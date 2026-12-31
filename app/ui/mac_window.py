"""macOS 에서 이 앱의 창을 어느 층에 어떤 차례로 둘지 정한다(``app.mac.windows`` 의 위젯 쪽).

진짜 macOS 화면이 아니면(Windows, 화면 없는 시험) 아무 일도 하지 않는다. 화면 없는 시험의
창 번호는 NSView 의 주소가 아니어서 메시지를 보내면 프로그램이 죽는다."""
from __future__ import annotations

import ctypes
import sys

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget

from ..mac import objc, windows
from . import mac_frame


def active() -> bool:
    return mac_frame.active()


def note_type() -> Qt.WindowType:
    """메모 창의 종류. macOS 에서 ``Qt.Tool`` 은 이 앱의 보통 창보다 늘 위에 있어 메인 창을
    가린다. 거기서는 보통 창으로 만든다."""
    return Qt.Window if sys.platform == "darwin" else Qt.Tool


def _view(widget: QWidget) -> int:
    return int(widget.winId())


def place(widget: QWidget, where: str) -> None:
    """``"normal"``(보통 창), ``"top"``(다른 창 위), ``"desktop"``(바탕화면 아이콘 자리)."""
    if not active():
        return
    view = _view(widget)
    if where == "desktop":
        windows.set_desktop(view, True)
        return
    windows.set_desktop(view, False)
    if where == "top":
        windows.set_level(view, windows.FLOATING)


def send_back(widget: QWidget) -> None:
    """같은 층의 맨 뒤로. 창은 보이면서 앞에 서므로 다 보인 뒤에 보낸다. 그사이 앞으로 부른
    창(``bring_front``)은 보내지 않는다."""
    if not active():
        return
    token = object()
    widget._mac_send_back = token

    def later() -> None:
        if (shiboken6.isValid(widget) and widget.isVisible()
                and getattr(widget, "_mac_send_back", None) is token):
            windows.order_back(_view(widget))

    QTimer.singleShot(0, later)


def bring_front(widget: QWidget) -> None:
    """다른 프로그램을 쓰는 중이어도 같은 층의 맨 앞으로."""
    if active():
        widget._mac_send_back = None
        windows.order_front(_view(widget))


def bring_above(widget: QWidget, number: int) -> None:
    """다른 창(번호) 바로 위로."""
    if active():
        widget._mac_send_back = None
        windows.order_above(_view(widget), number)


def is_behind(widget: QWidget, number: int) -> bool:
    """그 번호의 창보다 뒤에 있는가(둘 다 화면에 있을 때)."""
    if not active():
        return False
    mine = windows.number_of(_view(widget))
    for entry in windows.on_screen():
        if entry["number"] == mine:
            return False
        if entry["number"] == number:
            return True
    return False


def fix_size(widget: QWidget) -> None:
    """가장자리를 끌어 크기를 바꾸지 못하게 한다(창을 만든 뒤에 부른다)."""
    if active():
        windows.fix_size(_view(widget))


def shown_share(widget: QWidget) -> float:
    """창의 고른 점들 가운데 다른 창에 가려지지 않고 화면 안에 있는 몫."""
    if not active():
        return 1.0
    g = widget.geometry()
    points = [(g.left() + g.width() * (0.1 + 0.2 * i), g.top() + g.height() * (0.1 + 0.2 * j))
              for i in range(5) for j in range(5)]
    return windows.share_on_top(windows.number_of(_view(widget)), points)


def reduce_motion() -> bool:
    """시스템 설정의 '동작 줄이기'를 켰는가."""
    if not active():
        return False
    try:
        return bool(objc.send(objc.send(objc.cls("NSWorkspace"), "sharedWorkspace"),
                              "accessibilityDisplayShouldReduceMotion",
                              restype=ctypes.c_bool))
    except objc.FAILURES:
        return False


_SHADOW_DELAY_MS = 60


def refresh_shadow(widget: QWidget) -> None:
    """모양이 바뀐 창의 그림자를, 새 모양이 화면에 그려진 뒤에 다시 만든다."""
    if not active():
        return

    def later() -> None:
        if shiboken6.isValid(widget) and widget.isVisible():
            windows.refresh_shadow(_view(widget))

    QTimer.singleShot(_SHADOW_DELAY_MS, later)
