"""'알림 보내기'(내가 만들거나 고친 것을 다른 사람에게 알릴지)와, 이 PC 의 AI 에이전트가 메모를
바꿀 때의 알림(실제 소켓)."""
# ruff: noqa: F811
from __future__ import annotations

import json

import pytest

from app import i18n
from app.network.client_base import ClientBase
from app.settings import AppSettings
from app.ui.settings_dialog import SettingsDialog
from tests.test_agent_bridge import allow, make, ok, qapp, world  # noqa: F401
from tests.test_connection_states import back, net, write  # noqa: F401
from tests.two_pcs import GUEST, HOST

F = "f" * 32


def watch(world, win):
    """이 창에 표시된 알림과, 공유 PC 가 보낸 것."""
    win.shown, win.raw = [], []
    # 같은 메모를 잇달아 고치면 30초 동안 다시 알리지 않는다. 그것 때문에 조용한 것과 가린다.
    win._EDIT_NOTICE_COOLDOWN = 0.0
    win._show_notification = lambda text, *_a, **_k: win.shown.append(text)
    real = win._client._dispatch
    win._client._dispatch = lambda kind, data: (win.raw.append((kind, data)), real(kind, data))[1]
    return win


def choose(win, new=True, edit=True):
    win._settings.send_new_note, win._settings.send_note_edit = new, edit
    win._apply_notify_settings()


def settle(world, *wins):
    world.wait(lambda: False, 0.3)
    for w in wins:
        if w._announce_timer.isActive():
            w._announce_timer.stop()
            w._flush_announcements()


@pytest.fixture
def pair(world):
    """(공유 PC 의 창, 참여 PC 의 창). 알림을 적어 둔다."""
    guest = world.guest()
    return watch(world, world.win), watch(world, guest)


def swap(pair, sender):
    host, guest = pair
    return (guest, host) if sender == "guest" else (host, guest)


who_sends = pytest.mark.parametrize("sender", ["host", "guest"])


# ── 새 메모 ──

@who_sends
def test_a_new_note_is_told_unless_the_sender_turned_it_off(world, pair, sender):
    me, other = swap(pair, sender)
    name = GUEST if sender == "guest" else HOST
    me._client.create_note("#FFE066", 300, 260)
    settle(world, other)
    assert other.shown == [i18n.t("main.notify_new_note", name=name)]

    other.shown.clear()
    choose(me, new=False)
    me._client.create_note("#FFE066", 300, 260, note_id="a" * 32)
    assert world.wait(lambda: "a" * 32 in other._notes, 3)
    settle(world, me, other)
    assert other.shown == [] and me.shown == []
    # 이력에는 그대로 남고, 이력 항목에는 옛 버전이 모르는 값을 더하지 않는다.
    assert [h.user for h in world.repo.list_history("a" * 32)] == [name]
    entries = [d for kind, d in other.raw if kind == "history_appended"]
    assert entries[-1]["quiet"] is True and "quiet" not in entries[-1]["entry"]

    choose(me)
    me._client.create_note("#FFE066", 300, 260)
    settle(world, other)
    assert len(other.shown) == 1


@who_sends
def test_showing_a_private_note_or_folder_follows_the_same_choice(world, pair, sender):
    me, other = swap(pair, sender)
    mine = me._client.nickname()

    def open_note(nid):
        me._client.create_note("#FFE066", 300, 260, private_owner=mine, note_id=nid)
        assert world.wait(lambda: nid in me._notes, 3)
        me._client.set_note_privacy(nid, False)
        assert world.wait(lambda: nid in other._notes, 3)
        settle(world, other)

    open_note("1" * 32)
    assert other.shown == [i18n.t("main.notify_shared_note", name=mine)]
    other.shown.clear()
    choose(me, new=False)
    open_note("2" * 32)
    # 폴더째로 공개하는 것과, 나만 보던 폴더에서 꺼내는 것도 같다.
    me._client.create_folder("업무", "#FFE066", private=True, folder_id=F)
    for nid in ("3" * 32, "4" * 32):
        me._client.create_note("#FFE066", 300, 260, folder_id=F, note_id=nid)
    assert world.wait(lambda: "4" * 32 in me._notes, 3)
    me._client.set_note_folder("3" * 32, None)
    assert world.wait(lambda: "3" * 32 in other._notes, 3)
    me._client.update_folder(F, private=False)
    assert world.wait(lambda: "4" * 32 in other._notes, 3)
    settle(world, other)
    assert other.shown == []


