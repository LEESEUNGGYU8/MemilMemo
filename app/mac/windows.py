"""창의 층과 차례, 다른 프로그램의 창 목록.

macOS 는 창마다 층(level)이 있고 같은 층 안에서만 앞뒤가 바뀐다. 이 앱이 쓰는 층은 셋이다.

* 보통(0): 펼친 메모와 메인 창. 누른 창이 앞에 선다.
* 떠 있는 층(3): 벽에 붙은 탭. 다른 프로그램을 쓰는 중에도 보인다.
* 바탕화면 아이콘 바로 위: 아이콘으로 접은 메모와 폴더 아이콘. 어떤 창에도 가려진다.

앱의 창은 ``winId()``(NSView 의 주소)로, 다른 프로그램의 창은 창 번호(CGWindowID)로 가리킨다.
창 목록에는 권한이 필요 없지만 창의 제목은 '화면 기록' 권한이 있어야 온다."""
from __future__ import annotations

import ctypes
from functools import lru_cache

from .objc import FAILURES, framework, send, to_python

NORMAL, FLOATING = 0, 3
_DESKTOP_ICON_KEY = 18                # kCGDesktopIconWindowLevelKey
_ALL_SPACES, _STATIONARY, _SKIP_CYCLE = 1 << 0, 1 << 4, 1 << 6
_RESIZABLE = 1 << 3                   # NSWindowStyleMaskResizable
_ABOVE = 1                            # NSWindowAbove

_EVERY, _ONSCREEN_ONLY, _INCLUDING, _NO_DESKTOP = 0, 1 << 0, 1 << 3, 1 << 4
_SMALLEST = 60                        # 이보다 작은 것은 창으로 치지 않는다(도구 조각)


def _window(view: int) -> int:
    return send(view, "window") or 0


def set_level(view: int, level: int) -> bool:
    try:
        window = _window(view)
        if not window:
            return False
        send(window, "setLevel:", int(level), restype=None, argtypes=(ctypes.c_long,))
        return True
    except FAILURES:
        return False


def level_of(view: int) -> int | None:
    try:
        window = _window(view)
        return send(window, "level", restype=ctypes.c_long) if window else None
    except FAILURES:
        return None


@lru_cache(maxsize=1)
def desktop_level() -> int:
    """바탕화면 아이콘 바로 위의 층. 바탕화면 아이콘과 같은 층이면 누름을 Finder 가 받는다."""
    call = framework("CoreGraphics").CGWindowLevelForKey
    call.restype, call.argtypes = ctypes.c_int32, [ctypes.c_int32]
    return int(call(_DESKTOP_ICON_KEY)) + 1


def _set_behavior(window: int, bits: int) -> None:
    send(window, "setCollectionBehavior:", bits, restype=None, argtypes=(ctypes.c_ulong,))


def set_desktop(view: int, on: bool) -> bool:
    """바탕화면에 놓인 아이콘처럼 둔다: 모든 창의 뒤, 모든 데스크톱에, 창 넘기기에서 빠진다."""
    try:
        window = _window(view)
        if not window:
            return False
        _set_behavior(window, (_ALL_SPACES | _STATIONARY | _SKIP_CYCLE) if on else 0)
        return set_level(view, desktop_level() if on else NORMAL)
    except FAILURES:
        return False


def order_back(view: int) -> None:
    """같은 층의 맨 뒤로."""
    try:
        send(_window(view), "orderBack:", None, restype=None, argtypes=(ctypes.c_void_p,))
    except FAILURES:
        pass


def order_front(view: int) -> None:
    """앱이 뒤에 있어도 같은 층의 맨 앞으로(앱을 앞으로 부르지는 않는다)."""
    try:
        send(_window(view), "orderFrontRegardless", restype=None)
    except FAILURES:
        pass


def order_above(view: int, number: int) -> None:
    """다른 창(번호) 바로 위로. 다른 프로그램의 창이어도 된다."""
    try:
        send(_window(view), "orderWindow:relativeTo:", _ABOVE, int(number), restype=None,
             argtypes=(ctypes.c_long, ctypes.c_long))
    except FAILURES:
        pass


def fix_size(view: int) -> None:
    """가장자리를 끌어 크기를 바꾸지 못하게 한다. Qt 는 테두리 없는 창에도 크기 조절을 켜 둔다."""
    try:
        window = _window(view)
        if not window:
            return
        mask = send(window, "styleMask", restype=ctypes.c_ulong) or 0
        if mask & _RESIZABLE:
            send(window, "setStyleMask:", mask & ~_RESIZABLE, restype=None,
                 argtypes=(ctypes.c_ulong,))
    except FAILURES:
        pass


