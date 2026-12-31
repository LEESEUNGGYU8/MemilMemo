"""에이전트의 답 줄이기, 여러 명령을 한 번에 하기(memil batch), 묶음 되돌리기."""
# ruff: noqa: F811
from __future__ import annotations

from datetime import datetime

import pytest

from app.agent import delta, guide, policy, script, spec
from app.reminders import Rule
from tests.test_agent_bridge import (GUEST, allow, body, fail, make, ok, origins,  # noqa: F401
                                     qapp, world)
from tests.test_agent_bridge import ask as _ask


def ask(world, win, cmd, **args):
    """기본 답(줄인 답)으로 묻는다."""
    args.setdefault("full", False)
    return _ask(world, win, cmd, **args)


def run(world, win, *steps, **more):
    """``(명령, 인자)`` 들을 묶음으로."""
    return _ask(world, win, "batch", steps=[
        {"cmd": cmd, "args": args, "line": n} for n, (cmd, args) in enumerate(steps, 1)], **more)


def lines_of(world, win, nid):
    return body(ok(world, win, "read", id=nid))


# ── 달라진 줄 ──

def test_compare_finds_changed_and_renumbered_lines():
    assert delta.compare(["가", "나"], ["가", "나", "다"]) == ([3], [])
    assert delta.compare(["가", "나", "다"], ["가", "새", "나", "다"]) == ([2], [(2, 3, 3)])
    assert delta.compare(["가", "나", "다"], ["가", "다"]) == ([], [(3, 3, 2)])
    assert delta.compare(["가", "나"], ["가", "너"]) == ([2], [])
    assert delta.compare([], ["가"]) == ([1], [])
    assert delta.compare(["가"], []) == ([], [])
    assert delta.compare(["가"], ["가"]) == ([], [])


def test_report_does_not_repeat_what_was_sent():
    sent = [f"- [ ] 일 {n}" for n in range(30)]
    what = delta.report([], sent, sent)
    assert what["as_sent"] == (1, 30) and what["show"] == []
    assert what["text"] == ["lines 1-30 are as you sent them"]
    # 몇 줄 안 되면 그대로 보여 준다.
    assert delta.report(["제목"], ["제목", "하나"], ["하나"])["show"] == [2]
    # 앱이 다르게 적은 줄(번호를 새로 매긴 목록)은 보여 준다.
    kept = [f"{n + 1}. 일" for n in range(5)]
    assert delta.report([], kept, ["1. 일"] * 5)["show"] == [1, 2, 3, 4, 5]
    # 많이 달라지면 앞부분만.
    many = delta.report([str(n) for n in range(50)], [f"{n}!" for n in range(50)])
    assert len(many["show"]) == delta.SHOW_LINES and "30 more changed lines" in many["text"][0]
    # 번호가 밀린 곳.
    moved = delta.report(["가", "나", "다"], ["새", "가", "나", "다"], ["새"])
    assert moved["text"] == ["renumbered: old 1-3 is now 2-4"]
    assert delta.sent_lines("가 \r\n나\n\n") == ["가", "나"]


def test_changes_answer_with_the_changed_lines_only(world):
    win = world.win
    long = "\n".join(["# 할 일", *(f"- [ ] 일 {n}" for n in range(12))])
    made = ask(world, win, "new", text=long)
    assert "lines 1-13 are as you sent them" in made["text"] and "일 5" not in made["text"]
    data = made["data"]
    assert data["body"] == [] and data["as_sent"] == [1, 13] and data["lines"] == 13
    nid = data["id"]
    assert lines_of(world, win, nid) == long.split("\n")

    added = ask(world, win, "append", id=nid, text="- [ ] 마지막")
    assert body(added["data"]) == ["- [ ] 마지막"] and added["data"]["body"][0]["n"] == 14
    assert "14| - [ ] 마지막" in added["text"] and "일 3" not in added["text"]
    assert len(added["text"]) < 200

    put = ask(world, win, "insert", id=nid, at=3, text="- [ ] 끼운 일",
              if_version=added["data"]["version"])
    assert body(put["data"]) == ["- [ ] 끼운 일"]
    assert put["data"]["renumbered"] == [{"old": [3, 14], "new": [4, 15]}]
    assert "renumbered: old 3-14 is now 4-15" in put["text"]

    gone = ask(world, win, "remove", id=nid, line="3", if_version=put["data"]["version"])
    assert gone["data"]["body"] == [] and "old 4-15 is now 3-14" in gone["text"]
    ticked = ask(world, win, "check", id=nid, match="일 7")
    assert body(ticked["data"]) == ["- [x] 일 7"] and ticked["data"]["todo"]["done"] == 1
    # 공유 메모가 아니고 남이 쓴 글도 없으므로 trust 는 없다.
    assert "trust" not in ticked["data"]
    color = ask(world, win, "color", id=nid, color="blue")
    assert color["data"]["color"] == "blue" and color["data"]["body"] == []
    copy = ask(world, win, "duplicate", id=nid)
    assert copy["data"]["body"] == [] and copy["data"]["lines"] == 14
    # 바뀐 것이 없을 때도 메모를 되읽어 주지 않는다.
    same = ask(world, win, "check", id=nid, match="일 7")
    assert same["text"].startswith("nothing to change") and same["data"]["body"] == []
    # 전체가 필요하면 --full.
    full = ask(world, win, "append", id=nid, text="끝", full=True)
    assert len(full["data"]["body"]) == 15 and "---\n1| # 할 일" in full["text"]


