"""에이전트 통로의 파이프 이름. 표준 라이브러리만 쓴다(명령줄 프로그램도 불러 쓴다).

앱이 평소 쓰는 통로(``ipc.ipc_name``, 작업 표시줄의 '새 메모' 따위)와는 다른 이름이다.
에이전트 통로는 설정에서 켰을 때만 생긴다.
"""
from __future__ import annotations

import getpass
import hashlib
import os
import stat
import sys
import tempfile

from .. import config, packaging


def _suffix() -> str:
    try:
        user = getpass.getuser() or "default"
    except Exception:  # noqa: BLE001
        user = "default"
    name = "".join(ch if ch.isalnum() else "_" for ch in user)
    if packaging.is_packaged():
        name += "-Store"                # 설치판과 스토어판은 따로 듣는다
    if config.isolated_run():
        # 데이터 폴더를 따로 쓰는 시험 실행은 실제 앱과 섞이지 않게 이름도 따로 쓴다.
        tag = hashlib.sha1(
            os.environ.get("APPDATA", "").encode("utf-8", "ignore")).hexdigest()
        name += f"-{tag[:10]}"
    return name


def agent_pipe_name() -> str:
    return f"SyncNotes-Agent-{_suffix()}"


def app_pipe_name() -> str:
    """앱이 떠 있는지 볼 때 쓰는 이름(``ipc.ipc_name`` 과 같아야 한다)."""
    return f"SyncNotes-IPC-{_suffix()}"


# macOS 의 confstr 번호 _CS_DARWIN_USER_TEMP_DIR: 사용자마다 따로 있는 임시 폴더.
_DARWIN_USER_TEMP_DIR = 65537


def address(name: str) -> str:
    """QLocalServer 와 QLocalSocket 에 넘길 주소. Windows 는 파이프 이름 그대로다.

    그 밖에서는 소켓 파일의 경로다. 이름만 넘기면 Qt 는 환경 변수가 가리키는 임시 폴더에
    만드는데, 그 변수를 물려받지 않은 에이전트는 다른 폴더를 본다."""
    if sys.platform == "win32":
        return name
    folder = ""
    if sys.platform == "darwin":
        try:
            folder = os.confstr(_DARWIN_USER_TEMP_DIR) or ""
        except (OSError, ValueError):
            pass
    return os.path.join(folder or tempfile.gettempdir(), name)


class _Socket:
    """소켓을 파이프 파일처럼 다루게 싼 것(memil 이 쓰는 만큼만)."""

    def __init__(self, sock) -> None:
        self._sock = sock
        self.write = sock.sendall
        self.read = sock.recv
        self.close = sock.close


def _mine(path: str) -> bool:
    """이 소켓 파일을 만든 쪽이 지금 사용자인가(``owned_by_me`` 와 같은 까닭)."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid()


class NotMine(Exception):
    """이 이름으로 기다리는 쪽이 지금 사용자의 앱이 아니다."""


def connect(name: str):
    """통로에 붙어 읽고 쓰는 것을 돌려준다. 없으면 FileNotFoundError, 바쁘면 다른 OSError."""
    path = address(name)
    if sys.platform == "win32":
        conn = open("\\\\.\\pipe\\" + path, "r+b", buffering=0)
        if owned_by_me(conn.fileno()):
            return conn
        conn.close()
        raise NotMine(name)
    if not os.path.lexists(path):
        raise FileNotFoundError(path)
    if not _mine(path):
        raise NotMine(name)
    import socket
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(path)
    except ConnectionRefusedError:
        # 앱이 끝맺지 못하고 꺼져 파일만 남았다.
        sock.close()
        raise FileNotFoundError(path) from None
    except OSError:
        sock.close()
        raise
    return _Socket(sock)


def pipe_exists(name: str) -> bool:
    """이 이름으로 듣는 앱이 있는가. Windows 는 붙지 않고 목록만 본다."""
    if sys.platform != "win32":
        try:
            connect(name).close()
        except (OSError, NotMine):
            return False
        return True
    try:
        return name in os.listdir("\\\\.\\pipe\\")
    except OSError:
        return False


def taken(name: str) -> bool:
    """떠 있는 다른 실행이 이 이름으로 듣고 있는가. macOS 는 남이 듣는 소켓 파일도 지울 수
    있으므로, 남은 파일을 치우기 전에 확인한다(Windows 는 지워지지 않는다)."""
    return sys.platform != "win32" and pipe_exists(name)


def server_is_mine(name: str) -> bool:
    """방금 듣기 시작한 통로가 정말 내 것인가.

    다른 사용자가 같은 이름의 파이프를 먼저 만들어 두면, Windows 는 나중에 만든 쪽의 권한
    설정을 무시하고 먼저 만든 쪽의 것을 쓴다. 그러면 나만 붙을 수 있게 한 통로에 누구나 붙어
    명령을 내린다. 파이프의 주인이 나인지 붙어 보아 확인한다."""
    if sys.platform != "win32":
        return True
    for _try in range(3):
        try:
            connect(name).close()
            return True
        except NotMine:
            return False
        except OSError:
            continue
    return False


def owned_by_me(fd: int) -> bool:
    """이 파이프를 만든 쪽이 지금 사용자인가.

    파이프 이름은 누구나 먼저 만들 수 있다. PC 를 여럿이 쓸 때 다른 사용자가 같은 이름으로
    기다리고 있으면 memil 이 그쪽에 메모 글을 보내고, 그쪽이 돌려준 글을 에이전트가 읽게
    된다. 파이프의 주인을 내 계정과 견주어 그런 파이프에는 아무것도 보내지 않는다. 앱은
    파이프를 만들 때 주인을 자기 계정으로 적는다(Qt 의 UserAccessOption). 확인하지 못하면
    아니라고 답한다.
    """
    try:
        import msvcrt
        return handle_is_mine(msvcrt.get_osfhandle(fd))
    except (ImportError, OSError, ValueError):
        return False


def handle_is_mine(handle: int) -> bool:
    """``owned_by_me`` 와 같되 열린 핸들로 묻는다."""
    try:
        import ctypes
        from ctypes import wintypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        pointer = ctypes.POINTER(ctypes.c_void_p)
        advapi32.GetSecurityInfo.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.DWORD,
            pointer, pointer, pointer, pointer, pointer]
        advapi32.GetSecurityInfo.restype = wintypes.DWORD
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD)]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        advapi32.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        advapi32.EqualSid.restype = wintypes.BOOL
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        se_kernel_object, owner_information, token_query, token_user = 6, 0x1, 0x0008, 1
        owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
        failed = advapi32.GetSecurityInfo(
            wintypes.HANDLE(handle), se_kernel_object, owner_information,
            ctypes.byref(owner), None, None, None, ctypes.byref(descriptor))
        if failed or not owner.value:
            return False
        try:
            token = wintypes.HANDLE()
            if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), token_query,
                                             ctypes.byref(token)):
                return False
            try:
                size = wintypes.DWORD(0)
                advapi32.GetTokenInformation(token, token_user, None, 0, ctypes.byref(size))
                buffer = ctypes.create_string_buffer(size.value)
                if not advapi32.GetTokenInformation(token, token_user, buffer, size,
                                                    ctypes.byref(size)):
                    return False
                # TOKEN_USER 의 첫 칸이 계정의 SID 를 가리킨다.
                mine = ctypes.cast(buffer, pointer)[0]
                return bool(advapi32.EqualSid(owner, mine))
            finally:
                kernel32.CloseHandle(token)
        finally:
            kernel32.LocalFree(descriptor)
    except Exception:  # noqa: BLE001
        return False
