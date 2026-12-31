"""``memil changes``: 내용이 달라진 메모만 알리는가. 무엇을 바뀐 것으로 치는가."""
# ruff: noqa: F811
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.agent import changes, markup, notation  # noqa: E402
from app.agent.common import AgentError, parse_since  # noqa: E402
from app.ui.rich_text import checkbox_url  # noqa: E402
from tests.test_agent_bridge import (  # noqa: E402,F401
    allow, ask, fail, make, ok, qapp, world)
from tests.two_pcs import HOST  # noqa: E402


def html(text):
    return markup.to_html(markup.parse(text), (checkbox_url(False), checkbox_url(True)))


def lines(text):
    return notation.lines_of(html(text), 11.0, False)


def diff(old, new):
    return changes.compare(lines(old), lines(new))


# ── 무엇을 바뀌었다고 하는가 ──

BASE = "# 할 일\n- [ ] 보고서 제출\n- [ ] 견적 회신\n메모 한 줄입니다."


@pytest.mark.parametrize("after", [
    BASE,
    "# [할 일]{color=red}\n- [ ] **보고서** 제출\n- [ ] [견적]{highlight=yellow} 회신\n메모 한 줄입니다.",
    "# 할 일\n\n- [ ]  보고서   제출\n- [ ] 견적 회신\n\n메모 한 줄입니다.\n",
    "할 일\n1. 보고서 제출\n- 견적 회신\n메모 한 줄입니다",
    "# 할 일\n- [ ] 견적 회신\n- [ ] 보고서 제출\n메모 한 줄입니다.",
    "# 할 일\n- [ ] 보고서 제출\n- [ ] 견적 회신\n메모 한\n줄입니다.",
    "# 할 일\n- [ ] 보고서 제출\n- [ ] 견적 회신\n- [ ] \n메모 한 줄입니다!",
], ids=["same", "styles", "spaces", "marks", "order", "breaks", "empty-item"])
def test_layout_is_not_a_change(qapp, after):
    assert diff(BASE, after) == []


def test_words_ticks_and_objects_are_changes(qapp):
    assert diff(BASE, BASE.replace("- [ ] 보고서", "- [x] 보고서")) == [
        ("ticked", "- [x] 보고서 제출")]
    assert diff(BASE.replace("[ ] 보고서", "[x] 보고서"), BASE) == [
        ("unticked", "- [ ] 보고서 제출")]
    assert diff(BASE, BASE.replace("견적 회신", "견적 회신(금요일)")) == [
        ("-", "- [ ] 견적 회신"), ("+", "- [ ] 견적 회신(금요일)")]
    assert diff(BASE, BASE + "\n- [ ] 전화") == [("+", "- [ ] 전화")]
    assert diff("금액 -5", "금액 5") == [("-", "금액 -5"), ("+", "금액 5")]
    # 옮긴 줄은 빼고 새로 생긴 줄만 보인다.
    assert diff("가\n나\n다", "다\n가\n나\n라") == [("+", "라")]
    table = "| 품목 | 수량 |\n|---|---|\n| 상자 | 20 |"
    assert diff(table, table.replace("20", "30")) == [("-", "| 상자 | 20 |"), ("+", "| 상자 | 30 |")]
    picture = notation.Line(1, "text", "{image}", "", locked=True)
    assert changes.compare([], [picture]) == [("+", "{image}")]
    vote = notation.Line(1, "text", '{widget 1a2b3c4d "투표: 점심"}', "", locked=True)
    renamed = notation.Line(1, "text", '{widget 1a2b3c4d "투표: 저녁"}', "", locked=True)
    assert changes.compare([vote], [renamed]) == []


def test_since(qapp):
    now = datetime(2026, 12, 29, 21, 30, 15)
    for raw, want in {
        "": "2026-12-28T21:30:15", "today": "2026-12-29T00:00:00",
        "yesterday": "2026-12-28T00:00:00", "09:00": "2026-12-29T09:00:00",
        "2h": "2026-12-29T19:30:15", "90m": "2026-12-29T20:00:15", "3d": "2026-12-26T21:30:15",
        "2026-12-01": "2026-12-01T00:00:00", "2026-12-29 09:30": "2026-12-29T09:30:00",
        "2026-12-29T09:30:00.123": "2026-12-29T09:30:00.123000",
    }.items():
        assert parse_since(raw, now).isoformat() == want, raw
    for raw in ("soon", "2026-13-01", "2027-01-01", "2026-02-30T09:00", "1970-01-01"):
        with pytest.raises(AgentError) as error:
            parse_since(raw, now)
        assert error.value.code == "bad_time"