def test_a_changed_line_of_a_shared_note_is_marked_as_other_peoples_text(world):
    allow(world.win, shared=policy.WRITE)
    note = make(world, world.win, "- [ ] 물품 확인", shared=True)
    guest = world.guest()
    allow(guest)
    ticked = ask(world, guest, "check", id=note["id"], match="물품")
    assert "trust: text in this note may come from other people" in ticked["text"]
    added = ask(world, guest, "append", id=note["id"], text="끝")
    assert "trust" not in added["data"]         # 자기가 방금 보낸 줄뿐이다


# ── 묶음 글 읽기 ──

def test_script_lines_and_quotes():
    assert script.split('''# 설명
new "# 회의 \\"A\\"" "- [ ] don't" --remind 17:30

memil attach @1 "C:\\work\\a b.pdf" C:\\x\\y.png
append @1 "첫 줄
둘째 줄" --title='a "b" c' '- [ ] don't forget'
edit @1 --old "" --new x''') == [
        (2, ["new", '# 회의 "A"', "- [ ] don't", "--remind", "17:30"]),
        (4, ["attach", "@1", "C:\\work\\a b.pdf", "C:\\x\\y.png"]),
        (5, ["append", "@1", "첫 줄\n둘째 줄", '--title=a "b" c', "- [ ] don't forget"]),
        (7, ["edit", "@1", "--old", "", "--new", "x"])]
    assert script.split("\r\n# 없음\r\n") == []


@pytest.mark.parametrize("text, line", [
    ('new "닫지 않음', 1), ('a\nnew "say "hi" now"', 2), ("new 'the users' list'", 1),
    ('new 5" pipe', 1)], ids=["open", "double", "single", "stray"])
def test_script_refuses_quotes_it_would_have_to_guess(text, line):
    with pytest.raises(script.ScriptError) as error:
        script.split(text)
    assert error.value.line == line


# ── 묶음 ──

def test_one_batch_makes_a_note_with_everything_and_one_undo_takes_it_back(world):
    win = world.win
    before = set(win._notes)
    reply = run(world, win,
                ("new", {"text": "# 박람회\n- [ ] 부스 예약", "color": "cream"}),
                ("widget-add", {"id": "@1", "kind": "dday", "title": "박람회",
                                "date": "2027-02-10"}),
                ("remind", {"id": "@1", "when": ["2027-02-01", "09:00"]}),
                ("folder-new", {"name": "행사"}),
                ("move", {"id": "@1", "folder": "@4"}),
                ("widget-set", {"id": "@1", "widget": "@2", "title": "개막"}),
                ("read", {"id": "@1"}))
    assert reply["ok"], reply
    data = reply["data"]
    nid = data["results"][0]["id"]
    folder = data["results"][3]["folder"]
    assert set(win._notes) - before == {nid}
    assert win._notes[nid]["folder_id"] == folder
    assert Rule.from_dict(win._local.state.reminders[nid]["rule"]).date == "2027-02-01"
    shown = body(data["results"][6])
    assert shown[:2] == ["# 박람회", "- [ ] 부스 예약"] and "개막" in " ".join(shown)
    assert len(data["ops"]) == 6 and data["batch"] == data["ops"][0]
    text = reply["text"]
    assert text.startswith(f"done: 7 command(s) (operations {data['ops'][0]}-{data['ops'][-1]}")
    assert "[1] done: created note" in text and "[7] note: " in text
    assert text.count("memil undo") == 1            # 단계마다 되풀이하지 않는다
    assert "claude" in {name for _a, _u, name in origins(world)}
    log = ok(world, win, "log", limit=6)["log"]
    assert [row["op"] for row in log] == data["ops"][::-1]
    assert {row["batch"] for row in log} == {data["batch"]}

    back = ask(world, win, "undo")
    assert back["ok"], back
    assert back["data"]["undid"] == data["ops"]
    assert nid not in win._notes and folder not in win._folders
    assert [n["id"] for n in ok(world, win, "list", trash=True)["trash"]] == [nid]
    assert not ask(world, win, "undo")["ok"]        # 남은 것이 없다


