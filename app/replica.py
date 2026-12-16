"""참여한 PC 에 두는 메모 사본.

메모의 원본은 공유를 시작한 PC 한 곳에 있다. 그 PC 가 고장 나면 메모가 모두
사라지므로, 참여한 PC 마다 받은 메모를 그대로 적어 둔다. 담는 것은 호스트가
이 PC 에 보내 준 것, 곧 공개 메모와 내 '나만 보기' 메모뿐이다. 남의 비공개
메모는 애초에 오지 않으므로 사본에도 없다.

사본은 호스트가 꺼져 있을 때 읽기 전용으로 보여 주는 데 쓴다.

가장 조심하는 일은 **멀쩡한 사본을 빈 내용으로 덮어쓰는 것**이다. 호스트의
디스크가 나가 메모 파일이 새로 만들어지면, 같은 주소로 다시 붙은 게스트는
메모가 하나도 없는 첫 상태를 받는다. 그대로 따라 지우면 마지막 남은 사본까지
없어진다. 그래서 받은 것이 다른 메모 묶음이면(식별값이 다르거나, 겹치는 메모가
하나도 없으면) 가지고 있던 사본을 지우지 않고 다른 이름으로 옮겨 둔다."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject

from .models import Folder, Note
from .network.client_base import ClientBase

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
  id         TEXT PRIMARY KEY,
  version    INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL DEFAULT 0,
  data       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS folders (
  id   TEXT PRIMARY KEY,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

# 옮겨 둔 옛 사본을 몇 벌까지 남길지.
KEEP_ARCHIVES = 5
# 옮겨 둔 지 이만큼 지나지 않은 사본은 개수가 넘쳐도 지우지 않는다. 공유 PC 인
# 척하는 상대가 서로 다른 메모 묶음을 잇달아 보내 진짜 사본을 밀어내지 못하게 한다.
ARCHIVE_MIN_AGE_DAYS = 30
_STAMP = "%Y%m%d_%H%M%S"


def _stamp(note: dict[str, Any]) -> tuple[int, int]:
    return int(note.get("version") or 0), int(note.get("updated_at") or 0)


def _older_than(archive: Path, now: datetime, days: int) -> bool:
    """옮겨 둔 사본이 ``days`` 일보다 오래됐는가. 이름에 적힌 때로 본다
    (읽지 못하면 오래되지 않은 것으로 보고 남긴다)."""
    m = re.search(r"\.archive-(\d{8}_\d{6})", archive.name)
    if not m:
        return False
    try:
        moved = datetime.strptime(m.group(1), _STAMP)
    except ValueError:
        return False
    return (now - moved).total_seconds() > days * 86400


def archive_paths(replica_path: Path) -> list[Path]:
    """다른 메모 묶음을 받느라 옮겨 둔 옛 사본들(새것부터)."""
    replica_path = Path(replica_path)
    pattern = re.compile(
        re.escape(replica_path.stem) + r"\.archive-(\d{8}_\d{6})(?:-(\d+))?"
        + re.escape(replica_path.suffix) + "$")
    found = []
    try:
        entries = list(replica_path.parent.iterdir())
    except OSError:
        return []
    for p in entries:
        m = pattern.match(p.name)
        if m and p.is_file():
            # 같은 초에 옮긴 것은 뒤에 붙은 번호가 클수록 새것이다.
            found.append(((m.group(1), int(m.group(2) or 1)), p))
    return [p for _key, p in sorted(found, key=lambda x: x[0], reverse=True)]


@dataclass
class CopyInfo:
    """이 PC 에 있는 사본 한 벌."""
    path: Path
    current: bool        # 지금 받고 있는 사본인가(아니면 옮겨 둔 옛 사본)
    synced_at: int       # 마지막으로 받은 시각(ms)
    host: str
    nickname: str
    host_id: str
    note_count: int
    # "copy": 공유 PC 에서 받아 둔 사본. "host": 이 PC 가 공유 PC 였을 때의 메모 파일.
    # "backup": 공유 PC 의 메모 파일을 떠 둔 백업(백업 폴더의 것이나 사용자가 고른 파일).
    kind: str = "copy"
    # 사용자가 직접 고르거나 끌어다 놓은 파일인가.
    picked: bool = False
    # 업데이트하기 전에 떠 둔 사본인가(``db_update``).
    before_update: bool = False


def read_copy(path: Path | str) -> tuple[list[dict[str, Any]], list[dict[str, Any]],
                                         dict[str, str]]:
    """사본 파일을 읽기만 한다: (메모들, 폴더들, 딸린 정보)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("PRAGMA query_only = ON")

        def rows(table: str) -> list[dict[str, Any]]:
            out = []
            for (raw,) in conn.execute(f"SELECT data FROM {table}"):
                try:
                    item = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if isinstance(item, dict) and item.get("id"):
                    out.append(item)
            return out

        meta = {str(k): str(v) for k, v in conn.execute("SELECT key, value FROM meta")}
        return rows("notes"), rows("folders"), meta
    finally:
        conn.close()


