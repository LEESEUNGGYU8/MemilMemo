"""업데이트한 뒤 처음 켤 때의 안전장치: 사본, 대조, 한 묶음으로 더하기, 되돌리기."""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app import config, db_update
from app.database import SqliteRepository, check_database
from app.db_update import UpdateHeld, fingerprint, last_version, list_snapshots, shape
from app.models import Folder, Note

_V1_SQL = """
CREATE TABLE notes (
  id TEXT PRIMARY KEY, content TEXT NOT NULL DEFAULT '', color TEXT NOT NULL,
  width INTEGER NOT NULL DEFAULT 240, height INTEGER NOT NULL DEFAULT 200,
  created_by TEXT NOT NULL, created_at INTEGER NOT NULL, updated_by TEXT NOT NULL,
  updated_at INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1,
  deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE note_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, note_id TEXT NOT NULL, user TEXT NOT NULL,
  action TEXT NOT NULL, content_before TEXT, content_after TEXT, color_before TEXT,
  color_after TEXT, session_start INTEGER NOT NULL, session_end INTEGER NOT NULL
);
"""


def _old_file(path: Path, count: int = 5) -> Path:
    """첫 릴리스의 메모 파일(폴더도 비공개도 없던 때)."""
    conn = sqlite3.connect(str(path))
    conn.executescript(_V1_SQL)
    for i in range(count):
        conn.execute("INSERT INTO notes VALUES (?, ?, '#FFE066', 240, 200, '지우', ?, '지우', ?, 1, 0)",
                     (f"n{i}", f"옛 메모 {i} <b>굵게</b>", i, i))
        conn.execute("INSERT INTO note_history (note_id, user, action, content_before,"
                     " content_after, session_start, session_end) VALUES (?, '지우', 'edit', '', ?, 1, 2)",
                     (f"n{i}", f"이력 {i}"))
    conn.commit()
    conn.close()
    return path


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path: Path, table: str = "notes", cols: str = "id, content") -> list:
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute(f"SELECT {cols} FROM {table} ORDER BY rowid").fetchall()
    finally:
        conn.close()


def test_a_new_file_needs_no_copy_and_remembers_the_version(tmp_path):
    path = tmp_path / "notes.sqlite3"
    repo = SqliteRepository(path)
    assert repo.update_snapshot is None
    assert last_version(repo._conn) == config.APP_VERSION
    repo.close()
    assert not (tmp_path / db_update.SNAPSHOT_FOLDER).exists()


def test_the_same_version_opens_without_writing_a_byte(tmp_path):
    path = tmp_path / "notes.sqlite3"
    SqliteRepository(path).close()
    before = _file_hash(path)
    repo = SqliteRepository(path)
    repo.close()
    assert repo.update_snapshot is None and _file_hash(path) == before


def test_an_old_file_is_copied_first_and_keeps_every_row(tmp_path):
    path = _old_file(tmp_path / "notes.sqlite3")
    notes, history = _rows(path), _rows(path, "note_history", "*")
    repo = SqliteRepository(path)
    kept = repo.update_snapshot
    assert kept is not None and kept.parent.name == db_update.SNAPSHOT_FOLDER
    # 사본에는 손대기 전의 모양이 남는다.
    assert check_database(kept) == "" and _rows(kept) == notes
    conn = sqlite3.connect(str(kept))
    assert "folder_id" not in shape(conn)["notes"]
    conn.close()
    assert [(n.id, n.content) for n in repo.list_notes()] == notes
    assert repo.list_notes()[0].folder_id is None
    repo.insert_folder(Folder.new("업무", "지우"))
    repo.close()
    assert _rows(path, "note_history", "*") == history


def test_a_version_change_alone_also_keeps_a_copy(tmp_path, monkeypatch):
    path = tmp_path / "notes.sqlite3"
    repo = SqliteRepository(path)
    note = Note.new(user="지우")
    note.content = "업데이트 전"
    repo.insert_note(note)
    repo.close()
    kept = []
    for version in ("9.0.0", "9.0.1", "9.0.2", "9.0.3"):
        monkeypatch.setattr(config, "APP_VERSION", version)
        repo = SqliteRepository(path)
        kept.append(repo.update_snapshot)
        assert last_version(repo._conn) == version
        repo.close()
    assert all(kept)
    # 가장 새것 둘만 남는다.
    left = list_snapshots(path)
    assert len(left) == db_update.SNAPSHOTS_KEPT and kept[-1] in left
    assert _rows(left[0]) == [(note.id, "업데이트 전")]


