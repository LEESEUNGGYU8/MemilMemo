"""배포했던 버전마다 그때의 모양 그대로인 메모 파일을 지금 버전으로 연다.

표의 모양은 각 버전의 코드가 실제로 만든 파일에서 옮겨 적었다. ``app/database.py`` 에서
가져오지 않는다(거기를 고치면 시험의 '옛 파일'까지 함께 바뀌어 버린다). 새 버전을
배포해 모양이 달라지면 ``RELEASES`` 에 한 줄을 더한다."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app import config, db_update
from app.database import SqliteRepository, check_database
from app.db_update import fingerprint, last_version, shape

_NOTES_FIRST = """
CREATE TABLE notes (
  id TEXT PRIMARY KEY, content TEXT NOT NULL DEFAULT '', color TEXT NOT NULL,
  width INTEGER NOT NULL DEFAULT 240, height INTEGER NOT NULL DEFAULT 200,
  created_by TEXT NOT NULL, created_at INTEGER NOT NULL, updated_by TEXT NOT NULL,
  updated_at INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1,
  deleted INTEGER NOT NULL DEFAULT 0%s
);
CREATE TABLE note_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, note_id TEXT NOT NULL, user TEXT NOT NULL,
  action TEXT NOT NULL, content_before TEXT, content_after TEXT, color_before TEXT,
  color_after TEXT, session_start INTEGER NOT NULL, session_end INTEGER NOT NULL
);
CREATE INDEX idx_hist_note ON note_history(note_id, session_end DESC);
"""
_FIRST = _NOTES_FIRST % ""
_FOLDERS = _NOTES_FIRST % ", folder_id TEXT, private_owner TEXT" + """
CREATE TABLE folders (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL DEFAULT '#FFE066',
  created_by TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
  private_owner TEXT, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_folders_owner ON folders(private_owner, deleted);
CREATE INDEX idx_notes_folder ON notes(folder_id, deleted);
"""
_META = _FOLDERS + "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);\n"
_TRASH = _META + """
CREATE TABLE trash (
  note_id TEXT PRIMARY KEY, deleted_at INTEGER NOT NULL, deleted_by TEXT NOT NULL DEFAULT ''
);
"""
_WIDGETS = _TRASH + """
CREATE TABLE note_reminders (note_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE note_notices (
  note_id TEXT PRIMARY KEY, owner TEXT NOT NULL, set_at INTEGER NOT NULL
);
CREATE TABLE note_seen (
  note_id TEXT NOT NULL, user TEXT NOT NULL, version INTEGER NOT NULL,
  seen_at INTEGER NOT NULL, PRIMARY KEY (note_id, user)
);
CREATE TABLE note_widgets (
  widget_id TEXT PRIMARY KEY, note_id TEXT NOT NULL, data TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE participants (name TEXT PRIMARY KEY, last_seen INTEGER NOT NULL);
CREATE TABLE note_mentions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, note_id TEXT NOT NULL,
  by_user TEXT NOT NULL, at INTEGER NOT NULL
);
"""
RELEASES = {
    "SyncNotes first": _FIRST,              # 폴더와 '나만 보기'가 생기기 전
    "SyncNotes 1.0.4-1.0.7": _FOLDERS,
    "1.0.0-1.0.3": _META,
    "1.0.4": _TRASH,
    "1.1.0-1.2.0": _WIDGETS,
}
_NOTE_COLUMNS = ["id", "content", "color", "width", "height", "created_by", "created_at",
                 "updated_by", "updated_at", "version", "deleted", "folder_id", "private_owner"]
_FOLDER_COLUMNS = ["id", "name", "color", "created_by", "created_at", "updated_at",
                   "private_owner", "deleted"]
_TEXTS = ["한글 <b>굵게</b>", "日本語", "荞麦便签", "😀🧡 é", "", "따옴표 ' \" ; -- 주석",
          "\t탭\r\n줄바꿈\n", "그림" + "A" * 30000]
_ROWS = {
    "folders": ("f1", "폴더 '업무'", "#FFE066", "지우", 1, 2, "하준", 0),
    "meta": ("host_id", "host-1234"),
    "trash": ("n3", 5, "하준"),
    "note_reminders": ("n1", '{"id": "r1", "text": "알림"}'),
    "note_notices": ("n1", "하준", 7),
    "note_seen": ("n1", "하준", 2, 8),
    "note_widgets": ("w1", "n1", '{"type": "dday", "title": "마감"}', 9),
    "participants": ("하준", 10),
    "note_mentions": (1, "서연", "n2", "하준", 11),
}


def _file(path: Path, release: str, count: int = 40) -> Path:
    conn = sqlite3.connect(str(path))
    conn.executescript(RELEASES[release])
    tables = shape(conn)
    for i in range(count):
        row = [f"n{i}", _TEXTS[i % len(_TEXTS)], "#FFE066", 240, 200, "지우", i, "하준", i + 1,
               1 + i % 5, 1 if i == 3 else 0]
        if "folder_id" in tables["notes"]:
            row += ["f1" if i % 2 else None, "하준" if i % 7 == 1 else None]
        conn.execute(f"INSERT INTO notes VALUES ({','.join('?' * len(row))})", row)
        conn.execute("INSERT INTO note_history VALUES (NULL, ?, '하준', 'edit', ?, ?, NULL,"
                     " '#FFE066', ?, ?)", (f"n{i}", None if i % 3 else "전", f"후 {i}", i, i + 1))
    for table, row in _ROWS.items():
        if table in tables:
            conn.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)
    conn.commit()
    conn.close()
    return path


def _content(path: Path, tables: dict | None = None) -> tuple[dict, dict]:
    conn = sqlite3.connect(str(path))
    try:
        tables = tables or shape(conn)
        return tables, fingerprint(conn, tables)
    finally:
        conn.close()


releases = pytest.mark.parametrize("release", list(RELEASES))


@releases
def test_every_row_of_a_released_file_survives(tmp_path, release):
    path = _file(tmp_path / "notes.sqlite3", release)
    tables, before = _content(path)
    repo = SqliteRepository(path)
    # 사본은 손대기 전과 모양까지 같고, 메모 파일의 있던 내용은 하나도 달라지지 않는다.
    assert _content(repo.update_snapshot) == (tables, before)
    assert _content(path, tables)[1] == before
    assert repo.check() == "" and last_version(repo._conn) == config.APP_VERSION
    live = [f"n{i}" for i in range(40) if i != 3]
    assert [n.id for n in repo.list_notes()] == live
    assert {n.id: n.content for n in repo.list_notes()}["n5"] == _TEXTS[5]
    repo.close()
    raw = path.read_bytes()
    again = SqliteRepository(path)              # 두 번째부터는 쓰지 않는다
    again.close()
    assert again.update_snapshot is None and path.read_bytes() == raw


@releases
def test_the_updated_file_has_only_columns_older_versions_know(tmp_path, release):
    """옛 버전은 notes 와 folders 의 열을 모두 ``Note``, ``Folder`` 에 넘긴다. 모르는 열이
    하나라도 있으면 되돌린 옛 버전이 켜지지 않는다."""
    path = _file(tmp_path / "notes.sqlite3", release)
    SqliteRepository(path).close()
    conn = sqlite3.connect(str(path))
    assert shape(conn)["notes"] == _NOTE_COLUMNS
    assert shape(conn)["folders"] == _FOLDER_COLUMNS
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    conn.close()


@releases
def test_a_backup_made_by_a_released_version_can_be_restored(tmp_path, release):
    backup = _file(tmp_path / "backup.sqlite3", release)
    raw = backup.read_bytes()
    repo = SqliteRepository(tmp_path / "notes.sqlite3")
    repo.restore_from(backup)
    assert len(repo.list_notes()) == 39 and repo.check() == ""
    repo.close()
    assert backup.read_bytes() == raw


@releases
def test_an_old_version_killed_while_writing_loses_nothing(tmp_path, release):
    """설치 프로그램은 켜져 있는 옛 버전을 강제로 끝낸다. 그때 쓰던 것이 파일에 반쯤
    남아 있어도, 새 버전은 쓰기 전의 온전한 내용에서 시작한다."""
    path = _file(tmp_path / "notes.sqlite3", release, count=200)
    tables, before = _content(path)
    code = ("import os, sqlite3\n"
            f"c = sqlite3.connect({str(path)!r})\n"
            "c.execute('PRAGMA cache_size = 5')\n"
            "c.execute('BEGIN IMMEDIATE')\n"
            "c.execute(\"UPDATE notes SET content = content || 'x', version = 99\")\n"
            "os._exit(9)\n")
    assert subprocess.run([sys.executable, "-c", code], env=dict(os.environ),
                          timeout=60).returncode == 9
    journal = path.with_name(path.name + "-journal")
    assert journal.stat().st_size > 0           # 정말로 쓰다 만 상태인가
    repo = SqliteRepository(path)
    assert _content(repo.update_snapshot)[1] == before
    repo.close()
    assert _content(path, tables)[1] == before and check_database(path) == ""


def test_a_file_held_by_another_program_is_left_alone(tmp_path, monkeypatch):
    path = _file(tmp_path / "notes.sqlite3", "1.0.4")
    tables, before = _content(path)
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda p, **kw: real(p, **{"timeout": 0.1, **kw}))
    holder = real(str(path))
    holder.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(sqlite3.OperationalError):
            SqliteRepository(path)
    finally:
        holder.rollback()
        holder.close()
    assert _content(path) == (tables, before)
    repo = SqliteRepository(path)               # 놓아주면 그대로 이어진다
    assert len(repo.list_notes()) == 39
    repo.close()


def test_the_current_version_can_be_read_back_from_its_own_copy(tmp_path):
    """업데이트 전 사본으로 되돌려도 같은 메모가 열린다."""
    path = _file(tmp_path / "notes.sqlite3", "1.1.0-1.2.0")
    repo = SqliteRepository(path)
    was = [(n.id, n.content, n.version) for n in repo.list_notes()]
    for n in repo.list_notes()[:5]:
        repo.trash_note(n.id, "지우")
    kept = db_update.list_snapshots(path)
    assert kept == [repo.update_snapshot]
    repo.restore_from(kept[0])
    assert [(n.id, n.content, n.version) for n in repo.list_notes()] == was
    repo.close()
