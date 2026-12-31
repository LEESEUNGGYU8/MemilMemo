"""메모마다 '항상 위에 표시', 체크한 항목 삭제."""
from __future__ import annotations

import json

import pytest
from PySide6.QtGui import QTextCursor, QTextTableFormat
from PySide6.QtWidgets import QApplication

from app import i18n
from app.local_state import LocalStateStore
from app.settings import AppSettings
from app.ui import confirm, sticky_note, theme
from app.ui import note_fold as nf
from app.ui.rich_text import MARKER_CHECK0, MARKER_CHECK1, MARKER_SQUARE
from app.ui.sticky_note import StickyNoteWidget

from .two_pcs import GUEST, World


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


@pytest.fixture
def note(qapp):
    w = StickyNoteWidget({"id": "n", "version": 1, "color": "#FFE066", "width": 300,
                          "height": 260, "content": ""}, "지우",
                         settings=AppSettings(fold_animation=False))
    w.apply_local_state(200, 160)
    w.show()
    qapp.processEvents()
    yield w
    w._teardown = True
    w.close()


# ── 항상 위에 표시 ──

@pytest.fixture
def tops(monkeypatch):
    calls = []
    monkeypatch.setattr(sticky_note, "_set_window_topmost", lambda _h, on: calls.append(on))
    monkeypatch.setattr(sticky_note.mac_window, "active", lambda: False)
    return calls


def test_only_the_chosen_note_goes_on_top(note, tops):
    assert not note._wants_top()
    note.set_keep_top(True)
    assert tops == [True] and note._topmost
    note.set_keep_top(True)
    assert tops == [True]               # 같은 값이면 다시 하지 않는다
    note.set_keep_top(False)
    assert tops == [True, False] and not note._topmost


def test_an_icon_on_the_desktop_or_an_attached_note_is_not_on_top(note, tops):
    note.set_keep_top(True)
    note.fold(style=nf.FOLD_ICON)
    assert note._on_desktop() and not note._wants_top() and not note._topmost
    note.unfold()
    assert note._wants_top() and note._topmost
    note.set_attached("보고서.hwp", can_attach=True)
    assert not note._wants_top() and not note._topmost
    note.set_attached(None, can_attach=True)
    assert note._wants_top() and note._topmost


def test_the_choice_is_kept_on_this_pc_only(world, tmp_path):
    win = world.win
    note = win._stickies[world.nid]
    note.onTopToggled.emit(world.nid, True)
    assert note.keeps_top()
    path = win._local.path if hasattr(win._local, "path") else tmp_path / "host0.json"
    raw = json.loads(path.read_text("utf-8"))
    assert raw["top_notes"] == [world.nid]
    assert "top" not in " ".join(raw["notes"][world.nid])
    assert LocalStateStore(path).state.top_notes == [world.nid]
    # 메모를 다시 만들어도(다시 접속) 그대로다.
    world.client._send_hello()
    assert world.wait(lambda: win._stickies.get(world.nid) not in (None, note))
    assert win._stickies[world.nid].keeps_top()
    win._on_top_toggled(world.nid, False)
    assert "top_notes" not in json.loads(path.read_text("utf-8"))


# ── 체크한 항목 삭제 ──

def _write(note, lines):
    """줄마다 (글, 마커, 단계)."""
    cur = QTextCursor(note._text.document())
    cur.select(QTextCursor.Document)
    cur.removeSelectedText()
    for n, (text, _code, _level) in enumerate(lines):
        if n:
            cur.insertBlock()
        cur.insertText(text)
    doc = note._text.document()
    for n, (_text, code, level) in enumerate(lines):
        if code:
            note._set_block_marker(doc.findBlockByNumber(n), code, level)


def _read(note):
    out, block = [], note._text.document().begin()
    while block.isValid():
        out.append((block.text(), note._marker_code(block), note._text.block_level(block)))
        block = block.next()
    return out


T, C, L = MARKER_CHECK0, MARKER_CHECK1, MARKER_SQUARE