@pytest.mark.parametrize("failure", ["space", "copy"])
def test_without_a_copy_the_old_file_is_not_touched(tmp_path, monkeypatch, failure):
    path = _old_file(tmp_path / "notes.sqlite3")
    before = _file_hash(path)
    if failure == "space":
        monkeypatch.setattr(db_update.shutil, "disk_usage",
                            lambda _p: shutil._ntuple_diskusage(10, 10, 0))
    else:
        # 떠 둔 사본이 원본과 다르게 나왔다.
        real, calls = fingerprint, []

        def wrong(conn, tables):
            calls.append(1)
            out = real(conn, tables)
            return out if len(calls) == 1 else {**out, "notes": (0, "")}
        monkeypatch.setattr(db_update, "fingerprint", wrong)
    with pytest.raises(UpdateHeld) as held:
        SqliteRepository(path)
    assert held.value.reason == db_update.NO_SNAPSHOT
    assert _file_hash(path) == before
    assert not list((tmp_path / db_update.SNAPSHOT_FOLDER).iterdir())


def test_when_nothing_is_added_a_failed_copy_does_not_stop_the_app(tmp_path, monkeypatch):
    path = tmp_path / "notes.sqlite3"
    SqliteRepository(path).close()
    monkeypatch.setattr(config, "APP_VERSION", "9.0.0")
    monkeypatch.setattr(db_update.shutil, "disk_usage",
                        lambda _p: shutil._ntuple_diskusage(10, 10, 0))
    repo = SqliteRepository(path)
    assert repo.update_snapshot is None and last_version(repo._conn) != "9.0.0"
    repo.close()
    monkeypatch.undo()
    monkeypatch.setattr(config, "APP_VERSION", "9.0.0")
    repo = SqliteRepository(path)           # 다음에 켤 때 다시 뜬다
    assert repo.update_snapshot is not None
    repo.close()


def test_a_change_to_existing_rows_rolls_everything_back(tmp_path, monkeypatch):
    path = _old_file(tmp_path / "notes.sqlite3")
    before = _rows(path)
    real = db_update._missing
    monkeypatch.setattr(db_update, "_missing", lambda *a: real(*a) + [
        "UPDATE notes SET content = '망가짐' WHERE id = 'n2'"])
    with pytest.raises(UpdateHeld) as held:
        SqliteRepository(path)
    assert held.value.reason == db_update.CHANGED
    assert _rows(path) == before
    conn = sqlite3.connect(str(path))
    assert set(shape(conn)) == {"notes", "note_history"}    # 더한 표도 남지 않는다
    conn.close()


def test_a_failed_statement_rolls_everything_back(tmp_path, monkeypatch):
    path = _old_file(tmp_path / "notes.sqlite3")
    before = _rows(path)
    real = db_update._missing
    monkeypatch.setattr(db_update, "_missing",
                        lambda *a: real(*a) + ["CREATE TABLE notes (broken)"])
    with pytest.raises(sqlite3.Error):
        SqliteRepository(path)
    conn = sqlite3.connect(str(path))
    assert set(shape(conn)) == {"notes", "note_history"}
    conn.close()
    assert _rows(path) == before
    monkeypatch.undo()
    repo = SqliteRepository(path)           # 다음에는 제대로 맞춰진다
    assert len(repo.list_notes()) == len(before)
    repo.close()


def test_losing_power_in_the_middle_leaves_the_old_content(tmp_path):
    """표를 더하는 도중에 프로세스가 죽어도 다음에 열면 손대기 전 내용이다."""
    path = _old_file(tmp_path / "notes.sqlite3", count=300)
    before = _rows(path)
    code = (
        "import os, sys; sys.path.insert(0, os.getcwd())\n"
        "from app import db_update\n"
        "from app.database import SqliteRepository\n"
        "real, calls = db_update.fingerprint, []\n"
        "def die(conn, tables):\n"
        "    calls.append(1)\n"
        "    if len(calls) == 3:\n"          # 원본, 사본, 그리고 더한 뒤
        "        conn.execute(\"UPDATE notes SET content = 'x'\")\n"
        "        conn.execute('PRAGMA cache_spill = ON')\n"
        "        os._exit(9)\n"
        "    return real(conn, tables)\n"
        "db_update.fingerprint = die\n"
        f"SqliteRepository({str(path)!r})\n")
    env = dict(os.environ)
    env["APPDATA"] = env.get("SYNCNOTES_TEST_REAL_APPDATA") or env.get("APPDATA", "")
    done = subprocess.run([sys.executable, "-c", code], env=env, timeout=60,
                          cwd=str(Path(__file__).resolve().parent.parent))
    assert done.returncode == 9
    assert _rows(path) == before and check_database(path) == ""


