"""끊기거나 앱이 꺼져 답을 받지 못한 일이 다시 붙거나 다시 켠 뒤 이어지는가.

위젯을 누른 것, 끊기기 직전에 추가한 위젯, 에이전트가 만들던 메모를 본다."""
# ruff: noqa: F811
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit

from app import widgets
from app.agent import policy
from app.agent.journal import UNFINISHED, Journal, Unfinished
from app.local_state import LocalStateStore
from app.offline_drafts import DraftStore
from app.ui.safe_text import LONG_RUN, SafeTextDocument, has_long_run, show_plain

from .test_agent_bridge import allow, make, origins, qapp, world  # noqa: F401
from .test_connection_states import back, net, start, text, write  # noqa: F401
from .two_pcs import GUEST, HOST

NOW = 1_800_000_000_000
ROOT = Path(__file__).resolve().parent.parent


def put(world, kind, by=HOST, **settings) -> str:
    """공유 메모에 위젯 하나를 두고 그 id."""
    note = world.win._stickies[world.nid]
    note._request_edit()
    assert world.wait(note.is_editing, 5)
    wid = note.insert_widget(kind)
    note._commit_and_release()
    data = widgets.get(kind).new_data(by, **settings)
    world.repo.put_widget(wid, world.nid, data)
    world.server._broadcast_for_note(world.nid, make_changed(world, wid, data))
    assert world.wait(lambda: all(w._widget_store.get(wid, ("", None))[1] == data
                                  for w in world.windows), 5)
    return wid


def make_changed(world, wid, data):
    from app.protocol import MSG_WIDGET_CHANGED, make as message
    return message(MSG_WIDGET_CHANGED, note_id=world.nid, widget_id=wid, data=data, by=HOST)


def kept(world, wid):
    return world.repo.get_widget(wid)[1]


def lose(world, relay, guest, press):
    """누른 신호가 공유 PC 에 닿기 전에 끊긴다."""
    relay.stall = True
    press()
    world.wait(lambda: False, 0.1)
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    relay.stall = False


def restart(world, guest, port):
    """참여 PC 의 앱을 끄고, 같은 폴더의 파일로 다시 켠다."""
    path, drafts = guest._local.path, guest._drafts
    guest.prepare_quit()
    guest._client.stop()
    at = world.windows.index(guest)
    real, world.port = world.port, port
    fresh_store = LocalStateStore(path)
    old = world._window
    world._window = lambda client, role: _with(old(client, role), fresh_store, drafts)
    fresh = world.guest()
    world._window, world.port = old, real
    assert at < world.windows.index(fresh)
    return fresh


def _with(win, local, drafts):
    win._local = local
    win._drafts = drafts
    return win


# ── 위젯을 누른 직후 끊김 ──

@pytest.mark.parametrize("kind, settings, op, done", [
    ("vote", {"options": ["가", "나"]}, {"op": "vote", "option": 2},
     lambda d: d["options"][1]["voters"] == [GUEST]),
    ("order", {"menu": ["국밥"]}, {"op": "set_my_order", "item": "국밥", "qty": 2},
     lambda d: d["orders"] == {GUEST: {"국밥": 2}}),
    ("dday", {}, {"op": "set", "label": "마감", "date": "2027-01-02"},
     lambda d: d["label"] == "마감"),
    ("omok", {}, {"op": "move", "x": 7, "y": 7}, lambda d: d["moves"] == [[7, 7]]),
], ids=["vote", "order", "dday", "omok"])
def test_a_press_lost_in_a_cut_is_sent_again(world, net, kind, settings, op, done):
    relay, guest = net
    wid = put(world, kind, **settings)
    lose(world, relay, guest, lambda: guest._on_widget_op(world.nid, wid, op))
    assert not done(kept(world, wid))
    back(world, guest)
    assert world.wait(lambda: done(kept(world, wid)), 5)
    assert world.wait(lambda: not guest._local.state.widget_ops, 3)


