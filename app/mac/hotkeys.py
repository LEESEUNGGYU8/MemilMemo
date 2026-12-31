"""어디서나 쓰는 단축키와 마우스 단추(macOS).

* 키보드는 Carbon 의 ``RegisterEventHotKey`` 로 건다. 권한이 필요 없고, 걸어 둔 조합은 앞에
  있는 프로그램에 가지 않는다(Windows 의 ``RegisterHotKey`` 와 같다).
* 마우스 단추는 ``NSEvent`` 의 감시로 받는다. 권한은 필요 없지만 앞에 있는 프로그램도 그
  누름을 함께 받는다(막으려면 '손쉬운 사용' 권한을 받아야 한다).

조합 글의 'Ctrl' 은 Command 이고 'Win' 은 Control 이다. Qt 가 두 키를 그렇게 바꿔 알려 주므로
메모 안의 단축키(Command+B)와 같은 뜻이 된다."""
from __future__ import annotations

import ctypes
from typing import Callable

from .objc import FAILURES, Block, cls, framework, send

MODS = {"Ctrl": 0x0100, "Shift": 0x0200, "Alt": 0x0800, "Win": 0x1000}

KEYS = {
    "A": 0x00, "S": 0x01, "D": 0x02, "F": 0x03, "H": 0x04, "G": 0x05, "Z": 0x06, "X": 0x07,
    "C": 0x08, "V": 0x09, "B": 0x0B, "Q": 0x0C, "W": 0x0D, "E": 0x0E, "R": 0x0F, "Y": 0x10,
    "T": 0x11, "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "=": 0x18,
    "9": 0x19, "7": 0x1A, "-": 0x1B, "8": 0x1C, "0": 0x1D, "]": 0x1E, "O": 0x1F, "U": 0x20,
    "[": 0x21, "I": 0x22, "P": 0x23, "L": 0x25, "J": 0x26, "'": 0x27, "K": 0x28, ";": 0x29,
    "\\": 0x2A, ",": 0x2B, "/": 0x2C, "N": 0x2D, "M": 0x2E, ".": 0x2F, "Space": 0x31, "`": 0x32,
    "F17": 0x40, "F18": 0x4F, "F19": 0x50, "F20": 0x5A, "F5": 0x60, "F6": 0x61, "F7": 0x62,
    "F3": 0x63, "F8": 0x64, "F9": 0x65, "F11": 0x67, "F13": 0x69, "F16": 0x6A, "F14": 0x6B,
    "F10": 0x6D, "F12": 0x6F, "F15": 0x71, "Home": 0x73, "PageUp": 0x74, "Delete": 0x75,
    "F4": 0x76, "End": 0x77, "F2": 0x78, "PageDown": 0x79, "F1": 0x7A, "Left": 0x7B,
    "Right": 0x7C, "Down": 0x7D, "Up": 0x7E,
}
_NAMES = {code: name for name, code in KEYS.items()}


def key_name(code: int) -> str:
    """키의 자리 번호를 조합 글의 키 이름으로. 한글 입력 상태에서도 자리는 같다."""
    return _NAMES.get(code, "")


