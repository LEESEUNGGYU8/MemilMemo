"""메모 안 동영상과 슬라이드: 추가하기, 공유 PC 와 나누기, 재생, 쪽 넘기기, 전체 화면."""
from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import attachments as at  # noqa: E402
from app import file_insert, i18n, media_files, widgets  # noqa: E402
from app.ui import edit_menu, media_save, theme  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402
from app.widgets.media import TOP  # noqa: E402
from tests import media_samples as samples  # noqa: E402
from tests.two_pcs import GUEST, World  # noqa: E402

@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    # 창이 앞에 나왔다고 스스로 편집을 시작하지 않게 한다.
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    w = World(qapp, tmp_path)
    yield w
    w.close()


def key(target, code, mod=Qt.NoModifier):
    target.keyPressEvent(QKeyEvent(QEvent.KeyPress, code, mod))


def click(window, x, y):
    for kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
        QApplication.sendEvent(window, QMouseEvent(
            kind, QPointF(x, y), window.mapToGlobal(QPointF(x, y)), Qt.LeftButton,
            Qt.LeftButton if kind == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier))


# ── 추가하기 ──

def test_a_video_added_on_the_host_plays_on_a_guest(world):
    path = samples.video(world.tmp / "행사.avi", dark=10)
    guest = world.guest()
    note, wid = world.add(world.win, path)
    assert world.data(world.win, wid)["state"] == "loading"
    assert world.wait(lambda: world.data(guest, wid).get("state") == "ready")
    data = world.data(guest, wid)
    assert (data["name"], data["pw"], data["ph"]) == ("행사.avi", 320, 180)
    assert 2800 <= data["duration"] <= 3200
    assert set(at.hashes_in(json.dumps(data))) == {data["file"][0], data["poster"][0]}
    # 첫 장면이 검으면 뒤의 장면을 쓴다.
    poster = world.win._media.hub.image(data["poster"])
    assert poster.pixelColor(300, 150).lightness() > 200
    # 본문에는 그림만 있고 파일은 보관함에 있다.
    note._commit_and_release()
    content = world.repo.get_note(world.nid).content
    assert widgets.ids_in_html(content) == [wid] and data["file"][0] not in content
    assert len(content) < 40_000
    # 참여 PC 가 받아서 재생한다.
    there = guest._stickies[world.nid]
    there.show()
    assert world.wait(lambda: guest._media.hub.have(data["file"]))
    editor = there._widget_views[wid].editor
    editor.act("toggle")
    assert world.wait(lambda: editor.view.get("frame") is not None
                      and editor.player.position() > 100)
    assert editor.player.playing()
    there.hide()
    assert editor.player is None                # 숨긴 메모는 재생하지 않는다


def test_a_pdf_becomes_slides_that_turn_like_powerpoint(world):
    path = samples.pdf(world.tmp / "발표.pdf", 5)
    note, wid = world.add(world.win, path, file_insert.M_SLIDES)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    data = world.data(world.win, wid)
    assert len(data["pages"]) == 5 and data["source"] == "pdf"
    editor = note._widget_views[wid].editor
    for code, page in ((Qt.Key_Right, 1), (Qt.Key_Space, 2), (Qt.Key_PageDown, 3),
                       (Qt.Key_Left, 2), (Qt.Key_Backspace, 1), (Qt.Key_End, 4),
                       (Qt.Key_Right, 4), (Qt.Key_Home, 0), (Qt.Key_PageUp, 0)):
        key(editor, code)
        assert editor.page() == page, code
    key(editor, Qt.Key_4)
    key(editor, Qt.Key_Return)
    assert editor.page() == 3
    # 쪽을 넘겨도 위젯 데이터는 바뀌지 않는다(저마다 자기 쪽을 본다).
    assert world.data(world.win, wid) == data


def test_a_wrong_file_says_why_and_can_be_removed(world):
    bad = world.tmp / "아님.mp4"
    bad.write_bytes(b"not a video at all" * 10)
    note, wid = world.add(world.win, str(bad))
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "failed")
    assert world.data(world.win, wid)["error"] == "format"
    note.delete_widget(wid)
    assert wid not in note._widget_views and not world.win._media.busy()