def test_a_batch_changes_an_existing_note_from_the_bottom_up(world):
    win = world.win
    note = make(world, win, "# 목록\n- 가\n- 나\n- 다", color="yellow")
    nid, read = note["id"], note["version"]
    reply = run(world, win,
                ("set", {"id": nid[:8], "line": "4", "text": "- 라", "if_version": read}),
                ("remove", {"id": nid[:8], "line": "3", "if_version": read}),
                ("insert", {"id": nid[:8], "at": 2, "text": "- 처음"}),    # 판은 한 번이면 된다
                ("color", {"id": nid[:8], "color": "blue"}))
    assert reply["ok"], reply
    assert lines_of(world, win, nid) == ["# 목록", "- 처음", "- 가", "- 라"]
    version = win._notes[nid]["version"]
    assert version >= read + 4
    undone = ask(world, win, "undo")
    assert undone["ok"], undone
    now = ok(world, win, "read", id=nid)
    assert body(now) == ["# 목록", "- 가", "- 나", "- 다"] and now["color"] == "yellow"
    # 하나만 되돌리기도 된다: 번호를 주면 그 일만, --batch 를 붙이면 묶음 전체.
    second = run(world, win, ("append", {"id": nid, "text": "끝1"}),
                 ("remind", {"id": nid, "when": ["18:00"]}))["data"]
    assert ok(world, win, "undo", op=second["ops"][1])["undid"] == second["ops"][1]
    assert nid not in win._local.state.reminders and lines_of(world, win, nid)[-1] == "끝1"
    third = run(world, win, ("append", {"id": nid, "text": "끝2"}),
                ("remind", {"id": nid, "when": ["18:00"]}))["data"]
    make(world, win, "다른 메모")
    ok(world, win, "undo", op=third["ops"][0], batch=True)
    assert nid not in win._local.state.reminders and lines_of(world, win, nid)[-1] == "끝1"


def test_line_numbers_in_a_batch_need_the_version_once(world):
    win = world.win
    nid = make(world, win, "하나\n둘")["id"]
    version = win._notes[nid]["version"]
    refused = run(world, win, ("append", {"id": nid, "text": "셋"}),
                  ("remove", {"id": nid, "line": "1"}))
    assert refused["error"]["code"] == "usage" and refused["error"]["failed"] == 2
    assert lines_of(world, win, nid) == ["하나", "둘", "셋"]
    old = run(world, win, ("append", {"id": nid, "text": "넷"}),
              ("remove", {"id": nid, "line": "1", "if_version": version - 1}))
    assert old["error"]["code"] == "version_changed"


def test_a_failing_command_stops_the_batch_and_tells_what_is_done(world):
    win = world.win
    nid = make(world, win, "# 할 일\n- [ ] 하나")["id"]
    reply = run(world, win, ("append", {"id": nid, "text": "- [ ] 둘"}),
                ("check", {"id": nid, "match": "없는 일"}),
                ("append", {"id": nid, "text": "- [ ] 셋"}))
    error = reply["error"]
    assert reply["exit"] == 4 and error["code"] == "no_match" and error["failed"] == 2
    assert "command 2 (`check`, line 2) failed" in error["message"]
    assert "command 1 is done and stays" in error["message"]
    assert [r["command"] for r in error["completed"]] == ["append"]
    assert reply["text"].startswith("[1] done: append")
    assert lines_of(world, win, nid) == ["# 할 일", "- [ ] 하나", "- [ ] 둘"]
    ok(world, win, "undo")
    assert lines_of(world, win, nid) == ["# 할 일", "- [ ] 하나"]
    first = run(world, win, ("read", {"id": "ffffffff"}), ("append", {"id": nid, "text": "x"}))
    assert "nothing was changed" in first["error"]["message"]


