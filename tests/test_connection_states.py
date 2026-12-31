"""연결이 느리거나, 멈추거나, 끊겼다가 다시 붙을 때 사람의 글과 에이전트의 답이 어긋나지 않는가.

공유 PC 와 참여 PC 사이에 :class:`~tests.relay.Relay` 를 두어 실제 소켓으로 본다."""
# ruff: noqa: F811
from __future__ import annotations

import time

import pytest
from PySide6.QtGui import QTextCursor

from app import widgets
from app.agent import bridge, notation, spec, waits
from app.network import guest_client
from app.network.host_server import HostServer

from .relay import Relay
from .test_agent_bridge import allow, body, fail, make, ok, origins, qapp, world  # noqa: F401
from .two_pcs import GUEST


@pytest.fixture
def net(world):
    """중계를 거쳐 붙은 참여 PC. (중계, 참여 PC 의 창)"""
    relay = Relay(world.port)
    real, world.port = world.port, relay.port
    guest = world.guest()
    world.port = real
    allow(world.win, shared="write")
    allow(guest)
    guest.shown = []
    guest._show_notification = lambda text, *_a, **_k: guest.shown.append(text)
    assert world.wait(lambda: guest._agent.shared_level() == "write", 5)
    yield relay, guest
    relay.close()


def start(win, cmd, **args):
    """명령을 시작만 한다. 답은 돌려준 목록에 들어온다."""
    replies: list = []
    win._agent.handle({"v": spec.PROTOCOL, "cmd": cmd, "args": args, "agent": "claude"},
                      replies.append)
    return replies


def answer(world, replies, seconds=8):
    assert world.wait(lambda: bool(replies), seconds), "답이 없다"
    return replies[0]


def back(world, guest):
    """다시 붙고, 다시 보낸 것까지 자리 잡기를 기다린다."""
    assert world.wait(lambda: guest._connected and not guest._pending_resend, 8)
    world.wait(lambda: False, 0.3)


def text(world, nid):
    note = world.repo.get_note(nid)
    return [line.text for line in notation.lines_of(note.content or "", 11.0)]


def write(world, win, nid, words, commit=True):
    note = win._stickies[nid]
    note._request_edit()
    assert world.wait(note.is_editing, 5)
    cursor = note._text.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText(words)
    if commit:
        note._commit_and_release()
    return note


def folder(world, guest):
    world.client.create_folder("업무", "#FFE066", folder_id="f" * 32)
    assert world.wait(lambda: "f" * 32 in guest._folders, 3)
    return "f" * 32


# ── 신호 없이 끊긴 연결 ──

def test_a_connection_that_went_silent_is_noticed_and_replaced(world, monkeypatch):
    """케이블을 뽑거나 공유 PC 가 절전에 들어가면 소켓은 끊겼다고 말해 주지 않는다."""
    monkeypatch.setattr(guest_client, "HEARTBEAT_MS", 100)
    relay = Relay(world.port)
    real, world.port = world.port, relay.port
    guest = world.guest()
    world.port = real
    guest._client._watch.start(100)             # 공유 PC 가 알린 간격 대신
    world.server._heartbeat_timer.start(50)
    seen = []
    guest._client.connectionChanged.connect(seen.append)
    world.wait(lambda: False, 1.0)
    assert seen == []                           # 신호가 오는 동안에는 끊지 않는다
    relay.stall = True
    assert world.wait(lambda: False in seen, 5)
    relay.stall = False
    assert world.wait(lambda: guest._connected, 8)
    relay.close()


# ── 에이전트의 수정 도중에 ──

def test_a_cut_before_the_note_is_locked_changes_nothing(world, net):
    relay, guest = net
    relay.delay = 0.1
    replies = start(guest, "append", id=world.nid, text="사라질 글")
    world.wait(lambda: False, 0.05)
    relay.cut()
    reply = answer(world, replies, 3)
    assert reply["error"]["code"] == "offline"
    assert "nothing was changed" in reply["error"]["message"]
    back(world, guest)
    assert text(world, world.nid) == [] and not world.server.locks.snapshot()
    relay.delay = 0.0
    assert body(ok(world, guest, "append", id=world.nid, text="다시")) == ["다시"]