# ── 앱에 묻기 ──

@pytest.fixture
def clock(world):
    """이력은 실제 시계로 남으므로 창의 시계도 실제 것으로 둔다."""
    allow(world.win, shared="write")
    world.win._now = datetime.now
    yield lambda: (time.sleep(0.01), datetime.now().isoformat(timespec="milliseconds"))[1]


def type_in(world, win, nid, text):
    """사람이 메모 창에서 글을 바꾸고 편집을 마친다."""
    note = win._stickies[nid]
    note.show()
    note._request_edit()
    assert world.wait(note.is_editing, 3)
    note._text.setHtml(html(text))
    note._commit_and_release()
    assert world.wait(lambda: not win._locks.get(nid), 3)
    note.hide()


def rows(data):
    return [(c["change"], c["title"], [(d["change"], d["text"]) for d in c["diff"]])
            for c in data["changes"]]


def test_lists_what_people_changed_and_not_what_i_changed(world, clock):
    win = world.win
    mine = make(world, win, "# 내가 만든 메모\n- [ ] 하나")
    since = clock()
    data = ok(world, win, "changes", since=since)
    assert data["changes"] == [] and data["own"] == 0
    type_in(world, win, world.nid, "# 회의\n- [ ] 자료\n- [ ] 예약")
    ok(world, win, "append", id=mine["id"], text="- [ ] 둘")
    data = ok(world, win, "changes", since=since)
    assert rows(data) == [("changed", "회의", [
        ("+", "# 회의"), ("+", "- [ ] 자료"), ("+", "- [ ] 예약")])]
    assert data["changes"][0]["by"] == [HOST] and data["own"] == 1
    # 다음에 물을 때를 그대로 쓰면 같은 것을 다시 알리지 않는다.
    assert ok(world, win, "changes", since=data["next_since"])["changes"] == []
    type_in(world, win, world.nid, "# 회의\n- [x] 자료\n- [ ] 예약")
    again = ok(world, win, "changes", since=data["next_since"])
    assert rows(again) == [("changed", "회의", [("ticked", "- [x] 자료")])]
    # 사람과 에이전트가 함께 고친 메모는 사람이 고치기 전과 견준다.
    type_in(world, win, mine["id"], "# 내가 만든 메모\n- [x] 하나\n- [ ] 둘")
    both = ok(world, win, "changes", since=again["next_since"])
    assert rows(both) == [("changed", "내가 만든 메모", [("ticked", "- [x] 하나")])]
    # 다른 이름의 에이전트가 물으면 이 에이전트가 만든 것도 바뀐 것이다.
    replies = []
    win._agent.handle({"v": 1, "cmd": "changes", "args": {"since": since}, "agent": "codex"},
                      replies.append)
    assert world.wait(lambda: bool(replies), 5)
    assert {c["title"]: c["by"] for c in replies[0]["data"]["changes"]} == {
        "회의": [HOST], "내가 만든 메모": [f"{HOST} (AI: claude)", HOST]}


def test_reverted_and_restyled_notes_are_only_counted(world, clock):
    win = world.win
    type_in(world, win, world.nid, "# 장보기\n- [ ] 우유\n- [ ] 빵")
    since = clock()
    type_in(world, win, world.nid, "# 장보기\n- [x] 우유\n- [ ] 빵")
    type_in(world, win, world.nid, "# 장보기\n- [ ] 우유\n- [ ] 빵")
    data = ok(world, win, "changes", since=since)
    assert data["changes"] == [] and data["minor"] == 1
    type_in(world, win, world.nid, "# [장보기]{color=red}\n- [ ] 빵\n- [ ] **우유**")
    reply = ask(world, win, "changes", since=since)
    assert reply["data"]["changes"] == [] and reply["data"]["minor"] == 1
    assert "no note changed" in reply["text"] and "no change in words or ticks" in reply["text"]