@pytest.mark.parametrize("lines", [
    [("제목", 0, 0), ("하나", C, 0), ("둘", T, 0), ("셋", C, 0)],
    [("하나", C, 0), ("둘", T, 0)],                       # 첫 줄
    [("하나", C, 0), ("제목", 0, 0), ("목록", L, 1)],       # 다음 줄의 서식이 바뀌지 않는다
    [("", 0, 0), ("하나", C, 0), ("", 0, 0), ("둘", C, 1), ("끝", 0, 0)],
    [("묶음", C, 0), ("딸린 일", T, 1), ("끝낸 딸린 일", C, 1)],
])
def test_only_checked_lines_go(note, lines):
    note.enter_edit_mode()
    _write(note, lines)
    want = [x for x in lines if x[1] != C]
    assert _read(note) == lines
    assert note.delete_checked()
    assert _read(note) == want
    note._text.undo()
    assert _read(note) == lines


def test_a_note_of_only_checked_lines_becomes_empty(note):
    note.enter_edit_mode()
    _write(note, [("하나", C, 0), ("둘", C, 0)])
    assert note.delete_checked()
    assert _read(note) == [("", 0, 0)]
    assert not note.delete_checked()


def test_checked_lines_inside_a_table(note):
    note.enter_edit_mode()
    cur = QTextCursor(note._text.document())
    cur.insertText("위")
    table = cur.insertTable(1, 2, QTextTableFormat())
    left = table.cellAt(0, 0).firstCursorPosition()
    for n, text in enumerate(("하나", "둘", "셋")):
        if n:
            left.insertBlock()
        left.insertText(text)
    table.cellAt(0, 1).firstCursorPosition().insertText("넷")
    doc = note._text.document()
    numbers = {}
    block = doc.begin()
    while block.isValid():
        numbers[block.text()] = block.blockNumber()
        block = block.next()
    for text, code in (("하나", C), ("둘", T), ("셋", C), ("넷", C)):
        note._set_block_marker(doc.findBlockByNumber(numbers[text]), code)
    assert note.delete_checked()
    assert [x[0] for x in _read(note)] == ["위", "둘", "", ""]
    assert not note.has_checked()
    from app.ui.doc_lines import in_table
    assert in_table(doc.findBlockByNumber(1)) and in_table(doc.findBlockByNumber(2))


def _checklist(world):
    note = world.edit(world.win)
    _write(note, [("우유", C, 0), ("빵", T, 0)])
    note._commit_and_release()
    assert world.wait(lambda: "우유" in world.repo.get_note(world.nid).content
                      and not world.server.locks.snapshot())
    return note


def test_the_note_is_asked_once_and_the_history_keeps_the_text(world, monkeypatch):
    note = _checklist(world)
    asked = []
    monkeypatch.setattr(confirm, "ask", lambda *a, **k: asked.append((a[2], k)) or len(asked) > 1)
    told = []
    monkeypatch.setattr(world.win, "_show_notification", lambda text, warn=False: told.append(text))
    before = len(world.repo.list_history(world.nid))
    note.deleteCheckedRequested.emit(world.nid)
    assert asked[0][0] == "체크한 항목 1개를 삭제할까요?" and asked[0][1]["danger"]
    assert "우유" in world.repo.get_note(world.nid).content      # 취소했다
    note.deleteCheckedRequested.emit(world.nid)
    assert world.wait(lambda: "우유" not in world.repo.get_note(world.nid).content)
    assert "빵" in world.repo.get_note(world.nid).content
    assert not note.is_editing() and not world.server.locks.snapshot()
    entries = world.repo.list_history(world.nid)
    assert len(entries) == before + 1
    assert "우유" in max(entries, key=lambda e: e.id).content_before
    assert told == []           # 공유 PC 는 바로 지운다. 지우지 못했다고 하지 않는다


def test_a_reset_on_the_sharing_pc_reports_that_it_was_done(world):
    note = _checklist(world)
    assert note.uncheck_all() and not note.has_checked()
    assert not note.uncheck_all()                               # 해제할 것이 없다


def test_nothing_is_deleted_while_someone_else_edits(world, monkeypatch):
    note = _checklist(world)
    other = world.guest(GUEST)
    theirs = world.edit(other)
    assert world.wait(note.is_locked_by_other)
    told = []
    monkeypatch.setattr(confirm, "ask", lambda *a, **k: True)
    monkeypatch.setattr(world.win, "_show_notification", lambda text, warn=False: told.append(text))
    note.deleteCheckedRequested.emit(world.nid)
    assert told == [i18n.t("sticky.delete_checked_busy")]
    assert theirs.is_editing() and "우유" in world.repo.get_note(world.nid).content