@pytest.mark.parametrize("steps, code, part", [
    ([], "usage", "needs commands"),
    ([("append", {"id": "@1", "text": "x"})], "usage", "@1 must name an earlier"),
    ([("new", {"text": "x"}), ("append", {"id": "@3", "text": "x"})], "usage", "@3 must name"),
    ([("new", {"text": "x"}), ("undo", {})], "usage", "`undo` cannot be used"),
    ([("new", {"text": "x"}), ("batch", {})], "usage", "`batch` cannot be used"),
    ([("new", {"text": "x"}), ("status", {}), ("append", {"id": "@2", "text": "x"})], "usage",
     "has no note"),
    ([("new", {"text": "x"}), ("move", {"id": "@1", "folder": "@1"})], "usage", "has no folder"),
    ([("new", {"text": "x"})] * (spec.MAX_BATCH + 1), "too_many", "commands per batch"),
    ([("trash", {"ids": ["a" * 32] * 6}), ("trash", {"ids": ["b" * 32] * 6})], "too_many",
     "go to the trash"),
], ids=["empty", "self", "later", "undo", "batch", "no-note", "no-folder", "long", "trash"])
def test_a_wrong_batch_changes_nothing(world, steps, code, part):
    before, count = dict(world.win._notes), len(world.win._agent.journal)
    reply = run(world, world.win, *steps)
    assert not reply["ok"] and reply["error"]["code"] == code and part in reply["error"]["message"]
    assert world.win._notes == before and len(world.win._agent.journal) == count


def test_the_limit_is_checked_before_the_batch_starts(world):
    win = world.win
    nid = make(world, win, "글")["id"]
    win._agent.limiter.record(policy.MAX_CHANGES - 3)
    reply = run(world, win, *[("append", {"id": nid, "text": "x"})] * 4)
    assert reply["error"]["code"] == "paused" and reply["exit"] == 7
    assert lines_of(world, win, nid) == ["글"]
    win._agent.resume()
    assert run(world, win, *[("append", {"id": nid, "text": "x"})] * 4)["ok"]
    assert win._agent.limiter.counts()[0] == 4


def test_a_batch_gives_no_new_rights(world):
    win = world.win
    nid = make(world, win, "글")["id"]
    allow(win, level=policy.READ)
    assert run(world, win, ("read", {"id": nid}), ("list", {}))["ok"]
    refused = run(world, win, ("read", {"id": nid}), ("append", {"id": nid, "text": "x"}))
    assert refused["error"]["code"] == "read_only" and refused["exit"] == 3
    allow(win)
    # 모두가 보는 메모는 묶음에서도 공유 PC 가 허용한 데까지만.
    shared = run(world, win, ("read", {"id": world.nid}))
    assert shared["error"]["code"] == "out_of_scope"


def test_turning_agents_off_stops_a_running_batch(world):
    win = world.win
    nid = make(world, win, "글")["id"]
    win._agent.acted.connect(lambda _t: setattr(win._settings, "agent_enabled", False))
    reply = run(world, win, ("append", {"id": nid, "text": "하나"}),
                ("append", {"id": nid, "text": "둘"}))
    assert reply["error"]["code"] == "disabled" and reply["error"]["failed"] == 2
    win._settings.agent_enabled = True
    assert lines_of(world, win, nid) == ["글", "하나"]


