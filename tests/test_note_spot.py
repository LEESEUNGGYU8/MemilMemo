"""에이전트가 만든 메모를 놓을 빈 자리 찾기(화면의 좌표만으로)."""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRect, QSize

from app.ui.note_spot import GAP, free_spot, least_covered

AREA = QRect(0, 0, 1920, 1032)
START = QPoint(120, 120)


def _clear(rect, taken):
    return not any(rect.adjusted(-GAP + 1, -GAP + 1, GAP - 1, GAP - 1).intersects(r)
                   for r in taken)


def test_an_empty_screen_keeps_the_usual_spot():
    assert free_spot(AREA, QSize(280, 260), [], START) == START
    # 큰 창은 화면 안으로 당긴다.
    assert free_spot(AREA, QSize(300, 1000), [], START) == QPoint(120, 32)


def test_the_spot_is_free_and_lines_up_with_a_neighbour():
    row = [QRect(60, 60, 300, 300), QRect(380, 60, 300, 300), QRect(700, 60, 300, 300)]
    spot = free_spot(AREA, QSize(320, 560), row, START)
    assert _clear(QRect(spot, QSize(320, 560)), row)
    assert spot == QPoint(60, 380)                       # 첫 메모 바로 아래, 왼쪽 변을 맞춰
    # 더 가까워도 왼쪽 변이 어긋나는 자리(80, 380)보다 맞는 자리를 고른다.
    assert free_spot(AREA, QSize(280, 260), row, START) == QPoint(60, 380)
    # 아래에 들어가지 않는 긴 메모는 옆으로 간다.
    tall = free_spot(AREA, QSize(320, 800), row, START)
    assert tall == QPoint(1020, 60)


def test_many_notes_in_a_row_never_overlap():
    taken = [QRect(1200, 200, 700, 700)]
    for i in range(7):
        size = QSize(280, 260 + 20 * (i % 3))
        spot = free_spot(AREA, size, taken, START)
        assert spot is not None and AREA.contains(QRect(spot, size))
        assert _clear(QRect(spot, size), taken)
        taken.append(QRect(spot, size))


def test_a_full_screen_covers_as_little_as_possible():
    taken = [QRect(0, 0, 1920, 700), QRect(0, 700, 1500, 332), QRect(1500, 700, 420, 332)]
    size = QSize(280, 260)
    assert free_spot(AREA, size, taken, START) is None
    spot = least_covered(AREA, size, taken, START)
    assert AREA.contains(QRect(spot, size))
    # 작은 창을 통째로 덮지 않고, 가장 큰 창의 한쪽에 놓는다.
    assert QRect(spot, size).intersected(taken[0]).size() == size


def test_other_screens_do_not_count():
    side = [QRect(-1900, 100, 300, 300), QRect(2000, 100, 300, 300)]
    assert free_spot(AREA, QSize(280, 260), side, START) == START


def test_hundreds_of_notes_are_quick():
    taken = [QRect(10 + 9 * (i % 200), 10 + 37 * (i // 9), 280, 260) for i in range(220)]
    t = time.perf_counter()
    if free_spot(AREA, QSize(400, 700), taken, START) is None:
        least_covered(AREA, QSize(400, 700), taken, START)
    assert time.perf_counter() - t < 2.0
