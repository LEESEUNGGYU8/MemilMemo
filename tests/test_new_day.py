"""앱을 켜 둔 채 날짜가 바뀌면 D-day, 달력의 오늘, 목록의 시각도 바뀐다."""
from __future__ import annotations

import datetime as real

import pytest
from PySide6.QtWidgets import QApplication

from app import datetime_fmt, i18n
from app.ui import theme
from app.ui.sticky_note import StickyNoteWidget

from .two_pcs import World


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    w = World(qapp, tmp_path, files=False)
    yield w
    w.close()


def _pass_midnight(monkeypatch, win):
    today = win._drawn_day
    later = real.datetime.combine(today + real.timedelta(days=1), real.time(0, 1))

    class Clock(real.datetime):
        @classmethod
        def now(cls, tz=None):
            return later

    monkeypatch.setattr(datetime_fmt, "datetime", Clock)
    monkeypatch.setattr(win, "_now", lambda: later)
    return today, later.date()


def test_widgets_and_cards_follow_the_new_day(world, monkeypatch):
    note = world.edit(world.win)
    dday, calendar = note.insert_widget("dday"), note.insert_widget("calendar")
    editors = [note.widget_views()[w].editor for w in (dday, calendar)]
    card = world.win._cards[world.nid]
    before = card._stamp_full
    today, tomorrow = _pass_midnight(monkeypatch, world.win)
    assert [e.today for e in editors] == [today, today]
    world.win._on_schedule_tick()
    assert [e.today for e in editors] == [tomorrow, tomorrow]
    assert ":" in before and card._stamp_full != before
    assert card._stamp_full == datetime_fmt.fmt_card_timestamp(card._updated_at)
    assert ":" not in card._stamp_full


def test_nothing_is_redrawn_while_the_day_is_the_same(world, monkeypatch):
    drawn = []
    monkeypatch.setattr(type(world.win._cards[world.nid]), "refresh_stamp",
                        lambda self: drawn.append(self))
    world.win._on_schedule_tick()
    assert drawn == []
    _pass_midnight(monkeypatch, world.win)
    world.win._on_schedule_tick()
    world.win._on_schedule_tick()
    assert len(drawn) == 1
