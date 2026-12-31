"""메인 창의 '할 일': 여러 메모에 있는 끝나지 않은 할 일을 메모별로 모아 보인다.

상자를 누르면 그 메모의 할 일을 체크하고, 글이나 메모 이름을 누르면 메모를 연다. 무엇을
보일지와 체크하는 일은 메인 창이 한다. 여기서는 놓고 그리는 일만 한다."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from . import theme
from .note_card import ClampLabel
from .rich_text import draw_checkbox

HEAD_HEIGHT = 32
GROUP_GAP = 12              # 메모와 메모 사이
SWATCH_X, SWATCH = 8, 12
TEXT_X = SWATCH_X + SWATCH + 9      # 메모 이름이 시작하는 자리. 상자도 여기서 시작한다
BOX_EM = 17                 # draw_checkbox 에 주는 글자 크기(상자 한 변은 15픽셀)
BOX_SIDE = BOX_EM * 0.88
ROW_PAD = 6
INDENT, MOST_INDENT = 18, 4
RIGHT = 10
_HOVER, _PRESSED = QColor("#F3F3F3"), QColor("#E9E9E9")
_INK, _MUTED = QColor("#1F1F1F"), QColor("#707070")


@dataclass
class TodoItem:
    number: int             # 메모 안의 줄 번호
    text: str
    checked: bool = False   # 이 목록에서 방금 체크한 것
    depth: int = 0          # 위에 보이는 할 일에 딸린 단계


@dataclass
class TodoGroup:
    note_id: str
    title: str
    color: str
    items: list[TodoItem] = field(default_factory=list)

    def remaining(self) -> int:
        return sum(1 for item in self.items if not item.checked)


class _Line(QAbstractButton):
    """목록의 한 줄(메모 이름이나 할 일). 마우스를 올리면 옅은 바탕을 그린다."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)

    def _paint_back(self, p: QPainter, rect: QRectF, over: bool) -> None:
        if self.isDown() or over:
            p.setPen(Qt.NoPen)
            p.setBrush(_PRESSED if self.isDown() else _HOVER)
            p.drawRoundedRect(rect, 8, 8)

    def _paint_focus(self, p: QPainter) -> None:
        if theme.keyboard_focus(self):
            p.setPen(QPen(QColor(theme.COLOR_FOCUS), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)


class NoteHead(_Line):
    """메모 색, 이름, 남은 할 일의 수. 누르면 메모를 연다."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.group: TodoGroup | None = None
        self._shown: tuple = ()

    def show_group(self, group: TodoGroup) -> None:
        left = group.remaining()
        now = (group.note_id, group.title, group.color, left)
        self.group = group
        if now == self._shown:
            return
        self._shown = now
        self.setAccessibleName(f"{group.title} {left}")
        self.setText(group.title)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self.group is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._paint_back(p, QRectF(self.rect()), self.underMouse())
        color = QColor(self.group.color)
        box = QRectF(SWATCH_X, (self.height() - SWATCH) / 2, SWATCH, SWATCH)
        p.setPen(QPen(QColor(0, 0, 0, 60), 1) if color.lightness() > 225 else Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(box, 3, 3)
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Medium)
        p.setFont(font)
        p.setPen(_MUTED)
        count = str(self.group.remaining())
        wide = p.fontMetrics().horizontalAdvance(count)
        p.drawText(QRectF(self.width() - RIGHT - wide, 0, wide, self.height()),
                   Qt.AlignVCenter, count)
        font.setPixelSize(13)
        font.setWeight(QFont.Bold)
        p.setFont(font)
        p.setPen(_INK)
        room = self.width() - TEXT_X - wide - RIGHT - 12
        p.drawText(QRectF(TEXT_X, 0, room, self.height()), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.text(), Qt.ElideRight, int(room)))
        self._paint_focus(p)
        p.end()


class TodoRow(_Line):
    """할 일 한 줄. 상자는 체크하고, 글은 메모를 연다(Space 와 Enter 도 같다)."""

    checkToggled = Signal()
    opened = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.note_id = ""
        self.item: TodoItem | None = None
        self._on_box = False        # 마우스가 상자 쪽에 있다
        self._pressed_box = False
        self._label = ClampLabel(3, self)
        self._label.setTextFont(13)

    def nextCheckState(self) -> None:  # noqa: N802
        """체크 표시는 메모의 본문이 정한다(누른 것만으로 바뀌지 않는다)."""

    def show_item(self, note_id: str, item: TodoItem) -> None:
        if (note_id, item) == (self.note_id, self.item):
            return
        self.note_id, self.item = note_id, item
        self.setAccessibleName(item.text)
        self.setChecked(item.checked)
        self._label.setText(item.text)
        self._label.setColor(_MUTED if item.checked else _INK)
        self._label.setStrikeOut(item.checked)
        self._place()
        self.update()

    def _box_left(self) -> int:
        return TEXT_X + (min(self.item.depth, MOST_INDENT) * INDENT if self.item else 0)

    def _text_left(self) -> int:
        return int(self._box_left() + BOX_SIDE + 9)

    def height_for(self, width: int) -> int:
        room = max(24, width - self._text_left() - RIGHT)
        return self._label.heightForWidth(room) + 2 * ROW_PAD

    def _place(self) -> None:
        room = max(24, self.width() - self._text_left() - RIGHT)
        self._label.setGeometry(self._text_left(), ROW_PAD, room,
                                max(0, self.height() - 2 * ROW_PAD))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def _over_box(self, x: float) -> bool:
        return x < self._text_left() - 3

    def event(self, event) -> bool:
        if event.type() in (QEvent.HoverEnter, QEvent.HoverMove, QEvent.HoverLeave):
            over = (event.type() != QEvent.HoverLeave
                    and self._over_box(event.position().x()))
            if over != self._on_box:
                self._on_box = over
                self.update()
        return super().event(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pressed_box = self._over_box(event.position().x())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        pressed = self.isDown()
        super().mouseReleaseEvent(event)
        if pressed and event.button() == Qt.LeftButton and self.rect().contains(
                event.position().toPoint()):
            (self.checkToggled if self._pressed_box else self.opened).emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self.checkToggled.emit()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.opened.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self.item is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left = self._box_left()
        em = self._label.fontMetrics().height()
        cy = ROW_PAD + em / 2       # 여러 줄이면 첫 줄 옆
        box = QRectF(left - 6, cy - BOX_SIDE / 2 - 6, BOX_SIDE + 12, BOX_SIDE + 12)
        over_box = self.underMouse() and (self._on_box or (self.isDown() and self._pressed_box))
        if over_box:
            # 상자 위에서는 상자만 짙어져, 글을 누를 때와 하는 일이 다름을 보인다.
            p.setPen(Qt.NoPen)
            p.setBrush(_PRESSED)
            p.drawRoundedRect(box, 6, 6)
        else:
            self._paint_back(p, QRectF(self._text_left() - 6, 0,
                                       self.width() - self._text_left() + 6, self.height()),
                             self.underMouse())
        draw_checkbox(p, self.item.checked, left + BOX_SIDE / 2, cy, BOX_EM, False)
        self._paint_focus(p)
        p.end()


class TodoList(QWidget):
    """메모마다 이름 한 줄과 그 아래의 할 일들. 줄의 위젯은 다시 쓴다(고르던 자리를
    잃지 않고, 하나를 체크할 때마다 모두 새로 만들지 않는다)."""

    checkRequested = Signal(str, int, str, bool)    # 메모, 줄 번호, 글, 체크할 것인가
    openRequested = Signal(str, int, str)           # 메모, 줄 번호(이름을 눌렀으면 -1), 글

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TodoList")
        self.setStyleSheet("QWidget#TodoList { background: transparent; }")
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.groups: list[TodoGroup] = []
        self.heads: list[NoteHead] = []
        self.rows: list[TodoRow] = []
        self._shape: list[int] = []         # 메모마다의 줄 수(줄이 놓인 차례가 바뀌었는가)

    def set_groups(self, groups: list[TodoGroup]) -> None:
        if groups == self.groups:
            return
        self.groups = groups
        items = [(g.note_id, item) for g in groups for item in g.items]
        while len(self.heads) < len(groups):
            self.heads.append(self._new_head())
        while len(self.rows) < len(items):
            self.rows.append(self._new_row())
        for pool, used in ((self.heads, len(groups)), (self.rows, len(items))):
            for spare in pool[used:]:
                spare.hide()
                spare.deleteLater()
            del pool[used:]
        for head, group in zip(self.heads, groups):
            head.show_group(group)
        for row, (note_id, item) in zip(self.rows, items):
            row.show_item(note_id, item)
        shape = [len(g.items) for g in groups]
        if shape != self._shape:
            self._shape = shape
            self._order_tabs()
        before = self.height()
        self._arrange()
        for w in (*self.heads, *self.rows):
            if w.isHidden():
                w.show()
        if self.heightForWidth(self.width()) != before:
            self.updateGeometry()

    def _new_head(self) -> NoteHead:
        head = NoteHead(self)
        head.clicked.connect(
            lambda _c=False, h=head: self.openRequested.emit(h.group.note_id, -1, ""))
        return head

    def _new_row(self) -> TodoRow:
        row = TodoRow(self)
        row.checkToggled.connect(lambda r=row: self.checkRequested.emit(
            r.note_id, r.item.number, r.item.text, not r.item.checked))
        row.opened.connect(lambda r=row: self.openRequested.emit(
            r.note_id, r.item.number, r.item.text))
        return row

    def _in_order(self) -> list[QWidget]:
        out, at = [], 0
        for head, group in zip(self.heads, self.groups):
            out.append(head)
            out += self.rows[at:at + len(group.items)]
            at += len(group.items)
        return out

    def _order_tabs(self) -> None:
        line = self._in_order()
        for a, b in zip(line, line[1:]):
            QWidget.setTabOrder(a, b)

    def _spots(self, width: int):
        """(위젯, 위, 높이)를 차례로, 끝으로 (None, 전체 높이, 0)."""
        margin = self.contentsMargins()
        inner = width - margin.left() - margin.right()
        y = margin.top()
        for n, w in enumerate(self._in_order()):
            if isinstance(w, NoteHead):
                y += GROUP_GAP if n else 0
                height = HEAD_HEIGHT
            else:
                height = w.height_for(inner)
            yield w, y, height
            y += height
        yield None, y + margin.bottom(), 0

    def _arrange(self) -> None:
        margin = self.contentsMargins()
        inner = self.width() - margin.left() - margin.right()
        for w, y, height in self._spots(self.width()):
            if w is not None:
                w.setGeometry(margin.left(), y, inner, height)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._arrange()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        for w, y, _height in self._spots(width):
            if w is None:
                return math.ceil(y)
        return 0

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, self.heightForWidth(max(320, self.width())))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, 0)