# ── 수정 ──

@who_sends
def test_an_edit_is_told_unless_the_sender_turned_it_off(world, pair, sender):
    me, other = swap(pair, sender)
    mine = me._client.nickname()
    choose(me, edit=False)
    write(world, me, world.nid, "첫 글")
    assert world.wait(lambda: "첫 글" in other._notes[world.nid]["content"], 5)
    # 쓰는 동안 저장된 글도, 편집을 마칠 때 오는 이력도 알리지 않는다.
    write(world, me, world.nid, " 이어서", commit=False)
    me._stickies[world.nid]._autosave_while_editing()
    assert world.wait(lambda: "이어서" in other._notes[world.nid]["content"], 5)
    me._stickies[world.nid]._commit_and_release()
    settle(world, other)
    assert other.shown == []
    assert any(d.get("quiet") for kind, d in other.raw if kind == "note_updated")
    assert [h.action for h in world.repo.list_history(world.nid)].count("update") == 2

    choose(me)
    write(world, me, world.nid, " 끝")
    settle(world, other)
    assert other.shown == [i18n.t("main.notify_edited_titled", name=mine,
                                  title="첫 글 이어서 끝")]


def test_the_two_choices_are_separate(world, pair):
    host, guest = pair
    write(world, guest, world.nid, "글")
    settle(world, host)
    host.shown.clear()
    choose(guest, new=False, edit=True)
    guest._client.create_note("#FFE066", 300, 260)
    write(world, guest, world.nid, " 하나")
    settle(world, host)
    assert len(host.shown) == 1 and "수정" in host.shown[0]
    # 다른 사람의 선택은 그대로다.
    write(world, host, world.nid, " 둘")
    settle(world, guest)
    assert len(guest.shown) == 1


def test_a_mention_still_calls(world, pair):
    host, guest = pair
    called = []
    host._client.mentioned.connect(lambda nid, by, _at: called.append((nid, by)))
    choose(guest, new=False, edit=False)
    write(world, guest, world.nid, f"@{HOST} 확인")
    assert world.wait(lambda: called == [(world.nid, GUEST)], 5)
    # 새로 만든 메모에 처음 쓴 글에서도.
    guest._client.create_note("#FFE066", 300, 260, note_id="b" * 32)
    assert world.wait(lambda: "b" * 32 in guest._stickies, 3)
    write(world, guest, "b" * 32, f"@{HOST} 이것도")
    assert world.wait(lambda: len(called) == 2, 5)
    settle(world, host)
    assert host.shown == []


def test_a_cut_in_the_middle_of_an_edit_is_quiet_too(world, net):
    relay, guest = net
    host = watch(world, world.win)
    write(world, guest, world.nid, "처음")
    settle(world, host)
    host.shown.clear()
    choose(guest, new=False, edit=False)
    write(world, guest, world.nid, " 쓰는 중", commit=False)
    guest._stickies[world.nid]._autosave_while_editing()
    assert world.wait(lambda: "쓰는 중" in host._notes[world.nid]["content"], 5)
    relay.refuse = True
    relay.cut()
    assert world.wait(lambda: not world.server.locks.snapshot(), 5)
    settle(world, host)
    assert host.shown == []
    # 다시 붙으면 묻지 않아도 공유 PC 가 안다. 끊긴 동안 쓴 글을 보낼 때도 조용하다.
    relay.refuse = False
    back(world, guest)
    write(world, guest, world.nid, " 다시")
    guest._client.create_note("#FFE066", 300, 260)
    settle(world, host)
    assert host.shown == []


