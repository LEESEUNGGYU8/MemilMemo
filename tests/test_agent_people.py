"""AI 에이전트가 사람을 부르고, 이력에서 지난 글로 되돌리는 일."""
# ruff: noqa: F811
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app import reminders as rm  # noqa: E402
from app.agent import markup, notation  # noqa: E402
from app.agent.common import describe_rule, parse_when  # noqa: E402
from app.agent.mcp import client_name  # noqa: E402
from tests.test_agent_bridge import (  # noqa: E402,F401
    NOW, allow, ask, body, fail, make, ok, qapp, world)
from tests.test_agent_text import stored  # noqa: E402
from tests.two_pcs import GUEST, HOST  # noqa: E402


def shared_world(world):
    """모두가 보는 메모까지 고칠 수 있는 공유 PC 와 참여한 PC 하나."""
    guest = world.guest()
    allow(world.win, shared="write")
    world.called = []
    guest._client.mentioned.connect(lambda note, by, _at: world.called.append((note, by)))
    return guest


# ── @이름 ──

def test_calling_someone_says_who_was_notified(world):
    guest = shared_world(world)
    win = world.win
    status = ask(world, win, "status")
    assert status["data"]["people"] == [{"name": GUEST, "connected": True}]
    assert f"{GUEST} (connected)" in status["text"]
    reply = ask(world, win, "new", text=f"# 견적\n@{GUEST} 확인하세요", shared=True)
    nid = reply["data"]["id"]
    assert reply["data"]["mentions"] == {"notified": [GUEST], "later": [], "not_notified": []}
    assert f"mentions: notified {GUEST}" in reply["text"]
    assert world.wait(lambda: world.called == [(nid, HOST)], 3)
    # 이미 있던 이름은 다시 부르지 않고, 답에도 적지 않는다.
    assert "mentions" not in ok(world, win, "append", id=nid, text="다른 줄")
    # 줄인 답에도 적는다.
    reply = ask(world, win, "append", id=nid, text=f"@{GUEST}님 다시", full=False)
    assert reply["data"]["mentions"]["notified"] == [GUEST] and "mentions:" in reply["text"]
    assert world.wait(lambda: len(world.called) == 2, 3)
    # 나간 사람은 다음에 접속할 때 전한다.
    guest._client.stop()
    assert world.wait(lambda: GUEST not in win._users, 5)
    reply = ask(world, win, "append", id=nid, text=f"@{GUEST} 나중에")
    assert reply["data"]["mentions"]["later"] == [GUEST]
    assert "on their next connection" in reply["text"]
    assert [m["note_id"] for m in world.repo.take_mentions(GUEST)] == [nid]


def test_when_nobody_is_notified_the_answer_says_why(world):
    shared_world(world)
    win = world.win
    # 나만 보는 메모.
    private = make(world, win, f"@{GUEST} 내용 확인", full=True)
    assert private["mentions"]["not_notified"] == [GUEST]
    assert "only the user" in private["mentions"]["why"]
    # 없는 이름, 사용자 자신. 메일 주소와 링크 안의 것은 부른 것이 아니다.
    data = ok(world, win, "new", shared=True,
              text=f"@없는사람 @{HOST} a@b.co https://example.com/@name")
    assert data["mentions"] == {"notified": [], "later": [], "not_notified": [HOST, "없는사람"]}
    assert "mentions" not in ok(world, win, "new", shared=True, text="a@b.co 로 보내기")
    # 그 메모를 모두에게 보이게 해도 그동안 적은 이름은 알리지 않는다. 그렇다고 알린다.
    data = ok(world, win, "privacy", id=private["id"], scope="shared")
    assert data["mentions"]["not_notified"] == [GUEST]
    world.wait(lambda: False, 0.4)
    assert world.called == []
    # 사본도 부르지 않는다.
    assert "mentions" not in ok(world, win, "duplicate", id=private["id"])


def test_solo_mode_has_nobody_to_call(world):
    win = world.win
    win._solo = True
    allow(win)
    win._apply_agent_settings()
    data = ask(world, win, "status")["data"]
    assert data["people"] == []
    note = make(world, win, "@누구 확인")
    assert "solo mode" in note["mentions"]["why"]


