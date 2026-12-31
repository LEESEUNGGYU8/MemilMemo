"""macOS 에서 앱이 그리는 창의 모서리를 둥글린다.

Windows 11 은 프레임 없는 창도 모서리를 둥글리지만 macOS 는 각진 채로 둔다. 창을
투명한 바탕으로 만들고(``prepare``) 내용을 그리는 레이어를 둥글게 자르면
(``round_corners``) 창 그림자도 그 모양을 따른다. 투명한 창은 Qt 가 바탕을 칠하지
않으므로 그릴 때마다 먼저 칠한다(``fill``). macOS 에서만 부른다."""
from __future__ import annotations

import ctypes

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from ..mac.objc import FAILURES, send

RADIUS = 10.0                # macOS 15 의 보통 창과 같은 크기


def active() -> bool:
    """진짜 macOS 화면에 그리는가(시험용 offscreen 은 아니다)."""
    return QApplication.platformName() == "cocoa"


def prepare(window: QWidget) -> None:
    """창을 투명한 바탕으로 만든다. 네이티브 창이 생기기 전에 부른다."""
    window.setAttribute(Qt.WA_TranslucentBackground)


def fill(window: QWidget, rect: QRect) -> None:
    """창의 바탕을 칠한다. 창의 그리기 이벤트가 창에 닿기 전에 부른다. 색은 스타일 시트가
    창에 준 바탕색과 같다(Qt 가 팔레트에 옮겨 놓는다)."""
    painter = QPainter(window)
    painter.fillRect(rect, window.palette().color(QPalette.Window))
    painter.end()


def round_corners(view: int, radius: float = RADIUS) -> bool:
    """창의 내용(``winId()`` 가 주는 NSView)을 둥글게 자르고 그림자를 다시 만든다."""
    try:
        layer = send(view, "layer")
        if not layer:
            return False
        on = radius > 0
        send(layer, "setCornerRadius:", float(radius), restype=None,
             argtypes=(ctypes.c_double,))
        # macOS 14 부터는 뷰의 설정이 레이어의 설정을 덮는다. 둘 다 켠다.
        send(view, "setClipsToBounds:", on, restype=None, argtypes=(ctypes.c_bool,))
        send(layer, "setMasksToBounds:", on, restype=None, argtypes=(ctypes.c_bool,))
        send(send(view, "window"), "invalidateShadow", restype=None)
        return True
    except FAILURES:
        return False


def set_shadow(view: int, on: bool) -> None:
    """창 그림자를 켜고 끈다. 투명한 창의 그림자는 그려진 모양을 따르므로, 모양이 바뀐 뒤에
    다시 부르면 새 모양으로 만든다."""
    try:
        window = send(view, "window")
        send(window, "setHasShadow:", bool(on), restype=None, argtypes=(ctypes.c_bool,))
        send(window, "invalidateShadow", restype=None)
    except FAILURES:
        pass
