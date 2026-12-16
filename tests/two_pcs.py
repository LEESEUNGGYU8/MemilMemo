"""공유 PC 하나와 참여 PC 여럿을 이 PC 안에서 실제 소켓으로 잇는 시험 틀."""
from __future__ import annotations

import time

from PySide6.QtNetwork import QHostAddress

from app import attachments as at
from app.database import SqliteRepository
from app.local_state import LocalStateStore
from app.network.guest_client import GuestClient
from app.network.host_client import HostLocalClient
from app.network.host_server import HostServer
from app.settings import AppSettings
from app.sync.history_tracker import HistoryTracker
from app.sync.lock_manager import LockManager
from app.ui.main_window import MainWindow

HOST, GUEST = "민수", "지우"


class World:
    """이 PC 안의 공유 PC 하나와 참여 PC 들(실제 소켓, 저마다 다른 폴더)."""

    def __init__(self, qapp, tmp_path, files=True):
        self.qapp, self.tmp = qapp, tmp_path
        self.windows, self.clients = [], []
        self.repo = SqliteRepository(tmp_path / "host" / "notes.sqlite3")
        self.store = at.BlobStore(tmp_path / "host" / at.FOLDER)
        self.server = HostServer(self.repo, LockManager(60_000), HistoryTracker(self.repo),
                                 host_nickname=HOST, files=self.store if files else None)
        assert self.server._server.listen(QHostAddress(QHostAddress.LocalHost), 0)
        self.port = self.server._server.serverPort()
        self.client = HostLocalClient(self.server, HOST)
        self.win = self._window(self.client, "host")
        self.client.start()
        assert self.wait(lambda: self.win._widgets_known)
        self.client.create_note("#FFE066", 360, 340)
        assert self.wait(lambda: bool(self.win._stickies))
        self.nid = self.repo.list_notes()[0].id

    def _window(self, client, role):
        settings = AppSettings(fold_animation=False)
        settings.save = lambda path=None: None
        win = MainWindow(client=client, settings=settings, role=role, local_state=LocalStateStore(
            self.tmp / f"{role}{len(self.windows)}.json"))
        self.windows.append(win)
        self.clients.append(client)
        return win

    def guest(self, nick=GUEST):
        store = at.BlobStore(self.tmp / nick / at.FOLDER)
        client = GuestClient("127.0.0.1", self.port, nick, store=store)
        win = self._window(client, "guest")
        client.start()
        assert self.wait(lambda: win._widgets_known)
        return win

    def wait(self, cond, seconds=15.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.qapp.processEvents()
            if cond():
                return True
            time.sleep(0.002)
        return False

    def edit(self, win):
        note = win._stickies[self.nid]
        note.show()
        # 한 프로세스에 창이 여럿이라 늦게 온 창 바꿈이 편집을 끝내기도 한다.
        for _try in range(3):
            note._request_edit()
            if self.wait(note.is_editing, 2):
                return note
        raise AssertionError("편집을 시작하지 못했다")

    def data(self, win, wid):
        entry = win._widget_store.get(wid)
        return entry[1] if entry else {}

    def add(self, win, path, mode=None):
        note = self.edit(win)
        before = set(note._widget_data)
        note._text.attach_files([path], mode)
        new = [w for w in note._widget_data if w not in before]
        return note, (new[0] if new else None)

    def close(self):
        for win, client in zip(self.windows, self.clients, strict=True):
            win.stop_media()
            win._force_quit = True
            win._teardown_stickies()
            win.close()
            if isinstance(client, GuestClient):
                client.stop()
        self.server.stop()
        self.repo.close()
        self.qapp.processEvents()