def test_a_lock_taken_back_for_being_idle_is_quiet_too(world, pair, monkeypatch):
    host, guest = pair
    write(world, guest, world.nid, "처음")
    settle(world, host)
    host.shown.clear()
    choose(guest, edit=False)
    guest._client.acquire_lock(world.nid)
    assert world.wait(lambda: world.nid in world.server.locks.snapshot(), 3)
    row = world.repo.get_note(world.nid)
    guest._client.update_note(world.nid, "<p>고친 글</p>", row.color, row.width, row.height,
                              row.version)
    assert world.wait(lambda: "고친 글" in host._notes[world.nid]["content"], 3)
    monkeypatch.setattr(world.server.locks, "reap_idle", lambda: [world.nid])
    host.raw.clear()
    world.server._on_idle_reap()
    settle(world, host)
    assert [d.get("quiet") for kind, d in host.raw if kind == "history_appended"] == [True]
    assert host.shown == []


def test_a_strange_value_keeps_telling(world, pair):
    from app.protocol import MSG_SET_NOTIFY, make as message
    host, guest = pair
    for data in ({}, {"new": 0, "edit": "아니요"}, {"new": None}):
        guest._client._send(message(MSG_SET_NOTIFY, **data))
    guest._client.create_note("#FFE066", 300, 260)
    settle(world, host)
    assert len(host.shown) == 1


def test_a_client_says_it_only_when_it_changes():
    client, sent = ClientBase("지우"), []
    client._send_notify = lambda: sent.append(client._tells)
    client.set_notify(True, True)
    client.set_notify(False, True)
    client.set_notify(False, True)
    client.set_notify(True, True)
    assert sent == [(False, True), (True, True)]


# ── AI 에이전트가 메모를 바꿀 때 ──

@pytest.fixture
def cards(world):
    """이 PC 에 표시된 알림 카드의 글."""
    win, shown = world.win, []
    win._toasts.show_text = lambda text, **_k: shown.append(text) or True
    win._settings.notify_agent = True

    def flush():
        assert win._agent_notice_timer.isActive()
        win._agent_notice_timer.stop()
        win._flush_agent_notice()
        out = list(shown)
        shown.clear()
        return out
    flush.shown = shown
    return flush


def test_agent_changes_are_silent_by_default(world, cards):
    world.win._settings.notify_agent = AppSettings().notify_agent
    make(world, world.win, "글")
    assert not world.win._agent_notice_timer.isActive() and cards.shown == []


def test_one_changed_note_is_named(world, cards):
    win = world.win
    nid = make(world, win, "주간 회의")["id"]
    ok(world, win, "append", id=nid, text="- [ ] 자료")
    assert cards() == ["AI 에이전트가 '주간 회의' 메모를 생성했습니다."]
    ok(world, win, "append", id=nid, text="- [ ] 회의실")
    assert cards() == ["AI 에이전트가 '주간 회의' 메모를 수정했습니다."]
    ok(world, win, "remind", id=nid, when=["17:30"])
    assert cards() == ["AI 에이전트가 '주간 회의' 메모의 알림을 변경했습니다."]
    ok(world, win, "trash", ids=[nid])
    assert cards() == ["AI 에이전트가 메모 1개를 휴지통으로 이동했습니다."]
    ok(world, win, "undo")
    assert cards() == ["AI 에이전트가 '주간 회의' 메모를 수정했습니다."]


def test_many_changes_become_one_card(world, cards):
    win = world.win
    ids = [make(world, win, f"메모 {n}")["id"] for n in range(3)]
    ok(world, win, "append", id=ids[0], text="더")
    assert cards() == ["AI 에이전트가 메모 3개를 변경했습니다."]
    ok(world, win, "folder-new", name="업무")
    assert cards() == ["AI 에이전트가 '업무' 폴더를 생성했습니다."]
    # 옮기는 것도 변경이다.
    ok(world, win, "move", id=ids[0], folder="업무")
    assert cards() == ["AI 에이전트가 '메모 0' 메모를 수정했습니다."]
    ok(world, win, "folder-new", name="개인")
    ok(world, win, "folder-edit", folder="업무", name="회사")
    assert cards() == ["AI 에이전트가 폴더 2개를 변경했습니다."]
    ok(world, win, "folder-edit", folder="회사", name="업무")
    ok(world, win, "append", id=ids[1], text="더")
    assert cards() == ["AI 에이전트가 메모와 폴더 2개를 변경했습니다."]
    ok(world, win, "trash", ids=ids)
    assert cards() == ["AI 에이전트가 메모 3개를 휴지통으로 이동했습니다."]