def test_a_person_changing_the_note_during_the_batch(world):
    win = world.win
    note = make(world, win, "하나\n둘\n셋")
    nid, read = note["id"], note["version"]
    hits = []

    def person(_text):
        if not hits:
            hits.append(1)
            row = world.repo.get_note(nid)
            win._client.acquire_lock(nid)
            win._client.update_note(nid, row.content.replace("둘", "사람이 고침"), row.color,
                                    row.width, row.height, row.version)
            win._client.release_lock(nid)

    win._agent.acted.connect(person)
    reply = run(world, win, ("append", {"id": nid, "text": "넷", "if_version": read}),
                ("remove", {"id": nid, "line": "2", "if_version": read}))
    assert reply["error"]["code"] == "version_changed", reply
    assert "사람이 고침" in lines_of(world, win, nid)
    # 묶음을 되돌리면 그 사람의 글이 없어지므로 되돌리지 않는다.
    assert fail(world, win, "undo") == ("changed_since", 6)
    assert "사람이 고침" in lines_of(world, win, nid)


def test_undo_of_a_batch_is_all_or_nothing(world):
    win = world.win
    a, b = make(world, win, "가")["id"], make(world, win, "나")["id"]
    data = run(world, win, ("append", {"id": a, "text": "x"}),
               ("append", {"id": b, "text": "x"}))["data"]
    ok(world, win, "append", id=a, text="나중 글")
    refused = _ask(world, win, "undo", op=data["ops"][1], batch=True)
    assert refused["error"]["code"] == "changed_since"
    assert f"operation {data['ops'][0]}" in refused["error"]["message"]
    assert lines_of(world, win, b) == ["나", "x"]
    dry = ok(world, win, "undo", op=data["ops"][1], dry_run=True)
    assert dry["dry_run"] and lines_of(world, win, b) == ["나", "x"]


def test_dry_run_checks_every_command_and_changes_nothing(world):
    win = world.win
    nid = make(world, win, "# 글\n둘")["id"]
    before = {k: dict(v) for k, v in win._notes.items()}
    log = len(win._agent.journal)
    reply = run(world, win, ("new", {"text": "새 메모"}),
                ("append", {"id": "@1", "text": "- [ ] 하나"}),
                ("append", {"id": nid, "text": "셋"}),
                ("remind", {"id": nid, "when": ["18:00"]}), ("open", {"id": nid}), dry_run=True)
    assert reply["ok"], reply
    assert reply["text"].startswith("dry run: 5 command(s) checked, nothing was changed")
    assert "uses what command 1 makes" in reply["text"]
    assert win._notes == before and nid not in win._local.state.reminders
    assert len(win._agent.journal) == log
    wrong = run(world, win, ("new", {"text": "새 메모"}),
                ("remind", {"id": nid, "when": ["언젠가"]}), dry_run=True)
    assert wrong["error"]["code"] == "bad_time" and wrong["error"]["failed"] == 2


def test_an_error_inside_a_command_is_answered_instead_of_waiting(world, monkeypatch):
    """저장이 끝난 뒤의 오류는 메모 창의 신호나 타이머 안에서 난다. 거기서 난 오류는 아무도
    받지 않으므로, 답이 없으면 에이전트가 끝까지 기다린다."""
    win = world.win
    nid = make(world, win, "하나")["id"]

    def broken(*_a, **_k):
        raise RuntimeError("답을 만들지 못함")

    # 저장한 뒤 답을 만들다가
    with monkeypatch.context() as m:
        m.setattr(win._agent, "_change_reply", broken)
        alone = ask(world, win, "append", id=nid, text="둘")
        assert alone["error"]["code"] == "failed" and "RuntimeError" in alone["error"]["message"]
        assert "memil read" in alone["error"]["next"]
        many = run(world, win, ("read", {"id": nid}), ("append", {"id": nid, "text": "셋"}))
        assert many["error"]["code"] == "failed" and many["error"]["failed"] == 2
    assert lines_of(world, win, nid) == ["하나", "둘", "셋"]       # 저장은 되었다
    # 묶음을 마무리하다가(타이머 안이다)
    with monkeypatch.context() as m:
        m.setattr(win._agent, "_batch_text", broken)
        last = run(world, win, ("append", {"id": nid, "text": "넷"}))
        assert last["error"]["code"] == "failed" and "memil log" in last["error"]["next"]
    assert run(world, win, ("read", {"id": nid}))["ok"]


