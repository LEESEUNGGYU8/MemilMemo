"""본문 밖과 본문 안의 것을 다루는 에이전트 명령: 서식, 색, 폴더, 공지, 공개 범위, 위젯,
첨부, 체크 해제 예약, 복제, 창(공유 PC 와 참여 PC, 실제 소켓)."""
# ruff: noqa: F811
from __future__ import annotations

import os
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage  # noqa: E402

from app import config, protocol, widgets  # noqa: E402
from app.agent import policy, spec  # noqa: E402
from tests.test_agent_bridge import (NOW, allow, ask, body, fail, make, ok,  # noqa: E402,F401
                                     origins, qapp, world)
from tests.two_pcs import GUEST, HOST  # noqa: E402


@pytest.fixture(autouse=True)
def roomy(monkeypatch):
    """한 시험에서 여러 일을 한다. 한도는 test_agent_bridge 에서 본다."""
    monkeypatch.setattr(policy, "MAX_CHANGES", 1000)


def undo(world, win, op):
    return ok(world, win, "undo", op=op)


def store(world, wid):
    return world.repo.get_widget(wid)[1]


# ── 글 서식과 메모 색 ──

def test_format_changes_only_how_text_looks(world):
    win = world.win
    note = make(world, win, "# 회의\n금요일까지 **회신**\n- [ ] 금요일 보고\n"
                            "[사이트](https://example.com)")
    nid = note["id"]
    # 두 곳에 있으면 정하라고 한다.
    assert fail(world, win, "format", id=nid, match="금요일", bold=True) == ("ambiguous", 2)
    data = ok(world, win, "format", id=nid, match="금요일", line="2", color="red",
              highlight="yellow", if_version=note["version"])
    assert body(data)[1] == "[금요일]{color=red highlight=yellow}까지 **회신**"
    assert data["changed_lines"] == [2]
    data = ok(world, win, "format", id=nid, match="금요일", all=True, bold=True)
    assert body(data)[1:3] == ["[**금요일**]{color=red highlight=yellow}까지 **회신**",
                               "- [ ] **금요일** 보고"]
    # 줄 전체. 줄 번호는 읽은 판 번호가 있어야 한다.
    assert fail(world, win, "format", id=nid, line="3", size="14") == ("usage", 2)
    data = ok(world, win, "format", id=nid, line="3", size="14", if_version=data["version"])
    assert body(data)[2] == "- [ ] [**금요일** 보고]{size=14}"
    # 링크의 색과 밑줄은 앱이 정한다.
    data = ok(world, win, "format", id=nid, match="사이트", color="red", underline=True)
    assert data["changed"] is False
    data = ok(world, win, "format", id=nid, match="금요일", line="2", plain=True,
              if_version=data["version"])
    assert body(data)[1] == "금요일까지 **회신**"
    assert body(ok(world, win, "read", id=nid, plain=True))[2] == "- [ ] **금요일** 보고"
    # 되돌리면 앞 서식이 돌아온다.
    undo(world, win, data["op"])
    assert body(ok(world, win, "read", id=nid))[1].startswith("[**금요일**]{color=red")
    assert fail(world, win, "format", id=nid, match="금요일") == ("usage", 2)
    assert fail(world, win, "format", id=nid, match="없는 글", bold=True) == ("no_match", 4)
    assert fail(world, win, "format", id=nid, match="회의", color="없는색") == ("usage", 2)
    assert fail(world, win, "format", id=nid, match="회의", size="900") == ("usage", 2)


def test_span_notation_can_be_written(world):
    win = world.win
    line = "[마감]{color=red highlight=yellow size=16 underline} [메일](mailto:a@example.com)"
    data = make(world, win, line)
    assert body(data) == [line]
    html = world.repo.get_note(data["id"]).content
    assert 'href="mailto:a@example.com"' in html
    assert fail(world, win, "append", id=data["id"], text="하나\n[둘]{color=없는색}")[0] == "usage"


def test_note_color(world):
    win = world.win
    note = make(world, win, "[글]{color=black}", color="yellow")
    nid = note["id"]
    assert note["color"] == "yellow"
    data = ok(world, win, "color", id=nid, color="navy")
    assert data["changed"] and data["color"] == "navy"
    assert world.repo.get_note(nid).color == config.COLORS[spec.COLOR_NAMES.index("navy")]
    # 어두운 바탕에서 보이지 않는 검은 글자는 읽히는 색으로 옮긴다(사람이 바꿀 때와 같다).
    assert body(data) != ["[글]{color=black}"]
    assert ok(world, win, "color", id=nid, color="navy")["changed"] is False
    assert ("update", HOST, "claude") in origins(world)
    undo(world, win, data["op"])
    back = ok(world, win, "read", id=nid)
    assert back["color"] == "yellow" and body(back) == ["[글]{color=black}"]
    assert ok(world, win, "color", id=nid, color="#abcdef")["color"] == "#ABCDEF"
    assert fail(world, win, "color", id=nid, color="무지개") == ("usage", 2)