def test_an_old_sharing_pc_gets_a_link_instead(qapp, tmp_path):
    w = World(qapp, tmp_path, files=False)
    try:
        path = samples.video(tmp_path / "행사.avi", frames=5)
        guest = w.guest()
        assert guest._client.files_ok() is False
        note, wid = w.add(guest, path)
        assert wid is None and "행사.avi" in note._text.toPlainText()
        assert note._lock_label.text() == i18n.t("attach.media_host_old")
    finally:
        w.close()


def test_powerpoint_files_become_links_without_powerpoint(world, monkeypatch):
    monkeypatch.setattr(media_files, "has_powerpoint", lambda: False)
    deck = world.tmp / "발표.pptx"
    deck.write_bytes(b"PK\x03\x04")
    note, wid = world.add(world.win, str(deck))
    assert wid is None and "발표.pptx" in note._text.toPlainText()
    assert note._lock_label.text() == i18n.t("attach.no_powerpoint")


# ── 상단바의 첨부 방식 ──

def choose_mode(note, wid, mode, monkeypatch):
    """상단바의 '첨부 방식'을 눌러 ``mode`` 를 선택한다. 메뉴의 (글, 체크)를 돌려준다."""
    seen = []

    def run(menu, _pos):
        seen.extend((a.text(), a.isChecked()) for a in menu.actions())
        next(a for a in menu.actions() if a.text() == i18n.t("attach.mode_" + mode)).trigger()

    monkeypatch.setattr(edit_menu, "run_menu", run)
    note._sync_widget_views()
    editor = note._widget_views[wid].editor
    hit = editor.find_hit(local="mode")
    assert hit is not None and hit.x < 10 and hit.y + hit.h <= TOP      # 상단바의 왼쪽
    editor.trigger(dict(hit.action), editor.canvas.hit_rect(hit))
    return seen


def link_modes(note, name, mode, monkeypatch):
    """링크의 우클릭 메뉴에서 '첨부 방식'의 ``mode`` 를 선택한다. 하위 메뉴의 (글, 체크)를
    돌려준다. 하위 메뉴가 없으면 빈 목록."""
    seen = []

    def run(menu, _pos):
        sub = next((a.menu() for a in menu.actions()
                    if a.menu() and a.text() == i18n.t("attach.mode_button")), None)
        for act in sub.actions() if sub is not None else []:
            mark = act.defaultWidget()._text_lbl.styleSheet()
            seen.append((act.text(), "font-weight: 700" in mark))
            if act.text() == i18n.t("attach.mode_" + mode):
                act.trigger()

    monkeypatch.setattr(edit_menu, "run_menu", run)
    at = note._text.toPlainText().index(name) + 2
    note._show_link_menu(note._text.link_at(at)[2], QPoint(), at)
    return seen


def test_switching_to_a_link_stops_the_work(world, monkeypatch):
    path = samples.video(world.tmp / "행사.avi")
    note, wid = world.add(world.win, path)
    assert note._text.attach_button() is None           # 재생기를 덮는 단추는 없다
    seen = choose_mode(note, wid, "link", monkeypatch)
    assert seen == [("동영상 재생", True), ("링크", False), ("파일", False)]
    assert "행사.avi" in note._text.toPlainText()
    assert not world.win._media.busy()
    note._sync_widget_views()
    assert wid not in note._widget_views


def test_the_mode_changes_after_the_edit_has_ended(world, monkeypatch):
    """탐색기에서 끌어다 놓으면 넣자마자 편집이 끝난다. 그 뒤에 바꿔도 저장된다."""
    path = samples.video(world.tmp / "행사.avi")
    note = world.edit(world.win)
    note._text.setPlainText("앞글 뒷글\n다음 줄")
    cursor = note._text.textCursor()
    cursor.setPosition(3)                               # 줄 가운데
    note._text.setTextCursor(cursor)
    note._text.attach_files([path])
    wid = next(iter(note._widget_data))
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    note._commit_and_release()
    assert world.wait(lambda: wid in widgets.ids_in_html(world.repo.get_note(world.nid).content))
    choose_mode(note, wid, "link", monkeypatch)
    stored = lambda: world.repo.get_note(world.nid).content         # noqa: E731
    assert world.wait(lambda: "행사.avi</span></a>" in stored())
    assert widgets.ids_in_html(stored()) == []
    # 둘레의 글과 줄은 바뀌지 않는다.
    lines = [line.strip() for line in note._text.toPlainText().split("\n")]
    assert lines[0] == "앞글 뒷글" and lines[1].endswith("행사.avi") and lines[2] == "다음 줄"
    # 링크로 바꾼 뒤에는 단추가 없다. 우클릭 메뉴로 다시 재생기로(편집은 끝나 있다).
    note._commit_and_release()
    assert not note.is_editing() and note._text.attach_button() is None
    assert link_modes(note, "행사.avi", "player", monkeypatch) == [
        ("동영상 재생", False), ("링크", True), ("파일", False)]
    assert world.wait(lambda: len(widgets.ids_in_html(stored())) == 1)
    assert "행사.avi</span></a>" not in stored() and "뒷글" in stored() and "다음 줄" in stored()


