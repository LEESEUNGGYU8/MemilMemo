"""이름의 정렬(CFStringCompareWithOptionsAndLocale). Finder 와 같은 차례다: 언어에 맞게(중국어
간체는 병음, 번체는 획수), 대소문자를 가리지 않고, 숫자는 수로 견준다."""
from __future__ import annotations

import ctypes
from functools import lru_cache, total_ordering

from . import objc

# kCFCompareCaseInsensitive | kCFCompareLocalized | kCFCompareNumerically
_OPTIONS = 1 | 32 | 64


class _Range(ctypes.Structure):
    _fields_ = [("location", ctypes.c_long), ("length", ctypes.c_long)]


@lru_cache(maxsize=None)
def _library() -> ctypes.CDLL:
    cf = objc.framework("CoreFoundation")
    cf.CFStringCompareWithOptionsAndLocale.restype = ctypes.c_long
    cf.CFStringCompareWithOptionsAndLocale.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, _Range, ctypes.c_ulong, ctypes.c_void_p]
    cf.CFLocaleCreate.restype = ctypes.c_void_p
    cf.CFLocaleCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cf.CFStringCreateWithBytes.restype = ctypes.c_void_p
    cf.CFStringCreateWithBytes.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long,
                                           ctypes.c_uint32, ctypes.c_bool]
    cf.CFStringGetLength.restype = ctypes.c_long
    cf.CFStringGetLength.argtypes = [ctypes.c_void_p]
    cf.CFRelease.restype = None
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    return cf


def _string(text: str) -> int:
    raw = text.encode("utf-8", "replace")
    made = _library().CFStringCreateWithBytes(None, raw, len(raw), 0x08000100, False)   # UTF-8
    if not made:
        raise ValueError(text)
    return made


@lru_cache(maxsize=None)
def _locale(name: str) -> int:
    return _library().CFLocaleCreate(None, _string(name)) or 0


@total_ordering
class Key:
    """견줄 때마다 묻는 정렬 키(CoreFoundation 은 키를 글자로 만들어 주지 않는다)."""

    def __init__(self, text: str, locale: str) -> None:
        self._release = _library().CFRelease
        self._text = _string(text)
        self._length = _library().CFStringGetLength(self._text)
        self._locale = _locale(locale)

    def __del__(self) -> None:
        if getattr(self, "_text", 0):
            self._release(self._text)
            self._text = 0

    def _compare(self, other: Key) -> int:
        return _library().CFStringCompareWithOptionsAndLocale(
            self._text, other._text, _Range(0, self._length), _OPTIONS, self._locale)

    def __eq__(self, other) -> bool:
        return isinstance(other, Key) and self._compare(other) == 0

    def __lt__(self, other) -> bool:
        return self._compare(other) < 0

    __hash__ = None


def key(text: str, locale: str) -> Key | None:
    """만들지 못하면 None."""
    try:
        return Key(text or "", locale.replace("-", "_"))
    except objc.FAILURES:
        return None
