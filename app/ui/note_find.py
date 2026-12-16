"""메모 안에서 검색: 본문 아래에 놓이는 한 줄(입력란, 몇 번째인지, 이전, 다음, 닫기).

찾은 글은 본문에 칠해 보이기만 한다(``QTextEdit.setExtraSelections``). 문서는 바꾸지 않으므로
저장도, 수정 이력도 생기지 않는다. 줄을 닫으면 칠한 것이 사라진다.

    bar = NoteFindBar(text_edit, parent)
    bar.open("회의")        # 줄을 열고 첫 결과로 간다
    bar.step(+1)            # 다음 결과
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QTextEdit, QToolButton,
                               QWidget)

from .. import i18n
from .icons import svg_icon
from .search_entry import HangulPreedit

HEIGHT = 30
# 메모 하나에서 칠하는 결과의 수. 아주 긴 메모에서 한 글자를 찾아도 멈추지 않게 한다.
MAX_MATCHES = 500
# 찾은 글의 바탕. 지금 가리키는 것은 짙은 주황에 먹색 글자로 칠하고, 나머지는 글자색을
# 바꾸지 않고 옅게 칠한다(밝은 메모에서는 노란 메모와도 구별되는 주황, 어두운 메모에서는 노랑).
_HIT_NOW = QColor("#FF8C00")
_INK_ON_HIT = QColor("#1F1F1F")
_HIT_LIGHT = QColor(255, 140, 0, 80)
_HIT_DARK = QColor(255, 214, 10, 105)
# 줄의 안쪽 여백(왼쪽, 오른쪽). 오른쪽은 메모의 크기 조절 손잡이가 겹칠 때 넓힌다.
_PAD_LEFT, _PAD_RIGHT = 12, 4


def find_all(doc: QTextDocument, query: str, limit: int = MAX_MATCHES) -> list[tuple[int, int]]:
    """본문에서 ``query`` 가 있는 자리들 ``(시작, 끝)``. 대소문자는 가리지 않는다."""
    out: list[tuple[int, int]] = []
    if not query:
        return out
    cursor = doc.find(query, 0)
    while not cursor.isNull() and len(out) < limit:
        if cursor.selectionEnd() == cursor.selectionStart():
            break
        out.append((cursor.selectionStart(), cursor.selectionEnd()))
        cursor = doc.find(query, cursor.selectionEnd())
    return out


def mark_hits(edit: QTextEdit, spans: list[tuple[int, int]], now: int = -1,
              dark: bool = False) -> None:
    """``edit`` 의 글에서 ``spans`` 자리를 칠한다(문서는 바꾸지 않는다). ``now`` 번째는
    지금 가리키는 것으로 짙게 칠한다. 빈 목록을 주면 칠한 것을 지운다."""
    marks = []
    doc = edit.document()
    for i, (start, end) in enumerate(spans):
        mark = QTextEdit.ExtraSelection()
        cursor = QTextCursor(doc)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        mark.cursor = cursor
        fmt = QTextCharFormat()
        if i == now:
            fmt.setBackground(_HIT_NOW)
            fmt.setForeground(_INK_ON_HIT)
        else:
            fmt.setBackground(_HIT_DARK if dark else _HIT_LIGHT)
        mark.format = fmt
        marks.append(mark)
    edit.setExtraSelections(marks)


class NoteFindBar(QWidget):
    """메모 본문 아래의 검색 줄."""

    closed = Signal()

    def __init__(self, edit: QTextEdit, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edit = edit
        self._matches: list[tuple[int, int]] = []
        self._at = -1
        self.setFixedHeight(HEIGHT)
        self.setAttribute(Qt.WA_TranslucentBackground)
        row = QHBoxLayout(self)
        row.setContentsMargins(_PAD_LEFT, 2, _PAD_RIGHT, 2)
        row.setSpacing(2)
        self.input = QLineEdit(self)
        self.input.setPlaceholderText(i18n.t("find.placeholder"))
        self.input.setAccessibleName(i18n.t("find.placeholder"))
        self.input.setFrame(False)
        self.input.setClearButtonEnabled(False)
        self.input.textChanged.connect(self._on_query)
        # 조합 중인 한글도 바로 찾는다(메인 창의 검색과 같다).
        self._ime = HangulPreedit(self.input)
        self._ime.changed.connect(self._on_query)
        self.input.installEventFilter(self)
        row.addWidget(self.input, 1)
        self.count = QLabel("", self)
        self.count.setTextFormat(Qt.PlainText)
        self.count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.count)
        row.addSpacing(4)
        self.prev_btn = self._button("chevron_left", "find.prev", lambda: self.step(-1))
        self.next_btn = self._button("chevron_right", "find.next", lambda: self.step(+1))
        self.close_btn = self._button("close", "find.close", self.close_bar)
        for b in (self.prev_btn, self.next_btn, self.close_btn):
            row.addWidget(b)
        # 편집 중에 글이 바뀌면 다시 찾는다(치는 동안에는 기다린다).
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.setInterval(150)
        self._again.timeout.connect(lambda: self._search(keep=True))
        edit.document().contentsChanged.connect(self._on_doc_changed)
        self._ink, self._dark = "#3A3A3A", False
        self.set_ink(self._ink, self._dark)
        self.hide()

    def _button(self, icon: str, tip_key: str, handler) -> QToolButton:
        b = QToolButton(self)
        b.setProperty("find_icon", icon)
        b.setIconSize(QSize(14, 14))
        b.setFixedSize(24, 24)
        b.setToolTip(i18n.t(tip_key))
        b.setAccessibleName(i18n.t(tip_key))
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        b.setAutoRaise(True)
        b.clicked.connect(handler)
        return b

    def set_right_inset(self, extra: int) -> None:
        """오른쪽 끝을 ``extra`` 만큼 비운다(이 줄이 메모의 맨 아래일 때 크기 조절 손잡이 자리)."""
        self.layout().setContentsMargins(_PAD_LEFT, 2, _PAD_RIGHT + max(0, int(extra)), 2)

    def set_ink(self, ink: str, dark: bool) -> None:
        """메모 색에 맞춘 글자색(어두운 메모에서는 밝게)."""
        self._ink, self._dark = ink, dark
        soft = "#B8B8B8" if dark else "#6B6B6B"
        hover = "rgba(255, 255, 255, 0.16)" if dark else "rgba(0, 0, 0, 0.08)"
        line = "rgba(255, 255, 255, 0.30)" if dark else "rgba(0, 0, 0, 0.22)"
        self.input.setStyleSheet(
            f"QLineEdit {{ background: transparent; color: {ink}; font-size: 12px;"
            f" border: none; border-bottom: 1px solid {line}; border-radius: 0px;"
            " padding: 2px 2px; selection-background-color: #2563EB;"
            " selection-color: #FFFFFF; }"
            f"QLineEdit:focus {{ border-bottom: 1px solid {ink}; }}")
        palette = self.input.palette()
        palette.setColor(palette.ColorRole.PlaceholderText, QColor(soft))
        self.input.setPalette(palette)
        self.count.setStyleSheet(
            f"color: {soft}; font-size: 11px; background: transparent; padding: 0px 2px;")
        for b in (self.prev_btn, self.next_btn, self.close_btn):
            b.setIcon(svg_icon(b.property("find_icon"), color=ink))
            b.setStyleSheet(
                "QToolButton { border: none; padding: 0px; border-radius: 5px;"
                " background: transparent; }"
                f"QToolButton:hover {{ background: {hover}; }}")
        if not self.isHidden():
            self._paint(scroll=False)

    # ── 열고 닫기 ──

    def is_open(self) -> bool:
        return not self.isHidden()

    def open(self, query: str | None = None, *, focus: bool = True) -> None:
        """줄을 연다. ``query`` 를 주면 그 글로, 아니면 본문에서 고른 글(한 줄일 때)로
        시작한다. 고른 글도 없으면 전에 찾던 글이 남는다."""
        if query is None:
            picked = self._edit.textCursor().selectedText()
            if picked and " " not in picked and "￼" not in picked:
                query = picked
        self.show()
        if query is not None and query != self.input.text():
            self.input.setText(query)       # 바뀌면 _on_query 가 찾는다
        else:
            self._search(keep=False)
        if focus:
            self.input.setFocus(Qt.ShortcutFocusReason)
            self.input.selectAll()

    def close_bar(self) -> None:
        if self.isHidden():
            return
        self.hide()
        self._again.stop()
        self._matches, self._at = [], -1
        self._edit.setExtraSelections([])
        self.closed.emit()

    # ── 찾기 ──

    def query(self) -> str:
        """찾는 글(조합 중인 한글 포함)."""
        return self._ime.query()[0]

    def matches(self) -> list[tuple[int, int]]:
        return list(self._matches)

    def current(self) -> int:
        """지금 가리키는 결과의 차례(0부터). 없으면 -1."""
        return self._at

    def _on_query(self, _text: str = "") -> None:
        if not self.isHidden():
            self._search(keep=False)

    def _on_doc_changed(self) -> None:
        if not self.isHidden():
            self._again.start()

    def _search(self, *, keep: bool) -> None:
        """다시 찾는다. ``keep`` 이면 가리키던 자리 근처를 그대로 가리키고(글이 바뀐 때),
        아니면 글자 커서 뒤의 첫 결과로 간다."""
        was = self._matches[self._at][0] if 0 <= self._at < len(self._matches) else None
        self._matches = find_all(self._edit.document(), self.query())
        if not self._matches:
            self._at = -1
        elif keep and was is not None:
            self._at = next((i for i, (s, _e) in enumerate(self._matches) if s >= was),
                            len(self._matches) - 1)
        else:
            start = self._edit.textCursor().selectionStart()
            self._at = next((i for i, (s, _e) in enumerate(self._matches) if s >= start), 0)
        self._paint(scroll=not keep)

    def step(self, by: int) -> None:
        """다음(+1)이나 이전(-1) 결과로 간다. 끝에서는 처음으로 돌아온다."""
        if not self._matches:
            return
        self._at = (self._at + by) % len(self._matches)
        self._paint(scroll=True)

    def _paint(self, *, scroll: bool) -> None:
        doc = self._edit.document()
        mark_hits(self._edit, self._matches, self._at, self._dark)
        total = len(self._matches)
        self.count.setText(f"{self._at + 1}/{total}" if self.query() else "")
        for b in (self.prev_btn, self.next_btn):
            b.setEnabled(total > 1)
        if scroll and 0 <= self._at < total:
            # 글자 커서는 옮기지 않는다(편집 중이던 자리를 잃지 않게). 보이게만 굴린다.
            start, end = self._matches[self._at]
            cursor = QTextCursor(doc)
            cursor.setPosition(end)
            rect = self._edit.cursorRect(cursor)
            cursor.setPosition(start)
            rect = rect.united(self._edit.cursorRect(cursor))
            view = self._edit.viewport().rect()
            if not view.contains(rect):
                bar = self._edit.verticalScrollBar()
                bar.setValue(bar.value() + rect.center().y() - view.center().y())
                hbar = self._edit.horizontalScrollBar()
                if rect.left() < view.left() or rect.right() > view.right():
                    hbar.setValue(hbar.value() + rect.center().x() - view.center().x())

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.input and event.type() == QEvent.KeyPress:
            key = event.key()
            if key == Qt.Key_Escape:
                self.close_bar()
                self._edit.setFocus(Qt.OtherFocusReason)
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.step(-1 if event.modifiers() & Qt.ShiftModifier else +1)
                return True
            if key == Qt.Key_F3:
                self.step(-1 if event.modifiers() & Qt.ShiftModifier else +1)
                return True
        return False


__all__ = ["HEIGHT", "MAX_MATCHES", "NoteFindBar", "find_all"]
