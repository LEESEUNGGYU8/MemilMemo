"""Windows 10, 11 스티커 메모(plum.sqlite) 읽기.

스티커 메모는 DB 를 WAL 모드로 열어 두고 합치기(checkpoint)를 거의 하지 않아 내용이
대부분 ``plum.sqlite-wal`` 에 있다. 원본은 절대 sqlite3 로 열지 않는다(열었다 닫으면
WAL 이 합쳐져 지워지고, 지운 메모의 흔적도 사라진다). WAL 바이트를 먼저 메모리에
읽고, 그다음 본 파일을 읽어 임시 폴더의 사본만 연다. 스티커 메모 폴더에는 쓰지 않는다.

지운 메모(베타)는 WAL 프레임을 SQLite 레코드 단위로 풀어 찾는다. 메모 Id 마다 가장
나중 판을 고르고, 지금 있는 메모의 Id 는 뺀다(그것은 고치기 전 글이다)."""
from __future__ import annotations

import datetime as _dt
import re
import shutil
import sqlite3
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .model import (
    COLOR_BY_THEME, COLOR_YELLOW, LIST_BULLET, SOURCE_PLUM, Image, ImportedNote, Paragraph, Run,
    drop_duplicates, trim_paragraphs,
)

DB_NAME = "plum.sqlite"
WAL_SUFFIX = "-wal"
MAX_DB = 512 * 1024 * 1024
MAX_IMAGE = 32 * 1024 * 1024

# 칸 이름을 못 읽었을 때 쓰는 Note 표의 칸 순서(Windows 11, 2026 판).
NOTE_COLUMNS = [
    "Text", "WindowPosition", "IsOpen", "IsAlwaysOnTop", "CreationNoteIdAnchor", "Theme",
    "IsFutureNote", "RemoteId", "ChangeKey", "LastServerVersion", "RemoteSchemaVersion",
    "IsRemoteDataInvalid", "PendingInsightsScan", "Type", "Id", "ParentId", "CreatedAt",
    "DeletedAt", "UpdatedAt",
]
_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_DOTNET_EPOCH = _dt.datetime(1, 1, 1, tzinfo=_dt.timezone.utc)


def ticks_to_datetime(value) -> _dt.datetime | None:
    """.NET ticks(100ns, 0001-01-01 부터, UTC) → 시각."""
    if not isinstance(value, int) or value <= 0:
        return None
    try:
        when = _DOTNET_EPOCH + _dt.timedelta(microseconds=value // 10)
    except OverflowError:
        return None
    return when if 1995 <= when.year <= 2100 else None


# ── 글 ──

_TOKEN = re.compile(r"\\(id=[0-9a-fA-F-]{36}|[a-z]+)(-?\d+)?( ?)")
# 글자 서식(켜고 끄는 것). ``l`` 은 글머리 목록이다. 글머리 줄 앞에 ``\l`` 이 오고 다음 줄
# 앞에 ``\l0`` 이 온다(2026-12-02 에 사용자가 만든 실제 메모로 확인).
_TOGGLES = {"b": "bold", "i": "italic", "ul": "underline", "strike": "strike", "l": "list"}


def parse_text(text: str) -> list[Paragraph]:
    """Note.Text 를 문단들로. 줄마다 ``\\id=GUID`` 로 시작하고, 서식은 ``\\b`` ``\\b0`` 처럼
    켜고 끄는 제어어로 들어 있다. 아는 제어어만 서식으로 읽고 모르는 것은 글로 둔다
    (메모에 적은 ``C:\\Users`` 같은 글이 사라지지 않게)."""
    state = {"bold": False, "italic": False, "underline": False, "strike": False, "list": False}
    out: list[Paragraph] = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        para = Paragraph()
        listed = state["list"]
        pos = 0
        buf: list[str] = []

        def flush() -> None:
            if buf:
                para.add(Run("".join(buf), bold=state["bold"], italic=state["italic"],
                             underline=state["underline"], strike=state["strike"]))
                buf.clear()

        for m in _TOKEN.finditer(line):
            name, param = m.group(1), m.group(2)
            if name.startswith("id="):
                key = "id"
            elif name in _TOGGLES or name == "ulnone":
                key = name
            else:
                continue
            buf.append(line[pos:m.start()])
            flush()
            pos = m.end()
            if key == "id":
                continue
            if key == "ulnone":
                state["underline"] = False
                continue
            on = param is None or param != "0"
            state[_TOGGLES[key]] = on
            if key == "l" and on:
                listed = True
        buf.append(line[pos:])
        flush()
        if listed:
            para.list_kind = LIST_BULLET
        out.append(para)
    return trim_paragraphs(out)


def parse_position(value: str) -> tuple[str, tuple[int, int] | None, tuple[int, int] | None]:
    """``ManagedPosition=DeviceId:<모니터>;Position=x,y;Size=w,h`` → (모니터, 자리, 크기).
    자리는 그 모니터의 왼쪽 위 기준이다."""
    value = value or ""
    dev = re.search(r"DeviceId:(.*?)(?:;|$)", value)
    pos = re.search(r"Position=(-?\d+),(-?\d+)", value)
    size = re.search(r"Size=(\d+),(\d+)", value)
    return (dev.group(1) if dev else "",
            (int(pos.group(1)), int(pos.group(2))) if pos else None,
            (int(size.group(1)), int(size.group(2))) if size else None)


# ── SQLite 쪽과 레코드 ──

def _varint(b: bytes, i: int) -> tuple[int, int]:
    v = 0
    for k in range(9):
        c = b[i + k]
        if k == 8:
            return (v << 8) | c, i + 9
        v = (v << 7) | (c & 0x7F)
        if not c & 0x80:
            return v, i + k + 1
    return v, i + 9


def _record(payload: bytes, encoding: str) -> list | None:
    """레코드 하나를 값들로. 뒤가 잘렸으면 읽은 데까지(마지막 글은 잘린 채)."""
    try:
        hlen, j = _varint(payload, 0)
    except IndexError:
        return None
    if hlen < 2 or hlen > len(payload) or hlen > 512:
        return None
    types = []
    try:
        while j < hlen:
            t, j = _varint(payload, j)
            types.append(t)
    except IndexError:
        return None
    vals: list = []
    k = hlen
    for st in types:
        if st in (10, 11):
            return None
        if st == 0:
            vals.append(None)
        elif st in (1, 2, 3, 4, 5, 6):
            n = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 8}[st]
            if k + n > len(payload):
                return vals or None
            vals.append(int.from_bytes(payload[k:k + n], "big", signed=True))
            k += n
        elif st == 7:
            if k + 8 > len(payload):
                return vals or None
            vals.append(struct.unpack(">d", payload[k:k + 8])[0])
            k += 8
        elif st in (8, 9):
            vals.append(st - 8)
        else:
            n = (st - 12) // 2
            raw = payload[k:k + n]
            vals.append(raw if st % 2 == 0 else raw.decode(encoding, "replace"))
            k += n
            if k > len(payload):
                return vals
    return vals


