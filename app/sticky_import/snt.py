"""옛 스티커 메모(Windows 7, 8)의 StickyNotes.snt 읽기.

파일은 복합 파일(MS-CFB)이다. 메모마다 저장소 하나(이름은 GUID v1 의 앞 20자)가 있고 그 안의
스트림 ``0`` 이 RTF, ``3`` 이 서식 없는 글이다(``3`` 은 늦게 고쳐지거나 잘려 있어 RTF 를 못 읽을
때만 쓴다). 루트의 ``Metafile`` 에 메모마다 화면 자리, 처음 띄운 시각, 색 번호, 메모 Id 가
있다(구조체를 통째로 적은 것이라 32비트 판은 칸 위치가 다를 수 있어, 값의 모양으로 찾는다).

``recover`` 를 켜면 파일의 빈 섹터에 남은 지운 메모의 RTF 와 글 조각도 찾는다(베타)."""
from __future__ import annotations

import datetime as _dt
import re
import struct
from dataclasses import dataclass

from .cfb import TYPE_STORAGE, TYPE_STREAM, CompoundFile
from .model import (
    COLOR_BY_SNT, COLOR_YELLOW, SOURCE_SNT, ImportedNote, drop_duplicates, plain_paragraphs,
    text_key, trim_paragraphs,
)
from .rtf import parse_rtf

_ID_RE = re.compile(rb"(?:[0-9a-fA-F-]\x00){8,40}")
_GUID_HEAD = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-")
_GREGORIAN = _dt.datetime(1582, 10, 15, tzinfo=_dt.timezone.utc)


@dataclass
class MetaRecord:
    pos: tuple[int, int] | None = None
    size: tuple[int, int] | None = None
    shown: _dt.datetime | None = None
    color: int | None = None


def guid_time(name: str) -> _dt.datetime | None:
    """GUID v1 의 시각(만든 때, UTC). v1 이 아니거나 말이 안 되는 시각이면 None."""
    if not _GUID_HEAD.match(name):
        return None
    low, mid, hi = name[0:8], name[9:13], name[14:18]
    if hi[0] != "1":
        return None
    ticks = ((int(hi, 16) & 0x0FFF) << 48) | (int(mid, 16) << 32) | int(low, 16)
    try:
        when = _GREGORIAN + _dt.timedelta(microseconds=ticks // 10)
    except OverflowError:
        return None
    return when if 1995 <= when.year <= 2100 else None


def _systemtime(buf: bytes, at: int) -> _dt.datetime | None:
    if at < 0 or at + 16 > len(buf):
        return None
    y, mo, dow, d, h, mi, s, ms = struct.unpack_from("<8H", buf, at)
    if not (1995 <= y <= 2100 and 1 <= mo <= 12 and dow <= 6 and 1 <= d <= 31
            and h <= 23 and mi <= 59 and s <= 59 and ms <= 999):
        return None
    try:
        return _dt.datetime(y, mo, d, h, mi, s, ms * 1000, tzinfo=_dt.timezone.utc)
    except ValueError:
        return None


def _rect(buf: bytes, at: int) -> tuple[int, int, int, int] | None:
    if at < 0:
        return None
    left, top, right, bottom = struct.unpack_from("<4i", buf, at)
    w, h = right - left, bottom - top
    if not (-32768 < left < 32768 and -32768 < top < 32768 and 20 <= w <= 10000 and 20 <= h <= 10000):
        return None
    return left, top, w, h


def parse_metafile(meta: bytes, names: list[str]) -> dict[str, MetaRecord]:
    """Metafile 에서 메모 Id 마다 자리, 크기, 처음 띄운 시각, 색을 찾는다.

    레코드 끝의 Id 둘 가운데 두 번째가 그 레코드의 메모이고 첫 번째는 다음 메모다(원형
    목록). 그 앞쪽에서 SYSTEMTIME 모양을 찾고, 바로 앞 16바이트를 RECT, 바로 뒤 4바이트를
    색 번호로 읽는다."""
    wanted = set(names)
    strings = [(m.start(), m.end(), m.group().decode("utf-16-le")) for m in _ID_RE.finditer(meta)]
    own: dict[str, int] = {}
    for k, (start, _end, text) in enumerate(strings):
        if text not in wanted or text in own:
            continue
        if k and 0 <= start - strings[k - 1][1] <= 80:
            own[text] = strings[k - 1][0]
    for text in wanted - set(own):
        hits = [s for s, _e, t in strings if t == text]
        if len(hits) == 1:
            own[text] = hits[0]
    out: dict[str, MetaRecord] = {}
    for name, block in own.items():
        rec = MetaRecord()
        for at in range(block - 16, max(15, block - 240) - 1, -2):
            when = _systemtime(meta, at)
            rect = _rect(meta, at - 16) if when else None
            if when and rect:
                rec.shown = when
                rec.pos, rec.size = (rect[0], rect[1]), (rect[2], rect[3])
                if at + 20 <= len(meta):
                    color = struct.unpack_from("<I", meta, at + 16)[0]
                    rec.color = color if color < 64 else None
                break
        out[name] = rec
    return out


@dataclass
class SntResult:
    notes: list[ImportedNote]
    recovered: list[ImportedNote]


def read_snt(raw: bytes, *, recover: bool = False) -> SntResult:
    cf = CompoundFile(raw)
    kids = cf.children(cf.root)
    storages = [e for e in kids if e.type == TYPE_STORAGE]
    meta = next((cf.stream(e) for e in kids if e.type == TYPE_STREAM and e.name == "Metafile"), b"")
    records = parse_metafile(meta, [e.name for e in storages]) if meta else {}
    notes: list[ImportedNote] = []
    for st in storages:
        streams = {e.name: e for e in cf.children(st) if e.type == TYPE_STREAM}
        rtf = cf.stream(streams["0"]) if "0" in streams else b""
        plain = (cf.stream(streams["3"]).decode("utf-16-le", "replace").split("\0", 1)[0]
                 if "3" in streams else "")
        result = parse_rtf(rtf) if rtf else None
        paragraphs = result.paragraphs if result else []
        if not any(p.text.strip() for p in paragraphs) and plain.strip():
            paragraphs = trim_paragraphs(plain_paragraphs(plain))
        rec = records.get(st.name, MetaRecord())
        notes.append(ImportedNote(
            source=SOURCE_SNT, key=f"snt:{st.name}", paragraphs=paragraphs,
            color=COLOR_BY_SNT.get(rec.color, COLOR_YELLOW) if rec.color is not None else COLOR_YELLOW,
            pos=rec.pos, size=rec.size,
            created=guid_time(st.name) or rec.shown, modified=st.mtime))
    notes.sort(key=lambda n: (n.created or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc)))
    recovered = drop_duplicates(notes, carve(cf)) if recover else []
    return SntResult([n for n in notes if not n.is_empty()], recovered)


