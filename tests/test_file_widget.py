"""메모에 보관하는 파일: 추가하기, 다른 PC 에서 열기, 저장, 방식 바꾸기, 위험한 파일 막기."""
from __future__ import annotations

import os
import stat
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import attachments as at  # noqa: E402
from app import file_insert, i18n, opened_files, widgets  # noqa: E402
from app.network import blobs  # noqa: E402
from app.ui import edit_menu, link_open, media_save, theme  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402
from tests import media_samples as samples  # noqa: E402
from tests.two_pcs import HOST, World  # noqa: E402

HASH = "a" * 64
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows 파일 시스템의 기능")


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    monkeypatch.setattr(media_save, "_opened", {})
    w = World(qapp, tmp_path)
    yield w
    w.close()


@pytest.fixture
def launched(monkeypatch):
    """프로그램을 켜지 않고, 켜려던 경로만 모은다."""
    paths = []
    monkeypatch.setattr(link_open, "_start", lambda path, is_dir=False: paths.append(path))
    return paths


def sheet(world, name="견적 (최종).xlsx", body=b"PK\x03\x04" + b"cells" * 3000):
    path = world.tmp / name
    path.write_bytes(body)
    return str(path)


def ready(world, win, wid):
    return world.wait(lambda: world.data(win, wid).get("state") == "ready")


def there(world, win, wid):
    """``win`` 의 메모를 띄우고 그 위젯 칸을 준다."""
    note = win._stickies[world.nid]
    note.show()
    assert world.wait(lambda: wid in note._widget_views)
    return note, note._widget_views[wid]


def zone(path):
    try:
        with open(f"{path}:Zone.Identifier", encoding="ascii") as f:
            return f.read()
    except OSError:
        return ""


def press_card(block):
    hit = block.editor.find_hit(local="open")
    block.editor.trigger(dict(hit.action), block.editor.canvas.hit_rect(hit))


# ── 추가하고 다른 PC 에서 열기 ──

def test_a_file_added_on_one_pc_opens_on_another(world, launched):
    path = sheet(world)
    guest = world.guest()
    note, wid = world.add(world.win, path, file_insert.M_FILE)
    assert ready(world, guest, wid)
    os.remove(path)                                 # 원래 파일이 없어도 열린다
    note._commit_and_release()
    other, block = there(world, guest, wid)
    press_card(block)
    assert world.wait(lambda: bool(launched))
    copy = launched[0]
    assert os.path.basename(copy) == "견적 (최종).xlsx"
    assert open(copy, "rb").read() == b"PK\x03\x04" + b"cells" * 3000
    # 고쳐도 메모에 들어가지 않으므로 읽기 전용으로 열고 그렇게 알린다.
    assert not os.stat(copy).st_mode & stat.S_IWRITE
    assert other._lock_label.text() == i18n.t("attach.opened")
    if sys.platform == "win32":
        assert "ZoneId=3" in zone(copy)             # 다른 PC 에서 온 파일
    # 두 번 눌러도 한 번만 열린다.
    press_card(block)
    world.wait(lambda: False, 0.2)
    assert len(launched) == 1


def test_the_pc_that_added_the_file_opens_it_without_the_mark(world, launched):
    note, wid = world.add(world.win, sheet(world), file_insert.M_FILE)
    assert ready(world, world.win, wid)
    _note, block = there(world, world.win, wid)
    block.editor.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    assert world.wait(lambda: bool(launched))
    assert zone(launched[0]) == ""


def test_opening_needs_the_file_here_or_the_sharing_pc(world, launched, monkeypatch):
    guest = world.guest()
    _note, wid = world.add(world.win, sheet(world), file_insert.M_FILE)
    assert ready(world, guest, wid)
    other, block = there(world, guest, wid)
    hub = guest._media.hub
    assert world.wait(lambda: hub.have(world.data(guest, wid)["file"]))
    monkeypatch.setattr(hub.files, "is_open", lambda: False)
    monkeypatch.setattr(hub, "have", lambda ref: False)
    press_card(block)
    assert other._lock_label.text() == "공유 PC에 연결되면 열 수 있습니다."
    assert launched == []


def test_a_file_without_a_program_shows_the_windows_chooser(qapp, monkeypatch):
    asked = []

    def start(path, is_dir=False):
        error = OSError("no app")
        error.winerror = 1155
        raise error

    monkeypatch.setattr(link_open, "_start", start)
    monkeypatch.setattr(os, "startfile", lambda path, verb: asked.append((path, verb)),
                        raising=False)
    media_save._launch("a.zzz")
    assert asked == [("a.zzz", "openas")]


