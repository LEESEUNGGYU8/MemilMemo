"""메모를 그림으로 확인하기(memil snapshot): 화면을 찍지 않고 보이지 않는 창으로 그린다."""
# ruff: noqa: F811
from __future__ import annotations

import base64

import pytest
from PySide6.QtGui import QColor, QImage

from app import config
from app.agent import picture, policy, spec
from app.ui import note_fold as nf
from app.ui.sticky_note import StickyNoteWidget
from tests.test_agent_bridge import allow, ask, fail, make, ok, qapp, world  # noqa: F401


def shot(world, win, nid, **args):
    data = ok(world, win, "snapshot", id=nid, png="C:\\그림\\메모.png", **{"full": False, **args})
    img = QImage.fromData(base64.b64decode(data["png"]), "PNG")
    assert (img.width(), img.height()) == (data["width"], data["height"])
    return data, img


def ink(img, color, rect=None):
    """바탕과 다른 점의 수."""
    paper = QColor(color)
    x0, y0, x1, y1 = rect or (0, 0, img.width(), img.height())
    return sum(1 for y in range(y0, y1, 2) for x in range(x0, x1, 2)
               if abs(img.pixelColor(x, y).lightness() - paper.lightness()) > 60
               and img.pixelColor(x, y).alpha() > 200)


