"""plum.sqlite 의 자리에 적힌 모니터 장치 경로(``\\\\?\\DISPLAY#...``)를 Windows 의
모니터 이름(``\\\\.\\DISPLAY1``)과 잇는다. 스티커 메모는 모니터마다 그 왼쪽 위를 기준으로
자리를 적는다(2026-12-02, 이 PC 의 두 번째 모니터에 둔 메모로 확인)."""
from __future__ import annotations

import sys

EDD_GET_DEVICE_INTERFACE_NAME = 0x1


def interface_name(adapter: str) -> str:
    """``\\\\.\\DISPLAY1`` 같은 모니터 이름의 장치 경로. 모르면 빈 글."""
    if sys.platform != "win32" or not adapter:
        return ""
    import ctypes
    from ctypes import wintypes

    class DISPLAY_DEVICEW(ctypes.Structure):  # noqa: N801
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                    ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                    ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

    dd = DISPLAY_DEVICEW()
    dd.cb = ctypes.sizeof(DISPLAY_DEVICEW)
    try:
        ok = ctypes.windll.user32.EnumDisplayDevicesW(
            adapter, 0, ctypes.byref(dd), EDD_GET_DEVICE_INTERFACE_NAME)
    except (AttributeError, OSError):
        return ""
    return dd.DeviceID if ok else ""


def same_device(a: str, b: str) -> bool:
    return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()