def test_a_pdf_offers_its_own_modes(world, monkeypatch):
    path = samples.pdf(world.tmp / "발표.pdf", 2)
    note, wid = world.add(world.win, path, file_insert.M_SLIDES)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    assert choose_mode(note, wid, "link", monkeypatch) == [
        ("링크", False), ("슬라이드", True), ("파일", False)]
    note._text.document().undo()                        # 한 번에 슬라이드로 돌아온다
    note._sync_widget_views()
    assert wid in note._widget_views and "발표.pdf" not in note._text.toPlainText()


def test_the_first_link_has_the_button_on_its_line(world, monkeypatch):
    """PDF 는 처음에 링크로 들어간다. 단추는 그 링크와 같은 줄, 글 뒤에 있다. 슬라이드로
    바꿨다가 링크로 되돌리면 단추는 없고 우클릭 메뉴에서 바꾼다."""
    path = samples.pdf(world.tmp / "발표.pdf", 2)
    note, wid = world.add(world.win, path)
    text = note._text
    assert wid is None and text.attach_button() is not None
    run = text.link_at(text.toPlainText().index("발표.pdf") + 1)
    row = text.cursorRect(text._cursor_at(run[1]))
    button = text.attach_button().geometry()
    assert button.top() < row.bottom() and button.bottom() > row.top()      # 같은 줄
    assert button.left() == row.right() + 8
    text._switch_attachment("slides")
    wid = next(iter(note._widget_data))
    assert text.attach_button() is None
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    choose_mode(note, wid, "link", monkeypatch)
    assert "발표.pdf" in text.toPlainText() and text.attach_button() is None
    assert link_modes(note, "발표.pdf", "slides", monkeypatch) == [
        ("링크", True), ("슬라이드", False), ("파일", False)]
    assert "발표.pdf" not in text.toPlainText()


def test_a_moved_file_is_saved_first_and_then_linked(world, monkeypatch):
    path = samples.video(world.tmp / "행사.avi")
    note, wid = world.add(world.win, path)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    os.remove(path)
    dest = str(world.tmp / "새 자리.avi")
    monkeypatch.setattr(media_save.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (dest, "")))
    choose_mode(note, wid, "link", monkeypatch)
    assert world.wait(lambda: "새 자리.avi" in note._text.toPlainText())
    assert os.path.getsize(dest) == world.data(world.win, wid)["file"][1]


def test_only_the_person_who_added_the_file_sees_the_mode(world):
    path = samples.video(world.tmp / "행사.avi")
    guest = world.guest()
    note, wid = world.add(world.win, path)
    assert world.wait(lambda: world.data(guest, wid).get("state") == "ready")
    there = guest._stickies[world.nid]
    there.show()
    assert world.wait(lambda: wid in there._widget_views)
    assert there._widget_views[wid].editor.find_hit(local="mode") is None
    mine = note._widget_views[wid].editor
    assert mine.find_hit(local="mode") is not None
    # 다른 사람이 편집하는 동안에는 바꾸지 않고 누가 편집 중인지 알린다.
    note._commit_and_release()
    note.set_lock_holder(GUEST)
    note._change_media_mode(wid, "link")
    assert note._pending_switches == [] and wid in note._widget_views
    note.set_lock_holder(None)


def test_the_source_path_stays_on_this_pc(world):
    path = samples.video(world.tmp / "행사.avi")
    _note, wid = world.add(world.win, path)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    data = world.data(world.win, wid)
    assert str(world.tmp) not in json.dumps(data, ensure_ascii=False)
    media = world.win._media
    assert media.source_of("", data) == os.path.abspath(path)       # 복제한 메모의 위젯도 안다
    assert media._read_sources() == media._sources