def test_a_cut_while_saving_is_settled_after_reconnecting(world, net):
    """보낸 글이 사라졌으면 다시 보내고, 됐다고 답하며, 이력에는 여전히 AI 로 남는다."""
    relay, guest = net
    relay.delay = 0.2
    note = guest._stickies[world.nid]
    replies = start(guest, "append", id=world.nid, text="끊겨도 남는 글")
    assert world.wait(lambda: note.unsent_agent() == "claude", 5)
    relay.cut()
    reply = answer(world, replies)
    assert reply["ok"], reply
    back(world, guest)
    assert text(world, world.nid) == ["끊겨도 남는 글"]
    assert ("update", GUEST, "claude") in origins(world)
    assert not world.server.locks.snapshot() and guest.shown == []


def test_a_change_saved_just_before_the_cut_is_reported_as_done(world, net):
    relay, guest = net
    relay.delay = 0.2
    replies = start(guest, "append", id=world.nid, text="닿은 글")
    assert world.wait(lambda: text(world, world.nid) == ["닿은 글"], 5)
    relay.cut()                                 # 저장됐다는 답만 사라졌다
    assert answer(world, replies)["ok"]
    back(world, guest)
    assert text(world, world.nid) == ["닿은 글"]
    assert [o[0] for o in origins(world)].count("update") == 1


def test_an_agents_lost_text_never_becomes_a_new_note(world, net):
    """끊긴 사이에 사람이 그 메모를 고쳤으면 덮어쓰지도, 새 메모로 남기지도 않는다."""
    relay, guest = net
    relay.delay = 0.2
    note = guest._stickies[world.nid]
    replies = start(guest, "append", id=world.nid, text="에이전트의 글")
    assert world.wait(lambda: note.unsent_agent() == "claude", 5)
    relay.refuse = True
    relay.cut()
    assert world.wait(lambda: not guest._connected and not world.server.locks.snapshot(), 5)
    write(world, world.win, world.nid, "사람의 글")
    relay.refuse = False
    reply = answer(world, replies)
    assert reply["error"]["code"] == "offline"
    back(world, guest)
    assert text(world, world.nid) == ["사람의 글"]
    assert len(world.repo.list_notes()) == 1


@pytest.mark.parametrize("moment", ["before", "between", "after"])
def test_a_new_note_is_never_left_empty(world, net, moment):
    relay, guest = net
    relay.delay = 0.15
    known = {n.id for n in world.repo.list_notes()}

    def fresh():
        return [n for n in world.repo.list_notes() if n.id not in known]

    replies = start(guest, "new", text="# 새 메모\n내용")
    if moment == "between":
        assert world.wait(fresh, 5)                      # 생겼으나 답은 아직이다
    elif moment == "after":
        assert world.wait(lambda: len(guest._notes) > 1, 5)    # 잠금을 청했다
        world.wait(lambda: False, 0.1)
    relay.cut()
    reply = answer(world, replies)
    back(world, guest)
    if moment == "before":
        assert reply["error"]["code"] == "offline" and not fresh()
    else:
        assert reply["ok"], reply
        assert [text(world, n.id) for n in fresh()] == [["# 새 메모", "내용"]]


# ── 답이 늦을 때 ──

def test_an_edit_reported_as_failed_is_not_done_later(world, net, monkeypatch):
    monkeypatch.setattr(waits, "WAIT_MS", 400)
    relay, guest = net
    relay.stall = True
    code, _exit = fail(world, guest, "append", id=world.nid, text="늦은 글")
    assert code == "timeout"
    code, _exit = fail(world, guest, "append", id=world.nid, text="둘째")
    assert code == "busy"                       # 앞 요청의 답이 아직이다
    relay.stall = False
    assert world.wait(lambda: not guest._stickies[world.nid]._pending_lock, 5)
    world.wait(lambda: False, 0.3)
    assert text(world, world.nid) == [] and not world.server.locks.snapshot()
    assert body(ok(world, guest, "append", id=world.nid, text="다음")) == ["다음"]


