"""Mac 에서만 도는 길. 운영체제를 부르는 것은 가짜로 바꾸거나 부르지 않는 계산만 본다. 진짜
Mac 에서는 같은 시험이 운영체제를 부르는 부분(정렬, 창 층)까지 함께 본다."""
from __future__ import annotations

import os
import plistlib
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QComboBox,
    QPushButton,
    QWidget,
)

from app import config, file_links, hotkeys, i18n, mac_keys, settings, sort_key  # noqa: E402
from app import window_attach as wa  # noqa: E402
from app.locales import TABLES  # noqa: E402
from app.locales.mac import STRINGS as MAC_STRINGS  # noqa: E402
from app.mac import login, volumes  # noqa: E402
from app.ui import confirm, mac_app, theme, window_follow  # noqa: E402

PLATFORM = sys.platform


def _usual_look(app, monkeypatch) -> None:
    """Mac 의 모양을 입힌 시험이 끝나면 이 실행의 원래 모양으로 되돌린다."""
    monkeypatch.setattr(sys, "platform", PLATFORM)
    app.setStyleSheet(theme.build_stylesheet(theme.load_application_fonts("ko")))


real_mac = pytest.mark.skipif(sys.platform != "darwin", reason="Mac 의 함수를 부른다")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    return monkeypatch


# ── 공유 폴더와 경로 ──

MOUNT = """\
/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)
//minsu@NAS._smb._tcp.local/%EA%B3%B5%EC%9A%A9 on /Volumes/공용 (smbfs, nodev, nosuid, mounted by a)
//GUEST:@192.168.0.7/Work%20Files on /Volumes/Work Files (smbfs, nodev, mounted by a)
nas:/export on /Volumes/export (nfs, nodev)
"""


def test_mounted_shares_become_the_address_every_pc_understands():
    table = volumes.parse(MOUNT)
    assert table == [("NAS", "공용", "/Volumes/공용"),
                     ("192.168.0.7", "Work Files", "/Volumes/Work Files")]
    assert volumes.unc_for("/Volumes/공용/견적/a.xlsx", table) == r"\\NAS\공용\견적\a.xlsx"
    assert volumes.unc_for("/Volumes/공용", table) == r"\\NAS\공용"
    assert volumes.unc_for("/Volumes/공용2/a", table) is None
    assert volumes.unc_for("/Users/a/b.txt", table) is None


def test_an_address_finds_where_the_share_is_mounted():
    table = volumes.parse(MOUNT)
    assert volumes.path_for(r"\\nas\공용\견적\a.xlsx", table) == "/Volumes/공용/견적/a.xlsx"
    assert volumes.path_for(r"\\nas.local\공용", table) == "/Volumes/공용"
    assert volumes.path_for(r"\\NAS\공용문서\a", table) is None
    assert volumes.path_for(r"\\other\공용", table) is None
    assert volumes.url_for(r"\\NAS\Work Files\a b.txt") == "smb://NAS/Work%20Files/a%20b.txt"


def test_links_on_a_mac_take_mac_paths_and_shares(mac):
    mac.setattr(volumes, "mounts", lambda fresh=False: volumes.parse(MOUNT))
    assert file_links.is_local_path("/Users/a/견적.pdf")
    assert file_links.runs_when_opened("/Users/a/run.command")
    assert not file_links.runs_when_opened("/Users/a/견적.pdf")
    assert file_links.is_bundle("/Applications/Memil.app")
    assert file_links.shown_path(r"\\NAS\공용\a.txt").startswith("smb://NAS/")
    href = file_links.path_to_href("/Users/a/견적 1.pdf")
    assert file_links.href_to_path(href) == "/Users/a/견적 1.pdf"


