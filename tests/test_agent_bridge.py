"""AI 에이전트의 요청을 메인 창이 받아 처리하는가(공유 PC 와 참여 PC, 실제 소켓)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n, reminders as rm  # noqa: E402
from app.agent import policy, spec  # noqa: E402
from app.agent.common import AgentError, parse_when  # noqa: E402
from app.ui import theme, toast  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402
from tests.two_pcs import GUEST, HOST, World  # noqa: E402

NOW = datetime(2026, 12, 23, 10, 0)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    monkeypatch.setattr(toast, "user_is_busy", lambda: False)
    w = World(qapp, tmp_path)
    allow(w.win)
    yield w
    w.close()


def allow(win, level="write", shared=None):
    """이 창의 에이전트 연결을 켠다(통로는 열지 않고 요청을 바로 넣는다)."""
    win._settings.agent_enabled = True
    win._settings.agent_level = level
    if shared is not None:
        win._settings.agent_shared = shared
        win._client.set_agent_shared(shared)
    win._now = lambda: NOW


# 본문 전체를 답하게 할 수 있는 명령. 여기 시험들은 고친 뒤의 메모 전체를 본다(줄인 답은
# test_agent_batch.py 가 본다).
FULL = {c["name"] for c in spec.COMMANDS if any(a["name"] == "--full" for a in c["args"])}


def ask(world, win, cmd, **args):
    if cmd in FULL:
        args.setdefault("full", True)
    replies = []
    win._agent.handle({"v": spec.PROTOCOL, "cmd": cmd, "args": args, "agent": "claude"},
                      replies.append)
    assert world.wait(lambda: bool(replies), 12), f"{cmd}: 답이 없다"
    world.wait(lambda: False, 0.05)
    assert len(replies) == 1
    return replies[0]


def ok(world, win, cmd, **args):
    reply = ask(world, win, cmd, **args)
    assert reply["ok"], reply
    return reply["data"]


def fail(world, win, cmd, **args):
    reply = ask(world, win, cmd, **args)
    assert not reply["ok"], reply
    return reply["error"]["code"], reply["exit"]


def body(data):
    return [line["text"] for line in data["body"]]


def origins(world):
    """공유 PC 의 이력: (한 일, 한 사람, AI 에이전트의 이름)."""
    marks = world.repo.history_origins()
    return [(h.action, h.user, marks.get(h.id, "")) for h in world.repo.list_history()]


# ── 만들기와 읽기 ──

def test_new_note_with_todos_and_a_reminder(world):
    win = world.win
    data = ok(world, win, "new",
              text="# 12월 23일 할 일\n- [ ] 보고서 제출\n- [ ] 견적 회신\n- [x] 회의실 예약",
              remind="17:30")
    assert data["created"] and data["scope"] == "private"
    assert body(data) == ["# 12월 23일 할 일", "- [ ] 보고서 제출", "- [ ] 견적 회신",
                          "- [x] 회의실 예약"]
    assert data["title"] == "12월 23일 할 일"
    assert data["todo"] == {"done": 1, "total": 3}
    nid = data["id"]
    # 알림은 이 PC 의 '나만' 알림으로 걸린다.
    entry = win._local.state.reminders[nid]
    assert entry["rule"]["kind"] == "once" and entry["rule"]["date"] == "2026-12-23"
    assert entry["rule"]["time"] == "17:30"
    # 창은 생겼지만 편집 중이 아니다(사용자가 하던 일을 끊지 않는다).
    note = win._stickies[nid]
    assert not note.is_editing()
    # 공유 PC 의 이력에 만든 것과 고친 것이 모두 AI 로 남는다.
    mine = [o for o in origins(world) if o[2]]
    assert sorted(mine) == [("create", HOST, "claude"), ("update", HOST, "claude")]
    read = ok(world, win, "read", id=nid[:8])
    assert body(read) == body(data) and read["version"] == data["version"]
    assert read["reminder"]["next"] == "2026-12-23 17:30" and read["reminder"]["for"] == "me"


def test_the_note_keeps_real_formatting(world):
    win = world.win
    data = ok(world, win, "new", text="# 제목\n- 목록\n    - 둘째\n1. 하나\n1. 둘\n"
                                       "| 품목 | 수량 |\n|---|---|\n| 상자 | 20 |\n"
                                       "**굵게** [사이트](https://example.com)")
    assert body(data) == ["# 제목", "- 목록", "    - 둘째", "1. 하나", "2. 둘",
                          "| **품목** | **수량** |", "| 상자 | 20 |", "",
                          "**굵게** [사이트](https://example.com)"]
    stored = world.repo.get_note(data["id"]).content
    assert "<table" in stored and "https://example.com" in stored
    # 사람이 그 메모를 열어 고쳐도 서식이 그대로다.
    note = win._stickies[data["id"]]
    note.show()
    note._request_edit()
    assert world.wait(note.is_editing, 3)
    note._commit_and_release()
    note.hide()
    assert body(ok(world, win, "read", id=data["id"])) == body(data)


def make(world, win, text, **args):
    return ok(world, win, "new", text=text, **args)


# ── 줄 단위 수정 ──

def test_line_commands(world):
    win = world.win
    note = make(world, win, "# 할 일\n- [ ] 하나\n- [ ] 둘")
    nid, v = note["id"], note["version"]
    data = ok(world, win, "append", id=nid, text="- [ ] 셋\n- [ ] 넷")
    assert body(data)[-2:] == ["- [ ] 셋", "- [ ] 넷"] and data["version"] == v + 1
    # 줄 번호로 말하는 명령은 읽은 판 번호가 있어야 한다.
    assert fail(world, win, "insert", id=nid, at=2, text="- [ ] 영") == ("usage", 2)
    assert fail(world, win, "insert", id=nid, at=2, text="- [ ] 영",
                if_version=v) == ("version_changed", 6)
    v = data["version"]
    data = ok(world, win, "insert", id=nid, at=2, text="- [ ] 영", if_version=v)
    assert body(data) == ["# 할 일", "- [ ] 영", "- [ ] 하나", "- [ ] 둘", "- [ ] 셋",
                          "- [ ] 넷"]
    data = ok(world, win, "set", id=nid, line="3-4", text="- [x] 하나와 둘",
              if_version=data["version"])
    assert body(data) == ["# 할 일", "- [ ] 영", "- [x] 하나와 둘", "- [ ] 셋", "- [ ] 넷"]
    data = ok(world, win, "remove", id=nid, line="4-5", if_version=data["version"])
    assert body(data) == ["# 할 일", "- [ ] 영", "- [x] 하나와 둘"]
    assert fail(world, win, "remove", id=nid, line="9",
                if_version=data["version"]) == ("bad_line", 2)
    data = ok(world, win, "write", id=nid, text="새 본문\n둘째 줄",
              if_version=data["version"])
    assert body(data) == ["새 본문", "둘째 줄"]
    # 바꿀 것이 없으면 판 번호가 오르지 않는다.
    same = ok(world, win, "write", id=nid, text="새 본문\n둘째 줄",
              if_version=data["version"])
    assert same["changed"] is False and same["version"] == data["version"]


def test_check_and_edit(world):
    win = world.win
    note = make(world, win, "- [ ] 보고서 제출\n- [ ] 견적 회신\n- [ ] 견적 확인\n메모")
    nid = note["id"]
    data = ok(world, win, "check", id=nid, match="보고서")
    assert body(data)[0] == "- [x] 보고서 제출" and data["changed_lines"] == [1]
    assert fail(world, win, "check", id=nid, match="견적") == ("ambiguous", 2)
    assert fail(world, win, "check", id=nid, match="없는 글") == ("no_match", 4)
    assert fail(world, win, "check", id=nid, line="4",
                if_version=data["version"]) == ("not_a_checkbox", 2)
    data = ok(world, win, "check", id=nid, line="2-3", if_version=data["version"])
    assert body(data)[:3] == ["- [x] 보고서 제출", "- [x] 견적 회신", "- [x] 견적 확인"]
    data = ok(world, win, "check", id=nid, all=True, off=True)
    assert data["todo"] == {"done": 0, "total": 3}
    data = ok(world, win, "edit", id=nid, old="견적 회신", new="견적 회신(금요일까지)")
    assert body(data)[1] == "- [ ] 견적 회신(금요일까지)"
    assert fail(world, win, "edit", id=nid, old="견적", new="x") == ("ambiguous", 2)
    assert fail(world, win, "edit", id=nid, old="없는 글", new="x") == ("no_match", 4)
    data = ok(world, win, "edit", id=nid, old="견적", new="주문", all=True)
    assert body(data)[1:3] == ["- [ ] 주문 회신(금요일까지)", "- [ ] 주문 확인"]


def test_dry_run_changes_nothing(world):
    win = world.win
    note = make(world, win, "하나")
    data = ok(world, win, "append", id=note["id"], text="- [ ] 둘", dry_run=True)
    assert data["dry_run"] and [line["text"] for line in data["new_lines"]] == ["- [ ] 둘"]
    data = ok(world, win, "new", text="# 제목", dry_run=True)
    assert data["dry_run"] and "id" not in data
    assert ok(world, win, "trash", ids=[note["id"]], dry_run=True)["dry_run"]
    read = ok(world, win, "read", id=note["id"])
    assert body(read) == ["하나"] and read["version"] == note["version"]


# ── 보기 ──

def test_status_list_search_folders(world):
    win = world.win
    status = ok(world, win, "status")
    assert status["access"] == "write" and status["shared_notes"] == "none"
    assert status["now"] == "2026-12-23 10:00" and status["weekday"] == "wed"
    assert status["user"] == HOST and status["connected"] is True
    a = make(world, win, "# 장보기\n- [ ] 우유\n- [x] 달걀")
    b = make(world, win, "회의 메모\n우유 가격 확인")
    listed = ok(world, win, "list")
    ids = [n["id"] for n in listed["notes"]]
    # 모두가 보는 메모(World 가 만든 것)는 공유 PC 가 허용하지 않았으므로 빠진다.
    assert set(ids) == {a["id"], b["id"]} and listed["not_listed"] == 1
    assert [n["id"] for n in ok(world, win, "list", todo=True)["notes"]] == [a["id"]]
    found = ok(world, win, "search", query="우유")
    assert {n["id"] for n in found["notes"]} == {a["id"], b["id"]}
    lines = {n["id"]: [m["text"] for m in n["matches"]] for n in found["notes"]}
    assert lines[a["id"]] == ["- [ ] 우유"] and lines[b["id"]] == ["우유 가격 확인"]
    assert ok(world, win, "folders")["no_folder"] == 2
    assert fail(world, win, "read", id="zzzzzzzz") == ("not_found", 4)
    assert fail(world, win, "read", id="ab") == ("usage", 2)
    assert fail(world, win, "nothing") == ("usage", 2)


def test_history_shows_who_did_it(world):
    win = world.win
    note = make(world, win, "처음")
    ok(world, win, "append", id=note["id"], text="에이전트가 추가")
    # 사람이 고친다.
    sticky = win._stickies[note["id"]]
    sticky.show()
    sticky._request_edit()
    assert world.wait(sticky.is_editing, 3)
    sticky._text.moveCursor(sticky._text.textCursor().MoveOperation.End)
    sticky._text.insertPlainText("\n사람이 추가")
    sticky._commit_and_release()
    sticky.hide()
    assert world.wait(lambda: "사람이 추가" in world.repo.get_note(note["id"]).content, 3)
    history = ok(world, win, "history", id=note["id"])["history"]
    # 새것부터: 사람이 고침, 에이전트가 덧붙임, 에이전트가 본문을 채움, 에이전트가 만듦.
    assert [(h["action"], h["by"], h["agent"]) for h in history] == [
        ("update", "person", ""), ("update", "agent", "claude"),
        ("update", "agent", "claude"), ("create", "agent", "claude")]


# ── 알림 ──

def test_remind(world):
    win = world.win
    note = make(world, win, "약 먹기")
    nid = note["id"]
    data = ok(world, win, "remind", id=nid, when=["2026-12-24", "09:00"])
    assert data["reminder"]["next"] == "2026-12-24 09:00"
    assert win._local.state.reminders[nid]["rule"]["date"] == "2026-12-24"
    data = ok(world, win, "remind", id=nid, when=["08:00"], repeat="weekly", days="mon,fri")
    rule = win._local.state.reminders[nid]["rule"]
    assert rule["kind"] == "weekly" and rule["days"] == [0, 4] and rule["time"] == "08:00"
    assert data["reminder"]["next"] == "2026-12-25 08:00"      # 금요일
    data = ok(world, win, "remind", id=nid, when=["+90m"], lead=10)
    rule = win._local.state.reminders[nid]["rule"]
    assert (rule["date"], rule["time"], rule["lead"]) == ("2026-12-23", "11:30", 10)
    assert fail(world, win, "remind", id=nid, when=["2026-12-01"]) == ("bad_time", 2)
    assert fail(world, win, "remind", id=nid, when=["언젠가"]) == ("bad_time", 2)
    assert fail(world, win, "remind", id=nid, when=[]) == ("bad_time", 2)
    # 나만 보는 메모에는 다른 사람에게 보내는 알림을 걸 수 없다.
    assert fail(world, win, "remind", id=nid, when=["12:00"], audience="all") == ("usage", 2)
    ok(world, win, "remind", id=nid, clear=True)
    assert nid not in win._local.state.reminders
    assert ok(world, win, "remind", id=nid, clear=True)["changed"] is False


def test_remove_the_ticked_lines(world):
    win = world.win
    note = make(world, win, "# 할 일\n- [x] 하나\n    - [ ] 딸린 일\n글\n- [x] 둘\n- [ ] 셋")
    nid = note["id"]
    assert fail(world, win, "remove", id=nid) == ("usage", 2)
    assert fail(world, win, "remove", id=nid, line="2", checked=True,
                if_version=note["version"]) == ("usage", 2)
    dry = ask(world, win, "remove", id=nid, checked=True, dry_run=True)
    assert "2| - [x] 하나" in dry["text"] and "5| - [x] 둘" in dry["text"]
    data = ok(world, win, "remove", id=nid, checked=True)       # 판 번호가 없어도 된다
    assert data["removed"] == 2
    assert [t.strip() for t in body(data)] == ["# 할 일", "- [ ] 딸린 일", "글", "- [ ] 셋"]
    assert ok(world, win, "remove", id=nid, checked=True)["changed"] is False
    ok(world, win, "undo", op=data["op"])
    assert body(ok(world, win, "read", id=nid)) == body(note)
    assert fail(world, win, "remove", id=nid, checked=True,
                if_version=1) == ("version_changed", 6)


def test_todo_shows_what_is_left(world):
    win = world.win
    first = make(world, win, "# 오늘\n- [ ] 회신\n- [x] 예약\n    - [ ] **자료** 정리")
    make(world, win, "# 끝난 일\n- [x] 하나")
    make(world, win, "글만 있는 메모")
    reply = ask(world, win, "todo")
    data = reply["data"]
    assert [n["id"] for n in data["notes"]] == [first["id"]] and data["items_left"] == 2
    assert [(i["n"], i["text"].strip()) for i in data["notes"][0]["items"]] == [
        (2, "- [ ] 회신"), (4, "- [ ] 자료 정리")]
    assert "2| - [ ] 회신" in reply["text"] and "예약" not in reply["text"]
    # 에이전트에게 허용하지 않은 공유 메모는 들어가지 않고, 그렇다고 알린다.
    assert data["not_listed"] == 1 and "not included" in reply["text"]
    ok(world, win, "folder-new", name="업무")
    assert ask(world, win, "todo", folder="업무")["text"].startswith("nothing left to do")


def test_a_daily_reminder_after_its_time_starts_tomorrow(world):
    win = world.win
    note = make(world, win, "- [ ] 점검")
    text = ask(world, win, "reset-checks", id=note["id"], when=["00:01"], repeat="daily")["text"]
    day = (NOW + timedelta(days=1)).strftime("%Y-%m-%d")
    assert f"daily 00:01 from {day}" in text and f"next: {day} 00:01" in text
    # 매월은 날짜가 뜻이므로 오늘이 기준이다.
    text = ask(world, win, "remind", id=note["id"], when=["00:01"], repeat="monthly")["text"]
    assert f"monthly 00:01 from {NOW:%Y-%m-%d}" in text


# ── 휴지통과 되돌리기 ──

def test_trash_restore_and_undo(world):
    win = world.win
    a = make(world, win, "지울 메모")
    b = make(world, win, "남길 메모")
    data = ok(world, win, "trash", ids=[a["id"][:8]])
    assert [n["id"] for n in data["trashed"]] == [a["id"]]
    assert a["id"] not in win._notes
    assert [n["id"] for n in ok(world, win, "list", trash=True)["trash"]] == [a["id"]]
    assert fail(world, win, "read", id=a["id"]) == ("not_found", 4)
    ok(world, win, "restore", id=a["id"][:8])
    assert world.wait(lambda: a["id"] in win._notes, 3)
    assert body(ok(world, win, "read", id=a["id"])) == ["지울 메모"]
    marks = [o for o in origins(world) if o[0] in ("delete", "restore")]
    assert sorted(marks) == [("delete", HOST, "claude"), ("restore", HOST, "claude")]

    # 되돌리기: 고친 것, 휴지통으로 보낸 것, 만든 것.
    edited = ok(world, win, "append", id=b["id"], text="덧붙인 줄")
    log = ok(world, win, "log")["log"]
    assert log[0]["op"] == edited["op"] and log[0]["command"] == "append"
    undone = ok(world, win, "undo")
    assert undone["undid"] == edited["op"]
    assert body(ok(world, win, "read", id=b["id"])) == ["남길 메모"]
    assert fail(world, win, "undo", op=edited["op"])[1] == 4       # 이미 되돌렸다
    trashed = ok(world, win, "trash", ids=[b["id"]])
    ok(world, win, "undo", op=trashed["ops"][0])
    assert world.wait(lambda: b["id"] in win._notes, 3)
    c = make(world, win, "잘못 만든 메모")
    ok(world, win, "undo", op=c["op"])
    assert world.wait(lambda: c["id"] not in win._notes, 3)
    assert c["id"] in [n["id"] for n in ok(world, win, "list", trash=True)["trash"]]


def test_undo_refuses_when_the_note_changed_again(world):
    win = world.win
    note = make(world, win, "처음")
    first = ok(world, win, "append", id=note["id"], text="둘째")
    ok(world, win, "append", id=note["id"], text="셋째")
    assert fail(world, win, "undo", op=first["op"]) == ("changed_since", 6)


def test_a_made_note_can_be_taken_back_after_its_changes_are_undone(world):
    win = world.win
    note = make(world, win, "# 매출")
    graph = ok(world, win, "widget-add", id=note["id"], kind="graph", title="매출",
               chart="bar", labels="10월,11월", series=["매출=120,135"])
    refused = ask(world, win, "undo", op=note["op"])
    assert refused["error"]["code"] == "changed_since"
    # 무엇을 먼저 되돌릴지와, 메모를 없앨 때 할 일을 알려 준다.
    assert f"memil undo {graph['op']}" in refused["error"]["next"]
    assert f"memil trash {note['id'][:8]}" in refused["error"]["next"]
    ok(world, win, "undo", op=graph["op"])
    ok(world, win, "undo", op=note["op"])
    assert world.wait(lambda: note["id"] not in win._notes, 3)


def test_a_note_a_person_changed_is_not_taken_back(world):
    win = world.win
    note = make(world, win, "처음")
    first = ok(world, win, "append", id=note["id"], text="둘째")
    ok(world, win, "undo", op=first["op"])
    widget = win._stickies[note["id"]]
    assert widget.quick_change(lambda: widget._text.append("사람이 쓴 줄") or True)
    assert world.wait(lambda: "사람이 쓴 줄" in win._notes[note["id"]]["content"], 3)
    refused = ask(world, win, "undo", op=note["op"])
    assert refused["error"]["code"] == "changed_since"
    assert "memil undo" not in refused["error"]["next"]
    assert note["id"] in win._notes


def test_trash_takes_at_most_ten(world):
    win = world.win
    ids = [make(world, win, f"메모 {i}")["id"] for i in range(11)]
    assert fail(world, win, "trash", ids=ids) == ("too_many", 3)
    assert all(i in win._notes for i in ids)


# ── 권한 ──

def test_read_only_level(world):
    win = world.win
    note = make(world, win, "읽기만")
    allow(win, level="read")
    assert body(ok(world, win, "read", id=note["id"])) == ["읽기만"]
    for cmd, args in (("append", {"id": note["id"], "text": "x"}),
                      ("new", {"text": "x"}), ("trash", {"ids": [note["id"]]}),
                      ("remind", {"id": note["id"], "when": ["12:00"]}),
                      ("undo", {})):
        assert fail(world, win, cmd, **args) == ("read_only", 3), cmd
    assert body(ok(world, win, "read", id=note["id"])) == ["읽기만"]


def test_turned_off(world):
    world.win._settings.agent_enabled = False
    assert fail(world, world.win, "status") == ("disabled", 5)


def test_shared_notes_follow_the_sharing_pc(world):
    win = world.win
    shared = world.nid                      # 모두가 보는 메모
    assert fail(world, win, "read", id=shared) == ("out_of_scope", 3)
    assert fail(world, win, "new", text="모두에게", shared=True) == ("out_of_scope", 3)
    allow(win, shared="read")
    assert ok(world, win, "read", id=shared)["access"] == "read"
    assert fail(world, win, "append", id=shared, text="x") == ("out_of_scope", 3)
    assert fail(world, win, "trash", ids=[shared]) == ("out_of_scope", 3)
    allow(win, shared="write")
    data = ok(world, win, "append", id=shared, text="에이전트가 쓴 줄")
    assert body(data) == ["에이전트가 쓴 줄"] and data["scope"] == "shared"
    assert "trust" in data
    made = ok(world, win, "new", text="모두에게", shared=True)
    assert made["scope"] == "shared"
    assert world.repo.get_note(made["id"]).private_owner in (None, "")


def test_a_joined_pc_and_its_agent(world):
    guest = world.guest()
    allow(guest)
    # 공유 PC 가 허용하지 않으면 모두가 보는 메모는 보이지 않는다.
    assert ok(world, guest, "status")["shared_notes"] == "none"
    assert fail(world, guest, "read", id=world.nid) == ("out_of_scope", 3)
    # 나만 보는 메모는 만들고 고친다. 공유 PC 의 이력에 AI 로 남는다.
    note = make(world, guest, "# 지우의 할 일\n- [ ] 하나")
    assert note["scope"] == "private"
    assert world.repo.get_note(note["id"]).private_owner == GUEST
    data = ok(world, guest, "check", id=note["id"], match="하나")
    assert body(data) == ["# 지우의 할 일", "- [x] 하나"]
    assert sorted(o for o in origins(world) if o[1] == GUEST) == [
        ("create", GUEST, "claude"), ("update", GUEST, "claude"),
        ("update", GUEST, "claude")]
    # 참여한 PC 에서도 이력에 누가 했는지 보인다.
    history = ok(world, guest, "history", id=note["id"])["history"]
    assert {h["by"] for h in history} == {"agent"}
    # 공유 PC 가 범위를 넓히면 곧바로 따라간다.
    allow(world.win, shared="write")
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    data = ok(world, guest, "append", id=world.nid, text="참여한 PC 의 에이전트")
    assert body(data) == ["참여한 PC 의 에이전트"]
    assert world.wait(lambda: "참여한 PC 의 에이전트"
                      in world.win._notes[world.nid]["content"], 3)
    # 공유 PC 가 다시 막으면 서버도 받지 않는다(참여한 PC 의 앱을 고쳐도 소용없다).
    allow(world.win, shared="none")
    assert world.wait(lambda: guest._agent.shared_level() == "none", 3)
    assert fail(world, guest, "append", id=world.nid, text="x") == ("out_of_scope", 3)
    guest._agent._host["shared"] = "write"          # 고친 앱을 흉내 낸다
    assert fail(world, guest, "append", id=world.nid, text="x") == ("out_of_scope", 3)
    assert "x" != world.repo.get_note(world.nid).content


def test_an_old_sharing_pc_means_read_only(world):
    guest = world.guest()
    allow(guest)
    note = make(world, guest, "내 메모")
    guest._agent._host = None                # 에이전트를 모르는 옛 공유 PC
    status = ok(world, guest, "status")
    assert status["shared_notes"] == "none"
    assert body(ok(world, guest, "read", id=note["id"])) == ["내 메모"]
    assert fail(world, guest, "append", id=note["id"], text="x") == ("old_host", 5)
    assert fail(world, guest, "new", text="x") == ("old_host", 5)


# ── 사람과 겹칠 때 ──

def test_busy_while_the_user_edits(world):
    win = world.win
    note = make(world, win, "쓰는 중")
    sticky = win._stickies[note["id"]]
    sticky.show()
    sticky._request_edit()
    assert world.wait(sticky.is_editing, 3)
    assert fail(world, win, "append", id=note["id"], text="x") == ("busy", 6)
    assert fail(world, win, "trash", ids=[note["id"]]) == ("busy", 6)
    sticky._commit_and_release()
    sticky.hide()
    assert ok(world, win, "append", id=note["id"], text="이제 된다")["changed"]


def test_locked_by_someone_else(world):
    guest = world.guest()
    allow(world.win, shared="write")
    allow(guest)
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    world.edit(world.win)                    # 공유 PC 의 사람이 편집 중이다
    assert world.wait(lambda: guest._locked_by_other(world.nid) == HOST, 3)
    assert fail(world, guest, "append", id=world.nid, text="x") == ("locked", 6)


def test_offline_refuses_changes(world):
    guest = world.guest()
    allow(guest)
    note = make(world, guest, "끊기기 전")
    world.server.stop()
    assert world.wait(lambda: not guest._connected, 10)
    assert body(ok(world, guest, "read", id=note["id"])) == ["끊기기 전"]
    assert fail(world, guest, "append", id=note["id"], text="x") == ("offline", 5)
    assert fail(world, guest, "new", text="x") == ("offline", 5)


# ── 한도 ──

def test_pause_after_too_many_changes(world, monkeypatch):
    win = world.win
    monkeypatch.setattr(policy, "MAX_CHANGES", 3)
    paused = []
    win._agent.paused.connect(lambda: paused.append(1))
    note = make(world, win, "하나")                                # 1
    ok(world, win, "append", id=note["id"], text="둘")             # 2
    ok(world, win, "append", id=note["id"], text="셋")             # 3
    assert fail(world, win, "append", id=note["id"], text="넷") == ("paused", 7)
    assert fail(world, win, "append", id=note["id"], text="넷") == ("paused", 7)
    assert paused == [1] and ok(world, win, "status")["paused"] is True
    assert body(ok(world, win, "read", id=note["id"])) == ["하나", "둘", "셋"]
    win._agent.resume()
    assert ok(world, win, "append", id=note["id"], text="넷")["changed"]


def test_solo_mode_every_note_is_the_users(world):
    win = world.win
    win._solo = True                         # 공유하지 않고 혼자 쓰는 중
    allow(win)
    win._apply_agent_settings()
    status = ok(world, win, "status")
    assert status["mode"] == "solo" and status["shared_notes"] == "none"
    # 나만 보기로 표시하지 않은 메모도 지금은 이 사용자만 본다.
    read = ok(world, win, "read", id=world.nid)
    assert read["scope"] == "private" and read["access"] == "write" and "trust" not in read
    made = make(world, win, "# 혼자 쓰는 메모\n- [ ] 하나")
    assert made["scope"] == "private"
    data = ok(world, win, "check", id=made["id"], match="하나")
    assert body(data)[1] == "- [x] 하나"
    assert ("update", HOST, "claude") in origins(world)


def test_a_reminder_set_by_the_agent_rings(world, monkeypatch):
    """에이전트가 맞춘 알림도 사람이 맞춘 것과 같은 길로 울린다."""
    from datetime import timedelta
    win = world.win
    note = make(world, win, "# 오늘 할 일\n- [ ] 보고서 제출", remind="+30m")
    rung = []
    monkeypatch.setattr(win, "_ring_due", lambda due, now, now_ms: rung.extend(due))
    win._check_schedules()
    assert rung == []                                   # 아직 때가 아니다
    win._now = lambda: NOW + timedelta(minutes=31)
    win._check_schedules()
    assert len(rung) == 1 and note["id"] in repr(rung[0])


# ── 명령을 잘못 쓴 쪽이 다음에 바르게 쓰도록 ──

def test_an_error_names_the_command_that_works(world):
    win = world.win
    nid = make(world, win, "주간 회의\n- [ ] 자료 인쇄")["id"]
    # 체크 상자를 글로 바꾸려 하면 check 를 알려 준다. 그대로 해 보면 된다.
    error = ask(world, win, "edit", id=nid, old="- [ ] 자료 인쇄", new="- [x] 자료 인쇄")["error"]
    assert error["code"] == "no_match"
    assert 'check ID --match "자료 인쇄"' in error["next"]
    ok(world, win, "check", id=nid, match="자료 인쇄")
    # 체크 표시를 글로 적어 넣는 것은 막는다('- [ ] [x] 자료 인쇄'가 된다).
    for old, new in (("회의", "[x] 회의"), ("회의", "- [ ] 회의")):
        error = ask(world, win, "edit", id=nid, old=old, new=new)["error"]
        assert error["code"] == "usage" and 'check ID --match "회의"' in error["next"]
    assert ask(world, win, "edit", id=nid, old="[ ] 자료 인쇄", new="[x] 자료 인쇄")["error"][
        "next"].endswith('check ID --match "자료 인쇄"')
    # 서식 표시도 글로 들어간다. 원래 있던 표시는 메모의 내용이다.
    for new, style in (("**회의** 자료", "bold"), ("<b>회의</b>", "bold"), ("~~회의~~", "strike"),
                       ("<U>회의</u>", "underline")):
        error = ask(world, win, "edit", id=nid, old="회의", new=new)["error"]
        assert error["code"] == "usage" and f'format ID --match "회의" --{style}' in error["next"]
    ok(world, win, "edit", id=nid, old="회의", new="2 ** 3, a < b, *별* 회의")
    code = make(world, win, r"\*\*굵게\*\* 표기")["id"]
    ok(world, win, "edit", id=code, old="**굵게** 표기", new="**굵게** 쓰는 법")
    assert r"\*\*굵게\*\* 쓰는 법" in ask(world, win, "read", id=code)["text"]
    ok(world, win, "edit", id=nid, old="2 ** 3, a < b, *별* 회의", new="회의")
    # 번호 자리에 제목을 적으면 번호를 알려 준다. 알아서 정하지는 않는다.
    for title in ("주간 회의", "주간 회의 메모", "회의"):
        error = ask(world, win, "append", id=title, text="x")["error"]
        assert error["code"] == "not_found" and f"`{nid[:8]}` (주간 회의)" in error["next"], title
    assert "memil list" in ask(world, win, "append", id="없는 메모입니다", text="x")["error"]["next"]
    # @1 은 메모를 만든 그 호출 안에서만 통한다.
    error = ask(world, win, "append", id="@1", text="x")["error"]
    assert "same call" in error["message"] and "note id" in error["next"]


def test_a_title_of_a_note_agents_may_not_read_is_not_told(world, monkeypatch):
    win = world.win
    make(world, win, "비밀 계획")
    monkeypatch.setattr(win._agent, "_readable", lambda: [])
    assert "비밀 계획" not in json.dumps(
        ask(world, win, "read", id="비밀 계획")["error"]["next"], ensure_ascii=False)


@pytest.mark.parametrize("when, repeat, want", [
    ("monday 10:00", None, "2026-12-28 10:00"), ("Mon 10:00", None, "2026-12-28 10:00"),
    ("wed 10:30", None, "2026-12-23 10:30"), ("wednesday 09:00", None, "2026-12-30 09:00"),
    ("sunday", None, "2026-12-27 09:00"), ("friday 10:00", "weekly", "2026-12-25 10:00"),
    ("wed 09:00", "weekly", "2026-12-30 09:00"),
    # 모델은 사용자가 쓴 말을 그대로 보내기도 한다.
    ("금요일 15:00", None, "2026-12-25 15:00"), ("金曜日 15:00", None, "2026-12-25 15:00"),
    ("星期五 15:00", None, "2026-12-25 15:00"), ("週日 15:00", None, "2026-12-27 15:00"),
    ("Miércoles 15:00", None, "2026-12-23 15:00"), ("내일 15:00", None, "2026-12-24 15:00"),
    ("mañana 15:00", None, "2026-12-24 15:00"), ("모레", None, "2026-12-25 09:00")])
def test_a_weekday_is_the_coming_one(when, repeat, want):
    now = datetime(2026, 12, 23, 10, 0)             # 수요일
    rule = parse_when([when], now, repeat=repeat)
    assert rm.next_time(rule, now).strftime("%Y-%m-%d %H:%M") == want
    if repeat:
        assert rule.kind == "weekly" and len(rule.days) == 1


def test_days_of_a_weekly_reminder_in_the_users_words():
    now = datetime(2026, 12, 23, 10, 0)
    for days in ("mon,fri", "Monday, Friday", "월요일,금요일", "周一,周五", "lunes,viernes"):
        assert parse_when(["09:00"], now, repeat="weekly", days=days).days == [0, 4], days
    with pytest.raises(AgentError):
        parse_when(["09:00"], now, repeat="weekly", days="언젠가")


def test_a_weekday_and_a_date_do_not_mix():
    for words in ("monday 2026-12-28", "next monday 10:00", "monday tomorrow"):
        with pytest.raises(AgentError) as error:
            parse_when(words.split(), datetime(2026, 12, 23, 10, 0))
        assert error.value.code == "bad_time" and "now is 2026-12-23 10:00 wed" in error.value.next


def test_a_reminder_says_how_far_away_it_is(world):
    """날짜를 잘못 옮긴 것을 부른 쪽이 알아챈다. 시험의 지금은 2026-12-23 수요일 10시다."""
    win = world.win
    nid = make(world, win, "보고")["id"]
    for when, want in ((["10:30"], "2026-12-23 10:30 wed, today"),
                       (["tomorrow", "09:00"], "2026-12-24 09:00 thu, tomorrow"),
                       (["2027-02-01", "09:00"], "2027-02-01 09:00 mon, in 40 days")):
        reply = ask(world, win, "remind", id=nid, when=when)
        assert f"\nnext: {want} (for me)" in reply["text"]
