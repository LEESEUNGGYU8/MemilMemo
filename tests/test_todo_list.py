"""메인 창의 '할 일': 여러 메모의 끝나지 않은 할 일을 모아 보고 거기서 체크한다."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import i18n
from app.ui import main_shell as shell, theme
from app.ui.rich_text import MARKER_CHECK0, MARKER_CHECK1
from app.ui.sticky_note import StickyNoteWidget
from app.ui.todo_list import NoteHead, TodoGroup, TodoItem, TodoList

from .two_pcs import GUEST, HOST, World

T, C = MARKER_CHECK0, MARKER_CHECK1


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


def new_note(world, win):
    """메모를 하나 더 만들고 그 id 를 돌려준다."""
    before = set(win._stickies)
    client = world.clients[world.windows.index(win)]
    client.create_note("#BAE1FF", 300, 260)
    assert world.wait(lambda: set(win._stickies) - before)
    return (set(win._stickies) - before).pop()


def write(world, win, nid, lines):
    """본문을 줄마다 (글, 마커, 단계)로 쓰고 모든 PC 에 닿기를 기다린다."""
    note = win._stickies[nid]

    def change():
        doc = note._text.document()
        cur = QTextCursor(doc)
        cur.select(QTextCursor.Document)
        cur.removeSelectedText()
        for n, (text, _code, _level) in enumerate(lines):
            if n:
                cur.insertBlock()
            cur.insertText(text)
        for n, (_text, code, level) in enumerate(lines):
            if code:
                note._set_block_marker(doc.findBlockByNumber(n), code, level)
        return True

    assert world.wait(lambda: note._pending_commit is None and not note._pending_lock)
    version = world.repo.get_note(nid).version
    assert note.quick_change(change)
    assert world.wait(lambda: world.repo.get_note(nid).version > version)
    want = world.repo.get_note(nid).version
    assert world.wait(lambda: all(w._notes[nid]["version"] == want for w in world.windows
                                  if nid in w._notes))


def rows(win):
    """[(메모 이름, [(글, 체크, 단계)])]"""
    return [(g.title, [(i.text, i.checked, i.depth) for i in g.items])
            for g in win._todo_list.groups]


def state(world, nid):
    """공유 PC 에 저장된 할 일: [(글, 체크)]"""
    return [(t, on) for _n, on, _l, t in world.win._stickies[nid].todo_items()]


def row_of(win, text):
    return next(r for r in win._todo_list.rows if r.item.text == text)


def tick(win, text):
    row_of(win, text).checkToggled.emit()


def count(win):
    return win._rail.places["todo"].count_text()


@pytest.fixture
def two_notes(world):
    win, a = world.win, world.nid
    write(world, win, a, [("장보기", 0, 0), ("우유", T, 0), ("빵", C, 0), ("계란", T, 0)])
    b = new_note(world, win)
    write(world, win, b, [("출장 준비", 0, 0), ("짐 싸기", T, 0), ("충전기", T, 1),
                          ("표 예매", C, 0), ("좌석", T, 1), ("", T, 0)])
    return a, b


# ── 목록 ──

def test_open_todos_of_every_note_are_gathered(world, two_notes):
    win, (a, _b) = world.win, two_notes
    assert count(win) == "5"
    win._rail.places["todo"].click()
    assert win._place == shell.PLACE_TODO and win._place_title.text() == "할 일"
    assert win._place_count.text() == "5개" and win._scroll.widget() is win._todo_list
    assert win._rail.places["todo"].isChecked()
    # 나중에 수정한 메모가 먼저다. 체크한 것과 빈 줄은 보이지 않고, 위에 보이는 할 일에
    # 딸린 것만 들여 쓴다.
    assert rows(win) == [
        ("출장 준비", [("짐 싸기", False, 0), ("충전기", False, 1), ("좌석", False, 0)]),
        ("장보기", [("우유", False, 0), ("계란", False, 0)])]
    for gone in (win._size_btn, win._view_toggle, win._select_btn):
        assert gone.isHidden()
    assert not win._sort_btn.isHidden()
    # 숨긴 메모의 할 일도 보인다(바탕화면에 없을 뿐이다).
    win._set_note_visibility(a, False)
    assert count(win) == "5" and len(rows(win)) == 2
    win._rail.places["all"].click()
    assert win._scroll.widget() is win._cards_container
    for back in (win._size_btn, win._view_toggle, win._select_btn):
        assert not back.isHidden()


def test_the_sort_order_applies(world, two_notes):
    win = world.win
    win._rail.places["todo"].click()
    win.set_notes_sort("title")
    assert [title for title, _i in rows(win)] == ["장보기", "출장 준비"]


def test_checking_here_checks_the_note(world, two_notes):
    win, (a, _b) = world.win, two_notes
    win._rail.places["todo"].click()
    tick(win, "우유")
    assert row_of(win, "우유").item.checked         # 저장되기 전에도 바로 바뀐다
    assert world.wait(lambda: ("우유", True) in state(world, a))
    assert world.wait(lambda: count(win) == "4")
    assert win._place_count.text() == "4개"
    # 잘못 눌렀으면 그 자리에서 다시 누를 수 있다.
    assert ("우유", True, 0) in dict(rows(win))["장보기"]
    tick(win, "우유")
    assert world.wait(lambda: ("우유", False) in state(world, a))
    assert world.wait(lambda: count(win) == "5")
    tick(win, "우유")
    assert world.wait(lambda: count(win) == "4" and not win._todo_jobs)
    # 다른 곳에 다녀오면 체크한 것은 사라진다.
    win._rail.places["all"].click()
    win._rail.places["todo"].click()
    assert dict(rows(win))["장보기"] == [("계란", False, 0)]
    # 사람이 한 편집으로 남는다.
    assert [h["user"] for h in map(lambda e: e if isinstance(e, dict) else e.to_dict(),
                                   world.repo.list_history(a))][:1] == [HOST]


def test_checking_does_not_move_the_note(world, two_notes):
    win, (a, _b) = world.win, two_notes
    win._rail.places["todo"].click()
    assert [title for title, _i in rows(win)] == ["출장 준비", "장보기"]
    tick(win, "우유")
    assert world.wait(lambda: count(win) == "4" and not win._todo_jobs)
    assert win._sorted_note_ids()[0] == a           # 메모 목록에서는 맨 위로 간다
    assert [title for title, _i in rows(win)] == ["출장 준비", "장보기"]
    c = new_note(world, win)
    write(world, win, c, [("새 메모", 0, 0), ("전화", T, 0)])
    assert world.wait(lambda: [t for t, _i in rows(win)] == ["새 메모", "출장 준비", "장보기"])
    win._rail.places["todo"].click()                # 다시 선택하면 지금의 차례다
    assert [title for title, _i in rows(win)] == ["새 메모", "장보기", "출장 준비"]


def test_checking_several_quickly_loses_none(world, two_notes):
    win, (a, b) = world.win, two_notes
    win._settings.move_checked_to_bottom = True     # 줄이 옮겨 가도 글로 찾는다
    win._rail.places["todo"].click()
    for text in ("짐 싸기", "우유", "충전기", "계란", "좌석"):
        tick(win, text)
    assert world.wait(lambda: count(win) == "0" and not win._todo_jobs)
    assert all(on for nid in (a, b) for _t, on in state(world, nid) if _t)
    # 방금 체크한 줄이 남아 있는 동안에는 비었다고 하지 않는다.
    assert win._place_count.text() == "0개" and win._empty_panel.isHidden()
    win._rail.places["todo"].click()
    assert not win._empty_panel.isHidden()
    assert win._empty_title.text() == "남은 할 일이 없습니다"
    win._empty_action.click()
    assert win._place == shell.PLACE_ALL


def test_changes_by_others_show_up(world, two_notes):
    win, (a, _b) = world.win, two_notes
    guest = world.guest()
    guest._rail.places["todo"].click()
    win._rail.places["todo"].click()
    assert world.wait(lambda: rows(guest) == rows(win))
    tick(guest, "계란")
    assert world.wait(lambda: count(win) == "4")
    assert dict(rows(win))["장보기"] == [("우유", False, 0)]      # 내가 체크한 것이 아니다
    write(world, win, a, [("장보기", 0, 0), ("두부", T, 0)])
    assert world.wait(lambda: dict(rows(guest)).get("장보기") == [("두부", False, 0)])


# ── 고칠 수 없을 때 ──

def test_a_note_someone_is_editing_is_left_alone(world, two_notes):
    win, (a, _b) = world.win, two_notes
    guest = world.guest()
    note = guest._stickies[a]
    note.show()
    note._request_edit()
    assert world.wait(lambda: note.is_editing() and win._stickies[a].is_locked_by_other())
    win._rail.places["todo"].click()
    tick(win, "우유")
    assert win._status.currentMessage() == f"{GUEST}님이 편집 중입니다."
    assert not row_of(win, "우유").item.checked and not win._todo_jobs
    assert ("우유", False) in state(world, a)


def test_a_refused_lock_takes_the_check_back(world, two_notes):
    win, (a, _b) = world.win, two_notes
    win._rail.places["todo"].click()
    win._client.acquire_lock = lambda *_a, **_k: None       # 답이 늦는 동안
    tick(win, "우유")
    assert row_of(win, "우유").item.checked
    win._on_lock_denied(a, GUEST)
    assert not row_of(win, "우유").item.checked and not win._todo_jobs
    assert win._status.currentMessage() == f"{GUEST}님이 편집 중입니다."


def test_a_notice_of_another_person_cannot_be_checked(world, two_notes):
    a, _b = two_notes
    guest = world.guest()
    world.client.set_notice(a, True)
    assert world.wait(lambda: guest._stickies[a]._notice_blocks_me())
    guest._rail.places["todo"].click()
    tick(guest, "우유")
    assert guest._status.currentMessage() == f"{HOST}님만 수정할 수 있습니다."
    assert not row_of(guest, "우유").item.checked


def test_while_offline_the_check_is_kept_as_a_draft_or_refused(world, two_notes):
    _win, (a, _b) = world.win, two_notes
    guest = world.guest()
    guest._rail.places["todo"].click()
    guest._client.connectionChanged.emit(False)
    guest._drafts = None
    tick(guest, "우유")
    assert not guest._todo_jobs and not row_of(guest, "우유").item.checked
    assert guest._status.currentMessage() == i18n.t("main.status_offline_no_change")
    assert ("우유", False) in state(world, a)


def test_a_note_being_edited_here_is_changed_in_that_edit(world, two_notes):
    win, (a, _b) = world.win, two_notes
    note = world.edit(win)
    win._rail.places["todo"].click()
    tick(win, "우유")
    assert note.is_editing() and ("우유", True) in state(world, a)
    assert row_of(win, "우유").item.checked and count(win) == "4"


# ── 검색, 열기 ──

def test_search_finds_todos_by_their_text_or_note(world, two_notes):
    win = world.win
    win._rail.places["todo"].click()
    win._search_input.setText("우유")
    assert rows(win) == [("장보기", [("우유", False, 0)])] and win._place_count.text() == "1개"
    win._search_input.setText("출장")
    assert [t for t, _i in rows(win)] == ["출장 준비"] and win._place_count.text() == "3개"
    win._search_input.setText("dndb")               # 영문 자판으로 친 '우유'
    assert rows(win) == [("장보기", [("우유", False, 0)])]
    win._search_input.setText("없는 말")
    assert not win._empty_panel.isHidden() and win._empty_kind == "search"
    win._search_input.clear()
    assert len(rows(win)) == 2 and win._empty_panel.isHidden()


def test_the_text_and_the_name_open_the_note(world, two_notes, monkeypatch):
    win, (a, b) = world.win, two_notes
    opened, lines = [], []
    monkeypatch.setattr(win, "_take_note_out", opened.append)
    monkeypatch.setattr(StickyNoteWidget, "show_todo",
                        lambda self, n, text: lines.append((self.note_id, n, text)))
    win._rail.places["todo"].click()
    next(h for h in win._todo_list.heads if h.text() == "출장 준비").click()
    assert opened == [b] and lines == []
    row_of(win, "계란").opened.emit()
    assert opened == [b, a] and lines == [(a, 3, "계란")]


def test_opening_scrolls_to_the_line(world, qapp):
    win, nid = world.win, world.nid
    write(world, win, nid, [("긴 메모", 0, 0)] + [(f"할 일 {n}", T, 0) for n in range(60)])
    note = win._stickies[nid]
    note.show()
    qapp.processEvents()
    note._text.verticalScrollBar().setValue(0)
    assert note.show_todo(55, "할 일 54")
    block = note._text.document().findBlockByNumber(55)
    rect = note._text.cursorRect(QTextCursor(block))
    assert 0 <= rect.top() and rect.bottom() <= note._text.viewport().height()


def test_the_narrow_window_has_it_too(world, two_notes):
    win = world.win
    names = [a.text() for a in win._folder_selector_menu().actions()]
    assert "할 일" in names
    win._apply_narrow(True)
    win._choose_place(shell.PLACE_TODO)
    assert win._folder_chip.text() == "할 일" and len(rows(win)) == 2


def test_select_all_does_nothing_here(world, two_notes):
    win = world.win
    win._select_btn.setChecked(True)
    win._rail.places["todo"].click()
    assert not win._selection_mode and win._bulk_bar.isHidden()
    win._select_all_via_shortcut()
    assert not win._selection_mode


# ── 줄 ──

def _click(widget, x, y):
    pos = QPointF(x, y)
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton),
                          (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(widget, QMouseEvent(
            kind, pos, widget.mapToGlobal(pos), Qt.LeftButton, buttons, Qt.NoModifier))


@pytest.fixture
def board(qapp):
    w = TodoList()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(400, 300)
    w.set_groups([TodoGroup("a", "장보기", "#FFE066", [
        TodoItem(1, "우유"), TodoItem(2, "빵", True), TodoItem(3, "아주 긴 할 일 " * 12, depth=1)]),
        TodoGroup("b", "출장", "#FFFFFF", [TodoItem(4, "짐")])])
    w.show()
    qapp.processEvents()
    yield w
    w.close()


def test_the_box_checks_and_the_text_opens(board):
    checks, opens = [], []
    board.checkRequested.connect(lambda *a: checks.append(a))
    board.openRequested.connect(lambda *a: opens.append(a))
    milk, bread = board.rows[0], board.rows[1]
    _click(milk, milk._box_left() + 4, 12)
    _click(bread, bread._box_left() + 4, 12)
    assert checks == [("a", 1, "우유", True), ("a", 2, "빵", False)] and opens == []
    _click(milk, milk._text_left() + 10, 12)
    _click(board.heads[1], 60, 12)
    assert opens == [("a", 1, "우유"), ("b", -1, "")] and len(checks) == 2
    QTest.keyClick(milk, Qt.Key_Space)
    QTest.keyClick(milk, Qt.Key_Return)
    assert checks[-1] == ("a", 1, "우유", True) and opens[-1] == ("a", 1, "우유")
    assert milk.isChecked() is False and bread.isChecked()


def test_rows_wrap_and_never_overlap(board, qapp):
    for width in (620, 400, 240):
        board.resize(width, board.heightForWidth(width))
        qapp.processEvents()
        order = board._in_order()
        assert [type(w) is NoteHead for w in order] == [True, False, False, False, True, False]
        for above, below in zip(order, order[1:]):
            assert above.geometry().bottom() < below.geometry().top()
        assert order[-1].geometry().bottom() <= board.height()
    assert board.rows[2].height() > 2 * board.rows[0].height()
    assert board.rows[2]._box_left() > board.rows[0]._box_left()


def test_rows_are_reused(board):
    first = board.rows[0]
    groups = [TodoGroup("a", "장보기", "#FFE066", [TodoItem(1, "우유", True)])]
    board.set_groups(groups)
    assert board.rows == [first] and first.isChecked() and len(board.heads) == 1
    assert board.heads[0].accessibleName() == "장보기 0"
    assert first.childAt(QPoint(first._text_left() + 4, 12)) is None    # 글도 줄이 누름을 받는다
