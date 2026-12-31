"""화면에 늘어놓는 이름(폴더, 사람, 태그)의 정렬 키.

Windows 의 언어별 정렬(LCMapStringEx, LCMAP_SORTKEY)을 쓴다. 데이터 없이 중국어
간체는 병음 순, 번체는 획수 순, 일본어는 가나 순, 스페인어는 ñ 가 n 다음에 온다.
숫자는 수로 견준다('2월' 이 '10월' 앞). 대소문자는 가리지 않는다.
QCollator 는 쓰지 않는다. zh_CN 이 병음 순이 아니고 es_ES 가 옛 정렬이었다
(etc/plans/language-conveniences.md). macOS 는 app.mac.text_order 가 Finder 와 같은
차례로 견준다. 둘 다 아니거나 부르기에 실패하면 작은 글자와 숫자 자연 정렬로 놓는다. 정렬은 화면에만 쓴다(저장하거나 보내지 않는다)."""
from __future__ import annotations

import re
import sys

# 앱 언어 → Windows 지역 이름.
LOCALES = {"ko": "ko-KR", "en": "en-US", "ja": "ja-JP", "zh-Hans": "zh-CN",
           "zh-Hant": "zh-TW", "es": "es-ES"}

_LCMAP_SORTKEY = 0x400
_LINGUISTIC_IGNORECASE = 0x10
_SORT_DIGITSASNUMBERS = 0x8
_FLAGS = _LCMAP_SORTKEY | _LINGUISTIC_IGNORECASE | _SORT_DIGITSASNUMBERS

_DIGITS = re.compile(r"(\d+)")
_lcmap = None          # 처음 부를 때 찾는다. 못 쓰면 False.


def _windows_map():
    global _lcmap
    if _lcmap is None:
        _lcmap = False
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                fn = ctypes.WinDLL("kernel32", use_last_error=True).LCMapStringEx
                fn.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, ctypes.c_int,
                               ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                               ctypes.c_void_p]
                fn.restype = ctypes.c_int
                _lcmap = (fn, ctypes.create_string_buffer)
            except (OSError, AttributeError):
                _lcmap = False
    return _lcmap


def natural_key(text: str) -> tuple:
    """작은 글자와 숫자 자연 정렬('2' < '10')."""
    parts = _DIGITS.split((text or "").casefold())
    return tuple(int(p) if n % 2 else p for n, p in enumerate(parts))


def windows_key(text: str, locale: str) -> bytes | None:
    """Windows 정렬 키. 못 만들면 None."""
    lcmap = _windows_map()
    if not lcmap:
        return None
    fn, buffer = lcmap
    text = text or ""
    if not text:
        return b""
    size = fn(locale, _FLAGS, text, len(text), None, 0, None, None, None)
    if size <= 0:
        return None
    buf = buffer(size)
    if fn(locale, _FLAGS, text, len(text), buf, size, None, None, None) <= 0:
        return None
    return buf.raw[:size]


def system_key(text: str, locale: str):
    """운영체제의 정렬 키. 못 만들면 None."""
    if sys.platform == "darwin":
        from .mac import text_order
        return text_order.key(text, locale)
    return windows_key(text, locale)


def sort_key(text: str, lang: str | None = None) -> tuple:
    """``sorted(names, key=sort_key)``. ``lang`` 이 없으면 지금 앱 언어. 같은 키(대소문자만
    다름)끼리는 글 그대로 견줘 늘 같은 차례가 되게 한다."""
    if lang is None:
        from . import i18n
        lang = i18n.current_language()
    key = system_key(text, LOCALES.get(lang, "en-US"))
    if key is None:
        return (natural_key(text), text or "")
    return (key, text or "")


__all__ = ["LOCALES", "natural_key", "sort_key", "windows_key"]
