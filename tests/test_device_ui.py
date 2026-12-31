"""같은 이름으로 들어온 다른 PC 를 화면에서 허용하고 거절하기."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import attachments as at  # noqa: E402
from app import i18n, offline_drafts  # noqa: E402
from app.device_id import DeviceIdentity  # noqa: E402
from app.network.guest_client import GuestClient  # noqa: E402
from app.ui import confirm, theme, toast  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402

from .two_pcs import GUEST, HOST, World  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


class Pcs(World):
    def pc(self, name, nick=GUEST, identity=None):
        """이름이 ``nick`` 인 사람의 PC 한 대."""
        identity = identity or DeviceIdentity.new(name)
        client = GuestClient("127.0.0.1", self.port, nick,
                             store=at.BlobStore(self.tmp / name / at.FOLDER))
        client.set_identity(identity)
        win = self._window(client, "guest")
        win.identity = identity
        client.start()
        assert self.wait(lambda: win._widgets_known and win._connected)
        return win

    def private(self, win, count=1):
        for _ in range(count):
            before = set(win._notes)
            win._client.create_note("#FFE066", 300, 200, private_owner=win._client.nickname())
            assert self.wait(lambda b=before: set(win._notes) - b)
        return [n for n in win._notes if win._notes[n].get("private_owner")]


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    monkeypatch.setattr(toast, "user_is_busy", lambda: False)
    w = Pcs(qapp, tmp_path, files=False)
    yield w
    for win in w.windows:
        win._toasts.close_all()
    w.close()


def _shown(win):
    return [t for t in win._pc_toasts.values()]


def test_the_first_pc_is_not_asked_about(world):
    first = world.pc("OFFICE")
    assert first._pc_trusted and not world.win._waiting_pcs and not _shown(world.win)
    assert first._notice_mode == ""


def test_allowing_from_the_notification(world):
    first = world.pc("OFFICE")
    secret = world.private(first)[0]
    second = world.pc("LAPTOP")
    assert not second._pc_trusted and secret not in second._notes and world.nid in second._notes
    assert second._notice_mode == "device"
    # 그 이름을 쓰던 PC 와 공유 PC 두 곳에서 묻는다.
    assert world.wait(lambda: _shown(first) and _shown(world.win))
    assert first._waiting_pcs[0]["pc"] == "LAPTOP"
    _shown(first)[0].action.emit("allow")
    assert world.wait(lambda: second._pc_trusted and secret in second._notes)
    assert second._notice_mode == ""
    # 한 곳에서 답하면 다른 곳의 알림도 걷힌다.
    assert world.wait(lambda: not world.win._waiting_pcs and not _shown(world.win))
    # 다시 접속해도 묻지 않는다.
    again = world.pc("LAPTOP", identity=second.identity)
    assert again._pc_trusted and not first._waiting_pcs


def test_refusing_and_allowing_later_in_the_participants_window(world):
    world.pc("OFFICE")
    second = world.pc("LAPTOP")
    host = world.win
    assert world.wait(lambda: _shown(host))
    _shown(host)[0].action.emit("refuse")
    assert world.wait(lambda: host._waiting_pcs and host._waiting_pcs[0]["state"] == "refused"
                      and not _shown(host))
    host._open_sessions()
    dialog = host._sessions_dialog
    cards = dialog.waiting_cards()
    assert len(cards) == 1 and list(cards[0].buttons) == [True]     # 거절한 PC 는 허용만 있다
    cards[0].buttons[True].click()
    assert world.wait(lambda: second._pc_trusted)
    assert world.wait(lambda: not dialog.waiting_cards())
    dialog.close()


def test_the_unconfirmed_pc_is_told_what_to_do(world, monkeypatch):
    world.pc("OFFICE")
    second = world.pc("LAPTOP")
    told = []
    monkeypatch.setattr(confirm, "notify", lambda _p, title, text, **_k: told.append(text))
    second._on_notice_action()
    assert GUEST in told[0] and "참가자" in told[0]


def test_nobody_is_asked_during_a_presentation(world, monkeypatch):
    world.pc("OFFICE")
    monkeypatch.setattr(toast, "user_is_busy", lambda: True)
    world.pc("LAPTOP")
    host = world.win
    assert world.wait(lambda: host._waiting_pcs)
    assert not _shown(host) and not host._asked_pcs
    monkeypatch.setattr(toast, "user_is_busy", lambda: False)
    host._ask_about_pcs()                       # 1분마다 다시 본다
    assert len(_shown(host)) == 1


def test_the_name_of_the_sharing_pc_is_its_own_from_the_start(world):
    other = world.pc("LAPTOP", nick=HOST)
    assert not other._pc_trusted
    assert world.wait(lambda: _shown(world.win))


def test_private_text_written_while_unconfirmed_waits_as_a_draft(world, tmp_path):
    world.pc("OFFICE")
    second = world.pc("LAPTOP")
    second._drafts = offline_drafts.DraftStore(tmp_path / "drafts.sqlite3")
    before = {n.id for n in world.repo.list_notes()}
    second._keep_as_new_note("<p>비밀</p>", private=True)
    assert {n.id for n in world.repo.list_notes()} == before
    assert second._pending_drafts() == []           # 허용되기 전에는 올리지 않는다
    second._pc_trusted = True
    assert [d.content for d in second._pending_drafts()] == ["<p>비밀</p>"]
