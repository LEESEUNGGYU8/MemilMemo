"""'@이름' 알림이 실제로 화면에 뜨는가. 두 PC 의 창을 소켓으로 이어 처음부터 끝까지 본다."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n  # noqa: E402
from app.ui import theme, toast  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402
from tests.two_pcs import GUEST, HOST, World  # noqa: E402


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
    yield w
    w.close()


def write(world, win, text):
    note = world.edit(win)
    note._text.moveCursor(note._text.textCursor().MoveOperation.End)
    note._text.insertPlainText(text)
    note._commit_and_release()
    note.hide()


def calls(win):
    """지금 떠 있는 '불렀습니다' 알림을 부른 사람으로."""
    return [t.sub_text() for t in win._toasts.toasts() if "불렀습니다" in t.sub_text()]


def test_a_mention_shows_up_on_the_other_pc_both_ways(world):
    guest = world.guest()
    write(world, world.win, f"@{GUEST} 확인 부탁")
    assert world.wait(lambda: calls(guest) == [f"{HOST}님이 불렀습니다."], 5)
    assert calls(world.win) == []
    write(world, guest, f"\n@{HOST} 확인했습니다")
    assert world.wait(lambda: calls(world.win) == [f"{GUEST}님이 불렀습니다."], 5)


def test_calling_again_in_the_same_note_rings_again(world):
    guest = world.guest()
    write(world, world.win, f"@{GUEST} 첫 번째")
    assert world.wait(lambda: bool(calls(guest)), 5)
    first = guest._toasts.toasts()[0]
    write(world, world.win, "\n이름 없이 이어 쓴 줄")
    world.wait(lambda: False, 0.4)
    assert guest._toasts.toasts() == [first]        # 부르지 않은 수정은 조용하다
    write(world, world.win, f"\n@{GUEST} 두 번째")
    assert world.wait(lambda: calls(guest) and guest._toasts.toasts()[0] is not first, 5)
    assert len(calls(guest)) == 1                   # 같은 메모는 한 장만


def test_a_mention_waits_while_the_person_is_away_or_presenting(world, monkeypatch):
    guest = world.guest()
    busy = [True]
    monkeypatch.setattr(toast, "user_is_busy", lambda: busy[0])
    write(world, world.win, f"@{GUEST} 발표 끝나면")
    assert world.wait(lambda: bool(guest._held_mentions), 5) and calls(guest) == []
    guest._check_schedules()
    assert guest._held_mentions and calls(guest) == []
    busy[0] = False
    guest._check_schedules()
    assert calls(guest) == [f"{HOST}님이 불렀습니다."] and not guest._held_mentions
    assert guest._toasts.toasts()[0].persistent     # 닫을 때까지 남는다


def test_a_mention_made_while_offline_comes_with_the_next_connection(world):
    guest = world.guest()
    guest._client.stop()
    assert world.wait(lambda: not world.server._has_session(GUEST), 5)
    write(world, world.win, f"@{GUEST} 꺼져 있을 때")
    again = world.guest()
    assert world.wait(lambda: calls(again) == [f"{HOST}님이 불렀습니다."], 5)


def test_someone_who_just_joined_is_offered_after_the_at_sign(world):
    note = world.edit(world.win)
    note._text.insertPlainText("@")
    assert note.mention_choices() == []
    note._text.clear()
    world.guest()
    assert world.wait(lambda: note._people == [GUEST], 5)
    note = world.edit(world.win)
    note._text.insertPlainText("@")
    assert note.mention_choices() == [GUEST]


def test_copying_a_note_does_not_call_people_again(world):
    guest = world.guest()
    write(world, world.win, f"@{GUEST} 확인 부탁")
    assert world.wait(lambda: bool(calls(guest)), 5)
    guest._toasts.close_all()
    world.win.duplicate_note(world.nid)
    assert world.wait(lambda: sum("확인 부탁" in (n.content or "")
                                  for n in world.repo.list_notes()) == 2, 5)
    world.wait(lambda: False, 0.4)
    assert calls(guest) == []
