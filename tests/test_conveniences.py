"""1.2.0 다음에 더한 편의 기능: 모든 메모 잠시 숨기기, 메모 복제, 메모 안에서 검색, 목록 정렬,
폴더로 끌어다 놓기, 점프 목록, 이력 창 검색."""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from app import hotkeys, i18n  # noqa: E402
from app.local_state import FolderIconState, LocalStateStore  # noqa: E402
from app.network.client_base import ClientBase  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui import theme  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402

ME, OTHER = "지우", "서연"


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def note(nid, text="<p>메모</p>", **more):
    return {"id": nid, "version": 1, "color": "#FFE066", "width": 280, "height": 220,
            "content": text, "created_by": ME, "updated_by": ME,
            "updated_at": int(time.time() * 1000), **more}


class FakeClient(ClientBase):
    """보낸 요청을 적어 두기만 한다."""

    def __init__(self):
        super().__init__(ME)
        self.sent: list[tuple] = []

    def create_note(self, color, width, height, folder_id=None, private_owner=None,
                    quiet=False):
        self.sent.append(("create_note", color, width, height, folder_id, private_owner))

    def acquire_lock(self, note_id):
        self.sent.append(("acquire_lock", note_id))

    def release_lock(self, note_id):
        self.sent.append(("release_lock", note_id))

    def update_note(self, note_id, content, color, width, height, expected_version):
        self.sent.append(("update_note", note_id, content, color, width, height))

    def set_note_folder(self, note_id, folder_id):
        self.sent.append(("set_note_folder", note_id, folder_id))


def welcome(client, notes, folders=None):
    client.connectionChanged.emit(True)
    client._dispatch("welcome", {
        "users": [ME, OTHER], "host": OTHER, "locks": {}, "heartbeat_ms": 3000,
        "trash_days": 30, "reminders": {},
        "folders": folders if folders is not None else [
            {"id": "f1", "name": "업무", "color": "#BAFFC9", "private_owner": None}],
        "notes": notes})


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "bring_to_front",
                        lambda self, *, start_editing=False: self.show())
    client = FakeClient()
    win = MainWindow(client=client, local_state=LocalStateStore(tmp_path / "ls.json"),
                     role="guest", settings=AppSettings(fold_animation=False))
    welcome(client, [note("a", "<p>주간 회의</p>"), note("b", "<p>점심</p>", folder_id="f1"),
                     note("c", "<p>장보기</p>")])
    win.resize(780, 600)
    qapp.processEvents()
    yield win
    win._force_quit = True
    win._teardown_stickies()
    win.close()
    win.deleteLater()
    qapp.processEvents()


# ── 모든 메모 잠시 숨기기 ───────────────────────────────────────────────

def _shown(window) -> set[str]:
    return {nid for nid, w in window._stickies.items() if w.isVisible()}


def test_hiding_all_notes_brings_back_what_was_showing(window, qapp):
    window._set_note_visibility("c", False)             # 원래 숨겨 둔 메모
    assert _shown(window) == {"a", "b"}
    window.toggle_hide_all_notes()
    assert window.notes_hidden() and _shown(window) == set()
    # 메모마다의 숨김은 바뀌지 않는다(목록의 '숨김' 수가 그대로다).
    state = window._local.state
    assert [state.get_note_state(n).hidden for n in "abc"] == [False, False, True]
    window.toggle_hide_all_notes()
    assert not window.notes_hidden() and _shown(window) == {"a", "b"}


def test_a_note_opened_while_hiding_is_the_only_one_showing(window, qapp):
    window.set_all_notes_hidden(True)
    window._take_note_out("a")
    assert _shown(window) == {"a"}
    window._set_note_visibility("c", False)
    window._set_note_visibility("c", True)              # 목록에서 표시로 바꾼 메모
    assert _shown(window) == {"a", "c"}
    window._stickies["a"].hideRequested.emit("a")       # 닫은 메모는 다시 감춘다
    assert _shown(window) == {"c"}
    # 남이 만든 메모는 숨기는 동안 나타나지 않는다.
    window._client._dispatch("note_created", {"note": note("d", created_by=OTHER)})
    qapp.processEvents()
    assert "d" not in _shown(window)
    window.set_all_notes_hidden(False)
    assert {"b", "c"} <= _shown(window) and "a" not in _shown(window)


def test_hiding_all_notes_saves_what_was_being_written(window, qapp, monkeypatch):
    done = []
    monkeypatch.setattr(StickyNoteWidget, "_commit_and_release",
                        lambda self: done.append(self.note_id))
    window._stickies["a"]._edit_mode = True
    window.set_all_notes_hidden(True)
    assert done == ["a"]
    window._stickies["a"]._edit_mode = False


