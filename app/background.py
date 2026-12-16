"""화면을 멈추지 않고 하는 일 하나(파일 베끼기, 슬라이드 만들기).

일은 파이썬 스레드에서 돌고, 결과는 줄(queue)에 넣는다. 화면 스레드의 타이머가 꺼내
시그널로 알린다. 일꾼 스레드는 Qt 개체를 건드리지 않으므로, 창이 먼저 사라지거나 앱이
끝나는 길에도 죽지 않는다."""
from __future__ import annotations

import queue
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

_POLL_MS = 30


class Job(QObject):
    """일 하나. ``work(job)`` 을 일꾼 스레드에서 부른다.

    일 안에서는 :meth:`cancelled` 를 보고 그만두고, :meth:`report` 로 얼마나 했는지 알린다.
    끝나면 ``finished(결과)``, 예외가 나면 ``failed(예외)`` 를 화면 스레드에서 한 번 낸다.
    :meth:`cancel` 한 일은 어느 것도 내지 않는다."""

    finished = Signal(object)
    failed = Signal(object)
    progress = Signal(object)

    def __init__(self, work: Callable[["Job"], object], parent: QObject | None = None,
                 name: str = "memil-job") -> None:
        super().__init__(parent)
        self._work = work
        self._out: queue.SimpleQueue = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._drain)
        self._over = False

    def start(self) -> "Job":
        self._thread.start()
        self._timer.start()
        return self

    # ── 일꾼 스레드에서 부르는 것 ──

    def cancelled(self) -> bool:
        return self._stop.is_set()

    def report(self, value) -> None:
        self._out.put(("progress", value))

    def _run(self) -> None:
        try:
            self._out.put(("finished", self._work(self)))
        except BaseException as error:  # noqa: BLE001  어떤 실패든 화면에 알린다
            self._out.put(("failed", error))

    # ── 화면 스레드에서 부르는 것 ──

    def running(self) -> bool:
        return not self._over

    def cancel(self) -> None:
        """그만두게 한다. 결과를 알리지 않는다."""
        self._stop.set()
        self._over = True
        self._timer.stop()

    def wait(self, seconds: float) -> bool:
        """일꾼이 끝나기를 기다린다(앱이 끝나는 길). 끝났으면 True."""
        if self._thread.ident is not None:
            self._thread.join(seconds)
        return not self._thread.is_alive()

    def _drain(self) -> None:
        last = None
        while not self._over:
            try:
                kind, value = self._out.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                last = value            # 밀린 것은 마지막 하나만 알린다
                continue
            self._over = True
            self._timer.stop()
            if last is not None:
                self.progress.emit(last)
            (self.finished if kind == "finished" else self.failed).emit(value)
            return
        if last is not None and not self._over:
            self.progress.emit(last)