# ── 지운 메모(베타) ──

_RTF_START = b"{\\rtf"


def _rtf_span(blob: bytes, start: int) -> tuple[bytes, bool]:
    """``{\\rtf`` 부터 짝이 맞는 ``}`` 까지. 끝나지 않으면 NUL 이 이어지는 곳이나 다음
    ``{\\rtf`` 앞에서 자르고 끝까지 못 읽었다고 알린다."""
    depth, i, n = 0, start, len(blob)
    while i < n:
        b = blob[i]
        if b == 0x5C:          # 역빗금: 다음 글자는 그대로
            i += 2
            continue
        if b == 0x7B:
            depth += 1
        elif b == 0x7D:
            depth -= 1
            if depth == 0:
                return blob[start:i + 1], True
        elif b == 0 and blob[i:i + 4] == b"\0\0\0\0":
            return blob[start:i], False
        if i > start and blob.startswith(_RTF_START, i):
            return blob[start:i], False
        i += 1
    return blob[start:], False


_GOOD = re.compile(
    "[0-9A-Za-z가-힣ㄱ-ㆎぁ-ヿ一-鿿Ѐ-ӿÀ-ɏ"
    " \t\r\n.,!?'\"()\\[\\]:;/\\-+*&%#@~=_<>·…“”‘’]{6,}")
_SKIP_NAMES = {"Root Entry", "Metafile", "Version"}


def _utf16_fragments(blob: bytes) -> list[str]:
    """빈 자리에 남은 서식 없는 글(스트림 ``3``)의 조각. ASCII 바이트 둘이 한 글자로
    읽힌 것(RTF 같은 영문이 한자처럼 보이는 것)은 거른다."""
    out = []
    usable = len(blob) & ~1
    text = blob[:usable].decode("utf-16-le", "replace")
    for m in _GOOD.finditer(text):
        piece = m.group().strip()
        if len(piece) < 6 or piece in _SKIP_NAMES or _ID_RE.fullmatch(piece.encode("utf-16-le")):
            continue
        raw = blob[m.start() * 2:m.end() * 2]
        ascii_pairs = sum(1 for k in range(0, len(raw) - 1, 2)
                          if 0x20 <= raw[k] <= 0x7E and 0x20 <= raw[k + 1] <= 0x7E)
        if ascii_pairs * 2 > len(raw) // 2:
            continue
        if not any(ch.isalpha() for ch in piece):
            continue
        out.append(piece)
    return out


def carve(cf: CompoundFile) -> list[ImportedNote]:
    found: list[ImportedNote] = []
    blobs = [cf.free_mini_bytes(), cf.free_sector_bytes(), cf.tail_bytes()]
    for blob in blobs:
        if not blob.strip(b"\0"):
            continue
        pos = blob.find(_RTF_START)
        while pos >= 0:
            span, complete = _rtf_span(blob, pos)
            result = parse_rtf(span)
            if any(p.text.strip() for p in result.paragraphs):
                note = ImportedNote(source=SOURCE_SNT, key="", paragraphs=result.paragraphs,
                                    deleted=True, partial=not (complete and result.complete))
                note.key = text_key("snt-deleted", note.text)
                found.append(note)
            pos = blob.find(_RTF_START, pos + max(1, len(span)))
        for piece in _utf16_fragments(blob):
            note = ImportedNote(source=SOURCE_SNT, key=text_key("snt-deleted", piece),
                                paragraphs=trim_paragraphs(plain_paragraphs(piece)),
                                deleted=True, partial=True)
            found.append(note)
    return found