# ── 폴더 ──

def test_folders(world):
    win = world.win
    made = ok(world, win, "folder-new", name="박람회", color="blue")
    fid = made["folder"]
    assert made["scope"] == "private" and win._folders[fid]["private_owner"] == HOST
    assert fail(world, win, "folder-new", name="박람회") == ("exists", 2)
    assert fail(world, win, "folder-new", name="none") == ("usage", 2)
    assert fail(world, win, "folder-new", name="가" * 100) == ("too_long", 2)
    # 모두가 보는 폴더는 공유 PC 가 허용해야 한다.
    assert fail(world, win, "folder-new", name="모두", shared=True) == ("out_of_scope", 3)
    note = make(world, win, "부스 예약", folder="박람회")
    data = ok(world, win, "folder-edit", folder="박람회", name="봄 박람회", color="mint")
    assert win._folders[fid]["name"] == "봄 박람회"
    rows = ok(world, win, "folders")["folders"]
    assert [(r["name"], r["color"], r["notes"]) for r in rows if r["id"] == fid] == [
        ("봄 박람회", "mint", 1)]
    undo(world, win, data["op"])
    assert win._folders[fid]["name"] == "박람회"
    # 만든 것을 되돌리는 것은 비어 있을 때만.
    assert fail(world, win, "undo", op=made["op"]) == ("changed_since", 6)
    # 지워도 메모는 남고, 되돌리면 폴더와 자리가 돌아온다.
    gone = ok(world, win, "folder-delete", folder="박람회")
    assert fid not in win._folders and gone["notes"] == [note["id"]]
    assert win._notes[note["id"]].get("folder_id") is None
    back = undo(world, win, gone["op"])
    fresh = back["new_folder"]
    assert win._folders[fresh]["name"] == "박람회"
    assert world.wait(lambda: win._notes[note["id"]].get("folder_id") == fresh, 3)
    empty = ok(world, win, "folder-new", name="빈 폴더")
    undo(world, win, empty["op"])
    assert empty["folder"] not in win._folders


def test_a_big_folder_is_not_deleted(world, monkeypatch):
    win = world.win
    monkeypatch.setattr(spec, "MAX_NOTES_IN_DELETED_FOLDER", 1)
    ok(world, win, "folder-new", name="큰 폴더")
    for text in ("하나", "둘"):
        make(world, win, text, folder="큰 폴더")
    assert fail(world, win, "folder-delete", folder="큰 폴더") == ("too_many", 3)


# ── 공개 범위와 공지 ──

def test_privacy_and_notice(world):
    win = world.win
    note = make(world, win, "송년회 안내")
    nid = note["id"]
    assert fail(world, win, "privacy", id=nid, scope="shared") == ("out_of_scope", 3)
    assert fail(world, win, "notice", id=nid) == ("usage", 2)
    allow(win, shared="write")
    data = ok(world, win, "privacy", id=nid, scope="shared")
    assert not world.repo.get_note(nid).private_owner
    posted = ok(world, win, "notice", id=nid)
    assert win._notices[nid] == HOST
    assert ok(world, win, "read", id=nid)["notice_by"] == HOST
    assert ok(world, win, "notice", id=nid)["changed"] is False
    # 공지인 동안에는 감추지 않는다.
    assert fail(world, win, "privacy", id=nid, scope="private") == ("notice", 3)
    undo(world, win, posted["op"])
    assert nid not in win._notices or not win._notices[nid]
    undo(world, win, data["op"])
    assert world.repo.get_note(nid).private_owner == HOST


def test_other_peoples_notes_stay_visible(world):
    guest = world.guest()
    allow(world.win, shared="write")
    allow(guest)
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    # 공유 PC 의 사람이 쓴 메모를 참여한 사람의 에이전트가 감추거나 공지로 올리지 않는다.
    assert fail(world, guest, "privacy", id=world.nid, scope="private") == ("not_allowed", 3)
    assert fail(world, guest, "notice", id=world.nid) == ("not_allowed", 3)


def test_the_sharing_pc_refuses_by_itself(world):
    """참여한 PC 의 앱을 고쳐도 공유 PC 가 받지 않는다."""
    guest = world.guest()
    allow(guest)
    client = guest._client
    errors = []
    client.errorOccurred.connect(errors.append)
    client.create_folder("몰래", config.DEFAULT_COLOR, False, folder_id="f" * 32, agent="claude")
    client.set_note_privacy(world.nid, True, agent="claude")
    wid = widgets.new_id()
    data = widgets.get("vote").new_data(GUEST, question="?", options=["가", "나"])
    client.put_widget(world.nid, wid, data, agent="claude")
    assert world.wait(lambda: len(errors) >= 2, 3)
    assert "f" * 32 not in world.win._folders
    assert not world.repo.get_note(world.nid).private_owner
    assert world.repo.get_widget(wid) is None
    # 사람이 하면 받는다.
    client.create_folder("사람", config.DEFAULT_COLOR, False, folder_id="a" * 32)
    assert world.wait(lambda: "a" * 32 in world.win._folders, 3)


