"""메모에 넣은 파일을 본문과 따로 보관하는 곳: 보관, 조각 받기, 걷어 내기, 백업과 되살리기."""
from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import attachments as at
from app.attachment_care import AttachmentCare
from app.background import Job
from app.database import SqliteRepository
from app.models import Note, new_id, now_ms


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _wait(check, ms=5000):
    for _ in range(ms // 10):
        if check():
            return True
        QTest.qWait(10)
    return check()


def _widget(digest: str) -> dict:
    return {"kind": "video", "file": {"hash": digest, "size": 3}}


def _note(repo, note_id=None):
    now = now_ms()
    n = Note(id=note_id or new_id(), content="<p>글</p>", color="#FFF59D", width=200, height=200,
             created_by="지우", updated_by="지우", created_at=now, updated_at=now)
    repo.insert_note(n)
    return n.id


# ── 보관 ──


def test_put_file_keeps_one_copy_and_leaves_source(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_bytes(b"x" * 3_000_000)
    store = at.BlobStore(tmp_path / "attachments")
    seen = []
    digest, size = store.put_file(src, progress=lambda done, total: seen.append((done, total)))
    assert (digest, size) == (_sha(b"x" * 3_000_000), 3_000_000)
    assert store.has(digest, size) and store.verify(digest)
    assert seen[-1] == (size, size)
    assert store.put_bytes(b"x" * 3_000_000)[0] == digest
    assert store.all() == [digest]
    assert src.read_bytes() == b"x" * 3_000_000
    assert list((store.root / "incoming").iterdir()) == []


def test_put_replaces_damaged_copy(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    digest, _ = store.put_bytes(b"hello world")
    store.path(digest).write_bytes(b"hellO world")      # 크기는 같고 내용이 상했다
    src = tmp_path / "f"
    src.write_bytes(b"hello world")
    store.put_file(src)
    assert store.verify(digest)


def test_put_refuses_big_empty_and_full_disk(tmp_path, monkeypatch):
    store = at.BlobStore(tmp_path / "s")
    empty = tmp_path / "e"
    empty.write_bytes(b"")
    with pytest.raises(at.StoreError) as e:
        store.put_file(empty)
    assert e.value.key == at.E_EMPTY
    src = tmp_path / "f"
    src.write_bytes(b"1234567890")
    monkeypatch.setattr(at, "MAX_BYTES", 5)
    with pytest.raises(at.StoreError) as e:
        store.put_file(src)
    assert e.value.key == at.E_TOO_BIG
    monkeypatch.setattr(at, "MAX_BYTES", 500)
    monkeypatch.setattr(at, "KEEP_FREE", 1 << 60)
    with pytest.raises(at.StoreError) as e:
        store.put_file(src)
    assert e.value.key == at.E_NO_SPACE
    assert store.all() == []


def test_cancel_leaves_nothing(tmp_path):
    src = tmp_path / "f"
    src.write_bytes(b"a" * 100)
    store = at.BlobStore(tmp_path / "s")
    with pytest.raises(at.Cancelled):
        store.put_file(src, cancelled=lambda: True)
    assert store.all() == [] and list((store.root / "incoming").iterdir()) == []


def test_paths_never_leave_the_folder(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    for bad in ("../../x", "a" * 63, "A" * 64, "", None, "g" * 64, "a" * 64 + "\n"):
        assert not store.has(bad)
        with pytest.raises((ValueError, TypeError)):
            store.path(bad)


def test_incoming_takes_chunks_in_order_and_checks_hash(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    data = b"0123456789" * 1000
    inc = store.begin(_sha(data), len(data))
    assert inc.write(0, data[:4000])
    assert not inc.write(0, data[:4000])            # 되풀이
    assert not inc.write(5000, data[5000:6000])     # 건너뜀
    assert not inc.write(4000, data + b"x")         # 약속한 크기를 넘는다
    assert inc.write(4000, data[4000:])
    assert inc.done() and inc.finish()
    assert store.verify(_sha(data))

    wrong = store.begin(_sha(b"other"), 5)
    wrong.write(0, b"OTHER")
    assert not wrong.finish()
    assert not store.has(_sha(b"other"))
    assert list((store.root / "incoming").iterdir()) == []


def test_copy_to_exports(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    digest, _ = store.put_bytes(b"movie")
    out = tmp_path / "out" / "영상.mp4"
    out.parent.mkdir()
    store.copy_to(digest, out)
    assert out.read_bytes() == b"movie"
    assert [p.name for p in out.parent.iterdir()] == ["영상.mp4"]


def test_hashes_in_finds_nested_and_unknown_shapes():
    a, b = "a" * 64, "0123456789abcdef" * 4
    text = json.dumps({"kind": "future", "x": [{"y": a}], b: 1, "z": "a" * 65, "n": a + "g"})
    assert at.hashes_in(text) == {a, b}
    assert at.hashes_in(None) == set()


# ── 어느 메모 파일이 쓰는가 ──


def test_repository_counts_files_and_forgets_after_purge(tmp_path):
    repo = SqliteRepository(tmp_path / "notes.sqlite3")
    nid, other = _note(repo), _note(repo)
    h = _sha(b"v")
    repo.put_widget("w1", nid, _widget(h))
    repo.put_widget("w2", other, _widget(h))
    assert repo.files_used() == {h: {nid, other}}
    repo.trash_note(nid, "지우")
    assert repo.files_used() == {h: {nid, other}}        # 휴지통에서 되살릴 수 있다
    repo.purge_note(nid)
    assert repo.files_used() == {h: {other}}
    repo.close()


def test_used_by_database_is_unknown_for_damaged_files(tmp_path):
    good = tmp_path / "notes.sqlite3"
    repo = SqliteRepository(good)
    repo.put_widget("w", _note(repo), _widget(_sha(b"v")))
    repo.close()
    assert at.used_by_database(good) == {_sha(b"v")}
    bad = tmp_path / "notes.damaged-1.sqlite3"
    bad.write_bytes(b"not a database at all" * 100)
    assert at.used_by_database(bad) is None
    empty = tmp_path / "empty.sqlite3"
    empty.write_bytes(b"")
    assert at.used_by_database(empty) is None
    assert at.kept_by([good]) == {_sha(b"v")}
    assert at.kept_by([good, bad]) is None


# ── 걷어 내기 ──


def _fresh(store):
    """다음 실행처럼: 이번 실행에서 쓴 표시가 없는 같은 폴더."""
    return at.BlobStore(store.root)


def test_sweep_marks_first_and_removes_only_after_grace(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    keep, _ = store.put_bytes(b"keep")
    drop, _ = store.put_bytes(b"drop")
    again = _fresh(store)
    assert at.sweep(again, {keep}, 100, now=1000) == []
    assert at.sweep(again, {keep}, 100, now=1099) == []
    assert again.has(drop)
    # 그 사이에 다시 쓰였다가 또 쓰지 않게 되면 처음부터 다시 센다.
    assert at.sweep(again, {keep, drop}, 100, now=1150) == []
    assert at.sweep(again, {keep}, 100, now=1200) == []
    assert at.sweep(again, {keep}, 100, now=1250) == []
    assert at.sweep(again, {keep}, 100, now=1300) == [drop]
    assert again.all() == [keep]


def test_sweep_does_nothing_when_unsure_or_in_use(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    digest, _ = store.put_bytes(b"v")
    assert at.sweep(_fresh(store), None, 0, now=10) == []
    assert not (store.root / "unused.json").exists()
    # 이번 실행에서 넣은 파일은 기간이 지나도 지우지 않는다.
    at.sweep(store, set(), 0, now=10)
    assert at.sweep(store, set(), 0, now=99) == []
    assert store.has(digest)


# ── 백업과 되살리기 ──


def test_back_up_and_heal(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    dest = at.BlobStore(tmp_path / "backup" / "attachments")
    a, _ = store.put_bytes(b"aaa")
    b, _ = store.put_bytes(b"bbb")
    gone = _sha(b"never")
    assert at.back_up(store, dest, {a, b, gone}) == {gone}
    assert dest.verify(a) and dest.verify(b)
    store.remove(a, force=True)
    healed, missing = at.heal(store, {a, b, gone}, [at.BlobStore(tmp_path / "no"), dest])
    assert healed == {a} and missing == {gone}
    assert store.verify(a)


def test_damaged_file_never_reaches_the_backup(tmp_path):
    store = at.BlobStore(tmp_path / "s")
    dest = at.BlobStore(tmp_path / "b")
    a, _ = store.put_bytes(b"aaaa")
    store.path(a).write_bytes(b"aaaX")
    assert at.back_up(store, dest, {a}) == {a}
    assert not dest.has(a)


# ── 돌보는 일(일꾼 스레드) ──


def test_job_reports_and_cancels(qapp):
    got = []
    job = Job(lambda j: (j.report(1), j.report(2), "끝")[-1])
    job.progress.connect(lambda v: got.append(("p", v)))
    job.finished.connect(lambda v: got.append(("f", v)))
    job.start()
    assert _wait(lambda: ("f", "끝") in got)
    assert got[0] == ("p", 2)

    bad = Job(lambda j: 1 / 0)
    bad.failed.connect(lambda e: got.append(type(e)))
    bad.start()
    assert _wait(lambda: ZeroDivisionError in got)

    late = []
    quiet = Job(lambda j: "x")
    quiet.finished.connect(late.append)
    quiet.start()
    quiet.cancel()
    assert quiet.wait(2)
    QTest.qWait(80)
    assert late == []


def test_care_backs_up_heals_and_sweeps(qapp, tmp_path, monkeypatch):
    data = tmp_path / "data"
    repo = SqliteRepository(data / "notes.sqlite3")
    store = at.BlobStore(data / at.FOLDER)
    used, _ = store.put_bytes(b"used")
    loose, _ = store.put_bytes(b"loose")
    repo.put_widget("w", _note(repo), _widget(used))
    care = AttachmentCare(_fresh(store), data, lambda: set(repo.files_used()),
                          backup_dir=lambda: data / "backups", grace=0)
    healed = []
    care.healed.connect(healed.extend)
    care.after_backup()
    assert _wait(lambda: not care.busy())
    backup = at.BlobStore(data / "backups" / at.FOLDER)
    assert backup.all() == [used]

    store.remove(used, force=True)
    care.heal()
    assert _wait(lambda: healed == [used])
    assert store.verify(used)

    care.sweep()                      # 표시
    assert _wait(lambda: not care.busy())
    assert store.has(loose)
    care.sweep()                      # 지우기
    assert _wait(lambda: not care.busy())
    assert store.all() == [used]
    care.stop()
    repo.close()


def test_care_keeps_files_of_old_copies(qapp, tmp_path):
    """업데이트 전 사본이나 옮겨 둔 메모 파일이 쓰는 파일은 지우지 않는다. 확인하지 못하는
    메모 파일이 있으면 아무것도 지우지 않는다."""
    data = tmp_path / "data"
    live = SqliteRepository(data / "notes.sqlite3")
    old = SqliteRepository(data / "update-backups" / "notes_before_1.2.0_x.sqlite3")
    store = at.BlobStore(data / at.FOLDER)
    kept, _ = store.put_bytes(b"old")
    loose, _ = store.put_bytes(b"loose")
    old.put_widget("w", _note(old), _widget(kept))
    old.close()
    bad = data / "notes.damaged-1.sqlite3"
    bad.write_bytes(b"broken" * 1000)
    care = AttachmentCare(_fresh(store), data, lambda: set(live.files_used()), grace=0)
    for _ in range(2):
        care.sweep()
        assert _wait(lambda: not care.busy())
    assert store.all() == sorted([kept, loose])
    bad.unlink()
    for _ in range(2):
        care.sweep()
        assert _wait(lambda: not care.busy())
    assert store.all() == [kept]
    care.stop()
    live.close()


def test_care_skips_when_backup_folder_is_away(qapp, tmp_path):
    data = tmp_path / "data"
    live = SqliteRepository(data / "notes.sqlite3")
    store = at.BlobStore(data / at.FOLDER)
    loose, _ = store.put_bytes(b"loose")
    care = AttachmentCare(_fresh(store), data, lambda: set(live.files_used()), grace=0,
                          backup_dir=lambda: tmp_path / "usb" / "backup")
    for _ in range(3):
        care.sweep()
        assert _wait(lambda: not care.busy())
    assert store.all() == [loose]
    care.stop()
    live.close()


def test_old_versions_ignore_the_folder(tmp_path):
    """표와 열을 더하지 않는다: 옛 버전이 그대로 여는 메모 파일이다."""
    repo = SqliteRepository(tmp_path / "notes.sqlite3")
    repo.close()
    conn = sqlite3.connect(tmp_path / "notes.sqlite3")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert not any("file" in t or "blob" in t or "attach" in t for t in tables)