def test_reading_and_dry_runs_say_nothing(world, cards):
    win = world.win
    nid = make(world, win, "글")["id"]
    cards()
    ok(world, win, "read", id=nid)
    ok(world, win, "append", id=nid, text="x", dry_run=True)
    assert not win._agent_notice_timer.isActive() and cards.shown == []


def test_an_agents_work_follows_the_users_choice(world, pair):
    host, guest = pair
    allow(host, shared="write")
    allow(guest)
    assert world.wait(lambda: guest._agent.shared_level() == "write", 5)
    choose(guest, new=False, edit=False)
    ok(world, guest, "append", id=world.nid, text="에이전트가 쓴 글")
    settle(world, host)
    assert host.shown == []


# ── 설정 ──

def test_the_choices_are_in_the_settings(qapp, monkeypatch, tmp_path):
    s = AppSettings()
    assert (s.notify_agent, s.send_new_note, s.send_note_edit) == (False, True, True)
    monkeypatch.setattr(AppSettings, "save", lambda self, path=None: None)
    monkeypatch.setattr("app.ui.settings_dialog.set_windows_autostart", lambda on: True)
    monkeypatch.setattr("app.ui.settings_dialog.shell_menu.set_registered",
                        lambda *a, **k: None)
    dlg = SettingsDialog(s, role="host")
    switches = (dlg._notify_agent, dlg._send_new_note, dlg._send_note_edit)
    assert [w.isChecked() for w in switches] == [False, True, True]
    for w in switches:
        w.toggle()
    dlg._on_accept()
    assert (s.notify_agent, s.send_new_note, s.send_note_edit) == (True, False, False)
    dlg.deleteLater()
    # 손으로 고친 이상한 값은 기본값으로.
    monkeypatch.undo()
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"notify_agent": "예", "send_new_note": 3}), encoding="utf-8")
    again = AppSettings.load(path)
    assert (again.notify_agent, again.send_new_note, again.send_note_edit) == (False, True, True)


# ── 알림 카드의 크기 ──

@pytest.mark.parametrize("lang", ["ko", "en", "ja", "zh-Hans", "zh-Hant", "es"])
def test_a_long_text_is_never_cut_off_in_the_card(qapp, lang):
    from PySide6.QtCore import QRect, Qt

    from app.ui import theme
    from app.ui.toast import Toast, ToastManager
    i18n.set_language(lang)
    theme.apply_theme(qapp, theme.load_application_fonts(lang))
    try:
        name = "週次会議の準備事項と担当者の確認について…"
        texts = [i18n.t("agent.status_reminder", name=name), i18n.t("agent.toast_notes", count=2),
                 "짧은 글", "가나다라 " * 30]
        cards = [Toast(t, animate=False) for t in texts]
        cards += [Toast("제목 " * 20, animate=False, sub="덧붙이는 글 " * 14,
                        actions=[("열기", "open", True)])]
        for card in cards:
            card.setAttribute(Qt.WA_DontShowOnScreen)
            card.show()
            qapp.processEvents()
            for label in filter(None, (card._label, card._sub)):
                assert label.height() >= label.heightForWidth(label.width()), label.text()
        assert cards[2].height() < cards[0].height() + 1 < cards[3].height()
        # 여러 장이 쌓여도 겹치지 않는다.
        stack = ToastManager.__new__(ToastManager)
        stack._toasts, stack._area = cards[:3], lambda: QRect(0, 0, 1600, 900)
        ToastManager._place(stack)
        from app.ui.toast import _SHADOW
        for low, high in zip(cards, cards[1:3], strict=False):
            assert high.y() + high.height() - _SHADOW < low.y() + _SHADOW
    finally:
        for card in cards:
            card.close()
        i18n.set_language("ko")
        theme.apply_theme(qapp, "")