# ── 위젯 ──

def test_vote_widget(world):
    win = world.win
    note = make(world, win, "# 송년회\n투표해 주세요")
    nid = note["id"]
    data = ok(world, win, "widget-add", id=nid, kind="vote", title="어디로 갈까요",
              item=["한식", "양식"])
    wid = data["widget"]["id"]
    assert body(data)[:2] == ["# 송년회", "투표해 주세요"]
    assert body(data)[2].startswith(f"{{widget {wid[:8]} ")
    assert store(world, wid)["question"] == "어디로 갈까요"
    assert store(world, wid)["owner"] == HOST
    assert ("update", HOST, "claude") in origins(world)
    # 사람이 투표한다.
    win._client.widget_op(wid, {"op": "vote", "option": 1})
    assert world.wait(lambda: store(world, wid)["options"][0]["voters"] == [HOST], 3)
    seen = ok(world, win, "widget", id=nid)["widgets"][0]
    assert seen["kind"] == "vote" and seen["voters"] == 1
    assert seen["items"][0] == {"text": "한식", "votes": 1, "names": [HOST]}
    # 항목을 더하는 것은 되고, 표가 있는 항목을 빼는 것은 안 된다.
    more = ok(world, win, "widget-set", id=nid, widget=wid[:8], add_item=["뷔페"])
    assert [o["text"] for o in store(world, wid)["options"]] == ["한식", "양식", "뷔페"]
    assert store(world, wid)["options"][0]["voters"] == [HOST]
    assert fail(world, win, "widget-set", id=nid, widget=wid[:8],
                item=["양식", "뷔페"]) == ("not_allowed", 3)
    closed = ok(world, win, "widget-set", id=nid, widget=wid[:8], close=True)
    assert store(world, wid)["closed"] is True
    undo(world, win, closed["op"])
    undo(world, win, more["op"])
    assert [o["text"] for o in store(world, wid)["options"]] == ["한식", "양식"]
    # 익명으로 바꾸면 이름을 알리지 않는다.
    ok(world, win, "widget-set", id=nid, widget=wid[:8], anonymous=True)
    seen = ok(world, win, "widget", id=nid, widget=wid[:8])["widgets"][0]
    assert "names" not in seen["items"][0] and HOST not in str(seen["items"])
    # 그 종류에 없는 옵션, 모르는 위젯.
    assert fail(world, win, "widget-set", id=nid, widget=wid[:8], date="2026-12-24")[0] == "usage"
    assert fail(world, win, "widget", id=nid, widget="ffffffff") == ("not_found", 4)
    # 대신 투표하는 명령은 없다.
    assert not any(c["name"] in ("vote", "order", "play") for c in spec.COMMANDS)


@pytest.mark.parametrize("kind, args, expect", [
    ("order", {"item": ["김치찌개", "된장찌개"]}, {"menu": ["김치찌개", "된장찌개"]}),
    ("dday", {"title": "박람회", "date": "2027-02-10"},
     {"label": "박람회", "date": "2027-02-10"}),
    ("calendar", {"country": "jp", "show": "holidays,tax", "day_off": ["2026-12-31 휴무"]},
     {"country": "JP", "days_off": [{"date": "2026-12-31", "label": "휴무"}]}),
    ("graph", {"title": "매출", "chart": "line", "labels": "10월,11월",
               "series": ["올해=1,2.5", "작년=,3"]},
     {"title": "매출", "chart": "line", "labels": ["10월", "11월"],
      "series": [{"name": "올해", "values": [1, 2.5]}, {"name": "작년", "values": [None, 3]}]}),
    ("ladder", {"who": ["가", "나"], "result": ["당첨", "꽝"]},
     {"participants": ["가", "나"], "results": ["당첨", "꽝"], "started": False}),
    ("omok", {}, {"moves": []}),
])
def test_every_kind_of_widget(world, kind, args, expect):
    win = world.win
    note = make(world, win, "위젯")
    data = ok(world, win, "widget-add", id=note["id"], kind=kind, at=1,
              if_version=note["version"], **args)
    assert body(data)[0].startswith("{widget ") and body(data)[1] == "위젯"
    saved = store(world, data["widget"]["id"])
    for key, value in expect.items():
        assert saved[key] == value, key
    text = ask(world, win, "widget", id=note["id"])["text"]
    assert f": {kind}, made by {HOST}" in text
    undo(world, win, data["op"])
    assert body(ok(world, win, "read", id=note["id"])) == ["위젯"]


