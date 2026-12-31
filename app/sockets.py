"""접속을 받는 서버 두 가지. 들어온 접속의 소켓을 파이썬에서 만든다.

Qt 가 스스로 만든 소켓(기본 ``nextPendingConnection()``)은 스토어판에서 쓰면 안 된다.
PySide 는 파이썬 객체를 C++ 주소로 찾는데, 소켓은 자기 주소와 그보다 16바이트 뒤의 주소
(빈 기반 클래스 QIODeviceBase 의 자리)에 함께 적힌다. Qt 가 만든 소켓은 16바이트짜리이므로
뒤의 주소는 바로 다음 객체의 것이다. 보통은 메모리 블록 사이에 틈이 있어 겹치지 않지만,
패키지로 설치한 앱은 블록이 틈 없이 붙는 힙을 써서 겹친다. 그러면 소켓 옆에 생긴 문서의
틀(QTextFrame)을 물었을 때 소켓이 나온다("'QLocalSocket' object has no attribute 'begin'").
파이썬에서 만든 소켓은 덩치가 커서 두 주소가 모두 자기 안에 있다.
"""
from __future__ import annotations

from collections import deque

from PySide6.QtNetwork import QLocalServer, QLocalSocket, QTcpServer, QTcpSocket


class LocalServer(QLocalServer):
    """이 PC 안의 통로(파이프)를 듣는 서버."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._waiting: deque[QLocalSocket] = deque()

    def incomingConnection(self, descriptor: int) -> None:
        sock = QLocalSocket(self)
        if not sock.setSocketDescriptor(descriptor):
            sock.deleteLater()
            return
        self._waiting.append(sock)
        self.newConnection.emit()

    def hasPendingConnections(self) -> bool:
        return bool(self._waiting)

    def waiting_count(self) -> int:
        return len(self._waiting)

    def nextPendingConnection(self) -> QLocalSocket | None:
        return self._waiting.popleft() if self._waiting else None


class TcpServer(QTcpServer):
    """다른 PC 의 접속을 받는 서버."""

    def incomingConnection(self, descriptor: int) -> None:
        sock = QTcpSocket(self)
        if not sock.setSocketDescriptor(descriptor):
            sock.deleteLater()
            return
        self.addPendingConnection(sock)