def test_a_press_that_arrived_is_not_repeated(world, net):
    """답만 받지 못했다. 다시 보내면 새 판이 한 번 더 시작돼 그 사이 둔 돌이 사라진다."""
    relay, guest = net
    wid = put(world, "omok")
    guest._on_widget_op(world.nid, wid, {"op": "move", "x": 7, "y": 7})
    assert world.wait(lambda: kept(world, wid)["moves"] == [[7, 7]], 3)
    assert world.wait(lambda: not guest._local.state.widget_ops, 3)
    relay.delay = 0.3                                   # 답이 오는 데 걸리는 동안 끊는다
    guest._on_widget_op(world.nid, wid, {"op": "new_game"})
    assert world.wait(lambda: not kept(world, wid)["moves"], 3)
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    world.win._on_widget_op(world.nid, wid, {"op": "move", "x": 3, "y": 3})
    assert kept(world, wid)["moves"] == [[3, 3]]
    relay.delay = 0.0
    back(world, guest)
    world.wait(lambda: False, 0.5)
    assert kept(world, wid)["moves"] == [[3, 3]]
    assert not guest._local.state.widget_ops


def test_a_press_does_not_overwrite_what_someone_changed_meanwhile(world, net):
    relay, guest = net
    wid = put(world, "dday")
    lose(world, relay, guest, lambda: guest._on_widget_op(
        world.nid, wid, {"op": "set", "label": "내 이름", "date": "2027-01-02"}))
    world.win._on_widget_op(world.nid, wid, {"op": "set", "label": "먼저", "date": "2027-03-01"})
    back(world, guest)
    world.wait(lambda: False, 0.5)
    assert kept(world, wid)["label"] == "먼저"
    from app import i18n
    assert guest._status.currentMessage() == i18n.t("error.conflict")


def test_a_vote_lost_in_a_cut_joins_the_votes_of_others(world, net):
    relay, guest = net
    wid = put(world, "vote", options=["가", "나"])
    lose(world, relay, guest, lambda: guest._on_widget_op(
        world.nid, wid, {"op": "vote", "option": 1}))
    world.win._on_widget_op(world.nid, wid, {"op": "vote", "option": 1})
    back(world, guest)
    assert world.wait(lambda: kept(world, wid)["options"][0]["voters"]
                      == sorted([HOST, GUEST]), 5)


def test_a_press_waits_for_the_next_start_when_the_app_is_closed(world, net):
    relay, guest = net
    wid = put(world, "vote", options=["가", "나"])
    lose(world, relay, guest, lambda: guest._on_widget_op(
        world.nid, wid, {"op": "vote", "option": 1}))
    relay.refuse = True
    saved = json.loads(guest._local.path.read_text(encoding="utf-8"))
    assert [sent["op"]["op"] for sent in saved["widget_ops"]] == ["vote"]
    fresh = restart(world, guest, world.port)
    assert world.wait(lambda: kept(world, wid)["options"][0]["voters"] == [GUEST], 5)
    assert world.wait(lambda: not fresh._local.state.widget_ops, 3)
    assert "widget_ops" not in json.loads(fresh._local.path.read_text(encoding="utf-8"))


VOTE = widgets.get("vote").new_data(HOST, question="점심", options=["가", "나"])
OMOK = widgets.get("omok").new_data(HOST)
LADDER = widgets.get("ladder").new_data(HOST, participants=["가", "나"], results=["1", "2"])


def applied(kind, data, *ops, by=HOST):
    for op in ops:
        data, error = widgets.get(kind).apply_op(data, op, by, NOW)
        assert not error
    return data