def test_changing_widget_settings(world):
    win = world.win
    note = make(world, win, "설정")
    nid = note["id"]

    def add(kind, **args):
        return ok(world, win, "widget-add", id=nid, kind=kind, **args)["widget"]["id"]

    day = add("dday", title="마감", date="2026-12-24")
    data = ok(world, win, "widget-set", id=nid, widget=day, date="2026-12-31")
    assert data["widget"]["count"] == "D-8" and store(world, day)["label"] == "마감"
    cal = add("calendar", country="KR", day_off=["2026-12-24 휴무"])
    data = ok(world, win, "widget-set", id=nid, widget=cal, country="US", show="none",
              day_off=["2026-12-28"], remove_day_off=["2026-12-24"])
    assert store(world, cal)["country"] == "US"
    assert not any(store(world, cal)["packs"].values())
    assert [d["date"] for d in store(world, cal)["days_off"]] == ["2026-12-28"]
    undo(world, win, data["op"])
    assert [d["date"] for d in store(world, cal)["days_off"]] == ["2026-12-24"]
    assert store(world, cal)["packs"]["holidays"] is True
    graph = add("graph", labels="1,2", series=["a=1,2"])
    ok(world, win, "widget-set", id=nid, widget=graph, chart="line", series=["a=3,4"])
    assert store(world, graph)["chart"] == "line"
    assert store(world, graph)["series"][0]["values"] == [3, 4]
    assert fail(world, win, "widget-set", id=nid, widget=graph, labels="1,2,3")[0] == "usage"
    # 시작한 사다리는 바꾸지 않는다.
    ladder = add("ladder", who=["가", "나"])
    win._client.widget_op(ladder, {"op": "start"})
    assert world.wait(lambda: store(world, ladder)["started"], 3)
    assert fail(world, win, "widget-set", id=nid, widget=ladder,
                who=["다", "라"]) == ("not_allowed", 3)
    seen = ok(world, win, "widget", id=nid, widget=ladder)["widgets"][0]
    assert set(seen["outcome"]) == {"가", "나"}
    assert fail(world, win, "widget-add", id=nid, kind="vote", item=["하나"])[0] == "usage"
    assert fail(world, win, "widget-add", id=nid, kind="dday", date="내일")[0] == "usage"
    assert fail(world, win, "widget-add", id=nid, kind="graph", labels="1,2",
                series=["a=1"])[0] == "usage"


def test_orders_people_gave_are_kept(world):
    guest = world.guest()
    win = world.win
    allow(win, shared="write")
    nid = make(world, win, "점심", shared=True)["id"]
    wid = ok(world, win, "widget-add", id=nid, kind="order",
             item=["김밥", "라면"])["widget"]["id"]
    assert world.wait(lambda: wid in guest._widget_store, 3)
    guest._client.widget_op(wid, {"op": "set_my_order", "item": "김밥", "qty": 2})
    assert world.wait(lambda: store(world, wid)["orders"].get(GUEST), 3)
    assert fail(world, win, "widget-set", id=nid, widget=wid,
                item=["라면"]) == ("not_allowed", 3)
    seen = ok(world, win, "widget", id=nid)["widgets"][0]
    assert seen["items"][0] == {"text": "김밥", "quantity": 2, "names": f"{GUEST} 2"}
    # 다른 사람이 만든 위젯의 설정은 그 사람만 바꾼다.
    allow(guest)
    assert world.wait(lambda: guest._agent.shared_level() == "write", 3)
    assert fail(world, guest, "widget-set", id=nid, widget=wid,
                add_item=["떡볶이"]) == ("not_allowed", 3)


def test_remove_with_objects(world):
    win = world.win
    note = make(world, win, "앞\n뒤")
    data = ok(world, win, "widget-add", id=note["id"], kind="omok", at=2,
              if_version=note["version"])
    assert [t.startswith("{widget") for t in body(data)] == [False, True, False]
    for cmd, args in (("remove", {}), ("set", {"text": "x"})):
        assert fail(world, win, cmd, id=note["id"], line="2", if_version=data["version"],
                    **args) == ("locked_line", 3)
    gone = ok(world, win, "remove", id=note["id"], line="2", with_objects=True,
              if_version=data["version"])
    assert body(gone) == ["앞", "뒤"]
    undo(world, win, gone["op"])
    assert body(ok(world, win, "read", id=note["id"]))[1].startswith("{widget")


# ── 파일 첨부 ──

@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "files"
    folder.mkdir()
    image = QImage(40, 30, QImage.Format_RGB32)
    image.fill(QColor("#336699"))
    assert image.save(str(folder / "그림.png"))
    (folder / "글.txt").write_text("첫 줄\n둘째 줄", encoding="utf-8")
    (folder / "표.csv").write_text("품목,수량\n상자,20\n", encoding="utf-8")
    (folder / "견적.pdf").write_bytes(b"%PDF-1.4\n")
    return folder