def refresh_shadow(view: int) -> None:
    try:
        send(_window(view), "invalidateShadow", restype=None)
    except FAILURES:
        pass


def number_of(view: int) -> int:
    """창 번호. 아직 화면에 없으면 0."""
    try:
        return max(0, send(_window(view), "windowNumber", restype=ctypes.c_long) or 0)
    except FAILURES:
        return 0


# ── 화면에 있는 창 ──

def _copy(option: int, relative: int = 0) -> list[dict]:
    try:
        graphics, core = framework("CoreGraphics"), framework("CoreFoundation")
        call = graphics.CGWindowListCopyWindowInfo
        call.restype, call.argtypes = ctypes.c_void_p, [ctypes.c_uint32, ctypes.c_uint32]
        core.CFRelease.restype, core.CFRelease.argtypes = None, [ctypes.c_void_p]
        found = call(option, relative)
        if not found:
            return []
        try:
            return to_python(found) or []
        finally:
            core.CFRelease(found)
    except FAILURES:
        return []


def _rect(entry: dict) -> tuple[int, int, int, int]:
    b = entry.get("kCGWindowBounds") or {}
    x, y = float(b.get("X", 0)), float(b.get("Y", 0))
    return (round(x), round(y), round(x + float(b.get("Width", 0))),
            round(y + float(b.get("Height", 0))))


# 메뉴 막대와 Dock 의 창은 화면 전체를 덮는 투명한 판이어서 가리는 창으로 치지 않는다.
_DOCK_LEVEL = 20


def share_on_top(number: int, points: list[tuple[float, float]]) -> float:
    """``points`` 가운데 맨 위에 있는 창이 ``number`` 인 것의 몫. 목록을 읽지 못하면 1."""
    stack = [_entry(e) for e in _copy(_ONSCREEN_ONLY | _NO_DESKTOP)
             if (0 <= int(e.get("kCGWindowLayer", 0)) < _DOCK_LEVEL
                 or int(e.get("kCGWindowNumber", 0)) == number)
             and float(e.get("kCGWindowAlpha", 1)) > 0]
    if not number or not points or not stack:
        return 1.0
    seen = 0
    for x, y in points:
        top = next((e["number"] for e in stack
                    if e["rect"][0] <= x < e["rect"][2] and e["rect"][1] <= y < e["rect"][3]), 0)
        seen += top == number
    return seen / len(points)


def on_screen() -> list[dict]:
    """화면에 있는 보통 층의 창을 앞에서부터. ``number, pid, owner, title, rect``."""
    return [_entry(e) for e in _copy(_ONSCREEN_ONLY | _NO_DESKTOP)
            if e.get("kCGWindowLayer") == NORMAL and float(e.get("kCGWindowAlpha", 1)) > 0]


def one(number: int) -> dict | None:
    """그 번호의 창. 없어졌으면 None. ``visible`` 은 지금 화면에 있는가(내렸거나 숨기지 않았는가)."""
    # 내려 둔 창은 번호로 물으면 나오지 않는다. 화면 밖의 창까지 모두 담은 목록에서 찾는다.
    for option in (_INCLUDING, _EVERY):
        for e in _copy(option, int(number) if option == _INCLUDING else 0):
            if int(e.get("kCGWindowNumber", 0)) == int(number):
                return _entry(e)
    return None


def _entry(e: dict) -> dict:
    return {"number": int(e.get("kCGWindowNumber", 0)), "pid": int(e.get("kCGWindowOwnerPID", 0)),
            "owner": str(e.get("kCGWindowOwnerName") or ""),
            "title": str(e.get("kCGWindowName") or ""),
            "rect": _rect(e), "visible": bool(e.get("kCGWindowIsOnscreen"))}


def is_window(entry: dict) -> bool:
    left, top, right, bottom = entry["rect"]
    return right - left >= _SMALLEST and bottom - top >= _SMALLEST


def _ask_path(pid: int) -> str:
    try:
        call = ctypes.CDLL(None).proc_pidpath
        call.restype, call.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        buffer = ctypes.create_string_buffer(4096)
        return buffer.value.decode("utf-8", "replace") if call(pid, buffer, 4096) > 0 else ""
    except FAILURES:
        return ""


_paths: dict[tuple[int, str], str] = {}


def program_of(pid: int, owner: str = "") -> str:
    """그 프로세스의 실행 파일 경로. 프로세스 번호는 다시 쓰이므로 이름도 함께 받아 가린다.
    알아낸 것만 기억한다. 한 번 못 읽은 것을 기억하면 그 창이 목록에서 계속 빠진다."""
    path = _paths.get((pid, owner)) or _ask_path(pid)
    if path:
        if len(_paths) >= 256:
            _paths.clear()
        _paths[pid, owner] = path
    return path