def test_a_copy_cut_off_in_the_middle_is_cleared_next_time(tmp_path):
    """사본을 뜨는 도중에 꺼지면 메모 파일만 한 조각이 남는다. 다음에 뜰 때 치운다."""
    path = _old_file(tmp_path / "notes.sqlite3")
    folder = tmp_path / db_update.SNAPSHOT_FOLDER
    folder.mkdir()
    cut = folder / "notes_before_1.3.0_20260101_000000.sqlite3.part"
    done = folder / "notes_before_1.2.0_20250101_000000.sqlite3"
    others = [folder / "other_before_1.3.0_20260101_000000.sqlite3.part", folder / "내 파일.part"]
    for p in (cut, done, *others):
        p.write_bytes(b"x" * 100)
    repo = SqliteRepository(path)
    repo.close()
    assert not cut.exists() and done.exists() and all(p.exists() for p in others)
    assert list_snapshots(path) == [repo.update_snapshot, done]


def test_a_damaged_file_is_not_written_to(tmp_path, monkeypatch):
    path = _old_file(tmp_path / "notes.sqlite3", count=400)
    raw = bytearray(path.read_bytes())
    raw[8192:12288] = b"\x5a" * 4096
    path.write_bytes(bytes(raw))
    before = _file_hash(path)
    with pytest.raises(sqlite3.DatabaseError):
        SqliteRepository(path)
    assert _file_hash(path) == before


def test_a_file_from_a_newer_format_is_left_alone(tmp_path):
    path = tmp_path / "notes.sqlite3"
    SqliteRepository(path).close()
    conn = sqlite3.connect(str(path))
    conn.execute(f"PRAGMA user_version = {db_update.FORMAT + 1}")
    conn.commit()
    conn.close()
    before = _file_hash(path)
    with pytest.raises(UpdateHeld) as held:
        SqliteRepository(path)
    assert held.value.reason == db_update.NEWER and _file_hash(path) == before


def test_text_that_is_not_utf8_does_not_stop_the_check(tmp_path):
    path = _old_file(tmp_path / "notes.sqlite3")
    conn = sqlite3.connect(str(path))
    conn.execute("UPDATE notes SET content = CAST(x'FFFE41' AS TEXT) WHERE id = 'n1'")
    conn.commit()
    conn.close()
    repo = SqliteRepository(path)
    assert repo.update_snapshot is not None
    raw = repo._conn.execute(
        "SELECT CAST(content AS BLOB) FROM notes WHERE id = 'n1'").fetchone()[0]
    assert bytes(raw) == b"\xff\xfeA"
    repo.close()


def test_restoring_a_damaged_backup_leaves_the_current_notes(tmp_path):
    repo = SqliteRepository(tmp_path / "notes.sqlite3")
    note = Note.new(user="지우")
    note.content = "지금 메모"
    repo.insert_note(note)
    bad = _old_file(tmp_path / "bad.sqlite3", count=400)
    raw = bytearray(bad.read_bytes())
    raw[8192:12288] = b"\x5a" * 4096
    bad.write_bytes(bytes(raw))
    with pytest.raises(sqlite3.Error):
        repo.restore_from(bad)
    assert [n.content for n in repo.list_notes()] == ["지금 메모"]
    assert not (tmp_path / "notes.sqlite3.restore").exists()
    good = _old_file(tmp_path / "good.sqlite3")
    old_id = repo.host_id()
    repo.restore_from(good)
    assert len(repo.list_notes()) == 5 and repo.host_id() != old_id
    repo.close()


def test_the_schema_script_splits_into_whole_statements():
    from app import database
    parts = db_update.statements(database._SCHEMA_TABLES)
    assert len(parts) == database._SCHEMA_TABLES.count("CREATE TABLE")
    assert all(p.startswith("CREATE TABLE IF NOT EXISTS") and p.endswith(";") for p in parts)
