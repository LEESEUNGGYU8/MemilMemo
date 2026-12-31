"""확인창과 알림창.

묻는 문장이 곧 제목이다. 첫 줄은 다른 창의 이름이 놓이는 자리에 굵게, 줄바꿈 뒤의 글과
덧붙이는 글은 그 아래에 보통 글로 보인다. 단추에는 하는 일을 그대로 적고(삭제, 되돌리기),
기본 단추는 늘 '취소'다. 운영체제의 느낌표나 물음표 그림은 쓰지 않는다. 되돌릴 수 없는
일은 빨간 단추로 가린다(DESIGN.md '알림창과 확인창').

줄도 여기서 나눈다. Qt 에 맡기면 창의 폭이 첫 글에 맞춰져, 그 아래 글이 낱말
하나만 다음 줄로 넘어가곤 한다."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeySequence,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import i18n
from . import window_frame
from .theme import button_order, refresh_style

# 글 한 줄의 최대 폭(px). 이보다 긴 글만 줄을 나눈다.
MAX_LINE_WIDTH = 400
# 창의 가장 좁은 폭, 왼쪽과 오른쪽 여백, 닫기 단추가 글의 오른쪽에서 더 차지하는 폭.
_MIN_WIDTH, _SIDE, _CLOSE_ROOM = 320, 20, 32
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|(?<=[。！？])\s*")
_CLAUSE_END = re.compile(r"(?<=[、，])")
_PATH_STEP = re.compile(r"(?<=[\\/])")
_KANA = re.compile("[\u3040-\u30ff]")


def _fit(parts: list[str], joiner: str, fm: QFontMetrics, width: int) -> list[str]:
    """조각들을 차례로 이어 붙이되 한 줄이 ``width`` 를 넘지 않게 한다."""
    lines: list[str] = []
    for part in parts:
        if lines and fm.horizontalAdvance(lines[-1] + joiner + part) <= width:
            lines[-1] += joiner + part
        else:
            lines.append(part)
    return lines


def _units(text: str) -> tuple[list[str], str]:
    """한 문장을 나눠도 되는 조각들과, 조각을 다시 이을 때 넣는 글자.

    띄어 쓰는 글이면 낱말(한글은 그대로 두면 낱말 가운데서 끊긴다). 일본어는
    띄어 쓰지 않으므로('共有 PC' 같은 빈칸이 있어도) 쉼표로 끝나는 마디로 본다.
    나눌 곳이 없으면 빈 목록."""
    words = text.split(" ")
    if len(words) > 1 and not _KANA.search(text):
        return words, " "
    clauses = [c for c in _CLAUSE_END.split(text) if c]
    if len(clauses) > 1:
        return clauses, ""
    # 파일 경로는 폴더 이름 사이에서 나눈다(이름 한가운데서 끊기지 않게).
    steps = [c for c in _PATH_STEP.split(text) if c]
    return (steps, "") if len(steps) > 2 else ([], "")


def _anywhere(text: str, font: QFont, width: int) -> list[str]:
    """나눌 조각이 없거나 조각 하나가 폭보다 긴 글(일본어 문장, 파일 경로)을
    Qt 의 규칙으로 나눈다."""
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    lines: list[str] = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        lines.append(text[line.textStart():line.textStart() + line.textLength()].strip())
    layout.endLayout()
    return [ln for ln in lines if ln] or [text]


def _narrowest(lines_at, low: int, width: int) -> list[str]:
    """줄 수가 늘지 않는 가장 좁은 폭에서 나눈 줄들(줄 길이가 고르게 된다)."""
    count = len(lines_at(width))
    high = width
    while low < high:
        mid = (low + high) // 2
        if len(lines_at(mid)) <= count:
            high = mid
        else:
            low = mid + 1
    return lines_at(high)


def _balance(text: str, font: QFont, width: int) -> list[str]:
    """한 줄보다 긴 문장을 나눈다. 줄 수는 가장 적게, 줄 길이는 고르게 한다
    (마지막 줄에 낱말 하나만 남지 않게)."""
    fm = QFontMetrics(font)
    parts, joiner = _units(text)
    widest = max((fm.horizontalAdvance(p) for p in parts), default=width + 1)
    if widest > width:
        return _narrowest(lambda w: _anywhere(text, font, w), 40, width)
    return _narrowest(lambda w: _fit(parts, joiner, fm, w), widest, width)


def break_lines(text: str, font: QFont, width: int = MAX_LINE_WIDTH) -> str:
    """글을 보기 좋게 나눠 줄바꿈을 넣어 돌려준다.

    한 줄에 들어가면 그대로 둔다. 넘치면 문장이 끝나는 곳에서 먼저 나누고,
    한 문장이 한 줄보다 길 때만 그 문장 안에서 줄 길이를 고르게 나눈다.
    글에 이미 든 줄바꿈은 그대로 둔다."""
    fm = QFontMetrics(font)
    out: list[str] = []
    for paragraph in text.split("\n"):
        if fm.horizontalAdvance(paragraph) <= width:
            out.append(paragraph)
            continue
        sentences = [s for s in _SENTENCE_END.split(paragraph) if s]
        joiner = " " if " " in paragraph else ""
        for line in _fit(sentences, joiner, fm, width):
            if fm.horizontalAdvance(line) <= width:
                out.append(line)
            else:
                out.extend(_balance(line, font, width))
    return "\n".join(out)


class ConfirmBox(QDialog):
    """묻거나 알리는 창. ``action`` 을 주지 않으면 취소 단추만, ``cancel`` 을 주지 않으면 실행
    단추만 있다. 실행 단추로 닫으면 Accepted, 그 밖에는 Rejected 다."""

    def __init__(self, parent: QWidget | None, title: str, text: str, detail: str = "", *,
                 action: str = "", cancel: str = "", danger: bool = False) -> None:
        super().__init__(parent)
        self.setModal(True)                 # show() 로 띄우는 다운로드 창도 답을 기다린다
        # 화면에는 그리지 않지만 화면 낭독기와 작업 표시줄이 읽는다.
        self.setWindowTitle(title)
        text, _, rest = text.partition("\n")
        self._text, self._detail = text, ""

        root = QVBoxLayout(self)
        root.setSpacing(0)
        root.setSizeConstraint(QLayout.SetFixedSize)
        self.head = self._label("ConfirmText", "font-size: 14px; font-weight: 600; color: #1F1F1F;")
        self.head.setText(break_lines(text, self.head.font()))
        self.head.setMinimumWidth(_MIN_WIDTH - 2 * _SIDE - _CLOSE_ROOM)
        first = QHBoxLayout()
        first.setSpacing(0)
        first.addWidget(self.head)
        first.addSpacing(_CLOSE_ROOM)
        root.addLayout(first)
        self.note = self._label("ConfirmDetail", "font-size: 13px; color: #4B5563;")
        self.note.setContentsMargins(0, 10, 0, 0)
        root.addWidget(self.note)
        self.set_detail("\n".join(t for t in (rest.strip("\n"), detail) if t))
        root.addSpacing(20 if self._detail else 28)

        self.action_button = self._button(action, self.accept) if action else None
        self.cancel_button = self._button(cancel, self.reject) if cancel else None
        if self.action_button is not None and danger:
            self.action_button.setProperty("danger", True)
            refresh_style(self.action_button)
        if self.cancel_button is not None:
            self.cancel_button.setProperty("secondary", True)
            refresh_style(self.cancel_button)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for button in button_order(*filter(None, (self.action_button, self.cancel_button))):
            row.addWidget(button)
        root.addLayout(row)
        # 실수로 누른 Enter 가 실행으로 이어지지 않게 한다(Esc 는 늘 취소다). 초점은 Qt 가 기본
        # 단추에 준다. 여기서 주면 글쇠로 옮겨 온 것으로 알아 파란 테두리가 잠깐 보인다.
        safe = self.cancel_button or self.action_button
        safe.setDefault(True)

        # 첫 줄의 가운데를 닫기 단추의 가운데에 맞춘다(다른 창의 이름과 같은 높이).
        bar = window_frame.install(self, window_frame.BARE)
        top = (bar.height() - QFontMetrics(self.head.font()).height()) // 2
        root.setContentsMargins(_SIDE, top, _SIDE, 16)

    def _label(self, name: str, css: str) -> QLabel:
        label = QLabel(self)
        label.setObjectName(name)
        # 메모 제목, 폴더 이름, 닉네임이 문구에 들어간다. 글자 그대로 보인다.
        label.setTextFormat(Qt.PlainText)
        label.setStyleSheet(css)
        label.ensurePolished()              # 글꼴은 이때 정해진다. 그 전에 재면 폭이 다르다
        return label

    def _button(self, text: str, done) -> QPushButton:
        button = QPushButton(text, self)
        button.setCursor(Qt.PointingHandCursor)
        button.setMinimumWidth(96)
        button.clicked.connect(done)
        return button

    def set_detail(self, text: str) -> None:
        """덧붙인 글을 바꾼다. 창의 크기도 글에 맞는다."""
        self._detail = text
        self.note.setText(break_lines(text, self.note.font()))
        self.note.setVisible(bool(text))
        self.setAccessibleDescription(self.plain_text())

    def plain_text(self) -> str:
        """줄을 나누기 전의 글."""
        return "\n".join(t for t in (self._text, self._detail) if t)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 화면 낭독기가 창이 뜬 것을 바로 알리게 한다.
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.Alert))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.Copy):
            QGuiApplication.clipboard().setText(self.plain_text())
            return
        super().keyPressEvent(event)


def build_ask(parent: QWidget | None, title: str, text: str, *,
              action: str, detail: str = "", cancel: str = "",
              danger: bool = False
              ) -> tuple[ConfirmBox, QPushButton, QPushButton]:
    """확인창을 만들어 (창, 실행 단추, 취소 단추)를 돌려준다."""
    box = ConfirmBox(parent, title, text, detail, action=action, danger=danger,
                     cancel=cancel or i18n.t("common.btn_cancel"))
    return box, box.action_button, box.cancel_button


def _run(box: ConfirmBox) -> bool:
    accepted = box.exec() == QDialog.Accepted
    box.deleteLater()                       # 부모 창에 쌓이지 않게
    return accepted


def ask(parent: QWidget | None, title: str, text: str, *, action: str,
        detail: str = "", cancel: str = "", danger: bool = False) -> bool:
    """실행 단추를 눌렀으면 True."""
    return _run(build_ask(parent, title, text, action=action, detail=detail,
                          cancel=cancel, danger=danger)[0])


def build_notify(parent: QWidget | None, title: str, text: str) -> ConfirmBox:
    return ConfirmBox(parent, title, text, action=i18n.t("main.btn_ok"))


def notify(parent: QWidget | None, title: str, text: str) -> None:
    """확인 단추 하나만 있는 알림창."""
    _run(build_notify(parent, title, text))


def build_progress(parent: QWidget | None, title: str, text: str, detail: str) -> ConfirmBox:
    """하는 중인 일을 보이는 창. 취소 단추만 있고, 진행은 ``set_detail`` 로 바꾼다."""
    return ConfirmBox(parent, title, text, detail, cancel=i18n.t("common.btn_cancel"))
