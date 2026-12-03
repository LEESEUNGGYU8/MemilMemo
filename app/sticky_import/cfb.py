"""Microsoft 복합 파일(MS-CFB) 읽기. 옛 스티커 메모의 StickyNotes.snt 가 이 형식이다.

형식 문서(MS-CFB)대로 머리, FAT, 디렉터리, 미니 스트림만 읽는다. 쓰지 않는다.
지운 메모를 찾을 수 있게 빈 섹터와 빈 미니 섹터도 내준다. 망가진 파일에서도 끝없이
돌거나 터지지 않게 사슬마다 한 번 본 섹터를 다시 보지 않는다."""
from __future__ import annotations

import datetime as _dt
import struct
from dataclasses import dataclass

SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
FREESECT, ENDOFCHAIN = 0xFFFFFFFF, 0xFFFFFFFE
NOSTREAM = 0xFFFFFFFF
TYPE_EMPTY, TYPE_STORAGE, TYPE_STREAM, TYPE_ROOT = 0, 1, 2, 5
MAX_FILE = 256 * 1024 * 1024


class CFBError(ValueError):
    pass


@dataclass
class Entry:
    index: int
    name: str
    type: int
    left: int
    right: int
    child: int
    ctime: _dt.datetime | None
    mtime: _dt.datetime | None
    start: int
    size: int


def filetime(value: int) -> _dt.datetime | None:
    if not value:
        return None
    try:
        return _dt.datetime(1601, 1, 1, tzinfo=_dt.timezone.utc) + _dt.timedelta(microseconds=value // 10)
    except OverflowError:
        return None


class CompoundFile:
    def __init__(self, raw: bytes) -> None:
        if len(raw) < 512 or raw[:8] != SIGNATURE:
            raise CFBError("not a compound file")
        if len(raw) > MAX_FILE:
            raise CFBError("file too large")
        self.raw = raw
        major, _bo, sshift, mshift = struct.unpack_from("<HHHH", raw, 0x1A)
        if sshift not in (9, 12) or mshift != 6:
            raise CFBError("bad sector size")
        self.major = major
        self.ssize = 1 << sshift
        self.msize = 1 << mshift
        (_n_dir, n_fat, first_dir, _tx, cutoff, first_minifat, _n_minifat,
         first_difat, n_difat) = struct.unpack_from("<IIIIIIIII", raw, 0x28)
        self.cutoff = cutoff or 4096
        self.nsect = max(0, (len(raw) - self.ssize) // self.ssize)
        difat = list(struct.unpack_from("<109I", raw, 0x4C))
        sect, seen = first_difat, set()
        per = self.ssize // 4
        for _ in range(min(n_difat, self.nsect)):
            if sect >= self.nsect or sect in seen:
                break
            seen.add(sect)
            ent = struct.unpack_from(f"<{per}I", raw, self._off(sect))
            difat.extend(ent[:-1])
            sect = ent[-1]
        self.fat: list[int] = []
        for fs in difat[:n_fat]:
            if fs >= self.nsect:
                continue
            self.fat.extend(struct.unpack_from(f"<{per}I", raw, self._off(fs)))
        dir_data = self._chain_bytes(first_dir, self.fat)
        self.entries: list[Entry] = []
        for i in range(len(dir_data) // 128):
            e = dir_data[i * 128:(i + 1) * 128]
            nlen = struct.unpack_from("<H", e, 0x40)[0]
            name = e[:max(0, min(64, nlen) - 2)].decode("utf-16-le", "replace")
            left, right, child = struct.unpack_from("<III", e, 0x44)
            ctime, mtime = struct.unpack_from("<QQ", e, 0x64)
            start = struct.unpack_from("<I", e, 0x74)[0]
            size = struct.unpack_from("<Q", e, 0x78)[0]
            if major == 3:
                size &= 0xFFFFFFFF
            self.entries.append(Entry(i, name, e[0x42], left, right, child,
                                      filetime(ctime), filetime(mtime), start, size))
        if not self.entries or self.entries[0].type != TYPE_ROOT:
            raise CFBError("no root entry")
        root = self.entries[0]
        self.ministream = (self._chain_bytes(root.start, self.fat)[:root.size]
                           if root.start < self.nsect else b"")
        self.minifat: list[int] = []
        if first_minifat < self.nsect:
            mf = self._chain_bytes(first_minifat, self.fat)
            self.minifat = list(struct.unpack_from(f"<{len(mf) // 4}I", mf))

    # ── 섹터 ──
    def _off(self, sect: int) -> int:
        return (sect + 1) * self.ssize

    def _chain(self, start: int, table: list[int], limit: int) -> list[int]:
        out, sect, seen = [], start, set()
        while sect < len(table) and sect < limit and sect not in seen:
            seen.add(sect)
            out.append(sect)
            sect = table[sect]
        return out

    def _chain_bytes(self, start: int, table: list[int]) -> bytes:
        return b"".join(self.raw[self._off(s):self._off(s) + self.ssize]
                        for s in self._chain(start, table, self.nsect))

    # ── 항목 ──
    @property
    def root(self) -> Entry:
        return self.entries[0]

    def children(self, entry: Entry) -> list[Entry]:
        """저장소 아래 항목들(이름 순 나무를 차례로 돈다)."""
        out: list[Entry] = []
        stack: list[int] = []
        seen: set[int] = set()
        idx = entry.child
        while stack or (idx != NOSTREAM and idx < len(self.entries)):
            while idx != NOSTREAM and idx < len(self.entries) and idx not in seen:
                seen.add(idx)
                stack.append(idx)
                idx = self.entries[idx].left
            if not stack:
                break
            node = self.entries[stack.pop()]
            out.append(node)
            idx = node.right
        return out

    def stream(self, entry: Entry) -> bytes:
        if entry.type != TYPE_STREAM:
            return b""
        if entry.size < self.cutoff:
            nmini = len(self.ministream) // self.msize
            secs = self._chain(entry.start, self.minifat, nmini)
            data = b"".join(self.ministream[s * self.msize:(s + 1) * self.msize] for s in secs)
        else:
            data = self._chain_bytes(entry.start, self.fat)
        return data[:entry.size]

    # ── 지운 자리 ──
    def free_sector_bytes(self) -> bytes:
        """FAT 에서 비어 있다고 적힌 섹터들을 차례로 이은 것."""
        n = min(self.nsect, len(self.fat))
        return b"".join(self.raw[self._off(s):self._off(s) + self.ssize]
                        for s in range(n) if self.fat[s] == FREESECT)

    def free_mini_bytes(self) -> bytes:
        n = min(len(self.ministream) // self.msize, len(self.minifat))
        return b"".join(self.ministream[s * self.msize:(s + 1) * self.msize]
                        for s in range(n) if self.minifat[s] == FREESECT)

    def tail_bytes(self) -> bytes:
        """미니 스트림 뒤의 쓰지 않는 부분(미니 스트림 사슬의 마지막 섹터 남은 칸)."""
        root = self.root
        whole = self._chain_bytes(root.start, self.fat) if root.start < self.nsect else b""
        return whole[root.size:]