# ── 크기 바꾸기 ──

def test_the_widget_follows_the_hand_while_it_is_resized(world):
    path = samples.video(world.tmp / "행사.avi")
    note, wid = world.add(world.win, path)
    note.resize(640, 520)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    world.wait(lambda: False, 0.1)
    block = note._widget_views[wid]
    block.begin_resize()
    for width in (400, 390, 341, 300):
        block.resize_to(width)
        assert block.width() == width                   # 손이 멈추기를 기다리지 않는다
    block.resize_to(304)
    block.end_resize()
    assert block.width() == 300                         # 답이 오기 전에도 옛 폭으로 튀지 않는다
    assert world.wait(lambda: world.data(world.win, wid).get("w") == 300)
    world.wait(lambda: False, 0.1)
    assert block.width() == 300 and block.preview_width == 0
    # 손잡이를 누르기만 하면 크기가 바뀌지 않는다.
    sent = []
    block.opRequested.connect(sent.append)
    block.begin_resize()
    block.end_resize()
    assert sent == []


def test_a_refused_size_goes_back(world):
    path = samples.video(world.tmp / "행사.avi")
    note, wid = world.add(world.win, path)
    note.resize(640, 520)
    assert world.wait(lambda: wid in note._widget_views)
    world.wait(lambda: False, 0.1)
    block = note._widget_views[wid]
    before = block.width()
    block.opRequested.disconnect()                      # 공유 PC 가 답하지 않는다
    block._hold.setInterval(50)
    block.begin_resize()
    block.resize_to(260)
    block.end_resize()
    assert block.width() == 260
    assert world.wait(lambda: block.width() == before, 2)


def test_undo_and_redo_bring_the_video_back(world):
    path = samples.video(world.tmp / "행사.avi")
    note, wid = world.add(world.win, path)
    note._text.document().undo()
    note._sync_widget_views()
    assert not world.win._media.busy()
    note._text.document().redo()
    note._sync_widget_views()
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")


def test_work_cut_by_closing_the_app_goes_on_next_time(world):
    path = samples.video(world.tmp / "행사.avi")
    guest = world.guest()
    _note, wid = world.add(guest, path)
    assert world.wait(lambda: wid in world.win._widget_store)
    guest.stop_media()
    root = world.tmp / GUEST / at.FOLDER
    assert wid in json.loads((root / "pending.json").read_text(encoding="utf-8"))
    guest._client.stop()
    assert world.data(world.win, wid)["state"] == "loading"
    again = world.guest()
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    assert world.wait(lambda: not again._media.busy())
    assert not (root / "pending.json").exists()


def test_the_stored_picture_follows_when_nobody_is_editing(world):
    path = samples.pdf(world.tmp / "발표.pdf", 2)
    note, wid = world.add(world.win, path, file_insert.M_SLIDES)
    note._commit_and_release()
    note.hide()
    early = world.repo.get_note(world.nid)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    assert world.wait(lambda: world.repo.get_note(world.nid).version > early.version)
    late = world.repo.get_note(world.nid)
    assert late.content != early.content and widgets.ids_in_html(late.content) == [wid]
    assert not note.is_editing() and world.server.locks.holder(world.nid) is None


def test_a_copy_of_the_note_keeps_the_video(world):
    path = samples.video(world.tmp / "행사.avi", frames=10)
    note, wid = world.add(world.win, path)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    note._commit_and_release()
    world.win.duplicate_note(world.nid)
    assert world.wait(lambda: len(world.win._widget_store) == 2)
    copy = next(w for w in world.win._widget_store if w != wid)
    assert world.data(world.win, copy)["file"] == world.data(world.win, wid)["file"]


# ── 전체 화면 ──