def test_a_mac_path_received_on_windows_keeps_its_form(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert not file_links.is_full_path("/Users/a/견적.pdf")
    assert file_links.href_to_path("file:///Users/a/b%20c.pdf") == "/Users/a/b c.pdf"


# ── 로그인할 때 켜기 ──

def test_login_item_is_written_only_for_an_installed_app(tmp_path, mac):
    mac.setattr(login, "path", lambda: tmp_path / "LaunchAgents" / "x.plist")
    assert login.executable() is None and login.set_enabled(True) is False
    app = tmp_path / "MemilMemo.app" / "Contents"
    (app / "MacOS").mkdir(parents=True)
    exe = app / "MacOS" / "MemilMemo"
    exe.write_bytes(b"")
    (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "memil.test"}))
    mac.setattr(sys, "frozen", True, raising=False)
    mac.setattr(sys, "executable", str(exe))
    assert login.supported() and login.set_enabled(True) and login.enabled()
    doc = plistlib.loads(login.path().read_bytes())
    assert doc["ProgramArguments"] == [str(exe)] and doc["RunAtLoad"] is True
    assert doc["AssociatedBundleIdentifiers"] == ["memil.test"]
    # 앱을 옮긴 뒤 다시 켜면 새 자리로 바뀐다.
    moved = tmp_path / "Applications" / "MemilMemo.app"
    moved.parent.mkdir()
    (tmp_path / "MemilMemo.app").rename(moved)
    mac.setattr(sys, "executable", str(moved / "Contents" / "MacOS" / "MemilMemo"))
    assert login.set_enabled(True)
    assert "Applications" in plistlib.loads(login.path().read_bytes())["ProgramArguments"][0]
    assert login.set_enabled(False) and not login.enabled()
    # 내려받은 자리에서 바로 켠 앱은 임시 폴더에서 돈다. 그 자리는 적지 않는다.
    mac.setattr(sys, "executable",
                "/private/var/folders/x/AppTranslocation/1/d/MemilMemo.app/Contents/MacOS/MemilMemo")
    assert not login.supported()


def test_a_test_run_never_touches_the_login_items(mac):
    assert config.isolated_run()
    mac.setattr(login, "set_enabled", lambda on: pytest.fail("실제 로그인 항목을 건드렸다"))
    assert settings.set_windows_autostart(True) is False


# ── 글자와 글쇠 ──

def test_shortcuts_are_written_the_mac_way(mac):
    assert mac_keys.in_text("굵게 (Ctrl+B)") == "굵게 (⌘B)"
    assert mac_keys.in_text("취소선 (Ctrl+Shift+S)") == "취소선 (⇧⌘S)"
    assert mac_keys.in_text("이전 (Shift+Enter)") == "이전 (⇧↩)"
    assert mac_keys.in_text("Ctrl+click to open") == "⌘-click to open"
    assert mac_keys.in_text("1+1=2") == "1+1=2"
    before = i18n.current_language()
    try:
        for language, table in TABLES.items():
            i18n.set_language(language)
            left = [k for k in table if "Ctrl+" in i18n.t(k)]
            assert left == [], language
    finally:
        i18n.set_language(before)


def test_mac_wording_replaces_only_existing_keys():
    assert set(MAC_STRINGS) == set(TABLES)
    keys = [set(table) for table in MAC_STRINGS.values()]
    assert all(k == keys[0] for k in keys)
    for language, table in MAC_STRINGS.items():
        assert set(table) <= set(TABLES[language])
        assert not [v for v in table.values() if "Windows" in v or "\\" in v], language


def test_command_backspace_deletes_only_on_a_mac(mac):
    assert mac_keys.is_delete(Qt.Key_Delete, Qt.NoModifier)
    assert mac_keys.is_delete(Qt.Key_Backspace, Qt.ControlModifier)
    assert not mac_keys.is_delete(Qt.Key_Backspace, Qt.NoModifier)
    mac.setattr(sys, "platform", "win32")
    assert not mac_keys.is_delete(Qt.Key_Backspace, Qt.ControlModifier)


