"""Windows 스티커 메모 가져오기(Qt 없이 읽는 부분).

- Windows 10, 11: ``plum.sqlite``(WAL 모드 SQLite). ``plum.py``
- Windows 7, 8: ``StickyNotes.snt``(복합 파일 안의 RTF). ``snt.py``

원본 파일에는 쓰지 않는다. plum.sqlite 는 원본을 열지 않고 바이트로 읽어 임시 사본만 연다.
자동으로 찾는 곳은 지금 Windows 사용자의 폴더뿐이고, 다른 파일은 사용자가 직접 고른다."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .. import config
from .cfb import SIGNATURE as _CFB_SIGNATURE
from .model import ImportedNote

KIND_PLUM, KIND_SNT = "plum", "snt"
_PACKAGE = "Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe"


@dataclass
class Source:
    kind: str           # KIND_PLUM | KIND_SNT
    path: Path          # plum 은 LocalState 폴더, snt 는 파일


@dataclass
class ReadResult:
    source: Source
    notes: list[ImportedNote]
    recovered: list[ImportedNote]


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "")
    return Path(value) if value else None


def _real_local_appdata() -> Path | None:
    """Windows 가 알려 주는 실제 Local 폴더(환경 변수와 무관)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        CSIDL_LOCAL_APPDATA = 0x001C
        if ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_LOCAL_APPDATA, None, 0, buf) == 0 \
                and buf.value:
            return Path(buf.value)
    except Exception:  # noqa: BLE001
        pass
    profile = config._real_profile()
    return Path(profile) / "AppData" / "Local" if profile else None


def _real_folders() -> tuple[Path | None, Path | None, Path | None]:
    """실제 Local, Roaming, 사용자 폴더. 시험 실행처럼 환경 변수를 다른 곳으로 돌려
    띄워도 이 계정의 스티커 메모를 찾으려고 Windows 에 묻는다."""
    roaming, profile = config._real_appdata(), config._real_profile()
    return (_real_local_appdata(), Path(roaming) if roaming else None,
            Path(profile) if profile else None)


def _unique(paths) -> list[Path]:
    out, seen = [], set()
    for p in paths:
        if p is None:
            continue
        key = os.path.normcase(os.path.normpath(str(p)))
        if key not in seen:
            seen.add(key)
            out.append(Path(p))
    return out


def candidates() -> list[Source]:
    """이 사용자의 스티커 메모 데이터가 있을 만한 곳 가운데 실제로 있는 것.
    Windows 10, 11 판(plum)이 먼저, Windows 7 판(SNT)이 뒤에 온다."""
    out: list[Source] = []
    real_local, real_roaming, real_profile = _real_folders()
    locals_ = _unique([_env_path("LOCALAPPDATA"), real_local])
    roamings = _unique([_env_path("APPDATA"), real_roaming])
    profiles = _unique([_env_path("USERPROFILE"), real_profile])
    for local in locals_:
        out.append(Source(KIND_PLUM, local / "Packages" / _PACKAGE / "LocalState"))
    # Windows 를 새로 깔아 올린 PC 는 옛 판의 파일이 Windows.old 에 남는다.
    drive = os.environ.get("SystemDrive", "C:")
    olds = _unique(Path(drive + "\\") / "Windows.old" / "Users" / p.name / "AppData"
                   for p in profiles)
    for old in olds:
        out.append(Source(KIND_PLUM, old / "Local" / "Packages" / _PACKAGE / "LocalState"))
    for local in locals_:
        out.append(Source(KIND_SNT, local / "Packages" / _PACKAGE / "LocalState" / "Legacy"
                          / "ThresholdNotes.snt"))
    for roaming in roamings:
        out.append(Source(KIND_SNT, roaming / "Microsoft" / "Sticky Notes" / "StickyNotes.snt"))
    for old in olds:
        out.append(Source(KIND_SNT, old / "Roaming" / "Microsoft" / "Sticky Notes" / "StickyNotes.snt"))
    found, seen = [], set()
    for src in out:
        key = (src.kind, os.path.normcase(os.path.normpath(str(src.path))))
        if key in seen:
            continue
        seen.add(key)
        try:
            ok = ((src.path / "plum.sqlite").is_file() if src.kind == KIND_PLUM
                  else src.path.is_file() and src.path.stat().st_size > 0)
        except OSError:
            ok = False
        if ok:
            found.append(src)
    return found


def source_for_file(path: Path) -> Source | None:
    """사용자가 고른 파일이 무엇인지 내용으로 가린다. plum.sqlite 와 그 -wal 파일은
    그 폴더를, 복합 파일은 SNT 로 본다."""
    path = Path(path)
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError:
        return None
    if head[:8] == _CFB_SIGNATURE:
        return Source(KIND_SNT, path)
    name = path.name.lower()
    if head == b"SQLite format 3\x00" or name.startswith("plum.sqlite"):
        folder = path.parent
        if (folder / "plum.sqlite").is_file():
            return Source(KIND_PLUM, folder)
    return None


def read_source(src: Source, *, recover: bool = False) -> ReadResult:
    """메모를 읽는다. 읽을 수 없는 파일이면 ValueError 나 OSError."""
    try:
        if src.kind == KIND_SNT:
            from .snt import read_snt
            result = read_snt(Path(src.path).read_bytes(), recover=recover)
        else:
            from .plum import read_plum
            result = read_plum(src.path, recover=recover)
    except (OSError, ValueError):
        raise
    except Exception as exc:  # sqlite3.Error, struct.error 등: 스티커 메모 파일이 아니거나 망가졌다
        raise ValueError(str(exc)) from exc
    return ReadResult(src, result.notes, result.recovered)


__all__ = ["KIND_PLUM", "KIND_SNT", "ImportedNote", "ReadResult", "Source", "candidates",
           "read_source", "source_for_file"]