def test_a_person_can_edit_after_an_agent_gave_up(world, net, monkeypatch):
    monkeypatch.setattr(waits, "WAIT_MS", 300)
    relay, guest = net
    relay.stall = True
    assert fail(world, guest, "append", id=world.nid, text="늦은 글")[0] == "timeout"
    guest._stickies[world.nid]._request_edit()              # 사람이 메모를 누른다
    relay.stall = False
    assert world.wait(guest._stickies[world.nid].is_editing, 5)
    write(world, guest, world.nid, "사람의 글")
    assert world.wait(lambda: text(world, world.nid) == ["사람의 글"], 3)


def test_a_late_answer_still_fills_the_new_note(world, net, monkeypatch):
    relay, guest = net
    ready = guest._agent.note_ready

    def stall_now(note_id):
        """메모가 생겼다는 소식까지만 오고 그 뒤로 멈춘다."""
        monkeypatch.setattr(guest._agent, "note_ready", ready)
        monkeypatch.setattr(waits, "WAIT_MS", 400)
        relay.stall = True
        ready(note_id)

    monkeypatch.setattr(guest._agent, "note_ready", stall_now)
    reply = answer(world, start(guest, "new", text="늦게 채운 글"), 10)
    assert reply["error"]["code"] == "timeout" and "was created" in reply["error"]["message"]
    relay.stall = False
    nid = next(n for n in guest._notes if n != world.nid)
    assert world.wait(lambda: text(world, nid) == ["늦게 채운 글"], 5)
    world.wait(lambda: False, 0.4)
    assert not world.server.locks.snapshot()


@pytest.mark.parametrize("cmd, args", [
    ("move", {"folder": "업무"}), ("remind", {"when": ["15:00"], "audience": "all"}),
], ids=["move", "remind"])
def test_done_is_said_only_after_the_sharing_pc_agreed(world, net, monkeypatch, cmd, args):
    """화면은 답이 오기 전에 먼저 바뀐다. 화면을 보고 됐다고 하면 안 된다."""
    relay, guest = net
    folder(world, guest)
    monkeypatch.setattr(waits, "WAIT_MS", 300)
    relay.stall = True
    reply = answer(world, start(guest, cmd, id=world.nid, **args), 3)
    assert not reply["ok"] and reply["error"]["code"] == "timeout", reply
    relay.stall = False
    monkeypatch.setattr(waits, "WAIT_MS", 5000)
    world.wait(lambda: False, 0.4)


# ── 공유 PC 가 거절할 때 까닭을 알린다 ──

def test_the_reason_of_a_refusal_is_told_at_once(world, net):
    relay, guest = net
    relay.delay = 0.1
    began = time.monotonic()
    replies = start(guest, "append", id=world.nid, text="가")
    world.server.set_agent_shared("read")
    assert answer(world, replies)["error"]["code"] == "out_of_scope"
    world.server.set_agent_shared("write")
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    replies = start(guest, "new", text="가", shared=True)
    world.server.set_agent_shared("read")
    assert answer(world, replies)["error"]["code"] == "out_of_scope"
    world.server.set_agent_shared("write")
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    replies = start(guest, "append", id=world.nid, text="가")
    world.client.set_notice(world.nid, True)
    assert answer(world, replies)["error"]["code"] == "notice"
    world.client.set_notice(world.nid, False)
    world.wait(lambda: False, 0.4)
    replies = start(guest, "append", id=world.nid, text="가")
    world.client.delete_note(world.nid)
    assert answer(world, replies)["error"]["code"] == "not_found"
    assert time.monotonic() - began < 8         # 시간 초과까지 기다리지 않았다


def test_a_pc_that_was_not_allowed_yet_cannot_make_private_notes(world, net):
    _relay, guest = net
    guest._pc_trusted = False
    code, _exit = fail(world, guest, "new", text="가")
    assert code == "not_allowed"
    assert fail(world, guest, "folder-new", name="나")[0] == "not_allowed"
    assert ok(world, guest, "status")["private_notes_hidden"] is True
    assert make(world, guest, "모두에게", shared=True)["scope"] == "shared"


@pytest.mark.parametrize("gate", ["password", "open", "unverified"])
def test_status_says_what_the_user_has_to_do(world, net, gate):
    relay, guest = net
    relay.refuse = True
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    guest._gate = gate
    told = ok(world, guest, "status")["waiting_for_user"]
    assert "the user has to" in told
    reply = answer(world, start(guest, "append", id=world.nid, text="가"), 2)
    assert reply["error"]["code"] == "offline" and told in reply["error"]["message"]
    assert reply["error"]["next"].startswith("tell the user")
    guest._gate = ""