def test_folder_icons_hide_with_the_notes(window, qapp):
    window._local.state.folder_icons["f1"] = FolderIconState(40, 40, True)
    window._refresh_folder_icons()
    icon = window._folder_icons["f1"]
    assert icon.isVisible()
    window.set_all_notes_hidden(True)
    assert not icon.isVisible()
    window._refresh_folder_icons()                      # 다시 맞춰도 나타나지 않는다
    assert not icon.isVisible()
    window.set_all_notes_hidden(False)
    assert icon.isVisible()


def test_the_tray_menu_and_a_hotkey_hide_all_notes(window, qapp):
    assert hotkeys.ACT_HIDE_NOTES in hotkeys.ACTIONS
    assert hotkeys.DEFAULTS[hotkeys.ACT_HIDE_NOTES] == {"key": "", "mouse": ""}
    menu = QMenu()
    window._fill_tray_menu(menu)
    texts = [a.text() for a in menu.actions()]
    assert "모든 메모 잠시 숨기기" in texts and "메모 다시 표시" not in texts
    window._on_global_key(hotkeys.ACT_HIDE_NOTES)
    assert window.notes_hidden()
    window._fill_tray_menu(menu)
    texts = [a.text() for a in menu.actions()]
    assert "메모 다시 표시" in texts and "모든 메모 잠시 숨기기" not in texts
    window._on_global_key(hotkeys.ACT_HIDE_NOTES)
    assert not window.notes_hidden()
    menu.deleteLater()


# ── 메모 복제 ──────────────────────────────────────────────────────────

def _created(window, nid, **more):
    """공유 PC 가 새 메모를 만들었다고 알린다(내가 만든 것)."""
    kind, color, width, height, folder_id, private_owner = next(
        s for s in reversed(window._client.sent) if s[0] == "create_note")
    window._client._dispatch("note_created", {"note": note(
        nid, "", color=color, width=width, height=height, folder_id=folder_id,
        private_owner=private_owner, **more)})


def test_duplicating_a_note_copies_its_text_color_size_and_folder(window, qapp):
    window._notes["b"].update(color="#BAE1FF", private_owner=ME)
    window._local.state.set_note_state("b", w=320, h=180)
    window.duplicate_note("b")
    assert window._client.sent[-1] == ("create_note", "#BAE1FF", 320, 180, "f1", ME)
    _created(window, "b2")
    qapp.processEvents()
    assert ("acquire_lock", "b2") in window._client.sent
    window._client.lockGranted.emit("b2")
    sent = [s for s in window._client.sent if s[0] == "update_note"]
    assert sent[-1][1:4] == ("b2", "<p>점심</p>", "#BAE1FF")
    assert window._client.sent[-1] == ("release_lock", "b2")
    assert window._stickies["b2"].isVisible()               # 복제한 메모는 바로 보인다
    assert window._status.currentMessage() == "복제했습니다."


def test_a_duplicate_sits_beside_the_note_it_came_from(window, qapp):
    src = window._stickies["a"]
    src.move(300, 200)
    qapp.processEvents()
    window.duplicate_note("a")
    _created(window, "a2")
    qapp.processEvents()
    at = window._stickies["a2"].pos()
    assert (at.x() - 300, at.y() - 200) == (28, 28)


def test_a_duplicate_gets_its_own_widgets(window, qapp, monkeypatch):
    from PySide6.QtGui import QImage

    from app import widgets
    put = []
    monkeypatch.setattr(window._client, "put_widget",
                        lambda nid, wid, data: put.append((nid, wid, data)))
    window._widgets_ok = True
    image = QImage(8, 8, QImage.Format_ARGB32)
    image.fill(0xFF336699)
    old = widgets.new_id()
    url = widgets.to_data_url(widgets.to_png(image, old, "투표: 점심"))
    html = f'<p>위</p><p><img src="{url}" /></p><p>아래</p>'
    window._client._dispatch("note_updated", {"note": note("a", html, version=2)})
    data = {"kind": "vote", "question": "점심"}
    window._widget_store[old] = ("a", data)
    window.duplicate_note("a")
    queued = window._recreate_queue[-1]
    (new, copied), = queued["widgets"]
    assert new != old and copied == data and copied is not data
    assert widgets.ids_in_html(queued["content"]) == [new]
    assert widgets.label_from_data_url(
        queued["content"].split('src="')[1].split('"')[0]) == "투표: 점심"
    assert widgets.ids_in_html(window._notes["a"]["content"]) == [old]      # 원본은 그대로
    _created(window, "a2")
    assert put == [("a2", new, data)]
    assert window._widget_store[new] == ("a2", data)


