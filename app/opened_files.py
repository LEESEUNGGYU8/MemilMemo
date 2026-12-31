"""메모에 첨부한 파일을 연결된 프로그램으로 열 때 쓰는 사본.

보관함의 파일은 이름이 해시이고 한 번 놓이면 바뀌지 않아야 한다. 그래서 원래 이름의 사본을
``attachments/opened`` 에 만들어 연다. 사본은 읽기 전용이다: 고친 내용이 메모의 파일에
들어간다고 여기고 저장했다가 잃는 일이 없게, 프로그램이 다른 이름으로 저장하게 한다.

다른 PC 에서 온 파일에는 Windows 의 '다른 컴퓨터에서 온 파일' 표시(Zone.Identifier)를
남긴다. Office 가 매크로를 막고 제한된 보기로 연다. 메일로 받은 첨부 파일과 같다.

Qt 없이 돈다. 일꾼 스레드에서 불러도 된다."""
from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import stat
import sys
import time
import uuid
from pathlib import Path

FOLDER = "opened"
KEEP_SECONDS = 24 * 3600
_CHUNK = 1024 * 1024


def mark_from_elsewhere(path: Path | str) -> None:
    """다른 컴퓨터에서 온 파일이라고 적는다. 적을 수 없는 디스크(FAT 등)면 그냥 둔다."""
    if sys.platform == "win32":
        with contextlib.suppress(OSError):
            with open(f"{path}:Zone.Identifier", "w", encoding="ascii", newline="") as f:
                f.write("[ZoneTransfer]\r\nZoneId=3\r\n")


def _same(path: Path, digest: str) -> bool:
    sha = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while block := f.read(_CHUNK):
                sha.update(block)
    except OSError:
        return False
    return sha.hexdigest() == digest


def prepare(store, digest: str, name: str, *, mark: bool) -> str:
    """``digest`` 파일의 읽기 전용 사본을 ``name`` 으로 만들고 그 경로를 돌려준다. 이미
    열어 둔 같은 사본이 있으면 그것을 준다."""
    root = store.root / FOLDER
    purge(root)
    folder = root / digest[:16]
    path = folder / name
    if path.exists() and not _same(path, digest):
        folder = root / uuid.uuid4().hex[:16]       # 누가 고친 사본이다. 건드리지 않는다
        path = folder / name
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / f"{uuid.uuid4().hex[:8]}.part"
        try:
            shutil.copyfile(store.path(digest), part)
            if mark:
                mark_from_elsewhere(part)
            os.replace(part, path)
        finally:
            with contextlib.suppress(OSError):
                part.unlink()
        path.chmod(stat.S_IREAD)
    with contextlib.suppress(OSError):
        os.utime(folder)                            # 방금 열었다(걷어 내는 나이의 기준)
    return str(path)


def purge(root: Path, keep: float = KEEP_SECONDS) -> None:
    """하루가 지난 사본을 지운다. 아직 열려 있는 것은 지워지지 않으므로 다음에 다시 본다."""
    try:
        folders = [p for p in root.iterdir() if p.is_dir()]
    except OSError:
        return
    for folder in folders:
        try:
            if time.time() - folder.stat().st_mtime < keep:
                continue
            for path in folder.iterdir():
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
                path.unlink()
            folder.rmdir()
        except OSError:
            continue
