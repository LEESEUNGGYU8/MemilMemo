"""메모 파일을 이 버전에 맞추는 길과, 그 앞뒤의 안전장치.

메모 파일의 모양은 더하기만 한다(표와 열을 새로 만들 뿐 있던 것을 바꾸거나 지우지
않는다). 그래서 옛 버전도 같은 파일을 열 수 있다. 그래도 업데이트한 뒤 처음 켤 때가
가장 조심할 때이므로, 파일에 손을 대기 전후로 다음을 지킨다.

1. 파일이 온전한지 먼저 본다. 상해 있으면 아무것도 쓰지 않고 그만둔다(백업으로
   되살리는 길은 main 이 맡는다).
2. 버전이 바뀌었거나 표를 더해야 하면 지금 내용을 ``update-backups`` 폴더에 떠 두고,
   그 사본이 원본과 같은지 줄 하나하나의 지문으로 대조한다. 대조가 끝나기 전에는
   메모 파일에 쓰지 않는다.
3. 표를 더하는 일은 한 묶음(트랜잭션)으로 한다. 끝내기 전에 있던 내용의 지문을 다시
   떠서 하나라도 달라졌으면 통째로 되돌린다. 도중에 꺼져도 SQLite 가 다음에 열 때
   되돌린다.
4. 사본을 만들지 못했는데 표를 더해야 하면 시작하지 않는다. 더할 것이 없으면(버전만
   바뀌었으면) 그대로 켜고, 다음에 켤 때 사본을 다시 떠 본다.
5. 더 새 버전이 모양을 바꿔 놓은 파일은 열지 않는다(``FORMAT``)."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

# 이 버전이 읽고 쓸 줄 아는 메모 파일의 모양. 옛 버전이 열면 안 되는 변경을 하게
# 되면 이 수를 올리고 파일의 ``PRAGMA user_version`` 에 적는다. 지금까지의 변경은 모두
# 더하기여서 파일에는 0 이 적혀 있다.
FORMAT = 1

SNAPSHOT_FOLDER = "update-backups"
SNAPSHOTS_KEPT = 2
# 사본을 뜨고도 남아 있어야 하는 디스크 공간(바이트).
_SPARE = 32 * 1024 * 1024
_VERSION_KEY = "app_version"
_SNAPSHOT_NAME = re.compile(r"^(.+)_before_(.+)_(\d{8}_\d{6})(?:-\d+)?\.sqlite3$")
_TABLE_NAME = re.compile(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", re.I)
_INDEX_NAME = re.compile(r"CREATE INDEX IF NOT EXISTS\s+(\w+)", re.I)

NO_SNAPSHOT, NEWER, CHANGED = "snapshot", "newer", "changed"


class UpdateHeld(sqlite3.OperationalError):
    """안전하게 맞출 수 없어 손대지 않고 그만뒀다. 메모 파일은 그대로다."""

    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.reason = reason


def statements(script: str) -> list[str]:
    """SQL 묶음을 문장 하나씩으로. ``executescript`` 는 트랜잭션을 끝내 버려 쓰지 않는다."""
    out, part = [], ""
    for line in script.splitlines(keepends=True):
        part += line
        if sqlite3.complete_statement(part):
            out.append(part.strip())
            part = ""
    return out


def _tables(conn: sqlite3.Connection) -> list[str]:
    return sorted(str(r[0]) for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite_%'"))


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(r[1]) for r in conn.execute(f'PRAGMA table_info("{table}")')]


def shape(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """표 이름에서 열 이름들로."""
    return {t: _columns(conn, t) for t in _tables(conn)}


def fingerprint(conn: sqlite3.Connection,
                tables: dict[str, list[str]]) -> dict[str, tuple[int, str]]:
    """표마다 줄 수와 내용의 지문. ``tables`` 에 적힌 열만 본다(새로 더한 열은 빼고
    대조하려고). 버전을 적는 줄은 바뀌는 것이 맞으므로 뺀다."""
    out: dict[str, tuple[int, str]] = {}
    for table, cols in tables.items():
        # 글을 바이트로 읽는다. 깨진 글자가 있어도 읽다가 멈추지 않는다.
        picked = ", ".join(f'typeof("{c}"), CAST("{c}" AS BLOB)' for c in cols)
        skip = f" WHERE key <> '{_VERSION_KEY}'" if table == "meta" else ""
        digest, count = hashlib.blake2b(digest_size=20), 0
        for row in conn.execute(f'SELECT {picked} FROM "{table}"{skip} ORDER BY rowid'):
            count += 1
            for value in row:
                raw = (b"\x00" if value is None
                       else value if isinstance(value, bytes) else str(value).encode("utf-8"))
                digest.update(len(raw).to_bytes(8, "little"))
                digest.update(raw)
        out[table] = (count, digest.hexdigest())
    return out


def _missing(conn: sqlite3.Connection, tables_sql: str, columns: dict, indexes_sql: str
             ) -> list[str]:
    """빠진 표, 열, 인덱스를 채우는 문장들. 다 있으면 빈 목록."""
    have = shape(conn)
    todo = []
    for sql in statements(tables_sql):
        m = _TABLE_NAME.search(sql)
        if m and m.group(1) not in have:
            todo.append(sql)
    for (table, column), kind in columns.items():
        if table in have and column not in have[table]:
            todo.append(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    indexes = {str(r[0]) for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index'")}
    for sql in statements(indexes_sql):
        m = _INDEX_NAME.search(sql)
        if m and m.group(1) not in indexes:
            todo.append(sql)
    return todo


def last_version(conn: sqlite3.Connection) -> str:
    """이 파일을 마지막으로 연 버전. 적혀 있지 않으면(1.2.0 까지) 빈 글."""
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (_VERSION_KEY,)).fetchone()
    except sqlite3.OperationalError:
        return ""
    return str(row[0]) if row and row[0] else ""


def bring_up_to_date(conn: sqlite3.Connection, path: Path, *, version: str,
                     tables_sql: str, columns: dict[tuple[str, str], str],
                     indexes_sql: str, snapshot: bool = True) -> Path | None:
    """열려 있는 메모 파일을 이 버전에 맞춘다. 떠 둔 사본의 경로를 돌려준다(없으면 None).

    ``snapshot`` 이 False 면 사본을 뜨지 않는다(방금 다른 파일에서 떠 온 임시 파일)."""
    found = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if found > FORMAT:
        raise UpdateHeld(NEWER, f"format {found}")
    before = shape(conn)
    todo = _missing(conn, tables_sql, columns, indexes_sql)
    if not todo and last_version(conn) == version:
        return None                 # 맞출 것이 없다. 한 글자도 쓰지 않는다.
    if not before:                  # 새로 만드는 파일
        _apply(conn, todo, {}, {}, version)
        return None

    result = "; ".join(str(r[0]) for r in conn.execute("PRAGMA quick_check"))
    if result != "ok":
        raise sqlite3.DatabaseError(result or "quick_check failed")
    was = fingerprint(conn, before)
    kept = None
    if snapshot:
        try:
            kept = _snapshot(conn, path, version, before, was)
        except (OSError, sqlite3.Error) as e:
            if todo:
                raise UpdateHeld(NO_SNAPSHOT, str(e)) from e
            return None             # 더할 것이 없다. 버전을 적지 않아 다음에 다시 뜬다.
    _apply(conn, todo, before, was, version)
    if kept is not None:
        _trim(kept.parent, path.stem)
    return kept


def _apply(conn: sqlite3.Connection, todo: list[str], before: dict, was: dict,
           version: str) -> None:
    """빠진 것을 더하고 버전을 적는다. 있던 내용이 달라졌으면 통째로 되돌린다."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        for sql in todo:
            conn.execute(sql)
        if before and fingerprint(conn, before) != was:
            raise UpdateHeld(CHANGED)
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                     (_VERSION_KEY, version))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _snapshot(conn: sqlite3.Connection, path: Path, version: str, tables: dict,
              was: dict) -> Path:
    """지금 내용을 떠서 원본과 같은지 대조한 뒤에만 제 이름을 준다."""
    folder = path.parent / SNAPSHOT_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    _clear_unfinished(folder, path.stem)
    need = path.stat().st_size + _SPARE
    if shutil.disk_usage(folder).free < need:
        raise OSError("not enough free space")
    safe = re.sub(r"[^0-9A-Za-z.]", "-", version) or "0"
    base = f"{path.stem}_before_{safe}_{datetime.now():%Y%m%d_%H%M%S}"
    dest, n = folder / f"{base}.sqlite3", 1
    while dest.exists():
        n += 1
        dest = folder / f"{base}-{n}.sqlite3"
    part = dest.with_name(dest.name + ".part")
    try:
        part.unlink(missing_ok=True)
        copy = sqlite3.connect(str(part))
        try:
            conn.backup(copy)
        finally:
            copy.close()
        with open(part, "rb+") as f:
            os.fsync(f.fileno())
        copy = sqlite3.connect(str(part))
        try:
            copy.execute("PRAGMA query_only = ON")
            if fingerprint(copy, tables) != was:
                raise sqlite3.DatabaseError("copy differs from the original")
        finally:
            copy.close()
        os.replace(part, dest)
    except BaseException:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return dest


