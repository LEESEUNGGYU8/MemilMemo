"""메인 창 아래의 한 줄 알림: 목록을 밀지 않고 겹쳐 뜨며, 아래 끝에서 올라와 나타나고
내려가며 사라진다. 움직임을 끄면 바로 나타나고 바로 사라진다."""
from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea, QVBoxLayout, QWidget  # noqa: E402

from app.ui import note_fold as nf  # noqa: E402
from app.ui import status_line as sl  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def host(qapp, monkeypatch):
    monkeypatch.setattr(nf, "system_animations_enabled", lambda: True)
    w = QWidget()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    w.list = QScrollArea()
    v.addWidget(w.list)
    w.resize(380, 400)
    w.show()
    qapp.processEvents()
    yield w
    w.close()
    w.deleteLater()


def _until(check, ms: int = 3000) -> bool:
    """움직임이 끝나기를 기다린다. 바쁜 PC 에서는 정해진 시간보다 늦게 끝난다."""
    end = time.monotonic() + ms / 1000
    while not check() and time.monotonic() < end:
        QTest.qWait(10)
    return check()


def _undo(line: sl.StatusLine) -> QPushButton:
    b = QPushButton("되돌리기", line)
    b.hide()
    line.addPermanentWidget(b)
    return b


def test_message_rises_over_the_list_without_pushing_it(qapp, host):
    line = sl.StatusLine(host)
    before = host.list.geometry()
    line.showMessage("연결이 끊겼습니다.", 3000)
    assert line.currentMessage() == "연결이 끊겼습니다." and line.isVisible()
    assert line.progress() < 1.0                     # 올라오는 중
    h = line.line_height()
    assert _until(lambda: line.progress() == 1.0)
    assert line.geometry().getRect() == (0, host.height() - h, host.width(), h)
    assert host.list.geometry() == before            # 목록은 그대로
    line.clearMessage()
    assert line.currentMessage() == "" and line.isVisible()
    assert line._label.text() == "연결이 끊겼습니다."   # 내려가는 동안 글은 남는다
    assert _until(lambda: not line.isVisible())
    assert line.progress() == 0.0 and line._label.text() == ""
    assert host.list.geometry() == before


def test_timeout_takes_the_line_down_and_a_new_message_turns_it_back(qapp, host):
    line = sl.StatusLine(host)
    line.showMessage("민수님이 접속했습니다.", 150)
    assert _until(lambda: line.currentMessage() == "")
    line.showMessage("메모를 옮겼습니다.", 3000)     # 내려가던 줄이 다시 올라온다
    assert _until(lambda: line.progress() == 1.0)
    assert line._label.text() == "메모를 옮겼습니다."


def test_without_motion_it_appears_and_leaves_at_once(qapp, host):
    line = sl.StatusLine(host, lambda: False)
    line.showMessage("저장했습니다.", 3000)
    assert line.progress() == 1.0 and line.isVisible()
    line.clearMessage()
    assert line.progress() == 0.0 and not line.isVisible()


def test_undo_keeps_the_line_up_at_one_height(qapp, host):
    line = sl.StatusLine(host, lambda: False)
    undo = _undo(line)
    line.showMessage("메모를 지웠습니다.", 3000)
    h = line.line_height()
    undo.show()
    line.refresh()
    assert line.line_height() == h                   # 단추가 들어와도 줄 높이는 같다
    line.clearMessage()
    assert line.isVisible() and line._label.text() == ""
    undo.hide()
    line.refresh()
    assert not line.isVisible()


def test_line_follows_the_list_when_the_window_resizes(qapp, host):
    line = sl.StatusLine(host, lambda: False)
    line.showMessage("백업했습니다.", 3000)
    host.resize(300, 500)
    qapp.processEvents()
    h = line.line_height()
    assert line.geometry().getRect() == (0, 500 - h, 300, h)