def test_attach_to_a_private_note(world, files):
    win = world.win
    note = make(world, win, "# 자료")
    nid = note["id"]
    data = ok(world, win, "attach", id=nid, paths=[str(files / "견적.pdf"),
                                                 str(files / "그림.png"), str(files / "글.txt")])
    assert [a["as"] for a in data["attached"]] == ["link", "image", "text"]
    lines = body(data)
    assert lines[0] == "# 자료" and lines[1].startswith("[견적.pdf](") and lines[2] == "{image}"
    assert lines[3:5] == ["첫 줄", "둘째 줄"]
    # '첨부 방식' 단추는 사람이 첨부할 때만 보인다.
    assert win._stickies[nid]._text._attach_button is None
    undo(world, win, data["op"])
    assert body(ok(world, win, "read", id=nid)) == ["# 자료"]
    data = ok(world, win, "attach", id=nid, paths=[str(files / "표.csv")], mode="table")
    assert "| 상자 | 20 |" in body(data)
    data = ok(world, win, "attach", id=nid, paths=[str(files)], at=1,
              if_version=data["version"])
    assert body(data)[0].startswith("[files](")
    assert fail(world, win, "attach", id=nid, paths=[str(files / "없음.txt")]) == (
        "not_found", 4)
    assert fail(world, win, "attach", id=nid, paths=["글.txt"]) == ("usage", 2)
    assert fail(world, win, "attach", id=nid, paths=[str(files / "글.txt")],
                mode="slides") == ("usage", 2)


def test_files_are_not_shown_to_other_people(world, files):
    win = world.win
    allow(win, shared="write")
    assert fail(world, win, "attach", id=world.nid,
                paths=[str(files / "글.txt")]) == ("not_allowed", 3)
    nid = make(world, win, "그림이 든 메모")["id"]
    ok(world, win, "attach", id=nid, paths=[str(files / "그림.png")])
    assert fail(world, win, "privacy", id=nid, scope="shared") == ("not_allowed", 3)
    ok(world, win, "folder-new", name="모두의 폴더", shared=True)
    ok(world, win, "privacy", id=make(world, win, "글뿐인 메모")["id"], scope="shared")
    assert world.repo.get_note(nid).private_owner == HOST


def test_a_video_is_attached_in_the_name_of_the_agent(world, tmp_path):
    from tests import media_samples as samples
    clip = samples.video(tmp_path / "영상.avi", dark=10)
    win = world.win
    nid = make(world, win, "영상")["id"]
    data = ok(world, win, "attach", id=nid, paths=[str(clip)])
    assert data["attached"] == [{"name": "영상.avi", "as": "player"}]
    info = ok(world, win, "widget", id=nid)["widgets"][0]
    assert info["kind"] == "video" and info["name"] == "영상.avi"
    assert store(world, info["id"])["owner"] == HOST
    # 준비가 끝나면 앱이 본문의 그림을 다시 저장한다. 그 저장도 에이전트의 것으로 남고,
    # 사람이 고친 것이 아니므로 되돌릴 수 있다.
    assert world.wait(lambda: store(world, info["id"])["state"] == "ready", 15)
    assert world.wait(lambda: world.repo.get_note(nid).version > data["version"], 5)
    assert all(agent == "claude" for _a, _u, agent in origins(world) if _a == "update")
    undo(world, win, data["op"])
    assert body(ok(world, win, "read", id=nid)) == ["영상"]
    assert not win._agent._lock_names
    # 준비되는 동안 사람이 편집하고 있으면 그 편집은 사람의 것이다.
    data = ok(world, win, "attach", id=nid, paths=[str(clip)])
    wid = ok(world, win, "widget", id=nid)["widgets"][0]["id"]
    note = win._stickies[nid]
    note.show()
    note._request_edit()
    assert world.wait(note.is_editing, 3)
    assert world.wait(lambda: store(world, wid)["state"] == "ready", 15)
    assert not win._agent._lock_names
    note._text.textCursor().insertText("사람 ")
    note._commit_and_release()
    assert world.wait(lambda: "사람" in world.repo.get_note(nid).content, 3)
    assert origins(world)[0] == ("update", HOST, "")


# ── 체크 해제 예약, 복제, 창 ──