def test_a_reminder_for_an_unknown_person_is_refused(world):
    shared_world(world)
    win = world.win
    reply = ask(world, win, "remind", id=world.nid, when=["15:00"], audience="없는사람")
    assert reply["error"]["code"] == "not_found" and GUEST in reply["error"]["next"]
    data = ok(world, win, "remind", id=world.nid, when=["15:00"], audience=f"@{GUEST}")
    assert data["reminder"]["for"] == [GUEST] or GUEST in str(data["reminder"])


def test_who_read_the_users_notice(world):
    guest = shared_world(world)
    win = world.win
    ok(world, win, "append", id=world.nid, text="공지 내용")
    ok(world, win, "notice", id=world.nid)
    reply = ask(world, win, "read", id=world.nid)
    assert reply["data"]["notice_read"] == {"read": [], "not_yet": [GUEST]}
    assert f"read by 0 of 1 (not yet: {GUEST})" in reply["text"]
    # 남이 올린 공지는 읽은 사람을 알 수 없다.
    allow(guest)
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    assert "notice_read" not in ok(world, guest, "read", id=world.nid)


# ── 매월 반복 ──

@pytest.mark.parametrize("by,value,said", [
    ("date", rm.BY_DATE, "monthly 09:00 from 2027-01-12"),
    ("weekday", rm.BY_NTH, "monthly on the 2nd tue 09:00"),
    ("last", rm.BY_LAST, "monthly on the last day 09:00"),
], ids=["date", "weekday", "last"])
def test_monthly_kinds(by, value, said):
    rule = parse_when(["2027-01-12", "09:00"], NOW, repeat="monthly", by=by)
    assert rule.monthly == value and describe_rule(rule).startswith(said)


def test_monthly_kind_needs_monthly(world):
    nid = make(world, world.win, "월세")["id"]
    assert fail(world, world.win, "remind", id=nid, when=["09:00"], by="last") == ("usage", 2)
    data = ok(world, world.win, "remind", id=nid, when=["2026-12-31", "09:00"],
              repeat="monthly", by="last")
    assert data["reminder"]["next"] == "2026-12-31 09:00"
    assert world.win._local.state.reminders[nid]["rule"]["monthly"] == rm.BY_LAST


# ── 글머리 ──

def test_bullet_kinds_survive_a_rewrite(world):
    win = world.win
    lines = ["- 네모", "• 원", "→ 화살표", "    ⓘ 정보", "본문의 → 는 글자"]
    note = make(world, win, "\n".join(lines))
    assert body(note) == lines
    data = ok(world, win, "set", id=note["id"], line="3", text="→ 고친 화살표",
              if_version=note["version"])
    assert body(data)[2] == "→ 고친 화살표"
    content = win._notes[note["id"]]["content"]
    for name in ("square", "circle", "arrow", "info"):
        assert content.count(f"x-sticky-bullet:{name}") == 1
    # 표시가 아니라 글자로 적은 것은 글자로 남는다.
    plain = make(world, win, "\\→ 글자")
    assert "x-sticky-bullet" not in win._notes[plain["id"]]["content"]
    assert body(plain) == ["\\→ 글자"]


@pytest.mark.parametrize("sign", ["-", *markup.BULLET_SIGNS], ids=["square", "dot", "arrow", "info"])
def test_bullets_read_back_from_html(qapp, sign):
    assert [line.text for line in notation.lines_of(stored(f"{sign} 글"))] == [f"{sign} 글"]


# ── 지난 글 ──