def test_saving_marks_files_from_another_pc(world, monkeypatch):
    guest = world.guest()
    _note, wid = world.add(world.win, sheet(world), file_insert.M_FILE)
    assert ready(world, guest, wid)
    saved = {}
    for win in (world.win, guest):
        dest = str(world.tmp / f"저장{len(saved)}.xlsx")
        asked = []
        monkeypatch.setattr(media_save.QFileDialog, "getSaveFileName", staticmethod(
            lambda _p, _t, name, kinds, d=dest: (asked.append((name, kinds)), (d, ""))[1]))
        note, block = there(world, win, wid)
        block.saveRequested.emit(block.data())
        assert world.wait(lambda n=note: n._lock_label.text() == i18n.t("attach.saved"))
        assert os.path.basename(asked[0][0]) == "견적 (최종).xlsx" and "*.xlsx" in asked[0][1]
        assert os.stat(dest).st_mode & stat.S_IWRITE        # 저장한 것은 고칠 수 있다
        saved[win is guest] = zone(dest)
    assert saved[False] == ""
    assert "ZoneId=3" in saved[True] or sys.platform != "win32"


# ── 넣지 않는 것 ──

def test_programs_become_links(world):
    for name in ("설치.exe", "정리.bat", "바로 가기.lnk", "꾸러미.appx"):
        note, wid = world.add(world.win, sheet(world, name), file_insert.M_FILE)
        assert wid is None and name.rsplit(".", 1)[0] in note._text.toPlainText(), name


def test_a_program_name_from_another_pc_is_never_a_ready_file(world, launched):
    """다른 PC 가 위젯 데이터를 직접 만들어 보내도 실행 파일은 열 수 있는 상태가 되지 않는다."""
    kind = widgets.get("file")
    for name in ("견적.exe", "견적.xlsx.scr", "a.bat ", "a.js", "a.lnk", "a.xlsx:x.exe"):
        data = kind.validate(dict(kind.new_data(HOST), name=name, state="ready",
                                  file=[HASH, 10]))
        assert data["state"] == "failed" and data["file"] is None, name
        fresh = kind.new_data(HOST, name=name)
        out, error = kind.apply_op(fresh, {"op": "ready", "file": [HASH, 10]}, HOST, 1)
        assert error, name
    # 확인을 지나친 이름이 있어도 실행되는 이름으로 저장하거나 열지 않는다.
    assert media_save.file_name({"kind": "file", "name": "a.exe"}) == "a.exe.bin"
    assert media_save.file_name({"kind": "file", "name": "..\\..\\a/b:c.xlsx"}) == "_.._a_b_c.xlsx"
    assert media_save.file_name({"kind": "file", "name": "con.xlsx"}) == "_con.xlsx"
    assert media_save.file_name({"kind": "file", "name": "a\u202excod.xlsx"}) == "a_xcod.xlsx"
    assert media_save.file_name({"kind": "file", "name": ""}) == "파일"


def test_an_empty_file_says_why(world):
    _note, wid = world.add(world.win, sheet(world, "빈.xlsx", b""), file_insert.M_FILE)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "failed")
    assert world.data(world.win, wid)["error"] == "blank"
    _note, block = there(world, world.win, wid)
    assert block.editor.find_hit(local="open") is None


def test_a_sharing_pc_of_the_last_version_gets_a_link(world, monkeypatch):
    """1.3 의 공유 PC 는 동영상과 슬라이드만 안다."""
    monkeypatch.setattr(world.server.files, "welcome",
                        lambda _nick: {"max": at.MAX_BYTES, "missing": []})
    guest = world.guest()
    assert guest._client.files.kinds == blobs.FIRST_KINDS
    note, wid = world.add(guest, sheet(world), file_insert.M_FILE)
    assert wid is None and "견적 (최종).xlsx" in note._text.toPlainText()
    assert note._lock_label.text() == i18n.t("attach.media_host_old")
    # 링크의 메뉴에도 그 방식이 없다(남는 방식이 하나뿐이면 메뉴를 두지 않는다).
    text = note._text
    assert text.link_modes(text.link_at(text.toPlainText().index("견적") + 1)[2]) == []
    # 동영상은 그대로 넣는다.
    _note, clip = world.add(guest, samples.video(world.tmp / "행사.avi"))
    assert clip is not None and ready(world, guest, clip)


# ── 방식 바꾸기 ──

def pick(menu, title):
    return next(a for a in menu.actions() if a.text() == title)


def test_a_file_becomes_a_player_and_comes_back(world):
    path = samples.video(world.tmp / "행사.avi")
    note, wid = world.add(world.win, path)
    assert ready(world, world.win, wid)
    os.remove(path)                                 # 보관한 파일로 만든다
    for mode, kind in (("file", "file"), ("player", "video")):
        before = set(note._widget_views)
        note._change_media_mode(wid, mode)
        assert world.wait(lambda b=before: set(note._widget_views) - b != set())
        wid = (set(note._widget_views) - before).pop()
        assert ready(world, world.win, wid)
        data = world.data(world.win, wid)
        assert (data["kind"], data["name"]) == (kind, "행사.avi")
        assert len(note._widget_views) == 1
    # 원래 있던 자리를 잊지 않고, 보관함 안의 경로를 그 자리로 여기지 않는다.
    assert world.win._media.source_of(wid, data) == os.path.abspath(path)