def test_duplicate_is_in_the_note_menu_and_the_card_menu(window, qapp, monkeypatch):
    from app.ui import edit_menu
    asked = []
    monkeypatch.setattr(window, "duplicate_note", asked.append)
    card = window._cards["a"]
    card.duplicateRequested.disconnect()
    card.duplicateRequested.connect(asked.append)
    menu = card.build_menu()
    texts = [a.text() for a in menu.actions()]
    assert texts.index("복제") < texts.index("삭제")
    next(a for a in menu.actions() if a.text() == "복제").trigger()
    menu.deleteLater()
    w = window._stickies["a"]
    shown = []
    monkeypatch.setattr(edit_menu, "run_menu", lambda m, pos: shown.append(
        [a for a in m.actions() if a.text() == "복제"]))
    w.duplicateRequested.disconnect()
    w.duplicateRequested.connect(asked.append)
    w._show_more_menu()
    shown[0][0].trigger()
    assert asked == ["a", "a"]


def test_duplicating_needs_a_connection(window, qapp):
    window._client.connectionChanged.emit(False)
    qapp.processEvents()
    before = len(window._client.sent)
    window.duplicate_note("a")
    assert len(window._client.sent) == before and window._recreate_queue == []


# ── 메모 안에서 검색 ───────────────────────────────────────────────────

BODY = "<p>주간 회의 안건</p><p>회의실 예약</p><p>점심</p><p>Meeting 회의록</p>"


def _note_with(window, qapp, html=BODY):
    window._client._dispatch("note_updated", {"note": note("a", html, version=2)})
    qapp.processEvents()
    w = window._stickies["a"]
    w.show()
    qapp.processEvents()
    return w


def test_ctrl_f_opens_a_find_bar_in_the_note(window, qapp):
    from PySide6.QtGui import QKeySequence
    w = _note_with(window, qapp)
    bar = w.find_bar()
    assert not bar.is_open()
    assert any(s.key() == QKeySequence(QKeySequence.Find) for s in w._shortcuts)
    before = w.content_now()
    w.open_find()
    assert bar.is_open() and bar.count.text() == ""
    bar.input.setText("회의")
    assert len(bar.matches()) == 3 and bar.count.text() == "1/3"
    assert len(w._text.extraSelections()) == 3
    bar.step(+1)
    assert bar.count.text() == "2/3"
    bar.step(+1)
    bar.step(+1)                                   # 끝에서 처음으로 돌아온다
    assert bar.count.text() == "1/3"
    bar.step(-1)
    assert bar.count.text() == "3/3"
    bar.input.setText("meeting")                   # 대소문자를 가리지 않는다
    assert bar.count.text() == "1/1" and not bar.next_btn.isEnabled()
    bar.input.setText("없는 말")
    assert bar.count.text() == "0/0" and w._text.extraSelections() == []
    # 본문은 바뀌지 않는다(칠하기만 한다).
    assert w.content_now() == before and not w._text.document().isModified()
    bar.close_bar()
    assert not bar.is_open() and w._text.extraSelections() == []


def test_find_bar_keys(window, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    w = _note_with(window, qapp)
    bar = w.find_bar()
    w.open_find("회의")
    QTest.keyClick(bar.input, Qt.Key_Return)
    assert bar.count.text() == "2/3"
    QTest.keyClick(bar.input, Qt.Key_Return, Qt.ShiftModifier)
    assert bar.count.text() == "1/3"
    QTest.keyClick(bar.input, Qt.Key_Escape)
    assert not bar.is_open()


def test_find_starts_from_the_selected_text(window, qapp):
    from PySide6.QtGui import QTextCursor
    w = _note_with(window, qapp)
    cursor = w._text.textCursor()
    cursor.setPosition(0)
    cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 2)
    w._text.setTextCursor(cursor)
    w.open_find()
    assert w.find_bar().query() == "주간" and w.find_bar().count.text() == "1/1"


def test_find_follows_the_text_while_editing(window, qapp):
    w = _note_with(window, qapp)
    bar = w.find_bar()
    w.open_find("회의")
    w._text.setReadOnly(False)
    cursor = w._text.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    cursor.insertText(" 회의")
    bar._again.timeout.emit()
    assert len(bar.matches()) == 4
    w._text.setReadOnly(True)