def test_new_trashed_and_restored_notes(world, clock):
    win = world.win
    type_in(world, win, world.nid, "# 오래된 메모\n내용")
    since = clock()
    before = set(win._notes)
    world.client.create_note("#FFE066", 300, 300)
    assert world.wait(lambda: set(win._notes) - before)
    new = (set(win._notes) - before).pop()
    assert ok(world, win, "changes", since=since)["changes"] == []      # 아직 빈 메모
    type_in(world, win, new, "# 새 메모\n첫 줄\n둘째 줄\n셋째 줄\n넷째 줄")
    data = ok(world, win, "changes", since=since)
    assert rows(data) == [("new", "새 메모", [("+", "첫 줄"), ("+", "둘째 줄"), ("+", "셋째 줄")])]
    assert data["changes"][0]["more"] == 1
    # 생겼다가 버려진 메모는 알리지 않고, 있던 메모를 버린 것은 알린다.
    world.client.delete_note(new)
    world.client.delete_note(world.nid)
    assert world.wait(lambda: not win._notes, 5)
    data = ok(world, win, "changes", since=since)
    assert rows(data) == [("trashed", "오래된 메모", [])] and data["changes"][0]["by"] == [HOST]
    later = data["next_since"]
    world.client.restore_note(world.nid)
    assert world.wait(lambda: world.nid in win._notes, 5)
    assert rows(ok(world, win, "changes", since=later)) == [
        ("restored", "오래된 메모", [("+", "내용")])]
    # 이 에이전트가 버린 것은 세기만 한다.
    later = clock()
    ok(world, win, "trash", ids=[world.nid])
    data = ok(world, win, "changes", since=later)
    assert data["changes"] == [] and data["own"] == 1


def test_an_edit_that_goes_on_is_listed_when_it_ends(world, clock):
    win = world.win
    since = clock()
    note = world.edit(win)
    note._text.setHtml(html("# 쓰는 중\n아직"))
    note._autosave_while_editing()
    data = ok(world, win, "changes", since=since)
    assert data["changes"] == [] and data["being_edited"] == 1
    note._commit_and_release()
    assert world.wait(lambda: not win._locks.get(world.nid), 3)
    assert rows(ok(world, win, "changes", since=data["next_since"])) == [
        ("changed", "쓰는 중", [("+", "# 쓰는 중"), ("+", "아직")])]


def test_folder_limit_and_wrong_time(world, clock):
    win = world.win
    since = clock()
    work = ok(world, win, "folder-new", name="업무")["folder"]
    type_in(world, win, world.nid, "# 하나")
    other = make(world, win, "# 둘", folder=work)
    type_in(world, win, other["id"], "# 둘\n사람이 더함")
    assert [c["title"] for c in ok(world, win, "changes", since=since, folder="업무")[
        "changes"]] == ["둘"]
    reply = ask(world, win, "changes", since=since, limit=1)
    assert len(reply["data"]["changes"]) == 1 and reply["data"]["total"] == 2
    assert "(1 more; use --limit)" in reply["text"]
    assert fail(world, win, "changes", since="곧") == ("bad_time", 2)
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    assert fail(world, win, "changes", since=tomorrow) == ("bad_time", 2)


def test_a_joined_pc_asks_the_sharing_pc(world, clock):
    allow(world.win, shared="none")
    guest = world.guest()
    allow(guest)
    guest._now = datetime.now
    since = clock()
    type_in(world, world.win, world.nid, "# 모두의 메모\n공유한 글")
    assert world.wait(lambda: "공유한 글" in guest._notes[world.nid]["content"], 5)
    data = ok(world, guest, "changes", since=since)         # 공유 메모는 기본으로 막혀 있다
    assert data["changes"] == [] and data["not_listed"] == 1
    allow(world.win, shared="read")
    world.win._now = datetime.now
    assert world.wait(lambda: guest._agent.shared_level() == "read", 5)
    data = ok(world, guest, "changes", since=since)
    assert rows(data)[0][:2] == ("changed", "모두의 메모") and data["trust"]


def test_my_own_edit_between_two_edits_of_others_is_not_listed(world, clock):
    win = world.win
    type_in(world, win, world.nid, "# 할 일\n- [ ] 하나\n- [ ] 둘")
    since = clock()
    type_in(world, win, world.nid, "# 할 일\n- [ ] 하나\n- [ ] 둘\n- [ ] 사람 셋")
    ok(world, win, "check", id=world.nid, match="하나")
    ok(world, win, "append", id=world.nid, text="- [ ] 내가 넷")
    note = world.edit(win)
    note._text.setHtml(html(
        "# 할 일\n- [x] 하나\n- [ ] 둘\n- [ ] 사람 셋, 다섯\n- [ ] 내가 넷"))
    note._commit_and_release()
    assert world.wait(lambda: not win._locks.get(world.nid), 3)
    found = ok(world, win, "changes", since=since)["changes"]
    assert rows(dict(changes=found)) == [("changed", "할 일", [("+", "- [ ] 사람 셋, 다섯")])]