@pytest.mark.parametrize("kind, before, now, op, expected", [
    ("vote", VOTE, VOTE, {"op": "close"}, "send"),
    ("vote", VOTE, applied("vote", VOTE, {"op": "vote", "option": 1}), {"op": "close"}, "send"),
    ("vote", VOTE, applied("vote", VOTE, {"op": "close"}), {"op": "close"}, "done"),
    ("omok", OMOK, applied("omok", OMOK, {"op": "move", "x": 1, "y": 1}),
     {"op": "move", "x": 1, "y": 1}, "done"),
    ("omok", OMOK, applied("omok", OMOK, {"op": "move", "x": 1, "y": 1}),
     {"op": "move", "x": 2, "y": 2}, "stale"),
    ("ladder", LADDER, applied("ladder", LADDER, {"op": "start", "seed": 5}),
     {"op": "start"}, "done"),
    ("ladder", LADDER, applied("ladder", LADDER, {"op": "set_size", "w": 400}),
     {"op": "start"}, "send"),
], ids=["same", "others-voted", "closed", "placed", "board-moved", "started", "resized"])
def test_what_to_do_with_a_press_after_a_cut(kind, before, now, op, expected):
    assert widgets.get(kind).after_cut(before, now, op, HOST, NOW) == expected


# ── 위젯을 추가한 직후 끊기고 앱까지 끔 ──

@pytest.fixture
def drafts(net, tmp_path):
    guest = net[1]
    guest._drafts = DraftStore(tmp_path / "drafts.sqlite3")
    yield guest._drafts
    guest._drafts = None


def add_and_quit(world, relay, guest, kind="dday"):
    note = guest._stickies[world.nid]
    note._request_edit()
    assert world.wait(note.is_editing, 5)
    relay.stall = True
    wid = note.insert_widget(kind)
    note._commit_and_release()
    world.wait(lambda: False, 0.1)
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    relay.stall = False
    relay.refuse = True
    return wid


def test_a_widget_added_before_a_cut_survives_closing_the_app(world, net, drafts):
    relay, guest = net
    wid = add_and_quit(world, relay, guest)
    fresh = restart(world, guest, world.port)
    assert world.wait(lambda: world.repo.get_widget(wid) is not None, 5)
    assert world.wait(lambda: wid in widgets.ids_in_html(
        world.repo.get_note(world.nid).content), 5)
    assert world.wait(lambda: not drafts.pending(GUEST), 3)
    fresh._drafts = None


@pytest.mark.parametrize("ended", [True, False], ids=["ended", "still-editing"])
def test_text_saved_just_before_a_cut_survives_closing_the_app(world, net, drafts, ended):
    """보낸 것처럼 보이지만 닿지 않았다. 다시 붙기 전에 앱을 끄면 그 글이 사라졌다."""
    relay, guest = net
    note = guest._stickies[world.nid]
    note._request_edit()
    assert world.wait(note.is_editing, 5)
    relay.stall = True
    note._text.insertPlainText("끊기기 직전에 쓴 글")
    note._commit_and_release() if ended else note._idle_save()
    world.wait(lambda: False, 0.1)
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    assert [d.started_online for d in drafts.pending(GUEST)] == [True]   # 꺼지기 전에 이미 있다
    relay.stall = False
    relay.refuse = True
    fresh = restart(world, guest, world.port)
    assert world.wait(lambda: text(world, world.nid) == ["끊기기 직전에 쓴 글"], 5)
    assert world.wait(lambda: not drafts.pending(GUEST), 3)
    fresh._drafts = None


@pytest.mark.parametrize("then", ["nothing", "erased"])
def test_coming_back_without_closing_the_app_asks_and_copies_nothing(world, net, drafts, then):
    """끊긴 즉시 적어 둔 글은 다시 붙으면 조용히 처리된다."""
    relay, guest = net
    asked = []
    guest._ask_about_drafts = lambda: asked.append(True)
    note = guest._stickies[world.nid]
    note._request_edit()
    assert world.wait(note.is_editing, 5)
    relay.stall = True
    note._text.insertPlainText("보낸 글")
    note._idle_save()
    world.wait(lambda: False, 0.1)
    relay.refuse = True
    relay.cut()
    assert world.wait(lambda: not guest._connected, 3)
    relay.stall = False
    if then == "erased":                        # 끊긴 채 도로 지웠다. 지운 글이 살아나면 안 된다
        note._text.selectAll()
        note._text.insertPlainText("")
    note._commit_and_release()
    relay.refuse = False
    back(world, guest)
    world.wait(lambda: False, 1.0)
    assert text(world, world.nid) == (["보낸 글"] if then == "nothing" else [])
    assert len(world.repo.list_notes()) == 1
    assert not asked and not drafts.pending(GUEST)