def test_global_hotkeys_use_carbon_numbers(mac):
    combo = hotkeys.parse("Ctrl+Shift+N")
    assert combo is not None
    # cmdKey 0x100, shiftKey 0x200, 그리고 N 의 자리 번호.
    assert hotkeys.codes_of(combo) == (0x0300, 0x2D)


# ── 글자 크기와 글꼴, 확인창 ──

def test_text_is_measured_at_the_same_size_as_on_windows(mac):
    for name in ("QT_FONT_DPI", "QT_ENABLE_HIGHDPI_SCALING"):
        mac.delenv(name, raising=False)
    mac_app.prepare_environment()
    assert os.environ["QT_FONT_DPI"] == "96" and os.environ["QT_ENABLE_HIGHDPI_SCALING"] == "0"
    mac.setattr(sys, "platform", "win32")
    mac.delenv("QT_FONT_DPI")
    mac_app.prepare_environment()
    assert "QT_FONT_DPI" not in os.environ


def test_font_names_exist_on_the_mac(mac):
    names = theme.fallback_families("Pretendard Variable")
    assert "Malgun Gothic" not in names and "Apple SD Gothic Neo" in names
    assert "sans-serif" not in theme.font_stack("Pretendard Variable")
    # 메모 본문의 글꼴 이름은 다른 PC 도 보므로 바꾸지 않는다.
    assert "Malgun Gothic" in theme.content_font_stack()


def test_the_transparency_slider_jumps_to_where_it_is_pressed(qapp, mac):
    from app.ui.sticky_note import _JumpSlider
    bar = _JumpSlider(Qt.Horizontal)
    bar.setAttribute(Qt.WA_DontShowOnScreen)
    bar.setRange(0, 14)
    bar.resize(90, 24)
    bar.show()
    try:
        for x, value in ((88, 14), (2, 0), (45, 7)):
            QTest.mouseClick(bar, Qt.LeftButton, pos=QPoint(x, 12))
            assert abs(bar.value() - value) <= 1, (x, bar.value())
    finally:
        bar.close()
        bar.deleteLater()


def test_the_drop_down_list_opens_below_its_box(qapp, mac):
    qapp.setStyleSheet(theme.build_stylesheet("Pretendard"))
    bars = theme.ComboPopupBars(qapp)
    qapp.installEventFilter(bars)
    box = QComboBox()
    box.addItems(["가", "나", "다"])
    try:
        box.show()
        QApplication.processEvents()
        box.showPopup()
        view, popup = box.view(), box.view().parentWidget()
        assert popup.testAttribute(Qt.WA_TranslucentBackground)
        # 판의 테두리와 여백만큼 창이 커져 마지막 줄이 잘리지 않는다.
        assert view.geometry().getRect()[:2] == (5, 5)
        assert view.height() >= 3 * view.sizeHintForRow(0) > 3 * 20
        image = popup.grab().toImage()
        assert image.pixelColor(0, 0).alpha() < 40                  # 둥근 모서리 밖은 비어 있다
        assert image.pixelColor(20, popup.height() - 3).name() == "#ffffff"
        box.hidePopup()
    finally:
        qapp.removeEventFilter(bars)
        box.close()
        box.deleteLater()
        mac.setattr(sys, "platform", "win32")
        assert "combobox-popup" not in theme.build_stylesheet("Pretendard")
        _usual_look(qapp, mac)


def _asks():
    return [lambda: confirm.build_ask(None, "제목", "할까요?", action="실행")[0],
            lambda: confirm.build_ask(None, "제목", "할까요?", action="삭제", danger=True)[0]]