def test_the_card_menu_has_the_modes(world, monkeypatch):
    note, wid = world.add(world.win, sheet(world), file_insert.M_FILE)
    assert ready(world, world.win, wid)
    _note, block = there(world, world.win, wid)
    menu = block.build_menu()
    names = [a.text() for a in menu.actions() if a.text()]
    assert names[:3] == ["열기", "파일 저장…", "첨부 방식"]
    modes = pick(menu, "첨부 방식").menu()
    assert [(a.text(), a.isChecked()) for a in modes.actions()] == [("링크", False), ("파일", True)]
    pick(modes, "링크").trigger()
    assert world.wait(lambda: "견적 (최종).xlsx" in note._text.toPlainText())
    assert wid not in note._widget_views
    # 공유 PC 가 모르는 종류는 보이지 않는다.
    _note, clip = world.add(world.win, samples.video(world.tmp / "행사.avi"))
    note._sync_widget_views()
    monkeypatch.setattr(world.client.files, "kinds", blobs.FIRST_KINDS)
    seen = []
    monkeypatch.setattr(edit_menu, "run_menu",
                        lambda menu, _at: seen.extend(a.text() for a in menu.actions()))
    note._widget_views[clip]._show_modes(note.pos())
    assert seen == ["동영상 재생", "링크"]


def test_the_attach_menu_takes_any_file(world, monkeypatch):
    note = world.edit(world.win)
    good, bad = sheet(world), sheet(world, "설치.exe")
    monkeypatch.setattr("app.ui.sticky_note.QFileDialog.getOpenFileNames",
                        staticmethod(lambda *_a, **_k: ([good, bad], "")))
    note._attach_media("file")
    assert len(note._widget_data) == 1 and "설치.exe" in note._text.toPlainText()
    assert note._lock_label.text() == i18n.t("attach.program_link")


# ── 여는 사본 ──

def test_the_opened_copy_is_reused_until_someone_changes_it(tmp_path):
    store = at.BlobStore(tmp_path / at.FOLDER)
    digest, _size = store.put_bytes(b"one")
    first = opened_files.prepare(store, digest, "a.xlsx", mark=False)
    assert opened_files.prepare(store, digest, "a.xlsx", mark=False) == first
    os.chmod(first, stat.S_IREAD | stat.S_IWRITE)
    with open(first, "wb") as f:
        f.write(b"changed")
    again = opened_files.prepare(store, digest, "a.xlsx", mark=False)
    assert again != first and open(again, "rb").read() == b"one"
    assert open(first, "rb").read() == b"changed"           # 고친 사본은 남긴다
    assert store.verify(digest) and store.all() == [digest]


def test_old_copies_are_removed(tmp_path):
    store = at.BlobStore(tmp_path / at.FOLDER)
    old, _ = store.put_bytes(b"old")
    new, _ = store.put_bytes(b"new")
    first = opened_files.prepare(store, old, "old.xlsx", mark=False)
    past = time.time() - opened_files.KEEP_SECONDS - 60
    os.utime(os.path.dirname(first), (past, past))
    second = opened_files.prepare(store, new, "new.xlsx", mark=False)
    assert not os.path.exists(first) and os.path.exists(second)
    assert sorted(store.all()) == sorted([old, new])        # 보관한 파일은 지우지 않는다


def test_old_copies_are_removed_without_opening_another_file(qapp, tmp_path):
    """메모의 파일을 확인하지 못한 때에도(used 가 None) 열어 본 사본은 남지 않는다."""
    from app.attachment_care import AttachmentCare
    store = at.BlobStore(tmp_path / at.FOLDER)
    digest, _ = store.put_bytes(b"old")
    copy = opened_files.prepare(store, digest, "old.xlsx", mark=False)
    # 앱에서처럼 부모를 준다. 부모 없이 버리면 지우기로 한 일꾼과 함께 사라지며 Qt 가 죽는다.
    care = AttachmentCare(store, tmp_path, lambda: None, parent=qapp)

    def sweep():
        care.sweep()
        end = time.monotonic() + 5
        while care.busy() and time.monotonic() < end:
            qapp.processEvents()
            time.sleep(0.005)
        assert not care.busy()

    sweep()
    assert os.path.exists(copy)                 # 오늘 연 것은 남는다
    past = time.time() - opened_files.KEEP_SECONDS - 60
    os.utime(os.path.dirname(copy), (past, past))
    sweep()
    assert not os.path.exists(copy) and store.all() == [digest]
    care.stop()
    care.deleteLater()


@windows_only
def test_the_mark_is_what_windows_reads(tmp_path):
    path = tmp_path / "a.docm"
    path.write_bytes(b"x")
    opened_files.mark_from_elsewhere(path)
    assert zone(path) == "[ZoneTransfer]\nZoneId=3\n"