@dataclass
class _Frame:
    index: int
    pgno: int
    page: bytes
    txn_end: int = 0      # 이 프레임이 든 트랜잭션의 마지막(커밋) 프레임 번호


class _Pages:
    """쪽 번호로 쪽 찾기(넘침 쪽을 따라갈 때). 레코드가 있던 트랜잭션이 끝난 때의 그 쪽,
    곧 그 커밋까지 쓴 같은 쪽 가운데 가장 나중 것을 쓴다. WAL 에 없으면 본 파일의 쪽이다
    (WAL 은 본 파일 다음의 변화만 담는다)."""

    def __init__(self, db: bytes, frames: list[_Frame], psize: int) -> None:
        self.db, self.psize = db, psize
        self.frames = frames
        self.by_page: dict[int, list[_Frame]] = {}
        for f in frames:
            self.by_page.setdefault(f.pgno, []).append(f)

    def get(self, pgno: int, near: int) -> bytes | None:
        cands = self.by_page.get(pgno) if near >= 0 else None
        if cands:
            until = self.frames[near].txn_end if near < len(self.frames) else near
            before = [f for f in cands if f.index <= until]
            if before:
                return max(before, key=lambda f: f.index).page
        off = (pgno - 1) * self.psize
        if pgno >= 1 and off + self.psize <= len(self.db):
            return self.db[off:off + self.psize]
        if cands:
            return min(cands, key=lambda f: f.index).page
        return None