def test_a_folded_note_does_not_open_the_find_bar(window, qapp):
    w = _note_with(window, qapp)
    w.open_find("회의")
    w.fold()
    assert not w.find_bar().is_open()
    w._folded = True
    w.open_find("회의")
    assert not w.find_bar().is_open()
    w._folded = False


def test_a_note_opened_from_search_shows_the_word(window, qapp):
    w = _note_with(window, qapp)
    w.hide()
    window._search_input.setText("회의")
    qapp.processEvents()
    window._on_card_clicked("a")
    bar = w.find_bar()
    assert bar.is_open() and bar.query() == "회의" and bar.count.text() == "1/3"
    bar.close_bar()
    # 넣어 둘 때는 열지 않는다.
    w.in_view = lambda: True
    window._on_card_clicked("a")
    assert not bar.is_open()
    del w.in_view
    # 본문에 없는 말(초성, 폴더 이름)로 찾았으면 열지 않는다.
    w.hide()
    window._search_input.setText("ㅎㅇ")
    qapp.processEvents()
    window._on_card_clicked("a")
    assert not bar.is_open()
    # 여러 낱말이면 본문에 있는 첫 낱말로 찾는다.
    assert w.show_found("없는말 점심") and bar.query() == "점심"
    bar.close_bar()
    window._search_input.clear()


def test_quick_find_passes_the_word_to_the_note(window, qapp):
    w = _note_with(window, qapp)
    w.hide()
    window._open_quick_find()
    quick = window._quick_find
    quick._input.setText("예약")
    qapp.processEvents()
    quick._pick()
    assert w.find_bar().is_open() and w.find_bar().query() == "예약"
    w.find_bar().close_bar()
    quick.hide()


# ── 목록 정렬 ──────────────────────────────────────────────────────────

def _sorted_window(qapp, tmp_path, monkeypatch, sort="updated"):
    monkeypatch.setattr(StickyNoteWidget, "bring_to_front",
                        lambda self, *, start_editing=False: None)
    monkeypatch.setattr(AppSettings, "save", lambda self, path=None: None)
    client = FakeClient()
    win = MainWindow(client=client, local_state=LocalStateStore(tmp_path / "ls.json"),
                     role="guest", settings=AppSettings(fold_animation=False, notes_sort=sort))
    welcome(client, [
        note("n1", "<p>다 메모</p>", created_at=3000, updated_at=1000),
        note("n2", "<p>가 메모</p>", created_at=1000, updated_at=3000),
        note("n3", "<p>나 메모</p>", created_at=2000, updated_at=2000),
        note("n10", "<p>2번</p>", created_at=500, updated_at=500),
        note("n11", "<p>10번</p>", created_at=400, updated_at=400)])
    qapp.processEvents()
    return win


def _close(win, qapp):
    win._force_quit = True
    win._teardown_stickies()
    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_the_list_sorts_by_edit_time_creation_time_or_title(qapp, tmp_path, monkeypatch):
    from app.settings import NOTES_SORTS
    assert NOTES_SORTS == ("updated", "created", "title")
    win = _sorted_window(qapp, tmp_path, monkeypatch)
    assert win._visible_card_order() == ["n2", "n3", "n1", "n10", "n11"]
    win.set_notes_sort("created")
    assert win._visible_card_order() == ["n1", "n3", "n2", "n10", "n11"]
    assert win._settings.notes_sort == "created"
    win.set_notes_sort("title")                      # 숫자는 수로 견준다(2번이 10번 앞)
    assert win._visible_card_order() == ["n10", "n11", "n2", "n3", "n1"]
    win.set_notes_sort("updated")
    assert win._visible_card_order() == ["n2", "n3", "n1", "n10", "n11"]
    win.set_notes_sort("모르는 값")
    assert win._settings.notes_sort == "updated"
    _close(win, qapp)


def test_an_edited_note_goes_to_its_place_in_the_order(qapp, tmp_path, monkeypatch):
    win = _sorted_window(qapp, tmp_path, monkeypatch, sort="title")
    assert win._visible_card_order() == ["n10", "n11", "n2", "n3", "n1"]
    # 수정순이 아니면 수정한 메모가 맨 위로 가지 않는다. 제목이 바뀌면 그 자리로 간다.
    win._client._dispatch("note_updated", {"note": note(
        "n1", "<p>다 메모 수정</p>", created_at=3000, updated_at=9000, version=2)})
    assert win._visible_card_order() == ["n10", "n11", "n2", "n3", "n1"]
    win._client._dispatch("note_updated", {"note": note(
        "n1", "<p>1 먼저</p>", created_at=3000, updated_at=9500, version=3)})
    assert win._visible_card_order()[0] == "n1"
    # 새 메모도 제 자리에 놓인다.
    win._client._dispatch("note_created", {"note": note(
        "n4", "<p>나나</p>", created_by=OTHER, created_at=9900, updated_at=9900)})
    assert win._visible_card_order() == ["n1", "n10", "n11", "n2", "n3", "n4"]
    win.set_notes_sort("updated")
    assert win._visible_card_order()[:2] == ["n4", "n1"]
    _close(win, qapp)