def _clear_unfinished(folder: Path, stem: str) -> None:
    """사본을 뜨는 도중에 꺼져 남은 조각을 지운다. 제 이름을 얻은 사본은 건드리지 않는다."""
    for part in folder.glob("*.part"):
        m = _SNAPSHOT_NAME.match(part.name.removesuffix(".part"))
        if m and m.group(1) == stem:
            try:
                part.unlink()
            except OSError:
                pass


def list_snapshots(db_path: Path | str) -> list[Path]:
    """업데이트하기 전에 떠 둔 사본들(새것부터)."""
    db_path = Path(db_path)
    try:
        found = [(m.group(3), p.name, p) for p in (db_path.parent / SNAPSHOT_FOLDER).iterdir()
                 if (m := _SNAPSHOT_NAME.match(p.name)) and m.group(1) == db_path.stem]
    except OSError:
        return []
    return [p for _at, _name, p in sorted(found, reverse=True)]


def _trim(folder: Path, stem: str) -> None:
    for old in list_snapshots(folder.parent / f"{stem}.sqlite3")[SNAPSHOTS_KEPT:]:
        try:
            old.unlink()
        except OSError:
            pass


__all__ = ["CHANGED", "FORMAT", "NEWER", "NO_SNAPSHOT", "UpdateHeld", "bring_up_to_date",
           "fingerprint", "last_version", "list_snapshots", "shape", "statements"]
