"""Objective-C 메시지를 ctypes 로 보낸다.

arm64 는 ``objc_msgSend`` 를 인자와 돌려주는 값의 정확한 형으로 불러야 한다. ``send`` 는 부를
때마다 그 형을 받는다. 구조체를 돌려주는 메시지는 쓰지 않는다(Intel Mac 은 다른 함수를
불러야 한다). 모두 메인 스레드에서 부른다."""
from __future__ import annotations

import ctypes
import json
from functools import lru_cache

FRAMEWORKS = "/System/Library/Frameworks/{0}.framework/{0}"
FAILURES = (OSError, AttributeError, ctypes.ArgumentError, ValueError)


@lru_cache(maxsize=None)
def framework(name: str) -> ctypes.CDLL:
    return ctypes.CDLL(FRAMEWORKS.format(name))


@lru_cache(maxsize=None)
def _runtime() -> ctypes.CDLL:
    lib = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.sel_registerName.argtypes = [ctypes.c_char_p]
    lib.objc_getClass.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = [ctypes.c_char_p]
    return lib


@lru_cache(maxsize=None)
def _selector(name: str) -> int:
    return _runtime().sel_registerName(name.encode("ascii"))


@lru_cache(maxsize=None)
def _sender(restype, argtypes: tuple):
    proto = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)
    return proto(("objc_msgSend", _runtime()))


def send(target, name: str, *args, restype=ctypes.c_void_p, argtypes: tuple = ()):
    """``[target name:args]``. ``restype`` 을 주지 않으면 객체(주소)를 돌려받는다."""
    if not target:
        return None
    return _sender(restype, tuple(argtypes))(target, _selector(name), *args)


def cls(name: str) -> int:
    framework("AppKit")
    return _runtime().objc_getClass(name.encode("ascii")) or 0


def nsstring(text: str) -> int:
    return send(cls("NSString"), "stringWithUTF8String:", text.encode("utf-8"),
                argtypes=(ctypes.c_char_p,)) or 0


def text_of(string) -> str:
    raw = send(string, "UTF8String", restype=ctypes.c_char_p)
    return raw.decode("utf-8", "replace") if raw else ""


def to_python(value):
    """수, 글, 사전, 목록만 든 객체를 파이썬 값으로. 다른 것이 들었으면 None."""
    maker = cls("NSJSONSerialization")
    if not value or not send(maker, "isValidJSONObject:", value, restype=ctypes.c_bool,
                             argtypes=(ctypes.c_void_p,)):
        return None
    data = send(maker, "dataWithJSONObject:options:error:", value, 0, None,
                argtypes=(ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p))
    size = send(data, "length", restype=ctypes.c_ulong) if data else 0
    if not size:
        return None
    return json.loads(ctypes.string_at(send(data, "bytes"), size).decode("utf-8", "replace"))


# ── 블록(콜백) ──

class _Descriptor(ctypes.Structure):
    _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]


class _Block(ctypes.Structure):
    _fields_ = [("isa", ctypes.c_void_p), ("flags", ctypes.c_int), ("reserved", ctypes.c_int),
                ("invoke", ctypes.c_void_p), ("descriptor", ctypes.POINTER(_Descriptor))]


_BLOCK_IS_GLOBAL = 1 << 28


class Block:
    """파이썬 함수를 블록으로 싼 것. 넘긴 쪽이 쓰는 동안 이 객체를 쥐고 있어야 한다."""

    def __init__(self, function, restype, *argtypes) -> None:
        proto = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
        self._function = proto(lambda _block, *args: function(*args))
        self._descriptor = _Descriptor(0, ctypes.sizeof(_Block))
        isa = ctypes.addressof(ctypes.c_void_p.in_dll(ctypes.CDLL(None),
                                                      "_NSConcreteGlobalBlock"))
        self._block = _Block(isa, _BLOCK_IS_GLOBAL, 0,
                             ctypes.cast(self._function, ctypes.c_void_p),
                             ctypes.pointer(self._descriptor))

    @property
    def pointer(self) -> int:
        return ctypes.addressof(self._block)