def _fourcc(text: str) -> int:
    return int.from_bytes(text.encode("ascii"), "big")


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class _EventType(ctypes.Structure):
    _fields_ = [("event_class", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


_SIGNATURE = _fourcc("Meml")
_KEYBOARD, _PRESSED = _fourcc("keyb"), 5
_DIRECT_OBJECT, _HOTKEY_ID = _fourcc("----"), _fourcc("hkid")
_EXCLUSIVE = 1                        # 다른 프로그램이 쓰는 조합이면 걸리지 않게
_NOT_HANDLED = -9874
_FAILED = -1


class Keyboard:
    """걸어 둔 조합. 눌리면 ``pressed(번호)`` 를 메인 스레드에서 부른다."""

    def __init__(self, pressed: Callable[[int], None]) -> None:
        self._pressed = pressed
        self._refs: dict[int, ctypes.c_void_p] = {}
        self._handler = None                  # (Carbon 의 처리기, 파이썬 콜백)

    def register(self, number: int, mods: int, code: int) -> int:
        """걸었으면 0, 못 걸었으면 Carbon 의 오류 번호."""
        try:
            carbon = framework("Carbon")
            self._listen(carbon)
            call = carbon.RegisterEventHotKey
            call.restype = ctypes.c_int32
            call.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ctypes.c_void_p,
                             ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
            ref = ctypes.c_void_p()
            result = call(code, mods, _HotKeyID(_SIGNATURE, number),
                          carbon.GetEventDispatcherTarget(), _EXCLUSIVE, ctypes.byref(ref))
        except FAILURES:
            return _FAILED
        if result == 0:
            self._refs[number] = ref
        return result

    def unregister(self, number: int) -> None:
        ref = self._refs.pop(number, None)
        if ref is None:
            return
        try:
            call = framework("Carbon").UnregisterEventHotKey
            call.restype, call.argtypes = ctypes.c_int32, [ctypes.c_void_p]
            call(ref)
        except FAILURES:
            pass

    def _listen(self, carbon) -> None:
        if self._handler is not None:
            return
        proto = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_void_p)
        carbon.GetEventDispatcherTarget.restype = ctypes.c_void_p
        read = carbon.GetEventParameter
        read.restype = ctypes.c_int32
        read.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                         ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]

        def on_event(_next, event, _data):
            try:
                found = _HotKeyID()
                if read(event, _DIRECT_OBJECT, _HOTKEY_ID, None, ctypes.sizeof(found), None,
                        ctypes.byref(found)) == 0 and found.signature == _SIGNATURE:
                    self._pressed(int(found.id))
                    return 0
            except Exception:  # noqa: BLE001 - 운영체제로 예외를 넘기지 않는다
                pass
            return _NOT_HANDLED

        callback = proto(on_event)
        install = carbon.InstallEventHandler
        install.restype = ctypes.c_int32
        install.argtypes = [ctypes.c_void_p, proto, ctypes.c_ulong,
                            ctypes.POINTER(_EventType), ctypes.c_void_p,
                            ctypes.POINTER(ctypes.c_void_p)]
        ref = ctypes.c_void_p()
        kind = _EventType(_KEYBOARD, _PRESSED)
        if install(carbon.GetEventDispatcherTarget(), callback, 1, ctypes.byref(kind), None,
                   ctypes.byref(ref)) != 0:
            raise OSError("InstallEventHandler")
        self._handler = (ref, callback)


# ── 마우스 단추 ──

_OTHER_DOWN = 1 << 25                 # NSEventMaskOtherMouseDown
_FLAGS = {"Shift": 1 << 17, "Win": 1 << 18, "Alt": 1 << 19, "Ctrl": 1 << 20}
BUTTONS = {2: "MButton", 3: "XButton1", 4: "XButton2"}


def mods_of(flags: int) -> frozenset:
    return frozenset(name for name, bit in _FLAGS.items() if flags & bit)


class Mouse:
    """마우스 보조 단추. ``pressed(단추, 조합 키)`` 가 참을 돌려주면 이 앱의 창에서 누른 것은
    그 창에 가지 않는다(다른 프로그램의 창에서 누른 것은 막지 못한다)."""

    def __init__(self, pressed: Callable[[str, frozenset], bool]) -> None:
        self._pressed = pressed
        self._monitors: list = []
        self._blocks: list = []

    def active(self) -> bool:
        return bool(self._monitors)

    def _read(self, event) -> bool:
        try:
            button = BUTTONS.get(send(event, "buttonNumber", restype=ctypes.c_long))
            if button is None:
                return False
            flags = send(event, "modifierFlags", restype=ctypes.c_ulong) or 0
            return bool(self._pressed(button, mods_of(flags)))
        except Exception:  # noqa: BLE001 - 운영체제로 예외를 넘기지 않는다
            return False

    def start(self) -> bool:
        if self._monitors:
            return True
        try:
            events = cls("NSEvent")
            elsewhere = Block(lambda event: self._read(event) and None, None, ctypes.c_void_p)
            here = Block(lambda event: None if self._read(event) else event,
                         ctypes.c_void_p, ctypes.c_void_p)
            self._blocks = [elsewhere, here]
            for name, block in (("addGlobalMonitorForEventsMatchingMask:handler:", elsewhere),
                                ("addLocalMonitorForEventsMatchingMask:handler:", here)):
                monitor = send(events, name, _OTHER_DOWN, block.pointer,
                               argtypes=(ctypes.c_ulonglong, ctypes.c_void_p))
                if monitor:
                    # 뗄 때까지 살아 있게 쥔다.
                    self._monitors.append(send(monitor, "retain"))
            return bool(self._monitors)
        except FAILURES:
            return False

    def stop(self) -> None:
        monitors, self._monitors = self._monitors, []
        try:
            for monitor in monitors:
                send(cls("NSEvent"), "removeMonitor:", monitor, restype=None,
                     argtypes=(ctypes.c_void_p,))
                send(monitor, "release", restype=None)
        except FAILURES:
            pass
        self._blocks = []