def _leaf_records(page: bytes, pgno: int, psize: int, usable: int, pages: _Pages, near: int,
                  encoding: str):
    """표의 잎 쪽(0x0D)에 든 레코드들. (값들, 끝까지 읽었나)."""
    base = 100 if pgno == 1 else 0
    if len(page) < base + 8 or page[base] != 0x0D:
        return
    ncells = struct.unpack_from(">H", page, base + 3)[0]
    x = usable - 35
    m = ((usable - 12) * 32 // 255) - 23
    for c in range(min(ncells, (psize - base - 8) // 2)):
        ptr = struct.unpack_from(">H", page, base + 8 + 2 * c)[0]
        if ptr < base + 8 or ptr >= psize:
            continue
        try:
            plen, i = _varint(page, ptr)
            _rowid, i = _varint(page, i)
        except IndexError:
            continue
        if plen <= 0 or plen > MAX_DB:
            continue
        complete = True
        if plen <= x:
            payload = page[i:i + plen]
        else:
            k = m + ((plen - m) % (usable - 4))
            local = k if k <= x else m
            payload = page[i:i + local]
            if i + local + 4 > len(page):
                continue
            nxt = struct.unpack_from(">I", page, i + local)[0]
            seen: set[int] = set()
            chunks = [payload]
            have = len(payload)
            while have < plen and nxt and nxt not in seen:
                seen.add(nxt)
                opage = pages.get(nxt, near)
                if opage is None:
                    break
                chunk = opage[4:usable]
                chunks.append(chunk)
                have += len(chunk)
                nxt = struct.unpack_from(">I", opage, 0)[0]
            payload = b"".join(chunks)
            complete = have >= plen
            payload = payload[:plen]
        vals = _record(payload, encoding)
        if vals:
            yield vals, complete


def _wal_frames(wal: bytes) -> tuple[int, list[_Frame]]:
    if len(wal) < 32 or struct.unpack_from(">I", wal, 0)[0] not in (0x377F0682, 0x377F0683):
        return 0, []
    psize = struct.unpack_from(">I", wal, 8)[0]
    if psize == 1:
        psize = 65536
    if psize < 512 or psize & (psize - 1):
        return 0, []
    frames = []
    n = (len(wal) - 32) // (24 + psize)
    commits: set[int] = set()
    for f in range(n):
        off = 32 + f * (24 + psize)
        pgno, db_size = struct.unpack_from(">II", wal, off)
        frames.append(_Frame(f, pgno, wal[off + 24:off + 24 + psize]))
        if db_size:
            commits.add(f)
    # 커밋 프레임(머리에 DB 크기가 적힌 것)까지가 한 트랜잭션이다. 커밋 없이 끝난 뒤쪽은
    # 끝까지를 한 덩어리로 본다.
    end = n - 1
    for f in range(n - 1, -1, -1):
        if f in commits:
            end = f
        frames[f].txn_end = end
    return psize, frames


# ── 읽기 ──

@dataclass
class PlumResult:
    notes: list[ImportedNote]
    recovered: list[ImportedNote]


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    try:
        return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    except sqlite3.Error:
        return []


def _read_image(folder: Path, row: dict) -> Image | None:
    rel = str(row.get("LocalFileRelativePath") or "").replace("/", "\\").lstrip("\\")
    mid = str(row.get("Id") or "")
    mime = str(row.get("MimeType") or "")
    cands: list[Path] = []
    if rel:
        cands += [folder / rel, folder / "media" / rel, folder / "media" / Path(rel).name]
    media = folder / "media"
    if mid and media.is_dir():
        try:
            cands += sorted(p for p in media.iterdir() if p.name.startswith(mid))
        except OSError:
            pass
    root = folder.resolve()
    for path in cands:
        try:
            # 스티커 메모 폴더 밖을 가리키는 경로는 따르지 않는다.
            path.resolve().relative_to(root)
            if path.is_file() and 0 < path.stat().st_size <= MAX_IMAGE:
                return Image(path.read_bytes(), mime or _guess_mime(path.name),
                             str(row.get("AltText") or ""))
        except (OSError, ValueError):
            continue
    return None


def _guess_mime(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif",
            "bmp": "image/bmp", "webp": "image/webp"}.get(ext, "")


def _note_from_row(row: dict, *, deleted: bool = False, partial: bool = False) -> ImportedNote:
    monitor, pos, size = parse_position(str(row.get("WindowPosition") or ""))
    theme = str(row.get("Theme") or "").strip().lower()
    is_open = row.get("IsOpen")
    return ImportedNote(
        source=SOURCE_PLUM, key=f"plum:{row.get('Id')}",
        paragraphs=parse_text(row.get("Text") if isinstance(row.get("Text"), str) else ""),
        color=COLOR_BY_THEME.get(theme, COLOR_YELLOW), pos=pos, size=size, monitor=monitor,
        hidden=is_open == 0, created=ticks_to_datetime(row.get("CreatedAt")),
        modified=ticks_to_datetime(row.get("UpdatedAt")), deleted=deleted, partial=partial)


def snapshot(folder: Path) -> tuple[bytes, bytes]:
    """WAL 을 먼저, 그다음 본 파일을 메모리로 읽는다(둘 다 읽기만)."""
    wal_path = folder / (DB_NAME + WAL_SUFFIX)
    wal = b""
    if wal_path.is_file() and wal_path.stat().st_size <= MAX_DB:
        wal = wal_path.read_bytes()
    db_path = folder / DB_NAME
    if db_path.stat().st_size > MAX_DB:
        raise ValueError("file too large")
    return db_path.read_bytes(), wal


def read_plum(folder: Path, *, recover: bool = False) -> PlumResult:
    folder = Path(folder)
    db, wal = snapshot(folder)
    if db[:16] != b"SQLite format 3\x00":
        raise ValueError("not a SQLite database")
    tmp = Path(tempfile.mkdtemp(prefix="memil-sticky-"))
    try:
        (tmp / DB_NAME).write_bytes(db)
        if wal:
            (tmp / (DB_NAME + WAL_SUFFIX)).write_bytes(wal)
        conn = sqlite3.connect(str(tmp / DB_NAME))
        try:
            note_cols = _columns(conn, "Note") or NOTE_COLUMNS
            media_cols = _columns(conn, "Media")
            rows = [dict(zip(note_cols, r)) for r in conn.execute("SELECT * FROM Note")]
            media_rows = ([dict(zip(media_cols, r)) for r in conn.execute("SELECT * FROM Media")]
                          if media_cols else [])
        finally:
            conn.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    media_by_note: dict[str, list[dict]] = {}
    for m in media_rows:
        media_by_note.setdefault(str(m.get("ParentId") or ""), []).append(m)
    for items in media_by_note.values():
        items.sort(key=lambda m: m.get("CreatedAt") or 0)

    def attach(note: ImportedNote, nid: str, include_deleted: bool) -> None:
        for m in media_by_note.get(nid, []):
            if m.get("DeletedAt") and not include_deleted:
                continue
            image = _read_image(folder, m)
            if image is not None:
                note.images.append(image)

    notes, soft_deleted = [], []
    for row in rows:
        nid = str(row.get("Id") or "")
        if row.get("DeletedAt"):
            soft_deleted.append(row)
            continue
        note = _note_from_row(row)
        attach(note, nid, False)
        if not note.is_empty():
            notes.append(note)
    notes.sort(key=lambda n: n.created or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc))

    recovered: list[ImportedNote] = []
    if recover:
        active_ids = {str(r.get("Id")) for r in rows if not r.get("DeletedAt")}
        best: dict[str, tuple[int, dict, bool]] = {}

        def consider(row: dict, complete: bool) -> None:
            # 메모 Id 마다 글이 남은 가장 나중 판. 같은 때면 끝까지 읽은 것.
            nid = str(row.get("Id"))
            text = row.get("Text") if isinstance(row.get("Text"), str) else ""
            if nid in active_ids or not parse_text(text):
                return
            upd = row.get("UpdatedAt") if isinstance(row.get("UpdatedAt"), int) else 0
            have = best.get(nid)
            if have is None or upd > have[0] or (upd == have[0] and complete and not have[2]):
                best[nid] = (upd, row, complete)

        for row in soft_deleted:
            consider(row, True)
        for row, complete in _history(db, wal, note_cols):
            consider(row, complete)
        for nid, (_upd, row, complete) in best.items():
            note = _note_from_row(row, deleted=True, partial=not complete)
            attach(note, nid, True)
            recovered.append(note)
        recovered.sort(key=lambda n: n.modified or n.created
                       or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc))
        recovered = drop_duplicates(notes, recovered)
    return PlumResult(notes, recovered)


def _history(db: bytes, wal: bytes, note_cols: list[str]):
    """WAL 프레임과 본 파일의 쪽에 남은 Note 행들(옛 판 포함)."""
    psize, frames = _wal_frames(wal)
    if not psize and len(db) >= 100:
        psize = struct.unpack_from(">H", db, 16)[0]
        psize = 65536 if psize == 1 else psize
    if not psize:
        return
    reserved = db[20] if len(db) > 20 else 0
    usable = psize - reserved
    enc = {1: "utf-8", 2: "utf-16-le", 3: "utf-16-be"}.get(
        struct.unpack_from(">I", db, 56)[0] if len(db) >= 60 else 1, "utf-8")
    pages = _Pages(db, frames, psize)
    id_at = note_cols.index("Id") if "Id" in note_cols else -1
    text_at = note_cols.index("Text") if "Text" in note_cols else -1
    sources = [(f.page, f.pgno, f.index) for f in frames]
    for p in range(len(db) // psize):
        sources.append((db[p * psize:(p + 1) * psize], p + 1, -1))
    for page, pgno, near in sources:
        for vals, complete in _leaf_records(page, pgno, psize, usable, pages, near, enc):
            if len(vals) != len(note_cols) or id_at < 0:
                continue
            nid = vals[id_at]
            if not isinstance(nid, str) or not _GUID.match(nid):
                continue
            if text_at >= 0 and vals[text_at] is not None and not isinstance(vals[text_at], str):
                continue
            yield dict(zip(note_cols, vals)), complete