def test_picture_of_a_note_as_its_window_shows_it(world):
    win = world.win
    nid = make(world, win, "# 할 일\n- [ ] 보고서\n- [x] 견적", color="yellow")["id"]
    widget = win._stickies[nid]
    data, img = shot(world, win, nid)
    assert data["window"] == {"width": widget.width(), "height": widget.height()}
    scale = data["scale"]
    assert 1 <= scale <= 2 and img.width() == round(widget.width() * scale)
    assert "hidden_lines" not in data and "needs_width" not in data
    yellow = config.COLORS[spec.COLOR_NAMES.index("yellow")]
    body = (int(10 * scale), int((config.HANDLE_BAR_HEIGHT + 4) * scale), img.width() - 10,
            int(img.height() * 0.6))
    assert ink(img, yellow, body) > 100                         # 글이 그려졌다
    middle = img.pixelColor(img.width() // 2, img.height() - int(12 * scale))
    assert middle.name().upper() == yellow.upper()              # 메모의 색
    reply = ask(world, win, "snapshot", id=nid, png="C:\\그림\\메모.png", full=False)
    assert reply["text"].startswith("done: wrote C:\\그림\\메모.png (")
    assert "nothing is cut off" in reply["text"]


def test_it_tells_which_lines_are_cut_off(world):
    win = world.win
    nid = make(world, win, "\n".join(f"줄 {n}" for n in range(1, 41)))["id"]
    widget = win._stickies[nid]
    widget.place(None, (280, 260))
    data, _img = shot(world, win, nid)
    first, last = data["hidden_lines"]
    assert last == 40 and 5 < first < 20
    # 보인다고 한 줄은 정말 보이고, 숨었다고 한 첫 줄은 창 아래에 걸린다.
    layout = widget._text.document().documentLayout()
    bottom = widget._text.viewport().height() + 2
    doc = widget._text.document()
    assert layout.blockBoundingRect(doc.findBlockByNumber(first - 2)).bottom() <= bottom
    assert layout.blockBoundingRect(doc.findBlockByNumber(first - 1)).bottom() > bottom
    # 알려 준 높이로 키우면 다 보인다.
    widget.place(None, (280, data["needs_height"]))
    assert "hidden_lines" not in shot(world, win, nid)[0]
    widget.place(None, (280, 260))
    # 사용자가 굴려 둔 것과 상관없이 맨 위부터 그린다.
    top = shot(world, win, nid)[1]
    widget._text.verticalScrollBar().setValue(100)
    assert shot(world, win, nid)[1] == top and widget._text.verticalScrollBar().value() == 100
    whole, img = shot(world, win, nid, full=True)
    assert "hidden_lines" not in whole and whole["window"] == {"width": 280, "height": 260}
    assert img.height() / whole["scale"] == pytest.approx(data["needs_height"], abs=30)


def test_nothing_changes_for_the_user(world, monkeypatch):
    win = world.win
    nid = make(world, win, "# 표\n| 가 | 나 |\n|---|---|\n| 1 | 2 |")["id"]
    ok(world, win, "widget-add", id=nid, kind="dday", title="마감", date="2027-01-01")
    widget = win._stickies[nid]
    sent = []
    for name in ("update_note", "acquire_lock", "put_widget", "widget_op", "delete_note"):
        monkeypatch.setattr(win._client, name, lambda *a, _n=name, **k: sent.append(_n))
    before = (dict(win._notes[nid]), widget.geometry(), widget.isVisible(), len(win._stickies),
              win._local.state.get_note_state(nid).__dict__.copy())
    twins = []
    real = StickyNoteWidget.show
    monkeypatch.setattr(StickyNoteWidget, "show", lambda self: (twins.append(self), real(self)))
    shot(world, win, nid)
    world.wait(lambda: False, 0.3)
    assert not sent and not twins           # 보내는 것도, 화면에 띄우는 것도 없다
    assert before == (dict(win._notes[nid]), widget.geometry(), widget.isVisible(),
                      len(win._stickies), win._local.state.get_note_state(nid).__dict__)
    assert len(win._agent.journal.recent(1)) and win._agent.journal.recent(1)[0]["cmd"] \
        == "widget-add"                     # 기록에도 남지 않는다


@pytest.mark.parametrize("state", ["hidden", "folded", "icon"])
def test_a_folded_or_hidden_note_is_drawn_open(world, state):
    win = world.win
    nid = make(world, win, "# 접힌 메모\n글", color="blue")["id"]
    widget = win._stickies[nid]
    open_size = widget.size()
    if state == "hidden":
        win._set_note_visibility(nid, False)
    else:
        widget.fold(style=nf.FOLD_ICON if state == "icon" else nf.FOLD_SLIP)
    data, img = shot(world, win, nid)
    assert data["window"] == {"width": open_size.width(), "height": open_size.height()}
    blue = config.COLORS[spec.COLOR_NAMES.index("blue")]
    assert img.pixelColor(img.width() // 2, img.height() - 24).name().upper() == blue.upper()
    assert widget.is_folded() == (state != "hidden")


def test_widgets_are_in_the_picture(world):
    win = world.win
    nid = make(world, win, "수치", color="white")["id"]
    plain = shot(world, win, nid, full=True)[1]
    ok(world, win, "widget-add", id=nid, kind="graph", title="판매", chart="bar",
       labels="가,나", series=["작년=2,4", "올해=3,5"])
    data, img = shot(world, win, nid, full=True)
    assert "hidden_lines" not in data
    colors = {img.pixelColor(x, y).name() for y in range(0, img.height(), 6)
              for x in range(0, img.width(), 6) if img.pixelColor(x, y).hslSaturation() > 80}
    assert colors and img.height() > plain.height()     # 막대의 색


def test_without_wrapping_it_tells_the_width(world):
    win = world.win
    nid = make(world, win, "아주 긴 줄 " * 20)["id"]
    win._on_wrap_toggled(nid, False)
    data, _img = shot(world, win, nid)
    assert data["needs_width"] > data["window"]["width"]


def test_very_long_notes_have_a_limit(world, monkeypatch):
    monkeypatch.setattr(picture, "MAX_HEIGHT", 700)
    win = world.win
    nid = make(world, win, "\n".join(f"줄 {n}" for n in range(80)))["id"]
    data, img = shot(world, win, nid, full=True)
    assert img.height() <= 700 * data["scale"] + 1 and data["hidden_lines"][1] == 80


def test_it_follows_what_agents_may_read(world):
    win = world.win
    assert fail(world, win, "snapshot", id=world.nid, png="x.png") == ("out_of_scope", 3)
    allow(win, level=policy.READ)
    allow(win, level=policy.READ, shared=policy.READ)
    guest = world.guest()
    allow(guest, level=policy.READ)
    data, _img = shot(world, guest, world.nid)
    assert "trust" in data                  # 그림 속의 글도 남이 쓴 것일 수 있다


def test_a_picture_in_a_batch(world):
    win = world.win
    reply = ask(world, win, "batch", steps=[
        {"cmd": "new", "args": {"text": "# 확인"}},
        {"cmd": "snapshot", "args": {"id": "@1", "png": "C:\\a.png"}}])
    assert reply["ok"], reply
    assert base64.b64decode(reply["data"]["results"][1]["png"]).startswith(b"\x89PNG")


def test_slides_and_videos_in_the_picture(world, tmp_path):
    """첫 쪽과 첫 장면이 그려지고, 사용자의 창에서 보던 것은 그대로다."""
    from tests import media_samples as samples
    win = world.win
    nid = make(world, win, "# 자료")["id"]
    ok(world, win, "attach", id=nid, paths=[samples.pdf(tmp_path / "발표.pdf")], mode="slides")
    ok(world, win, "attach", id=nid, paths=[str(samples.video(tmp_path / "영상.avi", dark=0))])
    mine = [wid for wid, (note, _data) in win._widget_store.items() if note == nid]
    assert len(mine) == 2
    assert world.wait(lambda: all(world.repo.get_widget(wid)[1].get("state") == "ready"
                                  for wid in mine), 20)
    views = dict(win._stickies[nid].widget_views())
    data, img = shot(world, win, nid, full=True)
    assert "hidden_lines" not in data
    vivid = [(x, y) for y in range(0, img.height(), 8) for x in range(0, img.width(), 8)
             if img.pixelColor(x, y).hslSaturation() > 100]
    assert len(vivid) > 50              # 슬라이드와 첫 장면의 색(메모의 바탕은 옅다)
    assert dict(win._stickies[nid].widget_views()) == views


def test_a_widget_keeps_its_spacing_when_the_note_is_opened_again(world):
    """위젯 위아래 간격은 방금 넣었을 때와 다시 열었을 때가 같다(다르면 맞춘 창에 스크롤
    막대가 생긴다)."""
    win = world.win
    nid = make(world, win, "# 월별 매출")["id"]
    ok(world, win, "widget-add", id=nid, kind="graph", title="월별 매출", chart="bar",
       labels="10월,11월,12월", series=["매출=120,135,150"])
    ok(world, win, "append", id=nid, text="위젯 아래 글")

    def tops(text):
        doc = text.document()
        return [doc.findBlockByNumber(n).blockFormat().topMargin()
                for n in range(doc.blockCount())]

    live = win._stickies[nid]
    twin = win._agent._twin(win._notes[nid])
    try:
        assert tops(twin._text) == tops(live._text) and max(tops(live._text)) > 0
        twin.resize(live.size())
        assert win._agent._settle(twin) == live._content_height() <= live.height()
    finally:
        twin._teardown = True
        twin.close()