@pytest.mark.parametrize("platform", ["darwin"] if PLATFORM == "darwin" else ["win32", "darwin"])
def test_the_main_button_is_first_on_windows_and_last_on_a_mac(qapp, monkeypatch, platform):
    """사용자가 정한 것(2026-12-25): Mac 에서는 권하는 단추가 오른쪽 끝, 취소가 그 왼쪽이다."""
    from app.ui.sticky_import_dialog import StickyImportDialog
    from app.ui.window_pick import WindowPickDialog
    from tests.test_window_frames_applied import _dialogs
    win = wa.WindowInfo(1, "a.exe", "가", (0, 0, 9, 9))
    more = [lambda: StickyImportDialog(sources=[]), lambda: WindowPickDialog([win])]
    theme._same_style_everywhere(qapp)          # 진짜 Mac 에서만 스타일을 바꾼다
    monkeypatch.setattr(sys, "platform", platform)
    leave = {i18n.t(k) for k in ("common.btn_cancel", "sessions.btn_close", "update_dlg.btn_later",
                                 "drafts.btn_later")}
    seen = []
    try:
        qapp.setStyleSheet(theme.build_stylesheet("Pretendard"))
        for make in _dialogs() + more + _asks():
            d = make()
            d.setAttribute(Qt.WA_DontShowOnScreen)
            d.show()
            QApplication.processEvents()
            shown = [b for b in d.findChildren(QPushButton) if b.isVisible()]
            for weak in (b for b in shown if b.text() in leave):
                at = weak.mapTo(d, QPoint()).x()
                for main in shown:
                    if main.parent() is weak.parent() and main.y() == weak.y() \
                            and not main.property("secondary"):
                        gap = (at - main.mapTo(d, QPoint()).x() - main.width()
                               if platform == "win32" else
                               main.mapTo(d, QPoint()).x() - at - weak.width())
                        seen.append((type(d).__name__, gap))
            d.close()
            d.deleteLater()
    finally:
        _usual_look(qapp, monkeypatch)
    # 가운데에 삭제가 놓이는 것은 Windows 의 보류 창뿐이다.
    assert all(6 <= gap <= 8 for name, gap in seen
               if (platform, name) != ("win32", "DraftsDialog")), seen
    assert {name for name, _gap in seen} == {
        "ConnectDialog", "CopiesDialog", "DraftsDialog", "FolderEditDialog", "ColorPicker",
        "LinkDialog", "PasswordDialog", "ShareStartDialog", "ReminderDialog", "SettingsDialog",
        "UpdateAvailableDialog", "StickyImportDialog", "WindowPickDialog", "ConfirmBox"}
    assert len(seen) == 15


def test_delete_stays_away_from_save_on_a_mac(qapp, mac):
    from app.offline_drafts import KIND_NEW
    from app.ui.drafts_dialog import DraftsDialog
    d = DraftsDialog([(KIND_NEW, "끊긴 동안 쓴 글")])
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()
    QApplication.processEvents()
    try:
        assert d._discard.x() < d._later.x() < d._keep.x()
    finally:
        d.close()
        d.deleteLater()


def test_confirm_box_measures_its_lines_in_the_font_it_shows(qapp, mac):
    """글꼴이 정해지기 전에 재면 좁게 재어 줄이 다시 접힌다."""
    qapp.setStyleSheet(theme.build_stylesheet(theme.load_application_fonts("ko")))
    box = confirm.build_ask(None, "메모 삭제", "메모를 삭제할까요?", action="삭제",
                            detail="되돌릴 수 없습니다.")[0]
    labels = [box.head, box.note]
    before = [label.font().family() for label in labels]
    box.setAttribute(Qt.WA_DontShowOnScreen)
    box.show()
    try:
        QApplication.processEvents()
        assert [label.font().family() for label in labels] == before
        assert before[0] == box.font().family()
        for label in labels:
            assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
    finally:
        box.close()
        box.deleteLater()
        _usual_look(qapp, mac)


