"""에이전트 통로: 명령줄 프로그램 memil 이 붙는 로컬 파이프.

같은 Windows 사용자의 프로세스만 붙을 수 있다. 한 줄에 요청 하나(JSON)를 받고 한 줄로
답한다. 설정에서 '에이전트 연결'을 켰을 때만 듣는다.
"""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ..sockets import LocalServer
from . import pipe, spec

MAX_REQUEST = 4 * 1024 * 1024       # 요청 한 줄의 상한
MAX_CLIENTS = 8                     # 한꺼번에 다루는 연결. 넘치면 차례를 기다린다
MAX_WAITING = 64                    # 기다리는 연결까지 이보다 많으면 끊는다
SILENT_MS = 10_000                  # 붙고 나서 이만큼 요청이 없으면 자리를 비운다


class AgentChannel(QObject):
    def __init__(self, bridge, parent: QObject | None = None, name: str | None = None):
        super().__init__(parent)
        self._bridge = bridge
        self._name = name or pipe.agent_pipe_name()
        self._server = LocalServer(self)
        self._server.setSocketOptions(QLocalServer.UserAccessOption)
        self._server.newConnection.connect(self._on_new_connection)
        self._buffers: dict[QLocalSocket, bytearray] = {}
        # 아직 요청을 보내지 않은 연결. 멈춘 프로그램 몇이 자리를 모두 차지하면 다른
        # 명령이 답을 받지 못한다.
        self._silent: set[QLocalSocket] = set()

    def name(self) -> str:
        return self._name

    def is_listening(self) -> bool:
        return self._server.isListening()

    def listen(self) -> bool:
        if self._server.isListening():
            return True
        place = pipe.address(self._name)
        if not self._server.listen(place):
            if pipe.taken(self._name):
                return False
            QLocalServer.removeServer(place)
            if not self._server.listen(place):
                return False
        if not pipe.server_is_mine(self._name):
            self._server.close()
            return False
        return True

    def close(self) -> None:
        self._server.close()
        for sock in [*self._buffers, *self._waiting()]:
            sock.abort()
            sock.deleteLater()
        self._buffers.clear()
        self._silent.clear()

    def _waiting(self) -> list[QLocalSocket]:
        """아직 차례가 오지 않은 연결들을 꺼낸다."""
        out = []
        while (sock := self._server.nextPendingConnection()) is not None:
            out.append(sock)
        return out

    def _on_new_connection(self) -> None:
        """명령을 여럿 함께 부르는 에이전트가 있다. 자리가 차면 끊지 않고 기다리게 한다."""
        if self._server.waiting_count() > MAX_WAITING:
            for sock in self._waiting():
                sock.abort()
                sock.deleteLater()
            return
        while len(self._buffers) < MAX_CLIENTS:
            sock = self._server.nextPendingConnection()
            if sock is None:
                return
            self._buffers[sock] = bytearray()
            self._silent.add(sock)
            QTimer.singleShot(SILENT_MS, sock, lambda s=sock: self._drop_silent(s))
            sock.readyRead.connect(lambda s=sock: self._on_ready_read(s))
            sock.disconnected.connect(lambda s=sock: self._drop(s))
            if sock.bytesAvailable():
                self._on_ready_read(sock)

    def _drop_silent(self, sock: QLocalSocket) -> None:
        if sock in self._silent:
            sock.abort()
            self._drop(sock)

    def _drop(self, sock: QLocalSocket) -> None:
        self._silent.discard(sock)
        if self._buffers.pop(sock, None) is not None:
            sock.deleteLater()
            QTimer.singleShot(0, self, self._on_new_connection)     # 기다리던 다음 연결

    def _on_ready_read(self, sock: QLocalSocket) -> None:
        buf = self._buffers.get(sock)
        if buf is None:
            return
        buf += bytes(sock.readAll())
        if len(buf) > MAX_REQUEST:
            self._send(sock, {"ok": False, "exit": spec.EXIT_USAGE, "error": {
                "code": "too_long", "message": "the request is too large"}})
            sock.disconnectFromServer()
            return
        while True:
            end = buf.find(b"\n")
            if end < 0:
                return
            raw = bytes(buf[:end])
            del buf[:end + 1]
            if raw.strip():
                self._silent.discard(sock)
                self._handle(sock, raw)

    def _handle(self, sock: QLocalSocket, raw: bytes) -> None:
        try:
            request = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send(sock, {"ok": False, "exit": spec.EXIT_USAGE, "error": {
                "code": "usage", "message": "the request is not valid JSON"}})
            return
        self._bridge.handle(request, lambda answer, s=sock: self._send(s, answer))

    def _send(self, sock: QLocalSocket, answer: dict) -> None:
        if sock not in self._buffers or sock.state() != QLocalSocket.ConnectedState:
            return          # 기다리다 끊고 갔다
        try:
            raw = json.dumps(answer, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError) as error:    # 답이 없으면 끝까지 기다리게 된다
            raw = json.dumps({"ok": False, "exit": spec.EXIT_FAILED, "error": {
                "code": "failed", "message": f"the answer could not be sent: {error}"}}
            ).encode("utf-8")
        sock.write(raw + b"\n")
        sock.flush()
