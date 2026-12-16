"""찾기 입력칸에서 입력기가 조합 중인 한글을 찾는 말에 넣는다.

QLineEdit 의 ``text()`` 에는 조합 중인 글자가 없고, 그 글자가 바뀌어도 신호가 없다.
그래서 '안녕' 을 칠 때 '녕' 을 다 칠 때까지 '안' 으로만 찾는다(한 글자 늦음).
입력기 이벤트를 먼저 받아 조합 글자를 기억해 두고, 글이 그대로인데 조합 글자만
바뀌면 ``changed`` 를 낸다. 조합 글자에 한글이 있을 때만 쓴다. 중국어 병음이나
변환 전 가나로 찾으면 결과가 출렁이기 때문이다."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QLineEdit

from ..search_text import has_hangul


class HangulPreedit(QObject):
    """``edit`` 의 찾는 말(조합 중 한글 포함)을 ``query()`` 로 준다."""

    changed = Signal()

    def __init__(self, edit: QLineEdit) -> None:
        super().__init__(edit)
        self._edit = edit
        self._preedit = ""
        self._busy = False
        self._for_text: str | None = None
        edit.installEventFilter(self)

    def query(self) -> tuple[str, bool]:
        """``(찾는 말, 마지막 글자가 조합 중인가)``."""
        text = self._edit.text()
        pre = self._preedit
        # 글이 다른 길(setText, clear)로 바뀌었으면 기억한 조합 글자는 지난 것이다.
        if not pre or not has_hangul(pre) or not (self._busy or text == self._for_text):
            return text, False
        cur = max(0, min(len(text), self._edit.cursorPosition()))
        return text[:cur] + pre + text[cur:], cur == len(text)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if obj is not self._edit or event.type() != QEvent.InputMethod:
            return False
        text_before, pre_before = self._edit.text(), self._preedit
        # 확정과 새 조합이 한 이벤트로 온다. 확정으로 textChanged 가 나는 동안에도
        # 새 조합 글자가 보이게 먼저 바꿔 둔다.
        self._preedit = event.preeditString()
        self._busy = True
        try:
            self._edit.event(event)
        finally:
            self._busy = False
        self._for_text = self._edit.text()
        if self._for_text == text_before and self._preedit != pre_before:
            self.changed.emit()
        return True


class ClearOnEscape(QObject):
    """Esc 를 누르면 ``edit`` 의 글을 지운다(입력칸의 X 단추와 같다). 글이 없으면 Esc 를
    그대로 넘긴다."""

    def __init__(self, edit: QLineEdit) -> None:
        super().__init__(edit)
        self._edit = edit
        edit.installEventFilter(self)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if (obj is self._edit and event.type() == QEvent.KeyPress
                and event.key() == Qt.Key_Escape and self._edit.text()):
            self._edit.clear()
            return True
        return False


__all__ = ["ClearOnEscape", "HangulPreedit"]
