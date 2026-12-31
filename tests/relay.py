"""참여 PC 와 공유 PC 사이에 두는 중계. 신호를 늦추고, 멈추고, 끊고, 받지 않는다.

두 PC 사이의 망이 나쁠 때를 한 PC 안에서 흉내 낸다. 앱의 이벤트 루프와 따로 도는 스레드라
앱이 기다리는 동안에도 신호가 흐른다."""
from __future__ import annotations

import select
import socket
import threading
import time


class Relay:
    def __init__(self, target: int) -> None:
        self.target = target
        self.delay = 0.0            # 한 방향에 걸리는 시간(초)
        self.stall = False          # 연결은 있으나 아무것도 닿지 않는다(케이블, 절전)
        self.refuse = False         # 새 연결을 받지 않는다(공유 PC 의 앱이 꺼졌다)
        self._links: list[tuple] = []
        self._lock = threading.Lock()
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                near, _ = self._server.accept()
            except OSError:
                return
            if self.refuse:
                near.close()
                continue
            try:
                far = socket.create_connection(("127.0.0.1", self.target), 2)
            except OSError:
                near.close()
                continue
            with self._lock:
                self._links.append((near, far))
            for a, b in ((near, far), (far, near)):
                threading.Thread(target=self._pump, args=(a, b), daemon=True).start()

    def _pump(self, source, sink) -> None:
        waiting: list[tuple[float, bytes]] = []
        try:
            while True:
                ready, _, _ = select.select([source], [], [], 0.005)
                now = time.monotonic()
                if ready:
                    data = source.recv(65536)
                    if not data:
                        break
                    waiting.append((now + self.delay, data))
                while waiting and not self.stall and waiting[0][0] <= now:
                    sink.sendall(waiting.pop(0)[1])
        except (OSError, ValueError):
            pass
        for sock in (source, sink):
            sock.close()

    def cut(self) -> None:
        """지금 있는 연결을 모두 끊는다. 가던 신호는 사라진다."""
        with self._lock:
            links, self._links = self._links, []
        for pair in links:
            for sock in pair:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                sock.close()

    def close(self) -> None:
        self._server.close()
        self.cut()