def test_a_minimized_window_is_still_known(mac):
    """macOS 는 내려 둔 창을 번호로 물으면 빈 목록을 준다. 닫힌 창과 가려야 한다."""
    from app.mac import windows
    low = {"kCGWindowNumber": 7, "kCGWindowOwnerPID": 3, "kCGWindowOwnerName": "표",
           "kCGWindowBounds": {"X": 1, "Y": 2, "Width": 300, "Height": 200}}
    asked = []

    def copy(option, relative=0):
        asked.append((option, relative))
        return [] if option == windows._INCLUDING else [{"kCGWindowNumber": 1}, low]

    mac.setattr(windows, "_copy", copy)
    found = windows.one(7)
    assert found["number"] == 7 and not found["visible"] and found["rect"] == (1, 2, 301, 202)
    assert windows.one(9) is None
    assert asked[:2] == [(windows._INCLUDING, 7), (windows._EVERY, 0)]


def test_a_program_path_that_was_not_read_once_is_asked_again(mac):
    """못 읽은 것까지 기억하면 그 프로그램의 창이 앱을 다시 켤 때까지 목록에서 빠진다."""
    from app.mac import windows
    path = "/Applications/Table.app/Contents/MacOS/Table"
    answers = ["", path]
    mac.setattr(windows, "_paths", {})
    mac.setattr(windows, "_ask_path", lambda _pid: answers.pop(0))
    entry = {"number": 7, "pid": 3, "owner": "Table", "title": "", "visible": True,
             "rect": (0, 0, 300, 200)}
    mac.setattr(windows, "on_screen", lambda: [entry])
    assert wa.list_windows() == []
    assert [w.exe for w in wa.list_windows()] == [path]
    assert [w.exe for w in wa.list_windows()] == [path] and not answers      # 알아낸 것은 기억한다
    # 번호를 다른 프로그램이 이어받으면 다시 묻는다.
    answers.append("/Applications/Other.app/Contents/MacOS/Other")
    assert windows.program_of(3, "Other").endswith("/Other")


# ── 앱 메뉴와 창 단축키 ──

def test_app_menu_words_follow_the_language(qapp):
    words = mac_app._AppMenuWords("ko")
    assert words.translate("QMenuBar", "Quit %1") == "%1 종료"
    assert words.translate("MAC_APPLICATION_MENU", "Hide Others") == "기타 가리기"
    assert words.translate("QMenuBar", "Preferences...") == "설정…"
    assert not words.translate("QPushButton", "Quit %1")
    assert set(mac_app._APP_MENU) == set(TABLES)


class _Main(QWidget):
    def __init__(self):
        super().__init__()
        self.calls = []

    def _show_main_window(self):
        self.calls.append("main")
        self.show()

    def _open_settings(self):
        self.calls.append("settings")

    def handle_new_note_request(self, at=None):
        self.calls.append("note")

    def handle_find_request(self):
        self.calls.append("find")


@pytest.fixture
def running(qapp, monkeypatch):
    monkeypatch.setattr(mac_app.QMenu, "setAsDockMenu", lambda self: None, raising=False)
    main = _Main()
    main.setAttribute(Qt.WA_DontShowOnScreen)
    app = mac_app.MacApp(qapp, main)
    yield main, app
    qapp.removeEventFilter(app)
    qapp.removeTranslator(app._words)
    qapp.applicationStateChanged.disconnect(app._on_state)
    app.deleteLater()
    main.deleteLater()


def test_clicking_the_dock_icon_reopens_the_main_window(running):
    main, app = running
    app._on_state(Qt.ApplicationInactive)
    app._on_state(Qt.ApplicationActive)          # 다른 앱에서 돌아왔을 뿐이다
    assert main.calls == []
    app._on_state(Qt.ApplicationActive)          # Dock 아이콘을 눌렀다
    assert main.calls == ["main"]
    app._on_state(Qt.ApplicationActive)          # 이미 보인다
    assert main.calls == ["main"]


def test_dock_menu_and_settings(running):
    main, app = running
    for action in app._dock.actions():
        action.trigger()
    assert main.calls == ["note", "find", "main"]
    app._open_settings()
    assert main.calls[-2:] == ["main", "settings"]