def test_history_text_and_revert(world):
    win = world.win
    note = make(world, win, "처음 글")
    nid = note["id"]
    ok(world, win, "append", id=nid, text="둘째 줄")
    version = ok(world, win, "write", id=nid, text="모두 바뀐 글",
                 if_version=win._notes[nid]["version"])["version"]
    entries = ok(world, win, "history", id=nid)["history"]
    wanted = None
    for entry in entries:
        shown = ok(world, win, "history", id=nid, entry=entry["id"])
        if body(shown) == ["처음 글", "둘째 줄"]:
            wanted = entry["id"]
    assert wanted
    assert fail(world, win, "history", id=nid, entry=999999)[0] == "not_found"
    # 읽은 판을 함께 말해야 하고, 바뀌었으면 거절한다.
    assert not ask(world, win, "revert", id=nid, entry=wanted)["ok"]
    assert fail(world, win, "revert", id=nid, entry=wanted,
                if_version=version - 1)[0] == "version_changed"
    dry = ask(world, win, "revert", id=nid, entry=wanted, if_version=version, dry_run=True)
    assert dry["ok"] and win._notes[nid]["version"] == version
    data = ok(world, win, "revert", id=nid, entry=wanted, if_version=version)
    assert body(data) == ["처음 글", "둘째 줄"]
    assert ok(world, win, "undo")["changed"]
    assert body(ok(world, win, "read", id=nid)) == ["모두 바뀐 글"]


def test_revert_across_checkboxes_and_bullets(world):
    """체크 상자와 글머리표는 본문에서 그림이지만 메모에 넣은 그림이 아니다."""
    shared_world(world)
    win = world.win
    for first, second in (("- [ ] 하나\n• 점", "글"), ("글", "- [x] 하나\n→ 화살")):
        nid = ok(world, win, "new", text=first, shared=True)["id"]
        ok(world, win, "write", id=nid, text=second, if_version=win._notes[nid]["version"])
        entry = next(e["id"] for e in ok(world, win, "history", id=nid)["history"]
                     if body(ok(world, win, "history", id=nid, entry=e["id"]))
                     == first.split("\n"))
        data = ok(world, win, "revert", id=nid, entry=entry,
                  if_version=win._notes[nid]["version"])
        assert body(data) == first.split("\n")


def test_revert_does_not_show_a_removed_picture_again(world, tmp_path):
    from PySide6.QtGui import QColor, QImage
    shared_world(world)
    win = world.win
    picture = QImage(40, 30, QImage.Format_RGB32)
    picture.fill(QColor("#336699"))
    assert picture.save(str(tmp_path / "그림.png"))
    nid = make(world, win, "그림 메모")["id"]
    ok(world, win, "attach", id=nid, paths=[str(tmp_path / "그림.png")])
    held = ok(world, win, "read", id=nid)
    entry = next(e["id"] for e in ok(world, win, "history", id=nid)["history"]
                 if len(body(ok(world, win, "history", id=nid, entry=e["id"])))
                 == len(body(held)))
    line = next(i["n"] for i in held["body"] if "{image}" in i["text"])
    ok(world, win, "remove", id=nid, line=str(line), with_objects=True,
       if_version=win._notes[nid]["version"])
    ok(world, win, "privacy", id=nid, scope="shared")
    assert fail(world, win, "revert", id=nid, entry=entry,
                if_version=win._notes[nid]["version"])[0] == "not_allowed"


def test_revert_keeps_widgets_unless_told(world):
    win = world.win
    nid = make(world, win, "투표 전")["id"]
    ok(world, win, "widget-add", id=nid, kind="vote", title="점심", item=["김밥", "국수"])
    version = win._notes[nid]["version"]
    first = next(e["id"] for e in ok(world, win, "history", id=nid)["history"]
                 if body(ok(world, win, "history", id=nid, entry=e["id"])) == ["투표 전"])
    assert fail(world, win, "revert", id=nid, entry=first, if_version=version)[0] == "locked_line"
    data = ok(world, win, "revert", id=nid, entry=first, if_version=version, with_objects=True)
    assert body(data) == ["투표 전"]
    # 되돌리면 위젯이 돌아온다.
    assert ok(world, win, "undo")["changed"]
    assert any("widget" in line for line in body(ok(world, win, "read", id=nid)))


# ── 이력에 적는 이름 ──

@pytest.mark.parametrize("given,shown", [
    ("claude-ai", "Claude"), ("local-agent-mode-메밀메모", "Claude"),
    ("claude-code", "Claude Code"), ("Cursor", "Cursor"), (None, ""),
], ids=["desktop", "local", "code", "other", "none"])
def test_client_names(given, shown):
    assert client_name(given) == shown
