"""접속을 받는 서버가 소켓을 파이썬에서 만드는가(app/sockets.py).

Qt 가 만든 소켓은 스토어판의 메모리 배치에서 옆 객체와 뒤섞인다. 그 뒤섞임은 패키지로
설치한 앱에서만 나타나므로, 여기서는 소켓을 누가 만들었는지를 본다."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6  # noqa: E402
from PySide6.QtNetwork import QHostAddress, QLocalSocket, QTcpSocket  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.agent import pipe  # noqa: E402
from app.sockets import LocalServer, TcpServer  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "app"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def wait(qapp, done, seconds=5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if done():
            return True
        time.sleep(0.005)
    return False


def local():
    server = LocalServer()
    place = pipe.address(f"MemilMemo-test-sockets-{os.getpid()}")
    LocalServer.removeServer(place)
    assert server.listen(place)
    return server, QLocalSocket, lambda sock: sock.connectToServer(place)


def tcp():
    server = TcpServer()
    assert server.listen(QHostAddress.LocalHost, 0)
    return server, QTcpSocket, lambda sock: sock.connectToHost("127.0.0.1", server.serverPort())


@pytest.mark.parametrize("make", [local, tcp], ids=["local", "tcp"])
def test_incoming_sockets_are_made_in_python(qapp, make):
    server, kind, connect = make()
    came = []

    def take():
        while server.hasPendingConnections():
            came.append(server.nextPendingConnection())

    server.newConnection.connect(take)
    callers = [kind() for _ in range(3)]
    for n, sock in enumerate(callers):
        connect(sock)
        assert wait(qapp, lambda n=n: len(came) == n + 1)
    assert all(shiboken6.createdByPython(sock) for sock in came)
    assert not server.hasPendingConnections()
    # 주고받고 끊기는 것까지 Qt 가 만든 소켓과 같다.
    callers[1].write(b"hello")
    callers[1].flush()
    assert wait(qapp, lambda: came[1].bytesAvailable() == 5)
    assert bytes(came[1].readAll()) == b"hello" and not came[0].bytesAvailable()
    came[1].write(b"yes")
    came[1].flush()
    assert wait(qapp, lambda: callers[1].bytesAvailable() == 3)
    gone = []
    came[0].disconnected.connect(lambda: gone.append(0))
    callers[0].abort()
    assert wait(qapp, lambda: gone == [0])
    for sock in callers:
        sock.abort()
    server.close()


def test_no_other_place_lets_qt_make_the_sockets():
    made = [f"{path.relative_to(APP)}: {line.strip()}"
            for path in APP.rglob("*.py") if path.name != "sockets.py"
            for line in path.read_text(encoding="utf-8").splitlines()
            if re.search(r"\bQ(Local|Tcp)Server\(", line)]
    assert made == []