def test_command_w_closes_the_window_in_front(running, monkeypatch):
    main, app = running
    main.show()
    monkeypatch.setattr(mac_app.QApplication, "activeWindow", staticmethod(lambda: main))

    def press(key, mods=Qt.ControlModifier, kind=QEvent.KeyPress):
        return app.eventFilter(main, QKeyEvent(kind, key, mods))

    assert press(Qt.Key_W, Qt.NoModifier) is False
    assert press(Qt.Key_W, Qt.ControlModifier | Qt.ShiftModifier) is False
    assert press(Qt.Key_W, kind=QEvent.ShortcutOverride) is True and main.isVisible()
    assert press(Qt.Key_M) is True and not main.isMinimized()     # 내리기 단추가 없는 창
    assert press(Qt.Key_W) is True and not main.isVisible()


# ── 창에 붙이기 ──

def _window(number=7, title="", rect=(100, 100, 700, 500), minimized=False):
    return wa.WindowInfo(number, title, "/Applications/Numbers.app/Contents/MacOS/Numbers", rect,
                         minimized=minimized, owner="Numbers")


def test_without_titles_a_window_is_matched_by_its_program(mac):
    att = wa.Attachment("/Applications/Numbers.app/Contents/MacOS/Numbers", "견적")
    assert wa.matches(att, _window())
    assert wa.matches(att, _window(title="견적서"))
    assert not wa.matches(att, _window(title="회의록"))
    assert _window().program == "Numbers"


def test_a_note_follows_its_window_by_reading_its_place(qapp, mac):
    note = QWidget()
    note.setAttribute(Qt.WA_DontShowOnScreen)
    note.resize(100, 80)
    note.show()
    state = {"win": _window()}
    mac.setattr(wa, "window_info", lambda number: state["win"])
    follower = window_follow.WindowFollower(lambda: {"n": note}, list_windows=lambda: [state["win"]])
    try:
        att = wa.Attachment(state["win"].exe, "", "tl", 10, 20)
        follower.attach("n", att)
        assert follower._poll.isActive() and (note.x(), note.y()) == (110, 120)
        state["win"] = _window(rect=(300, 200, 900, 600))
        follower._on_poll()
        assert (note.x(), note.y()) == (310, 220)
        assert follower._poll.interval() == window_follow._POLL_MOVING_MS
        for _ in range(window_follow._STILL_TICKS + 1):
            follower._on_poll()
        assert follower._poll.interval() == window_follow._POLL_IDLE_MS
        # 창을 내리면 숨고, 다시 올리면 보인다.
        state["win"] = _window(rect=(300, 200, 900, 600), minimized=True)
        follower._on_poll()
        assert not note.isVisible()
        state["win"] = _window(rect=(300, 200, 900, 600))
        follower._on_poll()
        assert note.isVisible()
        follower.detach("n")
        assert not follower._poll.isActive()
    finally:
        follower.stop()
        note.close()
        note.deleteLater()


# ── 이름의 차례(진짜 Mac) ──

@real_mac
def test_names_sort_the_way_finder_does():
    assert sorted(["10월", "2월", "가", "B", "a"],
                  key=lambda n: sort_key.sort_key(n, "ko"))[-1] in ("가", "B")
    order = sorted(["항목 10", "항목 2"], key=lambda n: sort_key.sort_key(n, "ko"))
    assert order == ["항목 2", "항목 10"]
    # 병음 순: 阿(a) 北(bei) 中(zhong)
    assert sorted(["中", "北", "阿"],
                  key=lambda n: sort_key.sort_key(n, "zh-Hans")) == ["阿", "北", "中"]
    assert sorted(["ñu", "nz", "o"], key=lambda n: sort_key.sort_key(n, "es")) == ["nz", "ñu", "o"]


@real_mac
def test_region_comes_from_the_system():
    from app.widgets import holidays
    assert len(holidays.system_region()) == 2