def test_a_widget_in_text_kept_as_a_new_note_still_works(world, net, drafts):
    """그 사이 다른 사람이 글을 고쳤다. 내 글은 새 메모가 되고 위젯도 그 메모의 것이 된다."""
    relay, guest = net
    wid = add_and_quit(world, relay, guest)
    write(world, world.win, world.nid, "다른 사람의 글")
    guest._ask_about_drafts = lambda: guest._upload_drafts(guest._pending_drafts())
    relay.refuse = False
    back(world, guest)

    def moved():
        for note in world.repo.list_notes():
            for each in widgets.ids_in_html(note.content or ""):
                stored = world.repo.get_widget(each)
                if note.id != world.nid and stored and stored[0] == note.id:
                    return each
        return None

    assert world.wait(lambda: moved() is not None, 8)
    assert moved() != wid and kept(world, moved())["kind"] == "dday"


def test_an_agents_text_resent_after_a_restart_keeps_its_mark(world, net, drafts):
    relay, guest = net
    relay.stall = False
    write(world, guest, world.nid, "사람의 글")
    world.wait(lambda: not guest._stickies[world.nid].unsent_edit(), 3)
    note = guest._notes[world.nid]
    drafts.save_edit(world.nid, dict(note, content="<p>에이전트의 글</p>"),
                     base_version=note["version"], started_online=True, address="",
                     nickname=GUEST, agent="claude")
    fresh = restart(world, guest, world.port)
    assert world.wait(lambda: text(world, world.nid) == ["에이전트의 글"], 5)
    assert ("update", GUEST, "claude") in origins(world)
    fresh._drafts = None


# ── 에이전트가 메모를 만들던 중 앱이 꺼짐 ──

@pytest.fixture
def pen(world, tmp_path):
    allow(world.win)
    world.win._agent.unfinished = Unfinished(tmp_path / UNFINISHED)
    return world.win._agent


def killed_while_making(world, pen, cmd="new", **args):
    """메모는 생겼으나 채우기 전에 앱이 꺼진 상태. 그 메모의 id."""
    ready, pen.note_ready = pen.note_ready, lambda _nid: None
    start(world.win, cmd, **args)
    pen.note_ready = ready
    assert len(pen._new) == 1
    nid = next(iter(pen._new))
    pen._new.clear()
    for wait in list(pen._waits):
        pen._stop_wait(wait)
    pen.unfinished = Unfinished(pen.unfinished._path)       # 다시 켜면 파일에서 읽는다
    return nid


def test_a_note_being_made_when_the_app_died_is_filled_at_the_next_start(world, pen):
    nid = killed_while_making(world, pen, text=["# 제목", "- [ ] 할 일"], remind="2099-01-02 09:00")
    assert not (world.repo.get_note(nid).content or "").strip()
    pen.on_reloaded(set())
    assert world.wait(lambda: text(world, nid) == ["# 제목", "- [ ] 할 일"], 5)
    assert world.wait(lambda: not pen.unfinished._path.exists(), 3)
    assert nid in world.win._local.state.reminders
    entry = pen.journal.last_undoable()
    assert entry["note"] == nid and entry["agent"] == "claude"


def test_a_copy_being_made_when_the_app_died_is_filled_too(world, pen):
    write(world, world.win, world.nid, "복제할 글")
    allow(world.win, shared="write")
    nid = killed_while_making(world, pen, "duplicate", id=world.nid)
    pen.on_reloaded(set())
    assert world.wait(lambda: text(world, nid) == text(world, world.nid), 5)