def test_pinned_notices_stay_on_top_in_every_order(qapp, tmp_path, monkeypatch):
    win = _sorted_window(qapp, tmp_path, monkeypatch, sort="title")
    win._notices = {"n1": ME}
    win._pin_notices()
    assert win._visible_card_order() == ["n1", "n10", "n11", "n2", "n3"]
    win.set_notes_sort("created")
    assert win._visible_card_order() == ["n1", "n3", "n2", "n10", "n11"]
    win._notices = {}
    win._pin_notices()                               # 공지에서 내리면 제 차례로
    assert win._visible_card_order() == ["n1", "n3", "n2", "n10", "n11"]
    win.set_notes_sort("title")
    assert win._visible_card_order() == ["n10", "n11", "n2", "n3", "n1"]
    _close(win, qapp)


def test_the_sort_button_opens_a_menu_of_three(qapp, tmp_path, monkeypatch):
    from app.ui import edit_menu
    win = _sorted_window(qapp, tmp_path, monkeypatch)
    assert win._sort_btn.text() == "수정순" and win._sort_btn.toolTip() == "정렬"
    shown = []

    def run(menu, pos):
        shown.append([(a.text(), a.isChecked()) for a in menu.actions()])
        menu.actions()[2].trigger()

    monkeypatch.setattr(edit_menu, "run_menu", run)
    win._sort_btn.click()
    assert shown == [[("수정순", True), ("생성순", False), ("제목순", False)]]
    assert win._settings.notes_sort == "title" and win._sort_btn.text() == "제목순"
    # 옆의 크기 단추와 같은 모양이다.
    assert win._sort_btn.styleSheet() == win._size_btn.styleSheet()
    assert win._sort_btn.sizeHint().height() == win._size_btn.sizeHint().height()
    _close(win, qapp)


def test_an_unknown_sort_in_the_settings_file_falls_back(tmp_path):
    import json
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"notes_sort": "size"}), encoding="utf-8")
    assert AppSettings.load(path).notes_sort == "updated"
    path.write_text(json.dumps({"notes_sort": "title"}), encoding="utf-8")
    assert AppSettings.load(path).notes_sort == "title"


def test_the_sort_button_moves_beside_the_search_when_narrow(window, qapp):
    hdr = window._hdr
    window.resize(820, 460)
    window.show()
    qapp.processEvents()
    assert hdr.indexOf(window._sort_btn) == hdr.indexOf(window._size_btn) - 1
    window.hide()
    window._apply_narrow(True)
    assert window._sort_btn.parentWidget() is window._narrow_search
    window._apply_narrow(False)
    hdr = window._hdr
    assert hdr.indexOf(window._sort_btn) == hdr.indexOf(window._size_btn) - 1
    window.open_trash()
    assert window._sort_btn.isHidden()                  # 휴지통에는 정렬이 없다
    window._choose_place("all", "")
    assert not window._sort_btn.isHidden()


# ── 목록의 메모를 폴더로 끌어다 놓기 ───────────────────────────────────