def test_the_slide_show_ends_on_a_black_screen(world):
    path = samples.pdf(world.tmp / "발표.pdf", 3)
    note, wid = world.add(world.win, path, file_insert.M_SLIDES)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    editor = note._widget_views[wid].editor
    editor.go(1)
    key(editor, Qt.Key_F5, Qt.ShiftModifier)
    show = editor._show
    assert show.isVisible() and show.page() == 1
    click(show, 50, 50)
    assert show.page() == 2 and not show.ended()
    key(show, Qt.Key_Right)
    assert show.ended()
    key(show, Qt.Key_Left)
    assert not show.ended() and show.page() == 2
    key(show, Qt.Key_B)
    assert show._cover is not None
    key(show, Qt.Key_Space)                 # 가린 화면을 걷기만 하고 넘기지 않는다
    assert show._cover is None and show.page() == 2
    key(show, Qt.Key_1)
    key(show, Qt.Key_Return)
    assert show.page() == 0
    show.grab()
    key(show, Qt.Key_Escape)
    assert world.wait(lambda: editor._show is None)
    assert editor.page() == 0
    key(editor, Qt.Key_End)
    key(editor, Qt.Key_F5)                  # 처음부터
    assert editor._show.page() == 0
    editor._show.close()


def test_the_video_window_keeps_playing_where_it_was(world):
    path = samples.video(world.tmp / "행사.avi", frames=200)
    note, wid = world.add(world.win, path)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    assert world.wait(lambda: wid in note._widget_views)      # 배치는 조금 뒤에 한다
    editor = note._widget_views[wid].editor
    editor.act("toggle")
    assert world.wait(lambda: editor.player.position() > 200)
    editor.open_full()
    window = editor._full
    assert window.isVisible() and editor.player.playing()
    window.grab()
    key(window, Qt.Key_Right)
    assert world.wait(lambda: editor.player.position() > 4500)
    key(window, Qt.Key_Space)
    assert not editor.player.playing()
    key(window, Qt.Key_Escape)
    assert world.wait(lambda: editor._full is None)
    assert editor.player is not None


def test_removing_the_widget_closes_its_window(world):
    path = samples.pdf(world.tmp / "발표.pdf", 3)
    note, wid = world.add(world.win, path, file_insert.M_SLIDES)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    editor = note._widget_views[wid].editor
    editor.open_full()
    show = editor._show
    closed = []
    show.closed.connect(lambda: closed.append(True))
    note.delete_widget(wid)
    assert world.wait(lambda: bool(closed))


# ── 파일 저장 ──

def test_the_saved_name_never_trusts_the_note():
    video = {"kind": "video", "name": "..\\..\\몰래.exe"}
    assert media_save.file_name(video, b"\0\0\0\x18ftypmp42") == "몰래.exe.mp4".replace(
        "몰래", "_.._몰래")
    assert media_save.file_name({"kind": "video", "name": "행사.mov"}) == "행사.mov"
    assert media_save.file_name(
        {"kind": "slides", "source": "pdf", "name": "a.pptx"}) == "a.pptx.pdf"
    assert media_save.file_name({"kind": "slides", "source": "ppt", "name": ""}).endswith(".pptx")


def test_the_original_file_can_be_saved_again(world, monkeypatch):
    path = samples.video(world.tmp / "행사.avi", frames=10)
    note, wid = world.add(world.win, path)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    dest = world.tmp / "받은 것.avi"
    monkeypatch.setattr(media_save.QFileDialog, "getSaveFileName",
                        lambda *a, **k: (str(dest), ""))
    note._save_media_file(world.data(world.win, wid))
    assert world.wait(lambda: note._flash_text == i18n.t("attach.saved"))
    assert dest.read_bytes() == (world.tmp / "행사.avi").read_bytes()


def test_files_of_notes_are_known_to_the_caretaker(world):
    path = samples.video(world.tmp / "행사.avi", frames=10)
    guest = world.guest()
    _note, wid = world.add(guest, path)
    assert world.wait(lambda: world.data(guest, wid).get("state") == "ready")
    used = at.hashes_in(json.dumps(world.data(guest, wid)))
    assert guest.files_used() == used == set(world.repo.files_used())


def test_the_wheel_over_slides_still_scrolls_the_note(world):
    path = samples.pdf(world.tmp / "발표.pdf", 3)
    note, wid = world.add(world.win, path, file_insert.M_SLIDES)
    assert world.wait(lambda: world.data(world.win, wid).get("state") == "ready")
    editor = note._widget_views[wid].editor
    from PySide6.QtGui import QWheelEvent
    event = QWheelEvent(QPointF(20, 20), QPointF(20, 20), QPoint(0, 0), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(editor.canvas, event)
    assert editor.page() == 0
