"""명령줄 프로그램 memil 을 어디서나 부를 수 있게 한다.

설치판은 설치 폴더(SyncNotes.exe 와 memil.exe 가 있는 곳)를 사용자의 PATH 에 넣는다.
'에이전트 연결'을 켤 때 넣고 끌 때 뺀다. 스토어판은 패키지에 적어 둔 실행 별칭이 그 일을
하므로 아무것도 하지 않는다. Mac 에서는 앱 묶음 안에 두고 전체 경로를 알려 준다. 시험으로 띄운 실행과 소스에서 띄운 실행도 사용자 환경을
건드리지 않는다.
"""
from __future__ import annotations

import json
import ntpath
import os
import sys
from pathlib import Path

from .. import config, packaging

EXE_NAME = "memil.exe" if sys.platform == "win32" else "memil"


def command_dir() -> Path | None:
    """memil.exe 가 있는 폴더. 묶은 실행 파일이 아니거나 그 파일이 없으면 None."""
    if not getattr(sys, "frozen", False):
        return None
    folder = Path(sys.executable).resolve().parent
    return folder if (folder / EXE_NAME).exists() else None


def manages_path() -> bool:
    """이 실행이 사용자의 PATH 를 고쳐도 되는가."""
    return (sys.platform == "win32" and command_dir() is not None
            and not packaging.is_packaged() and not config.isolated_run())


def _norm(path: str) -> str:
    return ntpath.normcase(ntpath.normpath(ntpath.expandvars(path.strip().strip('"'))))


def with_entry(value: str, folder: str, present: bool) -> str:
    """PATH 값에 ``folder`` 를 넣거나 뺀 값. 다른 항목은 순서와 글자를 그대로 둔다."""
    target = _norm(folder)
    parts = [p for p in value.split(";")]
    kept = [p for p in parts if not p.strip() or _norm(p) != target]
    if not present:
        return ";".join(kept)
    if len(kept) != len(parts):
        return value                        # 이미 있다
    body = value.rstrip(";")
    return f"{body};{folder}" if body else folder


def _read_user_path():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_READ) as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ
    if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) or not isinstance(value, str):
        raise OSError("unexpected PATH value")
    return value, kind


def _write_user_path(value: str, kind: int) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)
    try:
        # 새로 여는 프로그램이 바뀐 PATH 를 받게 Windows 에 알린다.
        import ctypes
        HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x001A, 0x0002
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment",
            SMTO_ABORTIFHUNG, 1000, None)
    except Exception:  # noqa: BLE001
        pass


def on_path() -> bool:
    folder = command_dir()
    if folder is None or sys.platform != "win32":
        return False
    try:
        value, _kind = _read_user_path()
    except OSError:
        return False
    return with_entry(value, str(folder), True) == value


def sync_path(enabled: bool) -> bool:
    """PATH 를 설정에 맞춘다. 바꿨으면 True. 읽지 못한 값은 건드리지 않는다."""
    if not manages_path():
        return False
    folder = str(command_dir())
    try:
        value, kind = _read_user_path()
        wanted = with_entry(value, folder, enabled)
        if wanted == value:
            return False
        _write_user_path(wanted, kind)
        return True
    except OSError:
        return False


def program() -> str:
    """memil 의 전체 경로. PATH 를 보지 않는 프로그램(AI 앱의 설정 파일)에 적는다. 묶은 실행
    파일이 아니면 빈 글."""
    if packaging.is_packaged():
        # 패키지 폴더 안의 파일은 밖에서 바로 켜지 못한다. 실행 별칭의 자리를 적는다.
        local = os.environ.get("LOCALAPPDATA") or ""
        return ntpath.join(local, "Microsoft", "WindowsApps", EXE_NAME) if local else ""
    folder = command_dir()
    return str(folder / EXE_NAME) if folder is not None else ""


def mcp_launch() -> dict:
    """AI 앱이 ``memil mcp`` 를 띄우는 방법."""
    path = program()
    start = ({"command": path, "args": ["mcp"]} if path else
             {"command": sys.executable, "args": [
                 str(Path(__file__).resolve().parent.parent.parent / "cli" / "memil.py"), "mcp"]})
    if config.isolated_run():
        # 시험으로 띄운 앱의 것은 사용자가 쓰는 앱이 아니라 그 앱에 이어진다.
        start["env"] = {name: os.environ[name] for name in (
            "APPDATA", "LOCALAPPDATA", "USERPROFILE") if os.environ.get(name)}
    return start


def mcp_config() -> str:
    """AI 앱의 MCP 설정에 붙여넣는 JSON."""
    return json.dumps({"mcpServers": {"memil": mcp_launch()}}, ensure_ascii=False, indent=2)


def command() -> str:
    """에이전트에게 알려 줄 명령. PATH 에 있으면 이름만, 아니면 전체 경로."""
    if packaging.is_packaged():
        return "memil"
    folder = command_dir()
    if folder is None:
        root = Path(__file__).resolve().parent.parent.parent
        return f'"{sys.executable}" "{root / "cli" / "memil.py"}"'
    if manages_path() or on_path():
        return "memil"
    return f'"{folder / EXE_NAME}"'