def _drop_on(rail, button, ids, kind="drop"):
    """옆줄의 줄 위에 끌어 온 메모를 올리거나 놓는다."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QDragMoveEvent, QDropEvent

    from app.ui import main_shell as shell
    at = QPointF(button.mapTo(rail, QPoint(20, button.height() // 2)))
    mime = shell.notes_mime(ids)
    make = QDropEvent if kind == "drop" else QDragMoveEvent
    event = make(at.toPoint() if kind != "drop" else at, Qt.MoveAction, mime,
                 Qt.LeftButton, Qt.NoModifier)
    event._mime = mime                                   # 이벤트가 쓰는 동안 살려 둔다
    (rail.dropEvent if kind == "drop" else rail.dragMoveEvent)(event)
    return event


def test_a_card_dragged_onto_a_folder_moves_the_note(window, qapp):
    window.show()
    qapp.processEvents()
    rail = window._rail
    folder, loose = rail.folders["f1"], rail.folders[""]
    event = _drop_on(rail, folder, ["a"], kind="move")
    assert event.isAccepted() and folder.is_drop_target()
    event = _drop_on(rail, folder, ["a"])
    assert event.isAccepted() and not folder.is_drop_target()
    assert window._client.sent[-1] == ("set_note_folder", "a", "f1")
    assert window._notes["a"]["folder_id"] == "f1"
    assert window._status.currentMessage() == "'업무' 폴더로 이동했습니다."
    # 이미 그 폴더에 있는 메모는 보내지 않는다.
    before = len(window._client.sent)
    _drop_on(rail, rail.folders["f1"], ["a"])
    assert len(window._client.sent) == before
    # 미분류 줄에 놓으면 폴더에서 나온다.
    _drop_on(rail, rail.folders[""], ["b"])
    assert window._client.sent[-1] == ("set_note_folder", "b", None)
    assert loose is not None
    window.hide()


def test_only_folder_rows_take_a_drop(window, qapp):
    from PySide6.QtCore import QMimeData, QPoint, Qt
    from PySide6.QtGui import QDragMoveEvent
    window.show()
    qapp.processEvents()
    rail = window._rail
    place = rail.places["all"]
    event = _drop_on(rail, place, ["a"], kind="move")     # '전체 메모' 줄은 받지 않는다
    assert not event.isAccepted()
    other = QMimeData()
    other.setText("다른 것")
    at = rail.folders["f1"].mapTo(rail, QPoint(20, 10))
    event = QDragMoveEvent(at, Qt.MoveAction, other, Qt.LeftButton, Qt.NoModifier)
    rail.dragMoveEvent(event)
    assert not event.isAccepted() and not rail.folders["f1"].is_drop_target()
    window.hide()


def test_dragging_a_selected_card_takes_the_whole_selection(window, qapp, monkeypatch):
    from app.ui import main_shell as shell
    window.show()
    qapp.processEvents()
    ran = []
    monkeypatch.setattr(shell, "run_drag", lambda drag: ran.append(
        shell.dragged_note_ids(drag.mimeData())))
    assert window._card_drag_ids("a") == ["a"]
    window._cards["a"].dragRequested.emit("a")
    window._select_btn.setChecked(True)
    window._on_card_clicked("a")
    window._on_card_clicked("c")
    assert sorted(window._card_drag_ids("a")) == ["a", "c"]
    assert window._card_drag_ids("b") == ["b"]              # 선택하지 않은 카드는 하나만
    window._cards["c"].dragRequested.emit("c")
    assert ran[0] == ["a"] and sorted(ran[1]) == ["a", "c"]
    _drop_on(window._rail, window._rail.folders["f1"], ran[1])
    moved = {s[1] for s in window._client.sent if s[0] == "set_note_folder"}
    assert moved == {"a", "c"} and not window._selection_mode
    assert window._status.currentMessage() == "2개를 '업무' 폴더로 이동했습니다."
    window.hide()


def test_a_card_starts_a_drag_only_after_the_mouse_travels(window, qapp):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    window.show()
    qapp.processEvents()
    card = window._cards["a"]
    asked, clicked = [], []
    card.dragRequested.disconnect()
    card.dragRequested.connect(asked.append)
    card.clicked.disconnect()
    card.clicked.connect(clicked.append)
    start = QPoint(60, card.height() // 2)
    QTest.mousePress(card, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(card, start + QPoint(2, 0))
    assert asked == []
    QTest.mouseMove(card, start + QPoint(40, 6))
    assert asked == ["a"]
    QTest.mouseRelease(card, Qt.LeftButton, Qt.NoModifier, start + QPoint(40, 6))
    assert clicked == []                                 # 끈 것은 누른 것이 아니다
    # 휴지통과 폴더 창의 카드는 끌리지 않는다.
    from app.ui.note_card import NoteCard
    plain = NoteCard(note("z"), True)
    plain.dragRequested.connect(asked.append)
    plain.resize(300, 60)
    plain.show()
    QTest.mousePress(plain, Qt.LeftButton, Qt.NoModifier, QPoint(60, 20))
    QTest.mouseMove(plain, QPoint(120, 30))
    QTest.mouseRelease(plain, Qt.LeftButton, Qt.NoModifier, QPoint(120, 30))
    assert asked == ["a"]
    plain.close()
    window.hide()


# ── 작업 표시줄 목록 ───────────────────────────────────────────────────

def test_the_jump_list_has_find_and_clipboard_tasks():
    from app import ipc, win_jumplist
    tasks = win_jumplist.extra_tasks()
    assert [t[0] for t in tasks] == ["--find", "--clip-note --no-cursor"]
    assert [t[1] for t in tasks] == ["메모 검색", "클립보드로 새 메모"]
    assert all(t[2].endswith(".") for t in tasks)
    assert ipc.find_command(["app.exe", "--find"]) == ipc.CMD_FIND
    assert ipc.find_command(["app.exe"]) is None
    # 우클릭 메뉴의 것은 전처럼 마우스 자리에, 작업 표시줄의 것은 기본 자리에 만든다.
    assert ipc.clip_note_command(["app.exe", "--clip-note"]) == ipc.CMD_CLIP_NOTE_HERE
    assert ipc.clip_note_command(["app.exe", "--clip-note", "--no-cursor"]) == ipc.CMD_CLIP_NOTE
    assert ipc.clip_note_command(["app.exe", "--no-cursor"]) is None


def test_the_jump_list_registers_three_tasks(monkeypatch):
    import sys

    from app import config, packaging, win_jumplist
    if not getattr(win_jumplist, "_COMTYPES_OK", False):
        pytest.skip("comtypes 가 없다")
    made = []

    class Fake:
        def __getattr__(self, name):
            return lambda *a, **k: (0, None) if name == "BeginList" else self

    monkeypatch.setattr(config, "isolated_run", lambda: False)
    monkeypatch.setattr(packaging, "is_packaged", lambda: False)
    monkeypatch.setattr(win_jumplist, "CoCreateInstance", lambda *a, **k: Fake())
    monkeypatch.setattr(win_jumplist, "_make_task",
                        lambda **k: made.append((k["arguments"], k["title"])) or object())
    win_jumplist.register(exe_path=sys.executable)
    assert made == [("--new-note", "새 메모"), ("--find", "메모 검색"),
                    ("--clip-note --no-cursor", "클립보드로 새 메모")]


def test_commands_from_the_jump_list_reach_the_window(window, qapp, monkeypatch):
    from app import ipc
    seen = []
    monkeypatch.setattr(window, "_open_quick_find", lambda: seen.append("find"))
    monkeypatch.setattr(window, "handle_clip_note_request",
                        lambda spot=None: seen.append(("clip", spot)))
    window.handle_ipc_command(ipc.CMD_FIND)
    window.handle_ipc_command(ipc.CMD_CLIP_NOTE)
    assert seen == ["find", ("clip", None)]
    window.handle_ipc_command(ipc.CMD_CLIP_NOTE_HERE)
    assert seen[-1][0] == "clip" and seen[-1][1] is not None


# ── 수정 이력 창의 검색 ────────────────────────────────────────────────

def _history_entry(note_id, action, who, at, before, after):
    return {"note_id": note_id, "user": who, "action": action,
            "content_before": before, "content_after": after,
            "color_before": "#FFE066", "color_after": "#FFE066",
            "session_start": at - 1, "session_end": at, "id": at}


@pytest.fixture
def history(qapp):
    from app.ui.history_viewer import HistoryViewer
    v = HistoryViewer()
    v.set_notes([note("n1", "<p>주간 회의</p><p>3시 회의실</p>"),
                 note("n2", "<p>장보기</p><p>우유</p>")])
    v.set_entries([
        _history_entry("n1", "create", "지우", 100, None, ""),
        _history_entry("n1", "update", "지우", 200, "", "<p>주간 회의</p><p>2시</p>"),
        _history_entry("n1", "update", "민수", 300, "<p>주간 회의</p><p>2시</p>",
                       "<p>주간 회의</p><p>3시 회의실</p>"),
        _history_entry("n2", "update", "민수", 400, "", "<p>장보기</p><p>우유</p>"),
    ])
    v.show()
    qapp.processEvents()
    yield v
    v.close()
    v.deleteLater()


def _history_rows(v):
    from PySide6.QtCore import Qt
    return [v._list.item(i).data(Qt.UserRole)["id"] for i in range(v._list.count())]


def test_history_search_filters_by_body_name_and_person(history, qapp):
    assert _history_rows(history) == [400, 300, 200, 100]
    history.set_search("회의실")                       # 그 시점의 본문
    assert _history_rows(history) == [300]
    history.set_search("장보기")                       # 메모 이름
    assert _history_rows(history) == [400]
    history.set_search("민수")                         # 수정한 사람
    assert _history_rows(history) == [400, 300]
    history.set_search("민수 회의")                    # 모든 말이 맞아야 한다
    assert _history_rows(history) == [300]
    history.set_search("ㅈㅂㄱ")                       # 초성은 이름에서만
    assert _history_rows(history) == [400]
    history.set_search("")
    assert _history_rows(history) == [400, 300, 200, 100]
    # 메모 하나만 볼 때도 그 안에서 거른다.
    history.select_note("n1")
    history.set_search("2시")
    assert _history_rows(history) == [300, 200]


def test_history_search_with_no_match_offers_to_clear(history, qapp):
    history.set_search("없는말")
    assert history._list.isHidden() and not history._no_match.isHidden()
    assert history._no_match_text.text() == "'없는말'에 맞는 이력이 없습니다"
    history._no_match_clear.click()
    assert history.search_query() == "" and history._search_input.text() == ""
    assert not history._list.isHidden() and history._no_match.isHidden()
    assert len(_history_rows(history)) == 4


def test_history_search_marks_the_words_in_the_chosen_entry(history, qapp):
    history.set_search("회의실")
    history._list.setCurrentRow(0)
    marks = history._detail.extraSelections()
    assert [m.cursor.selectedText() for m in marks] == ["회의실"]
    # 찾는 말을 지우면 칠한 것도 사라지고, 고른 이력은 그대로다.
    history.set_search("")
    assert history._detail.extraSelections() == []
    assert history._current_entry["id"] == 300


def test_history_search_keys(history, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence, QShortcut
    from PySide6.QtTest import QTest
    assert any(s.key() == QKeySequence(QKeySequence.Find)
               for s in history.findChildren(QShortcut))
    history.focus_search()
    history._search_input.setText("회의")
    history._search_timer.stop()
    history._apply_search()
    QTest.keyClick(history._search_input, Qt.Key_Escape)     # 글이 있으면 지우기만 한다
    assert history._search_input.text() == "" and history.isVisible()


# ── 좁은 창의 설정과 수정 이력 ─────────────────────────────────────────

def test_a_narrow_window_still_has_settings_and_history(window, qapp, monkeypatch):
    opened = []
    monkeypatch.setattr(window, "_open_settings", lambda: opened.append("settings"))
    button = window._narrow_settings_btn
    window.resize(820, 460)
    window.show()
    qapp.processEvents()
    assert button.isHidden() and window._rail.settings_button.isVisible()
    window.resize(window.minimumWidth(), 460)
    qapp.processEvents()
    assert button.isVisible() and not window._rail.isVisible()
    assert button.toolTip() == "설정" == button.accessibleName()
    button.clicked.disconnect()
    button.clicked.connect(window._open_settings)
    button.click()
    assert opened == ["settings"]
    menu = window._folder_selector_menu()
    assert [a.text() for a in menu.actions() if not a.isSeparator()][-1] == "수정 이력"
    window.resize(820, 460)
    qapp.processEvents()
    assert button.isHidden()
    window.hide()


def test_the_round_buttons_have_no_blue_ring(window, qapp):
    """사용자 아이콘과 설정 단추: 창이 앞으로 나오거나 메뉴가 닫히면서 돌아온 초점에는 아무것도
    그리지 않고, Tab 으로 옮겨 오면 마우스를 올렸을 때와 같은 회색 동그라미만 그린다."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    window.resize(window.minimumWidth(), 460)
    window.show()
    qapp.processEvents()
    blue = QColor(theme.COLOR_FOCUS).rgb()
    for button in (window._me_btn, window._narrow_settings_btn):
        plain = button.grab().toImage()
        for reason, marked in ((Qt.ActiveWindowFocusReason, False), (Qt.PopupFocusReason, False),
                               (Qt.TabFocusReason, True)):
            button.setFocus(reason)
            button.setProperty("kbFocus", marked)       # KeyboardFocusMarker 가 붙이는 속성
            if not button.hasFocus():
                continue                                # 창을 앞으로 내지 못하는 환경
            image = button.grab().toImage()
            assert (image != plain) is marked
            assert all(image.pixel(x, y) != blue
                       for x in range(image.width()) for y in range(image.height()))
            button.clearFocus()
    window.hide()


def test_the_header_folds_before_its_title_is_cut(window, qapp):
    window.show()
    edge = window._narrow_below()
    for width, narrow in ((edge, False), (edge - 1, True)):
        window.resize(width, 460)
        qapp.processEvents()
        title = window._place_title
        assert window._rail.isHidden() is narrow
        assert title.width() >= title.fontMetrics().horizontalAdvance(i18n.t("main.place_all"))
    window.hide()
