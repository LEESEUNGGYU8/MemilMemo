"""메인 창 목록 아래의 한 줄 알림(상태줄).

목록 위에 겹쳐 뜬다. 나타날 때 목록을 밀어 올리지 않는다(DESIGN.md '상태와 안내').
목록 아래 끝에서 올라오며 나타나고, 글과 '되돌리기'가 모두 지나가면 내려가며 사라진다.
움직임은 메모를 접고 펼 때와 같은 설정과 빠르기를 따른다. 움직임을 끄면 바로
나타나고 바로 사라진다(그때도 목록은 밀리지 않는다).

``QStatusBar`` 와 같은 이름의 함수(showMessage, clearMessage, currentMessage,
messageChanged, addPermanentWidget)를 둬서 부르는 쪽은 그대로 쓴다."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget

from . import note_fold as nf
from .main_shell import ElidedLabel

ENTER_MS = 180
EXIT_MS = 140
MIN_HEIGHT = 26
# '되돌리기' 단추 위아래로 남기는 틈(줄이 단추를 꽉 끼지 않게).
V_PAD = 5

_QSS = (
    "QFrame#StatusLine { background: #FFFFFF; border: none; "
    "border-top: 1px solid #EFEFEF; }"
    "QFrame#StatusLine > QLabel { color: #4B5563; font-size: 12px; background: transparent; }"
)


class StatusLine(QFrame):
    """``host`` 의 아래 끝에 붙어 그 위에 겹쳐 그리는 상태줄."""

    messageChanged = Signal(str)

    def __init__(self, host: QWidget, animations_on: Callable[[], bool] | None = None) -> None:
        super().__init__(host)
        self.setObjectName("StatusLine")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(_QSS)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, V_PAD, 8, V_PAD)
        row.setSpacing(8)
        self._label = ElidedLabel("")
        self._label.setTextFormat(Qt.PlainText)
        row.addWidget(self._label, 1, Qt.AlignVCenter)
        self._row = row
        self._permanent: list[QWidget] = []
        self._message = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clearMessage)
        self._animations_on = animations_on or (lambda: True)
        self._shown = 0.0            # 0 = 아래로 숨음, 1 = 다 올라옴
        self._target = 0.0
        self._anim: QVariantAnimation | None = None
        host.installEventFilter(self)
        self.hide()

    # ── QStatusBar 와 같은 모양 ──

    def showMessage(self, text: str, timeout: int = 0) -> None:  # noqa: N802
        self._message = text or ""
        self._label.setText(self._message)
        if timeout > 0:
            self._timer.start(timeout)
        else:
            self._timer.stop()
        self.messageChanged.emit(self._message)
        self.refresh()

    def clearMessage(self) -> None:  # noqa: N802
        self._timer.stop()
        if not self._message:
            return
        self._message = ""
        # 내려가는 동안에는 글을 그대로 둔다(빈 줄이 내려가지 않게).
        self.messageChanged.emit("")
        self.refresh()

    def currentMessage(self) -> str:  # noqa: N802
        return self._message

    def addPermanentWidget(self, widget: QWidget) -> None:  # noqa: N802
        self._permanent.append(widget)
        self._row.addWidget(widget, 0, Qt.AlignVCenter)

    # ── 나타나고 사라지기 ──

    def wanted(self) -> bool:
        """보여야 하는가: 글이나 '되돌리기' 같은 붙박이 단추가 있을 때."""
        return bool(self._message) or any(not w.isHidden() for w in self._permanent)

    def refresh(self) -> None:
        if not self._message:
            # 글이 없으면 붙박이 단추만 남는다. 지난 글을 남겨 두지 않는다.
            if self.wanted():
                self._label.setText("")
        self._go(1.0 if self.wanted() else 0.0)

    def progress(self) -> float:
        return self._shown

    def _go(self, target: float) -> None:
        running = self._anim is not None
        if running and self._target == target:
            return
        if running:
            self._anim.stop()
            self._anim.deleteLater()
            self._anim = None
        self._target = target
        if target > 0:
            self.show()
            self.raise_()
        host = self.parentWidget()
        moving = (host is not None and host.isVisible() and self._animations_on()
                  and nf.system_animations_enabled())
        if not moving or self._shown == target:
            self._set_progress(target)
            if target == 0:
                self._hidden()
            return
        anim = QVariantAnimation(self)
        anim.setStartValue(float(self._shown))
        anim.setEndValue(float(target))
        whole = ENTER_MS if target > 0 else EXIT_MS
        anim.setDuration(nf.anim_ms(max(1, round(whole * abs(target - self._shown)))))
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(lambda v: self._set_progress(float(v)))
        anim.finished.connect(self._on_finished)
        self._anim = anim
        anim.start()

    def _on_finished(self) -> None:
        anim, self._anim = self._anim, None
        if anim is not None:
            anim.deleteLater()
        self._set_progress(self._target)
        if self._target == 0:
            self._hidden()

    def _hidden(self) -> None:
        self.hide()
        if not self._message:
            self._label.setText("")

    def _set_progress(self, value: float) -> None:
        self._shown = max(0.0, min(1.0, value))
        self._place()

    def line_height(self) -> int:
        """늘 같은 높이(되돌리기 단추가 들고 나도 줄 높이가 바뀌지 않게)."""
        m = self._row.contentsMargins()
        inner = self._label.sizeHint().height()
        for w in self._permanent:
            inner = max(inner, w.sizeHint().height())
        return max(MIN_HEIGHT, inner + m.top() + m.bottom())

    def _place(self) -> None:
        host = self.parentWidget()
        if host is None:
            return
        h = self.line_height()
        self.setGeometry(0, host.height() - round(h * self._shown), host.width(), h)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if obj is self.parentWidget() and event.type() == QEvent.Resize:
            self._place()
        return False
