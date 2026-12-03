"""고르는 창의 목록 판(DESIGN.md '목록 판').

백업에서 복원, 스티커 메모 가져오기처럼 왼쪽에 목록, 오른쪽에 미리 보기를 나란히 두는
창의 목록이다.

- 미리 보기 판과 같은 테두리와 높이로 두 칸의 위아래를 맞춘다.
- 스크롤 막대는 둥글게 그리고(Windows 스타일은 QSS 의 둥근 모서리를 무시한다) 줄과 띄운다.
- 묶음 머리는 줄의 글과 같은 세로줄에서 시작하고, 아래 줄들과 띄운다. 둘째 묶음부터는
  머리 위에 설정 쪽의 줄 사이 선과 같은 가벼운 선을 그어 앞 묶음과 나눈다.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QWidget,
)

from .theme import BAR_GAP_QSS, RoundedScrollBar

HEAD_ROLE = Qt.UserRole + 40
HEAD_PX = 14            # 줄의 글(13px)보다 한 단계 크게
HEAD_COLOR = "#6B6B6B"
INSET = 10              # 줄의 왼쪽 안쪽 여백(테마의 QListWidget::item padding)
# 그 안에서 스타일이 체크 상자나 그림 앞에 한 번 더 두는 여백(PM_FocusFrameHMargin + 1)은
# 그릴 때 스타일에서 받는다.
FIRST_TOP = 6           # 첫 묶음 머리 위. 글이 미리 보기 판의 첫 줄과 같은 높이에 온다
LINE_COLOR = "#EFEFEF"  # 설정 쪽의 줄 사이 선과 같은 색(DESIGN.md divider)
LINE_SIDE = 6           # 선의 양옆 여백(메뉴 구분선과 같다)
LINE_ABOVE = 10         # 앞 묶음의 마지막 줄과 선 사이
LINE_BELOW = 12         # 선과 머리 글 사이
GROUP_TOP = LINE_ABOVE + 1 + LINE_BELOW   # 둘째 묶음부터 머리 위
HEAD_BOTTOM = 8         # 머리 글과 첫 줄 사이

BAR_QSS = BAR_GAP_QSS
PANEL_QSS = (
    "QListWidget { background: #FFFFFF; border: 1px solid #ECECEC; border-radius: 10px;"
    " padding: 4px; }"
    # 막대 왼쪽에 틈을 두어 줄의 칠과 붙지 않게 한다. width 는 margin 을 포함한 폭이라
    # 손잡이는 16 - 5 - 3 = 8px(다른 둥근 막대와 같은 폭)이다.
    + BAR_QSS)
# 목록 옆에 두는 미리 보기 판(읽기만 하는 QPlainTextEdit). 목록 판과 테두리가 같다.
PREVIEW_QSS = (
    "QPlainTextEdit { background: #FAFBFD; border: 1px solid #ECECEC; border-radius: 10px;"
    " padding: 8px; color: #1F1F1F; }"
    + BAR_QSS)


def _head_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPixelSize(HEAD_PX)
    font.setWeight(QFont.DemiBold)
    return font


class _Delegate(QStyledItemDelegate):
    """묶음 머리 줄만 직접 그린다. 나머지 줄은 테마(QSS)가 그린다."""

    @staticmethod
    def _top(index) -> int:
        return FIRST_TOP if index.row() == 0 else GROUP_TOP

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        if not index.data(HEAD_ROLE):
            return size
        height = QFontMetrics(_head_font(option.font)).height()
        return QSize(size.width(), self._top(index) + height + HEAD_BOTTOM)

    def paint(self, painter, option, index) -> None:
        if not index.data(HEAD_ROLE):
            super().paint(painter, option, index)
            return
        font = _head_font(option.font)
        metrics = QFontMetrics(font)
        widget = option.widget
        style = widget.style() if widget is not None else QApplication.style()
        inset = INSET + style.pixelMetric(QStyle.PM_FocusFrameHMargin, option, widget) + 1
        rect = option.rect.adjusted(inset, self._top(index), -inset, 0)
        rect.setHeight(metrics.height())
        text = metrics.elidedText(str(index.data(Qt.DisplayRole) or ""), Qt.ElideRight,
                                  rect.width())
        painter.save()
        if index.row() > 0:
            y = option.rect.top() + LINE_ABOVE
            painter.fillRect(option.rect.left() + LINE_SIDE, y,
                             option.rect.width() - 2 * LINE_SIDE, 1, QColor(LINE_COLOR))
        painter.setFont(font)
        painter.setPen(QColor(HEAD_COLOR))
        painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, text)
        painter.restore()


class PickList(QListWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setVerticalScrollBar(RoundedScrollBar())
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideRight)
        self.setItemDelegate(_Delegate(self))
        self.setStyleSheet(PANEL_QSS)

    def add_heading(self, text: str) -> QListWidgetItem:
        """누를 수 없는 묶음 머리 줄('메모 2개')."""
        item = QListWidgetItem(text)
        item.setFlags(Qt.NoItemFlags)
        item.setData(HEAD_ROLE, True)
        self.addItem(item)
        return item


def is_heading(item: QListWidgetItem | None) -> bool:
    return bool(item is not None and item.data(HEAD_ROLE))


__all__ = ["BAR_QSS", "HEAD_ROLE", "PREVIEW_QSS", "PickList", "is_heading"]