# ── 사람이 쓴 글 ──

def _host_of_1_3_0(monkeypatch):
    """1.3.0 까지의 공유 PC: 잠금을 쥔 사람의 저장도 판 번호가 다르면 거절한다."""
    new = HostServer._handle_update

    def old(self, session, d):
        held, session.held = session.held, set()
        try:
            new(self, session, d)
        finally:
            session.held = held

    monkeypatch.setattr(HostServer, "_handle_update", old)


@pytest.mark.parametrize("host", ["now", "1.3.0"])
@pytest.mark.parametrize("change", ["folder", "private"])
def test_typed_text_survives_a_move_that_crosses_the_save(world, net, monkeypatch, host,
                                                          change):
    """쓴 글을 저장하는 사이에 다른 PC 가 폴더를 옮기거나 공개 범위를 바꿔도 판이 오른다."""
    relay, guest = net
    if host == "1.3.0":
        _host_of_1_3_0(monkeypatch)
    target = folder(world, guest)
    relay.delay = 0.15
    note = write(world, guest, world.nid, "첫 글", commit=False)
    if change == "folder":
        world.win._move_notes_to_folder([world.nid], target)
    else:
        guest._on_card_private_toggled(world.nid, True)
    note._commit_and_release()
    assert world.wait(lambda: text(world, world.nid) == ["첫 글"], 5)
    world.wait(lambda: False, 0.5)
    note = guest._stickies[world.nid]
    assert note._text.toPlainText() == "첫 글" and note.unsent_edit() is None
    write(world, guest, world.nid, " 둘째")
    assert world.wait(lambda: text(world, world.nid) == ["첫 글 둘째"], 5)
    assert guest.shown == [] and len(world.repo.list_notes()) == 1


def test_an_older_window_is_drawn_again_after_a_crossed_save(world, net):
    """1.3.0 까지의 창은 엇갈려 온 소식에 앞 글을 그린 채로 남는다. 다시 그리게 두 번 보낸다."""
    relay, guest = net
    target = folder(world, guest)
    relay.delay = 0.15
    got = []
    guest._client.noteUpdated.connect(lambda n: got.append(n.get("content") or ""))
    session = next(s for s in world.server._sessions.values() if s.nickname == GUEST)
    for device, times in (("", 3), ("새 버전", 1)):
        session.device = device
        before = world.repo.get_note(world.nid).content or ""
        note = write(world, guest, world.nid, "글", commit=False)
        got.clear()
        world.win._move_notes_to_folder([world.nid], target)
        target = None
        note._commit_and_release()
        assert world.wait(lambda: not world.server.locks.snapshot(), 5)
        world.wait(lambda: False, 0.5)
        now = world.repo.get_note(world.nid).content
        assert got == [before, now] + ([before, now] if times == 3 else [])
    session.device = ""


def test_a_widget_added_just_before_a_cut_comes_back_with_its_note(world, net):
    """글만 다시 보내면 그 자리에 그림만 남고 위젯은 열리지 않는다."""
    relay, guest = net
    relay.delay = 0.2
    note = guest._stickies[world.nid]
    note._request_edit()
    assert world.wait(note.is_editing, 5)
    wid = note.insert_widget("dday")
    assert wid in guest._widget_store
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    back(world, guest)
    assert world.wait(lambda: wid in widgets.ids_in_html(
        world.repo.get_note(world.nid).content), 5)
    assert world.repo.get_widget(wid) is not None
    assert world.wait(lambda: wid in guest._widget_store, 3)


# ── 틀 ──

def test_no_two_parts_of_the_bridge_use_the_same_name():
    """나누어 쓴 부분들이 한 객체로 합쳐진다. 이름이 겹치면 하나가 조용히 가려진다."""
    owners: dict[str, str] = {}
    for part in bridge.AgentBridge.__mro__:
        if not part.__module__.startswith("app."):
            continue
        for name in vars(part):
            if name.startswith("__") or name == "staticMetaObject":
                continue
            assert name not in owners, f"{name}: {owners[name]}, {part.__name__}"
            owners[name] = part.__name__