def test_reset_checks(world):
    win = world.win
    nid = make(world, win, "# 아침 점검\n- [x] 불 켜기\n- [x] 문 열기")["id"]
    data = ok(world, win, "reset-checks", id=nid, when=["08:00"], repeat="weekdays")
    assert data["check_reset"]["next"] == "2026-12-24 08:00"
    assert ok(world, win, "read", id=nid)["check_reset"]["text"].startswith("weekdays 08:00")
    # 메모를 고친 때(updated_at)는 실제 시계로 적힌다. 회차를 크게 넘긴 때로 옮기면 '그 뒤에 고친
    # 메모는 해제하지 않는다'에 걸려 실제 날짜에 따라 결과가 달라지므로 회차 직후로 옮긴다.
    win._now = lambda: datetime(2026, 12, 24, 8, 0, 30)
    win._check_schedules()
    assert world.wait(lambda: "- [x]" not in "\n".join(
        body(ok(world, win, "read", id=nid))), 5)
    data = ok(world, win, "reset-checks", id=nid, clear=True)
    assert nid not in win._local.state.check_resets
    undo(world, win, data["op"])
    assert nid in win._local.state.check_resets
    assert fail(world, win, "reset-checks", id=nid) == ("bad_time", 2)


def test_duplicate(world):
    win = world.win
    note = make(world, win, "# 원본\n[글]{color=red}", color="mint")
    ok(world, win, "widget-add", id=note["id"], kind="dday", title="마감", date="2026-12-24")
    data = ok(world, win, "duplicate", id=note["id"])
    assert data["id"] != note["id"] and data["scope"] == "private"
    assert body(data)[:2] == ["# 원본", "[글]{color=red}"]
    assert world.repo.get_note(data["id"]).color == world.repo.get_note(note["id"]).color
    mine = ok(world, win, "widget", id=note["id"])["widgets"][0]
    copy = ok(world, win, "widget", id=data["id"])["widgets"][0]
    assert copy["id"] != mine["id"] and copy["date"] == mine["date"]
    assert ("create", HOST, "claude") in origins(world)
    undo(world, win, data["op"])
    assert data["id"] not in win._notes and note["id"] in win._notes


def test_window(world):
    win = world.win
    nid = make(world, win, "창")["id"]
    note = win._stickies[nid]
    data = ok(world, win, "window", id=nid)
    assert data["shown"] and not data["folded"] and data["changed"] is False
    assert ask(world, win, "window", id=nid, on_top="on")["text"].startswith("done: ")
    ok(world, win, "window", id=nid, on_top="off")
    data = ok(world, win, "window", id=nid, move="60,50", size="340,300", transparency=20,
              wrap="off")
    assert (data["width"], data["height"]) == (340, 300) and data["transparency"] == 20
    assert (note.width(), note.height()) == (340, 300) and not data["wrap"]
    st = win._local.state.get_note_state(nid)
    assert (st.x, st.y) == (data["x"], data["y"])
    # 화면 밖으로는 보내지 않는다.
    data = ok(world, win, "window", id=nid, move="99999,99999")
    area = data["screen"]
    assert data["x"] + data["width"] <= area["x"] + area["width"]
    assert ok(world, win, "window", id=nid, action="hide")["shown"] is False
    assert win._local.state.get_note_state(nid).hidden
    assert fail(world, win, "window", id=nid, action="fold") == ("usage", 2)
    assert ok(world, win, "window", id=nid, action="show")["shown"] is True
    data = ok(world, win, "window", id=nid, action="fold")
    assert data["folded"] and world.wait(lambda: not note._fold_busy(), 3)
    assert fail(world, win, "window", id=nid, move="10,10") == ("usage", 2)
    ok(world, win, "window", id=nid, action="unfold")
    assert world.wait(lambda: not note._fold_busy() and not note.is_folded(), 3)
    assert fail(world, win, "window", id=nid, transparency=33) == ("usage", 2)
    assert fail(world, win, "window", id=nid, move="왼쪽") == ("usage", 2)
    # 이 PC 의 화면만 바꾸므로 되돌리기 기록에 남기지 않는다.
    assert all(e["command"] != "window" for e in ok(world, win, "log")["log"])


def test_dry_run_of_the_new_commands(world, files):
    win = world.win
    nid = make(world, win, "- [ ] 하나")["id"]
    ok(world, win, "folder-new", name="있는 폴더")
    before = (world.repo.get_note(nid).version, len(win._folders), len(win._widget_store))
    for cmd, args in (
            ("format", {"id": nid, "match": "하나", "bold": True}),
            ("color", {"id": nid, "color": "pink"}),
            ("folder-new", {"name": "새 폴더"}),
            ("folder-edit", {"folder": "있는 폴더", "name": "다른 이름"}),
            ("folder-delete", {"folder": "있는 폴더"}),
            ("widget-add", {"id": nid, "kind": "omok"}),
            ("attach", {"id": nid, "paths": [str(files / "글.txt")]}),
            ("reset-checks", {"id": nid, "when": ["08:00"]}),
            ("duplicate", {"id": nid}),
            ("window", {"id": nid, "action": "hide"})):
        assert ok(world, win, cmd, dry_run=True, **args)["dry_run"] is True, cmd
    assert before == (world.repo.get_note(nid).version, len(win._folders),
                      len(win._widget_store))
    assert nid not in win._local.state.check_resets