@pytest.mark.parametrize("how", ["written", "blocked", "deleted"])
def test_an_unfinished_note_is_left_alone_when_it_should_be(world, pen, how):
    nid = killed_while_making(world, pen, text="늦은 글")
    if how == "written":
        write(world, world.win, nid, "내가 쓴 글")
        write(world, world.win, nid, " 더")
    elif how == "blocked":
        world.win._settings.agent_level = policy.READ
    else:
        world.client.delete_note(nid)
        world.wait(lambda: nid not in world.win._notes, 3)
    pen.on_reloaded(set())
    world.wait(lambda: False, 0.2)
    assert not pen.unfinished._path.exists()
    if how != "deleted":
        assert "늦은 글" not in text(world, nid)


def test_a_finished_or_refused_note_leaves_nothing_behind(world, pen):
    make(world, world.win, "끝낸 글")
    assert not pen.unfinished._path.exists()
    assert not Journal(None).beside(UNFINISHED)


# ── 띄어쓰기 없이 긴 글 ──

def test_only_text_without_places_to_break_counts_as_a_long_run():
    assert has_long_run("가" * LONG_RUN) and has_long_run("짧은 글 " + "a" * LONG_RUN)
    assert not has_long_run("가" * (LONG_RUN - 1)) and not has_long_run("가나 " * LONG_RUN)
    assert not has_long_run("漢字かな" * LONG_RUN)


def test_a_long_run_is_laid_out_quickly(qapp):
    """Qt 는 낱말 사이를 찾느라 줄마다 끝까지 훑는다. 20만 자가 몇 초씩 걸렸다."""
    doc = SafeTextDocument()
    doc.setTextWidth(260)
    began = time.perf_counter()
    doc.setPlainText("a" * 200_000)
    doc.size()
    assert time.perf_counter() - began < 1.5
    assert doc.defaultTextOption().wrapMode() == QTextOption.WrapAnywhere
    doc.setPlainText("짧은 글")
    assert doc.defaultTextOption().wrapMode() == QTextOption.WrapAtWordBoundaryOrAnywhere


def test_previews_show_a_long_run_quickly(qapp):
    """백업에서 복원, 휴지통, 스티커 메모 인계의 미리 보기는 서식 없는 창이다."""
    view = QPlainTextEdit()
    view.resize(420, 400)
    view.ensurePolished()
    began = time.perf_counter()
    show_plain(view, "a" * 200_000)
    view.grab()
    assert time.perf_counter() - began < 2.5
    assert view.toPlainText() == "a" * 200_000
    show_plain(view, "짧은 글")
    assert view.wordWrapMode() == QTextOption.WrapAtWordBoundaryOrAnywhere


@pytest.mark.parametrize("name", ["copies_dialog", "trash_dialog", "sticky_import_dialog"])
def test_previews_of_notes_go_through_the_same_place(name):
    source = (ROOT / "app" / "ui" / f"{name}.py").read_text(encoding="utf-8")
    direct = [line for line in source.splitlines()
              if ".setPlainText(" in line and "i18n.t(" not in line]
    assert "show_plain(" in source and not direct


def test_an_editor_keeps_its_own_line_wrapping_choice(qapp):
    editor = QTextEdit()
    editor.setDocument(SafeTextDocument(editor))
    editor.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
    editor.setPlainText("a" * LONG_RUN)
    assert editor.document().defaultTextOption().wrapMode() == QTextOption.NoWrap
    editor.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
    assert editor.document().defaultTextOption().wrapMode() == QTextOption.WrapAnywhere
    cursor = editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    cursor.insertText("짧은 글")
    assert editor.wordWrapMode() == QTextOption.WrapAtWordBoundaryOrAnywhere
    editor.undo()
    assert editor.wordWrapMode() == QTextOption.WrapAnywhere