def copy_meta(path: Path | str) -> dict[str, str]:
    """사본 파일에 딸린 정보만 읽는다(메모는 읽지 않는다). 읽지 못하면 빈 dict."""
    path = Path(path)
    if not path.is_file():
        return {}
    try:
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("PRAGMA query_only = ON")
            return {str(k): str(v)
                    for k, v in conn.execute("SELECT key, value FROM meta")}
        finally:
            conn.close()
    except sqlite3.Error:
        return {}


def read_host_database(path: Path | str, nickname: str
                       ) -> tuple[list[dict[str, Any]], list[dict[str, Any]],
                                  dict[str, str]]:
    """이 PC 가 공유 PC 였을 때의 메모 파일을 읽기만 한다: (메모들, 폴더들, 딸린 정보).

    그 파일에는 모든 사람의 '나만 보기' 메모가 들어 있다. 공개 메모와
    ``nickname`` 의 것만 돌려준다(남의 비공개 폴더 안의 메모도 뺀다). 지운
    메모와 폴더는 넣지 않는다."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("PRAGMA query_only = ON")
        conn.row_factory = sqlite3.Row

        def mine(owner) -> bool:
            return not owner or owner == nickname

        folders = [dict(r) for r in conn.execute(
            "SELECT * FROM folders WHERE deleted = 0")]
        hidden = {f["id"] for f in folders if not mine(f.get("private_owner"))}
        folders = [f for f in folders if f["id"] not in hidden]
        notes = [dict(r) for r in conn.execute(
            "SELECT * FROM notes WHERE deleted = 0")]
        notes = [n for n in notes if mine(n.get("private_owner"))
                 and n.get("folder_id") not in hidden]
        meta = {str(k): str(v) for k, v in conn.execute("SELECT key, value FROM meta")}
    finally:
        conn.close()
    try:
        meta["synced_at"] = str(int(path.stat().st_mtime * 1000))
    except OSError:
        pass
    meta["nickname"] = nickname
    return notes, folders, meta


def read_source(info: CopyInfo, nickname: str = ""
                ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """목록의 한 줄(``list_copies`` 가 돌려준 것)을 읽는다."""
    if info.kind in ("host", "backup"):
        return read_host_database(info.path, nickname)
    return read_copy(info.path)


def file_kind(path: Path | str) -> str:
    """그 파일이 무엇인가: "backup"(공유 PC 의 메모 파일이나 그 백업), "copy"(참여한
    PC 가 받아 둔 사본), 둘 다 아니면 빈 글. 파일은 읽기만 한다."""
    from .database import _open_readonly, check_database

    path = Path(path)
    if not path.is_file() or check_database(path):
        return ""
    try:
        conn = _open_readonly(path)
        try:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return ""
    if {"id", "content", "color", "version", "deleted"} <= columns:
        return "backup"
    if {"id", "data"} <= columns and {"folders", "meta"} <= tables:
        return "copy"
    return ""


def backup_source(path: Path | str, *, picked: bool = False,
                  before_update: bool = False) -> CopyInfo:
    """백업 파일 하나를 목록의 한 줄로. 메모는 고를 때 읽는다(개수는 -1)."""
    from .backup import backup_time

    path = Path(path)
    return CopyInfo(path=path, current=False,
                    synced_at=int(backup_time(path) * 1000), host="", nickname="",
                    host_id="", note_count=-1, kind="backup", picked=picked,
                    before_update=before_update)


def source_from_file(path: Path | str) -> CopyInfo | None:
    """사용자가 고른 파일을 목록의 한 줄로. 메모 백업도 사본도 아니면 None."""
    path = Path(path)
    kind = file_kind(path)
    if kind == "backup":
        return backup_source(path, picked=True)
    if kind != "copy":
        return None
    try:
        notes, _folders, meta = read_copy(path)
    except (OSError, sqlite3.Error):
        return None
    try:
        synced = int(meta.get("synced_at") or 0)
    except ValueError:
        synced = 0
    return CopyInfo(path=path, current=False, synced_at=synced,
                    host=meta.get("host", ""), nickname=meta.get("nickname", ""),
                    host_id=meta.get("host_id", ""), note_count=len(notes),
                    picked=True)


def list_copies(replica_path: Path | str, host_db: Path | str | None = None,
                nickname: str = "") -> list[CopyInfo]:
    """이 PC 에 있는 사본들. 지금 사본이 먼저, 옮겨 둔 것은 새것부터.

    ``host_db`` 를 주면 이 PC 가 공유 PC 였을 때의 메모 파일도 끝에 넣는다
    (참여 중인 PC 에서만 준다. 사본으로 공유를 이어받았다가 원래 공유 PC 로
    돌아오면 그동안 쓴 메모가 거기에만 있다).

    메모가 하나도 없거나 읽지 못하는 파일은 넣지 않는다."""
    replica_path = Path(replica_path)
    out: list[CopyInfo] = []
    for path, current in [(replica_path, True)] + [
            (p, False) for p in archive_paths(replica_path)]:
        try:
            notes, _folders, meta = read_copy(path)
        except (OSError, sqlite3.Error):
            continue
        if not notes:
            continue
        try:
            synced = int(meta.get("synced_at") or 0)
        except ValueError:
            synced = 0
        out.append(CopyInfo(path=path, current=current, synced_at=synced,
                            host=meta.get("host", ""),
                            nickname=meta.get("nickname", ""),
                            host_id=meta.get("host_id", ""),
                            note_count=len(notes)))
    if host_db is not None:
        try:
            notes, _folders, meta = read_host_database(host_db, nickname)
        except (OSError, sqlite3.Error):
            notes = []
        if notes:
            out.append(CopyInfo(path=Path(host_db), current=False,
                                synced_at=int(meta.get("synced_at") or 0),
                                host="", nickname=nickname,
                                host_id=meta.get("host_id", ""),
                                note_count=len(notes), kind="host"))
    return out


def copy_to_show(replica_path: Path | str, address: str, nickname: str
                 ) -> Path | None:
    """공유 PC 에 붙기 전에 보여 줄 사본 파일. 없으면 None.

    붙으려는 주소에서 받은 사본을 고른다. 공유 PC 를 바꾼 직후에는 지금 사본이
    다른 공유 PC 의 것이므로, 옮겨 둔 것 가운데 그 주소에서 받은 것을 찾는다.
    다른 닉네임으로 받은 사본은 고르지 않는다(그 사람의 '나만 보기' 메모가 있다).
    주소가 적혀 있지 않은 사본은 지금 사본일 때만 고른다."""
    replica_path = Path(replica_path)
    for path in [replica_path] + archive_paths(replica_path):
        meta = copy_meta(path)
        if not meta or meta.get("nickname") != nickname:
            continue
        got = meta.get("address", "")
        if path == replica_path and (not got or not address):
            return path
        if got and got == address:
            return path
    return None


def missing_notes(copy_notes: list[dict[str, Any]],
                  host_notes: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """사본에는 있는데 지금 공유 PC 에는 없는 내용.

    공유 PC 에 그 메모가 아예 없거나, 있더라도 사본 쪽이 더 나중에 고친 다른
    내용이면 넣는다. 가져올 때는 새 메모로 만들기 때문에 있는 메모를 덮어쓰지
    않는다. 같은 글의 메모가 공유 PC 에 이미 있으면(앞서 가져온 것) 넣지 않는다:
    가져온 메모는 새 id 를 받으므로, id 만 보면 한 번 가져온 것이 다시 잡힌다.
    글이 없는 메모도 넣지 않는다."""
    have = {(n.get("content") or "") for n in host_notes.values()}
    out = []
    for note in copy_notes:
        content = note.get("content") or ""
        if not content or content in have:
            continue
        there = host_notes.get(note.get("id"))
        if there is None or (
                int(note.get("updated_at") or 0) > int(there.get("updated_at") or 0)):
            out.append(note)
    return out


def _put_extras(repo, extras: dict, note_ids: set, owner) -> None:
    """이어받는 PC 가 알던 공유 알림, 공지, 위젯을 새 메모 파일에 넣는다. 사본에 있는
    메모의 것만, 확인을 통과하는 것만 넣는다(하나가 잘못돼도 나머지는 넣는다)."""
    from . import reminders as rm
    from . import widgets
    for nid, raw in (extras.get("reminders") or {}).items():
        entry = rm.shared_from_dict(raw)
        if nid in note_ids and entry is not None:
            repo.set_reminder(nid, entry)
    for nid, who in (extras.get("notices") or {}).items():
        if nid in note_ids and isinstance(who, str) and who:
            repo.set_notice(nid, owner(who))
    for wid, pair in (extras.get("widgets") or {}).items():
        try:
            nid, data = pair
            if nid in note_ids and widgets.valid_id(wid):
                repo.put_widget(wid, nid, widgets.validate_any(data))
        except (TypeError, ValueError, widgets.WidgetError):
            continue


def build_host_database(copy_path: Path | str, db_path: Path | str,
                        nickname: str, extras: dict | None = None) -> Path | None:
    """사본으로 공유 PC 의 메모 파일을 새로 만든다(이 PC 가 공유를 이어받는다).

    이 PC 에 메모 파일이 이미 있으면 지우지 않고 옆으로 옮겨 둔다. 옮겨 둔 파일의
    경로를 돌려준다. 사본을 받을 때와 닉네임이 달라졌으면 '나만 보기' 메모의
    주인을 지금 닉네임으로 바꿔, 주인이 자기 메모를 못 보게 되는 일을 막는다.
    수정 이력은 사본에 없으므로 따라오지 않는다.

    ``extras`` 는 이 PC 가 알던 공유 알림, 공지, 위젯 데이터다(사본에는 메모와 폴더만
    있다). 넣지 않으면 이어받은 공유에서 사라지고, 다른 PC 의 공유 알림 사본도 비워진다."""
    from .backup import set_aside
    from .database import SqliteRepository

    copy_path, db_path = Path(copy_path), Path(db_path)
    notes, folders, meta = read_copy(copy_path)
    if not notes:
        raise ValueError("empty copy")
    was = meta.get("nickname", "")

    def owner(value):
        return nickname if (value and was and value == was) else (value or None)

    fresh = db_path.with_name(db_path.name + ".new")
    if fresh.exists():
        fresh.unlink()
    repo = SqliteRepository(fresh)
    try:
        folder_ids = set()
        for raw in folders:
            try:
                folder = Folder.from_dict(raw)
            except TypeError:
                continue
            folder.deleted = 0
            folder.private_owner = owner(folder.private_owner)
            repo.insert_folder(folder)
            folder_ids.add(folder.id)
        for raw in notes:
            try:
                note = Note.from_dict(raw)
            except TypeError:
                continue
            note.deleted = 0
            note.content = note.content or ""
            note.private_owner = owner(note.private_owner)
            if note.folder_id not in folder_ids:
                note.folder_id = None
            note.created_by = note.created_by or nickname
            note.updated_by = note.updated_by or note.created_by
            repo.insert_note(note)
        _put_extras(repo, extras or {}, {n.get("id") for n in notes if isinstance(n, dict)},
                    owner)
        # 그 공유에 참여하던 다른 PC 가 이 PC 를 찾았을 때 알아보게 한다.
        repo.set_took_over_from(meta.get("host_id", ""))
    finally:
        repo.close()
    kept = set_aside(db_path, "before-takeover")
    os.replace(fresh, db_path)
    return kept


def build_host_database_from_backup(backup_path: Path | str,
                                    db_path: Path | str) -> Path | None:
    """백업 파일의 내용으로 공유 PC 의 메모 파일을 새로 만든다(참여하던 PC 가 그
    백업으로 공유를 시작한다).

    고른 파일을 그대로 쓰지 않는다. 그 내용을 떠서 새 파일을 만든다. 이 PC 에 메모
    파일이 이미 있으면 지우지 않고 옆으로 옮겨 두고, 그 경로를 돌려준다. 새 파일은
    다른 메모 묶음으로 알아보게 식별값을 새로 받는다(옛 내용으로 돌아간 것이므로,
    참여한 PC 들이 가진 더 새로운 사본을 덮어쓰지 않게 한다)."""
    from .backup import set_aside
    from .database import SqliteRepository, check_database, snapshot_database

    backup_path, db_path = Path(backup_path), Path(db_path)
    if file_kind(backup_path) != "backup":
        raise ValueError("not a backup")
    fresh = db_path.with_name(db_path.name + ".new")
    if fresh.exists():
        fresh.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        snapshot_database(backup_path, fresh)
        problem = check_database(fresh)
        if problem:
            raise ValueError(problem)
        # 옛 버전의 백업일 수 있다. 빠진 표와 열을 채우고 식별값을 새로 받는다.
        repo = SqliteRepository(fresh, snapshot=False)
        try:
            repo.renew_host_id()
        finally:
            repo.close()
    except Exception:
        if fresh.exists():
            try:
                fresh.unlink()
            except OSError:
                pass
        raise
    kept = set_aside(db_path, "before-takeover")
    os.replace(fresh, db_path)
    return kept


class ReplicaStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        try:
            self._open()
        except sqlite3.DatabaseError:
            # 사본 파일이 상했다. 지우지 않고 옮겨 둔 뒤 새로 시작한다.
            self._close_quietly()
            self._move_aside("damaged")
            self._open()

    # ── 파일 ──

    def _open(self) -> None:
        conn = sqlite3.connect(str(self.path))
        self._conn = conn
        # 사본은 자주 조금씩 쓴다(누가 글을 쓸 때마다). 쓸 때마다 디스크를
        # 기다리지 않게 하되, 전원이 나가도 파일이 상하지는 않는 방식으로 둔다.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.executescript(_SCHEMA)
        conn.commit()
        conn.execute("SELECT count(*) FROM notes").fetchone()

    def _close_quietly(self) -> None:
        if self._conn is None:
            return
        try:
            self._conn.close()
        except sqlite3.Error:
            pass
        self._conn = None

    def close(self) -> None:
        self._close_quietly()

    def _move_aside(self, tag: str) -> Path | None:
        """지금 파일을 지우지 않고 다른 이름으로 옮긴다. 옮긴 경로를 돌려준다."""
        if not self.path.exists():
            return None
        base = f"{self.path.stem}.{tag}-{datetime.now().strftime(_STAMP)}"
        # 같은 초에 이미 옮긴 것이 있으면 번호를 하나 올린다. 지워져 빈 번호를
        # 다시 쓰지 않는다(다시 쓰면 새것이 옛것으로 보여 먼저 지워진다).
        taken = re.compile(re.escape(base) + r"(?:-(\d+))?"
                           + re.escape(self.path.suffix) + "$")
        used = [int(m.group(1) or 1) for p in self.path.parent.iterdir()
                if (m := taken.match(p.name))]
        n = max(used, default=0) + 1
        kept = self.path.with_name(
            f"{base}{self.path.suffix}" if n == 1
            else f"{base}-{n}{self.path.suffix}")
        os.replace(self.path, kept)
        for extra in ("-wal", "-shm"):
            side = self.path.with_name(self.path.name + extra)
            if side.exists():
                os.replace(side, kept.with_name(kept.name + extra))
        return kept

    def archives(self) -> list[Path]:
        """다른 메모 묶음을 받느라 옮겨 둔 옛 사본들(새것부터)."""
        return archive_paths(self.path)

    def _archive(self, host_id: str = "") -> None:
        """지금 사본을 옮겨 두고 새로 시작한다.

        ``host_id`` 의 공유 PC 에서 전에 받아 옮겨 둔 사본이 있으면 그것을 도로
        가져와 이어 쓴다. 공유 PC 둘을 오가는 PC 에 오갈 때마다 사본이 한 벌씩
        쌓이지 않고, 공유 PC 마다 한 벌만 남는다."""
        self._close_quietly()
        back = self._archive_of(host_id) if host_id else None
        self._move_aside("archive")
        if back is not None:
            os.replace(back, self.path)
            for extra in ("-wal", "-shm"):
                side = back.with_name(back.name + extra)
                if side.exists():
                    os.replace(side, self.path.with_name(self.path.name + extra))
        now = datetime.now()
        for old in self.archives()[KEEP_ARCHIVES:]:
            if not _older_than(old, now, ARCHIVE_MIN_AGE_DAYS):
                continue
            for extra in ("", "-wal", "-shm"):
                try:
                    old.with_name(old.name + extra).unlink()
                except OSError:
                    pass
        try:
            self._open()
        except sqlite3.DatabaseError:
            # 도로 가져온 사본이 상해 있다. 지우지 않고 옮겨 둔 뒤 새로 시작한다.
            self._close_quietly()
            self._move_aside("damaged")
            self._open()

    def _archive_of(self, host_id: str) -> Path | None:
        """옮겨 둔 사본 가운데 ``host_id`` 의 공유 PC 에서 받은 가장 새것."""
        for path in self.archives():
            if copy_meta(path).get("host_id") == host_id:
                return path
        return None

    # ── 읽기 ──

    def meta(self) -> dict[str, str]:
        rows = self._conn.execute("SELECT key, value FROM meta").fetchall()
        return {str(k): str(v) for k, v in rows}

    def note_ids(self) -> set[str]:
        return {r[0] for r in self._conn.execute("SELECT id FROM notes")}

    def is_empty(self) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM notes LIMIT 1").fetchone() is None

    def load(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """(메모들, 폴더들). 읽지 못하는 줄은 건너뛴다."""
        def rows(table: str) -> list[dict[str, Any]]:
            out = []
            for (raw,) in self._conn.execute(f"SELECT data FROM {table}"):
                try:
                    item = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if isinstance(item, dict) and item.get("id"):
                    out.append(item)
            return out
        return rows("notes"), rows("folders")

    # ── 쓰기 ──

    def _is_other_dataset(self, host_id: str, incoming: set[str]) -> bool:
        """받은 첫 상태가 지금 사본과 다른 메모 묶음의 것인가."""
        mine = self.note_ids()
        known = self.meta().get("host_id", "")
        if not mine:
            # 잃을 것은 없다. 다만 이 공유 PC 에서 받아 옮겨 둔 사본이 있으면 그것을
            # 도로 가져와 이어 쓴다. 빈 사본에 새로 받아 적으면 옮겨 둔 것과 두
            # 벌이 되고, 메모가 없는 공유 PC 를 오갈 때마다 한 벌씩 는다.
            return bool(host_id and known != host_id
                        and self._archive_of(host_id) is not None)
        if known and host_id:
            return known != host_id
        # 식별값을 모른다(옛 버전 호스트). 겹치는 메모가 하나도 없으면 다른 묶음이다.
        return not (mine & incoming)

    def apply_snapshot(self, notes: list[dict[str, Any]],
                       folders: list[dict[str, Any]], *, host_id: str = "",
                       host: str = "", address: str = "",
                       nickname: str = "") -> bool:
        """호스트가 보낸 첫 상태에 사본을 맞춘다.

        다른 메모 묶음이면 지금 사본을 옮겨 두고 새로 시작한다(그때 True)."""
        notes = [n for n in notes if isinstance(n, dict) and n.get("id")]
        folders = [f for f in folders if isinstance(f, dict) and f.get("id")]
        incoming = {n["id"] for n in notes}
        archived = self._is_other_dataset(host_id, incoming)
        if archived:
            self._archive(host_id)
        c = self._conn
        have = {r[0]: (int(r[1]), int(r[2])) for r in c.execute(
            "SELECT id, version, updated_at FROM notes")}
        with c:
            for n in notes:
                # 바뀐 메모만 다시 쓴다(그림이 든 메모는 몇 MB 씩 된다).
                if have.get(n["id"]) != _stamp(n):
                    self._put_note(n)
            gone = [(nid,) for nid in have if nid not in incoming]
            c.executemany("DELETE FROM notes WHERE id = ?", gone)
            c.execute("DELETE FROM folders")
            c.executemany(
                "INSERT INTO folders (id, data) VALUES (?, ?)",
                [(f["id"], json.dumps(f, ensure_ascii=False)) for f in folders])
            self._put_meta(host_id=host_id, host=host, address=address,
                           nickname=nickname)
        return archived

    def _put_note(self, note: dict[str, Any]) -> None:
        version, updated_at = _stamp(note)
        self._conn.execute(
            "INSERT OR REPLACE INTO notes (id, version, updated_at, data)"
            " VALUES (?, ?, ?, ?)",
            (note["id"], version, updated_at,
             json.dumps(note, ensure_ascii=False)))

    def _put_meta(self, **values: str) -> None:
        values["synced_at"] = str(int(time.time() * 1000))
        self._conn.executemany(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [(k, str(v)) for k, v in values.items()])

    def upsert_note(self, note: dict[str, Any]) -> None:
        if not note.get("id"):
            return
        with self._conn:
            self._put_note(note)
            self._put_meta()

    def delete_note(self, note_id: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            self._put_meta()

    def upsert_folder(self, folder: dict[str, Any]) -> None:
        if not folder.get("id"):
            return
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO folders (id, data) VALUES (?, ?)",
                (folder["id"], json.dumps(folder, ensure_ascii=False)))
            self._put_meta()

    def delete_folder(self, folder_id: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            self._put_meta()


class ReplicaSync(QObject):
    """호스트에서 오는 변화를 사본에 그대로 옮겨 적는다.

    화면(메인 창)과는 따로 듣는다. 화면은 응답을 기다리지 않고 먼저 고쳐
    보여 주기도 하지만, 사본에는 호스트가 확정해 보낸 것만 들어간다.

    사본을 쓰다 문제가 생겨도 앱은 멈추지 않는다. 그때는 적기를 그만둔다."""

    def __init__(self, store: ReplicaStore, client: ClientBase,
                 address: str = "", parent: QObject | None = None):
        super().__init__(parent)
        self._store: ReplicaStore | None = store
        self._client = client
        self._address = address
        client.welcomed.connect(self._on_welcomed)
        client.noteCreated.connect(lambda n: self._guard(self._upsert_note, n))
        client.noteUpdated.connect(lambda n: self._guard(self._upsert_note, n))
        client.noteDeleted.connect(
            lambda nid: self._guard(lambda s: s.delete_note(nid)))
        client.folderCreated.connect(
            lambda f: self._guard(lambda s: s.upsert_folder(f)))
        client.folderUpdated.connect(
            lambda f: self._guard(lambda s: s.upsert_folder(f)))
        client.folderDeleted.connect(
            lambda fid: self._guard(lambda s: s.delete_folder(fid)))

    @staticmethod
    def _upsert_note(store: ReplicaStore, note: dict) -> None:
        store.upsert_note(note)

    def _guard(self, fn, *args) -> None:
        if self._store is None:
            return
        try:
            if args:
                fn(self._store, *args)
            else:
                fn(self._store)
        except (sqlite3.Error, OSError):
            self._store = None

    def _on_welcomed(self, data: dict) -> None:
        # 붙은 주소는 도중에 바뀔 수 있다(주소가 바뀐 공유 PC 를 찾아갔다).
        host, port = self._client.address()
        if host:
            self._address = f"{host}:{port}"

        def apply(store: ReplicaStore) -> None:
            store.apply_snapshot(
                list(data.get("notes") or []), list(data.get("folders") or []),
                host_id=str(data.get("host_id") or ""),
                host=str(data.get("host") or ""),
                address=self._address,
                nickname=self._client.nickname())
        self._guard(apply)