def test_old_guests_do_not_break_on_the_agent_field():
    """없던 칸(agent)은 사람이 할 때 보내지 않는다."""
    assert protocol.by_agent("") == {} and protocol.by_agent("claude") == {"agent": "claude"}


def test_moving_a_picture_into_a_shared_folder_is_refused(world, files):
    win = world.win
    allow(win, shared="write")
    ok(world, win, "folder-new", name="모두의 폴더", shared=True)
    nid = make(world, win, "그림")["id"]
    ok(world, win, "attach", id=nid, paths=[str(files / "그림.png")])
    reply = ask(world, win, "move", id=nid, folder="모두의 폴더")
    note = world.repo.get_note(nid)
    # 옮긴 뒤에도 나만 보거나, 아예 옮기지 않거나 둘 중 하나다.
    assert note.private_owner == HOST, reply


def test_table_rows_through_the_commands(world):
    win = world.win
    note = make(world, win, "# 자재 주문\n| 품목 | 수량 |\n|---|---|\n| 상자 | 20 |")
    nid = note["id"]
    data = ok(world, win, "append", id=nid, text="| 라벨 | 200 |")
    assert body(data)[1:4] == ["| **품목** | **수량** |", "| 상자 | 20 |", "| 라벨 | 200 |"]
    data = ok(world, win, "set", id=nid, line="3", text="| 상자 | 30 |",
              if_version=data["version"])
    assert body(data)[2] == "| 상자 | 30 |"
    gone = ok(world, win, "remove", id=nid, line="4", if_version=data["version"])
    assert "라벨" not in "".join(body(gone))
    undo(world, win, gone["op"])
    assert body(ok(world, win, "read", id=nid))[3] == "| 라벨 | 200 |"
    now = ok(world, win, "read", id=nid)["version"]
    assert fail(world, win, "insert", id=nid, at=4, text="글", if_version=now) == (
        "locked_line", 3)
    # 색만 바꾼 일을 되돌리면 색을 되돌렸다고 알린다.
    data = ok(world, win, "color", id=nid, color="pink")
    assert "has the color from before it" in ask(world, win, "undo", op=data["op"])["text"]


def test_undo_does_not_show_new_files_to_other_people(world, files):
    """모두가 보던 메모를 비공개로 바꾸거나 비공개 폴더로 옮긴 뒤 그림을 첨부하고 되돌리는 경우."""
    win = world.win
    allow(win, shared="write")
    fid = ok(world, win, "folder-new", name="내 자료")["folder"]
    for how in ("privacy", "move"):
        nid = make(world, win, "글", shared=True)["id"]
        if how == "privacy":
            op = ok(world, win, "privacy", id=nid, scope="private")["op"]
        else:
            op = ok(world, win, "move", id=nid, folder=fid)["op"]
        attached = ok(world, win, "attach", id=nid, paths=[str(files / "그림.png")])["op"]
        assert fail(world, win, "undo", op=op) == ("not_allowed", 3), how
        assert win._note_is_private(win._notes[nid])
        undo(world, win, attached)
        undo(world, win, op)                    # 새로 들어온 것이 없으면 되돌린다
        assert not win._note_is_private(win._notes[nid])


# ── 에이전트가 만든 메모의 창 ──

def _scrolls(note):
    bar = note._text.verticalScrollBar()
    return bar.maximum() > bar.minimum()


def _apart(win):
    rects = [w.geometry() for w in win._stickies.values() if w.isVisible()]
    return not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_a_new_note_opens_at_the_size_of_its_text(world):
    win = world.win
    win.hide()
    short = win._stickies[make(world, win, "# 메모\n한 줄")["id"]]
    assert (short.width(), short.height()) == (config.DEFAULT_NOTE_WIDTH,
                                               config.DEFAULT_NOTE_HEIGHT)
    text = "\n".join(["# 회의록"] + [f"{i}번째 안건을 짧게 정리한 줄" for i in range(1, 16)])
    data = make(world, win, text)
    note = win._stickies[data["id"]]
    area = note._avail()
    assert note.height() > config.DEFAULT_NOTE_HEIGHT and not _scrolls(note)
    assert area.contains(note.geometry())
    # 공유 PC 와 이 PC 에 모두 그 크기로 저장된다.
    stored = world.repo.get_note(data["id"])
    assert (stored.width, stored.height) == (note.width(), note.height())
    st = win._local.state.get_note_state(data["id"])
    assert (st.x, st.y, st.w, st.h) == (note.x(), note.y(), note.width(), note.height())
    # 한 줄이 기본 폭보다 길면 넘어가지 않게 넓히되 한도를 넘지 않는다.
    wide = win._stickies[make(world, win, "가나다라마바사 아자차카타파하 가나다")["id"]]
    assert config.DEFAULT_NOTE_WIDTH < wide.width() <= 420
    assert wide._text.document().begin().layout().lineCount() == 1
    prose = win._stickies[make(world, win, "아주 긴 문장입니다. " * 60)["id"]]
    assert prose.width() == 420
    # 아주 긴 글은 화면을 다 차지하지 않는다.
    long = win._stickies[make(world, win, "\n".join(f"{i}줄" for i in range(300)))["id"]]
    assert long.height() <= area.height() * 0.8 and _scrolls(long)


