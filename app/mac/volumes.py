"""연결한 공유 폴더(SMB)와 그 네트워크 주소를 서로 바꾼다.

macOS 는 공유 폴더를 ``/Volumes/이름`` 에 연결해 쓴다. 메모에는 어느 PC 에서나 뜻이 같은
``\\\\서버\\공유\\파일`` 로 적고, 열 때 연결된 자리를 찾는다. 연결되어 있지 않으면 macOS 의
연결 창(이름과 비밀번호를 묻는다)을 거쳐 연결한다."""
from __future__ import annotations

import ctypes
import re
import subprocess
import threading
import time
from urllib.parse import quote, unquote

from .objc import FAILURES, cls, framework, nsstring, send, to_python

_LINE = re.compile(r"^//(?P<source>.+?) on (?P<point>/.+?) \((?P<kind>\w+)[,)]")
_BONJOUR = "._smb._tcp.local"
_KEEP_S = 2.0
_cache: tuple[float, list[tuple[str, str, str]]] = (0.0, [])
_lock = threading.Lock()


def parse(text: str) -> list[tuple[str, str, str]]:
    """``/sbin/mount`` 의 출력에서 ``(서버, 공유, 연결된 자리)``."""
    out = []
    for line in text.splitlines():
        found = _LINE.match(line)
        if found is None or found["kind"] != "smbfs":
            continue
        server, _, share = found["source"].rpartition("@")[2].partition("/")
        server = unquote(server)
        if server.lower().endswith(_BONJOUR):
            server = server[:-len(_BONJOUR)]
        if server and share:
            out.append((server, unquote(share).strip("/"), found["point"].rstrip("/")))
    return out


def mounts(fresh: bool = False) -> list[tuple[str, str, str]]:
    global _cache
    with _lock:
        at, known = _cache
        if not fresh and time.monotonic() - at < _KEEP_S:
            return known
        try:
            done = subprocess.run(["/sbin/mount"], capture_output=True, timeout=5)
            known = parse(done.stdout.decode("utf-8", "replace"))
        except (OSError, subprocess.SubprocessError):
            known = []
        _cache = (time.monotonic(), known)
        return known


def _host(name: str) -> str:
    name = name.lower().rstrip(".")
    return name[:-6] if name.endswith(".local") else name


def unc_for(path: str, table: list[tuple[str, str, str]] | None = None) -> str | None:
    """연결된 공유 폴더 안의 경로면 ``\\\\서버\\공유\\…``. 아니면 None."""
    for server, share, point in (mounts() if table is None else table):
        if path == point or path.startswith(point + "/"):
            rest = path[len(point):].strip("/")
            return "\\\\" + "\\".join([server, *share.split("/"), *(rest.split("/") if rest else [])])
    return None


def path_for(unc: str, table: list[tuple[str, str, str]] | None = None) -> str | None:
    """``\\\\서버\\공유\\…`` 가 지금 연결되어 있으면 이 Mac 에서의 경로. 아니면 None."""
    server, _, tail = unc.replace("\\", "/").strip("/").partition("/")
    for host, share, point in (mounts() if table is None else table):
        if _host(host) != _host(server):
            continue
        low, want = tail.lower(), share.lower()
        if low == want or low.startswith(want + "/"):
            rest = tail[len(share):].strip("/")
            return point + ("/" + rest if rest else "")
    return None


def url_for(unc: str) -> str:
    """``smb://서버/공유/…``. macOS 에서 공유 폴더를 적는 꼴이다."""
    server, _, tail = unc.replace("\\", "/").strip("/").partition("/")
    return "smb://" + quote(server) + ("/" + quote(tail) if tail else "")


def connect(unc: str) -> str | None:
    """공유 폴더를 연결하고 그 경로를 돌려준다. 이름과 비밀번호는 macOS 가 묻는다. 오래 걸릴 수
    있으므로 작업 스레드에서 부른다. 그만두거나 연결하지 못하면 None."""
    server, _, tail = unc.replace("\\", "/").strip("/").partition("/")
    share, _, rest = tail.partition("/")
    if not server or not share:
        return None
    try:
        mount = framework("NetFS").NetFSMountURLSync
        mount.restype = ctypes.c_int
        mount.argtypes = [ctypes.c_void_p] * 6 + [ctypes.POINTER(ctypes.c_void_p)]
        url = send(cls("NSURL"), "URLWithString:", nsstring(url_for(f"//{server}/{share}")),
                   argtypes=(ctypes.c_void_p,))
        points = ctypes.c_void_p()
        if not url:
            return None
        mount(url, None, None, None, None, None, ctypes.byref(points))
        where = to_python(points.value) if points.value else None
    except FAILURES:
        return None
    if where:
        return str(where[0]).rstrip("/") + ("/" + rest if rest else "")
    return path_for(unc, mounts(fresh=True))
