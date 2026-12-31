"""방금 첨부한 것 옆에 뜨는 '첨부 방식' 단추.

QToolButton 에 스타일을 입히면 글자의 세로 자리를 스타일이 정한다. 글꼴의 위쪽 여백만큼
글자가 상자의 아래로 내려가고(11px 글자가 위 6px, 아래 4px), 놓는 쪽은 그 자리를 알 수
없어 옆의 글과 맞출 수 없었다. 여기서는 직접 그린다. 글자의 가운데(대문자 높이의 절반)를
상자의 가운데에 놓으므로, 놓는 쪽은 상자의 가운데를 옆 글의 가운데에 맞추면 된다."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton

from .icons import svg_icon

# 링크와 같은 줄에 놓일 때의 높이. 본문 한 줄(11pt 에서 18px)과 같다. 더 크면 이름이 두 줄로
# 넘어간 링크에서 윗줄의 밑줄과 닿는다.
LINE_HEIGHT = 18
BLOCK_HEIGHT = 25       # 넣은 것 아래에 따로 놓일 때. 1.3.0 의 단추와 같은 높이다
_PAD = 9                # 글 왼쪽, 화살표 오른쪽
_GAP = 5                # 글과 화살표 사이
_ARROW = 10             # 화살표 그림의 크기
_RADIUS = 6
_INK = "#3A3A3A"
_EDGE = "#D4D4D4"


def cap_middle(font) -> float:
    """글자의 가운데가 기준선에서 얼마나 위에 있는가(대문자 높이의 절반). 한글, 한자, 숫자의
    가운데도 거의 같은 높이다. 글꼴이 알려 주는 대문자 높이는 그리는 엔진에 따라 실제와 다를
    때가 있어 'H' 를 그린 높이를 잰다."""
    return -QFontMetricsF(font).tightBoundingRect("H").top() / 2


class AttachChip(QAbstractButton):
    def __init__(self, text: str, parent=None, *, in_line: bool = False) -> None:
        super().__init__(parent)
        font = QFont(self.font())
        font.setPixelSize(11)
        self.setFont(font)
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover)
        self._shift = 0.0
        width = _PAD + QFontMetricsF(font).horizontalAdvance(text) + _GAP + _ARROW + _PAD
        self.setFixedSize(math.ceil(width), LINE_HEIGHT if in_line else BLOCK_HEIGHT)

    def set_shift(self, shift: float) -> None:
        """글자를 상자의 가운데에서 ``shift`` 만큼 내려 그린다(상자는 정수 자리에만 놓이므로
        놓는 쪽이 남은 반 픽셀 안쪽을 여기로 넘긴다)."""
        shift = max(-1.0, min(1.0, float(shift)))
        if shift != self._shift:
            self._shift = shift
            self.update()

    def text_baseline(self) -> float:
        """글자의 기준선(상자 위에서부터)."""
        return self.height() / 2 + self._shift + cap_middle(self.font())

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lit = self.isDown() or self.underMouse()
        p.setPen(QPen(QColor(_EDGE), 1))
        p.setBrush(QColor("#F3F3F3" if lit else "#FFFFFF"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS)
        p.setFont(self.font())
        p.setPen(QColor(_INK))
        p.drawText(QPointF(_PAD, self.text_baseline()), self.text())
        # 아래를 가리키는 화살표. 글자의 가운데 높이에 놓는다.
        mid = self.height() / 2 + self._shift
        svg_icon("chevron_down", size=_ARROW, color=_INK).paint(
            p, QRect(self.width() - _PAD - _ARROW, round(mid - _ARROW / 2), _ARROW, _ARROW))
        p.end()