def test_new_notes_do_not_cover_other_notes(world):
    win = world.win
    win.hide()
    for w in win._stickies.values():
        w.place((20, 20), (200, 200))
    for i in range(3):
        make(world, win, f"메모 {i}")
        # 가상 화면(800x800)에 들어가는 만큼만 만든다.
        assert _apart(win), [w.geometry() for w in win._stickies.values()]


def test_the_window_follows_the_text_until_the_user_touches_it(world):
    win = world.win
    win.hide()
    nid = make(world, win, "# 할 일\n- [ ] 하나")["id"]
    note = win._stickies[nid]
    first = note.height()
    ok(world, win, "append", id=nid, text="\n".join(f"- [ ] 할 일 {i}" for i in range(12)))
    grown = note.height()
    assert grown > first and not _scrolls(note)
    ok(world, win, "undo")
    assert note.height() == first
    ok(world, win, "widget-add", id=nid, kind="graph", title="매출",
       labels="10월,11월", series=["올해=12,15"])
    assert note.height() > first and not _scrolls(note)
    # 사용자가 크기를 바꾼 뒤에는 글이 늘어도 그대로다.
    note.place(None, (300, 200))
    spot = note.pos()
    ok(world, win, "append", id=nid, text="\n".join(f"줄 {i}" for i in range(12)))
    assert (note.width(), note.height()) == (300, 200) and note.pos() == spot


def test_notes_people_made_keep_their_window(world):
    win = world.win
    note = win._stickies[world.nid]
    before = note.geometry()
    allow(win, shared="write")
    ok(world, win, "append", id=world.nid, text="\n".join(f"줄 {i}" for i in range(30)))
    assert note.geometry() == before


def test_a_table_and_an_empty_note(world):
    win = world.win
    win.hide()
    row = "| " + " | ".join(f"아주긴항목이름{i}" for i in range(5)) + " |"
    table = win._stickies[make(world, win, "\n".join([row, "|---|---|---|---|---|", row]))["id"]]
    doc = table._text.document()
    assert doc.size().width() <= table._text.viewport().width() + 1 or table.width() == 720
    empty = make(world, win, "")["id"]
    note = win._stickies[empty]
    assert (note.width(), note.height()) == (config.DEFAULT_NOTE_WIDTH,
                                             config.DEFAULT_NOTE_HEIGHT)
    ok(world, win, "append", id=empty, text="\n".join(f"줄 {i}" for i in range(20)))
    assert note.height() > config.DEFAULT_NOTE_HEIGHT


def test_a_duplicate_keeps_its_size_beside_the_first(world):
    win = world.win
    win.hide()
    nid = make(world, win, "원본")["id"]
    win._stickies[nid].place((400, 40), (250, 180))
    copy = win._stickies[ok(world, win, "duplicate", id=nid)["id"]]
    assert (copy.width(), copy.height()) == (250, 180)
    assert not copy.geometry().intersects(win._stickies[nid].geometry())


def test_a_note_with_a_video_shows_all_of_it(world, tmp_path):
    from tests import media_samples as samples
    clip = samples.video(tmp_path / "영상.avi", dark=10)
    win = world.win
    win.hide()
    nid = make(world, win, "영상")["id"]
    ok(world, win, "attach", id=nid, paths=[str(clip)])
    wid = ok(world, win, "widget", id=nid)["widgets"][0]["id"]
    assert world.wait(lambda: store(world, wid)["state"] == "ready", 15)
    note = win._stickies[nid]
    assert world.wait(lambda: not _scrolls(note), 5), note.geometry()


def test_a_guest_gets_the_same_window(world):
    """참여 PC 에서는 답이 늦게 온다. 그래도 창의 크기와 자리는 같게 정해진다."""
    win = world.guest()
    allow(win)
    win.hide()
    for w in win._stickies.values():
        w.place((20, 20), (200, 200))
    data = make(world, win, "\n".join(f"{i}번째 줄" for i in range(20)))
    note = win._stickies[data["id"]]
    assert note.height() > config.DEFAULT_NOTE_HEIGHT and not _scrolls(note)
    stored = world.repo.get_note(data["id"])
    assert (stored.width, stored.height) == (note.width(), note.height())
    assert not any(note.geometry().intersects(w.geometry())
                   for nid, w in win._stickies.items() if nid != data["id"] and w.isVisible())
