"""로그인할 때 켜기: ``~/Library/LaunchAgents`` 에 파일 하나를 두고, 끄면 지운다.

앱을 옮기면 파일에 적힌 자리가 틀리게 되므로 켤 때마다 다시 적는다(``set_enabled``). 내려받은
자리에서 바로 켠 앱은 macOS 가 임시 폴더에서 돌린다(App Translocation). 그 자리는 다음에
없어지므로 적지 않는다."""
from __future__ import annotations

import plistlib
import sys
from pathlib import Path

LABEL = "com.memilmemo.login"


def path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def executable() -> Path | None:
    """로그인할 때 켤 실행 파일. 앱으로 묶이지 않았거나 임시 자리면 None."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable)
    if ".app/Contents/MacOS" not in exe.as_posix() or "/AppTranslocation/" in exe.as_posix():
        return None
    return exe


def supported() -> bool:
    return executable() is not None


def bundle_id(exe: Path) -> str:
    try:
        info = plistlib.loads((exe.parent.parent / "Info.plist").read_bytes())
        return str(info.get("CFBundleIdentifier") or "")
    except (OSError, ValueError, plistlib.InvalidFileException):
        return ""


def document(exe: Path) -> dict:
    doc = {"Label": LABEL, "ProgramArguments": [str(exe)], "RunAtLoad": True,
           "ProcessType": "Interactive", "LimitLoadToSessionType": "Aqua"}
    owner = bundle_id(exe)
    if owner:
        # 시스템 설정의 '로그인 항목'에 파일 이름이 아니라 앱 이름으로 나온다.
        doc["AssociatedBundleIdentifiers"] = [owner]
    return doc


def set_enabled(enabled: bool) -> bool:
    """켜고 끈다. 바라는 상태가 됐으면 참."""
    target = path()
    try:
        if not enabled:
            target.unlink(missing_ok=True)
            return True
        exe = executable()
        if exe is None:
            return False
        body = plistlib.dumps(document(exe))
        if not target.exists() or target.read_bytes() != body:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
        return True
    except OSError:
        return False


def enabled() -> bool:
    return path().exists()