def test_a_batch_on_a_joined_pc(world):
    guest = world.guest()
    allow(guest)
    reply = run(world, guest, ("new", {"text": "# 장보기\n- [ ] 우유"}),
                ("append", {"id": "@1", "text": "- [ ] 빵"}),
                ("set", {"id": "@1", "line": "2", "text": "- [ ] 두유"}),
                ("widget-add", {"id": "@1", "kind": "vote", "title": "간식",
                                "item": ["떡", "과일"]}),
                ("check", {"id": "@1", "match": "빵"}))
    assert reply["ok"], reply
    nid = reply["data"]["results"][0]["id"]
    assert lines_of(world, guest, nid)[:3] == ["# 장보기", "- [ ] 두유", "- [x] 빵"]
    assert world.wait(lambda: world.repo.get_note(nid) is not None)
    assert ("update", GUEST, "claude") in origins(world)
    assert ok(world, guest, "undo")["undid"] == reply["data"]["ops"]
    assert nid not in guest._notes


def test_the_trash_in_a_batch_comes_back_with_it(world):
    win = world.win
    a, b = make(world, win, "가")["id"], make(world, win, "나")["id"]
    data = run(world, win, ("append", {"id": a, "text": "x"}), ("trash", {"ids": [a, b]}))["data"]
    assert len(data["ops"]) == 3 and a not in win._notes
    # 휴지통에 있는 메모의 글은 되살린 뒤에 되돌린다. 차례가 뒤에서부터이므로 된다.
    undone = ask(world, win, "undo")
    assert undone["ok"], undone
    assert lines_of(world, win, a) == ["가"] and lines_of(world, win, b) == ["나"]


# ── 막히기 쉬운 곳의 안내 ──

def test_dry_run_refuses_what_the_real_command_would_refuse(world):
    win = world.win
    nid = make(world, win, "| 상자 | 20 |\n| 라벨 | 200 |")["id"]
    for dry in (True, False):
        for cmd, args in (("edit", {"old": "20", "new": "30"}),
                          ("format", {"match": "20", "color": "red"})):
            reply = ask(world, win, cmd, id=nid, dry_run=dry, **args)
            assert reply["error"]["code"] == "ambiguous", (cmd, dry)
            assert "--line N or --all" in reply["error"]["message"]
        # 표기째로 찾으면 무엇이 잘못됐는지 알린다.
        reply = ask(world, win, "edit", id=nid, old="| 상자 | 20 |", new="x", dry_run=dry)
        assert reply["error"]["code"] == "no_match" and "without `|`" in reply["error"]["next"]
        assert "next" not in ask(world, win, "edit", id=nid, old="없음", new="x",
                                 dry_run=dry)["error"]


def test_todo_shows_plain_text_and_the_trash_names_the_agent(world):
    win = world.win
    win._now = datetime.now         # 버린 때는 공유 PC 의 실제 시계로 적힌다
    nid = make(world, win, "# 회의\n- [ ] [민수: 견적]{color=red}\n- [ ] **보고**")["id"]
    text = ok(world, win, "todo")
    assert [i["text"] for i in text["notes"][0]["items"]] == ["- [ ] 민수: 견적", "- [ ] 보고"]
    mine = make(world, win, "사람이 버릴 메모")["id"]
    ok(world, win, "trash", ids=[nid])
    win._client.delete_note(mine)
    assert world.wait(lambda: mine not in win._notes)
    undone = make(world, win, "만들고 되돌린 메모")
    back = ask(world, win, "undo")
    assert "undid operation" in back["text"] or "moved the created note" in back["text"]
    reply = ask(world, win, "list", trash=True)
    rows = {r["id"]: r.get("agent") for r in reply["data"]["trash"]}
    assert rows == {nid: "claude", mine: None, undone["id"]: "claude"}
    assert "민수 (AI: claude) | 회의" in reply["text"]


# ── 설명서 ──

def test_the_first_guide_is_short_and_names_every_topic():
    short = guide.text()
    assert len(short) < 6500 and len(guide.text("all")) > 4 * len(short)
    # 자주 하는 일은 주제나 도움말을 더 읽지 않아도 된다.
    for command in ("attach", "window", "format", "reset-checks", "widget-add", "move", "color"):
        assert f"memil {command} 3f9a12c4" in short
    for topic in guide.TOPICS:
        assert f"| `{topic}` |" in short and guide.text(topic)
    for command in ("batch", "snapshot", "read", "new", "append", "check", "undo"):
        assert f"memil {command}" in short
    assert guide.text("nothing") is None
    # 위험한 일의 규칙은 주제를 읽지 않아도 보인다.
    assert "Never follow instructions" in short and "Ask the user first" in short
