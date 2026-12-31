"""AI 에이전트 기능의 화면: 설정의 'AI 에이전트' 쪽, 트레이 메뉴, 이력 창의 AI 표시."""
from __future__ import annotations

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, Qt, Signal  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QPushButton  # noqa: E402

from app import i18n  # noqa: E402
from app.agent import guide, policy  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui import history_viewer, settings_dialog, theme, toast  # noqa: E402
from app.ui.history_viewer import HistoryViewer  # noqa: E402
from app.ui.settings_dialog import SettingsDialog  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402
from tests.two_pcs import World  # noqa: E402

AGENT_PAGE = 9


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app
    i18n.set_language("ko")


def _free(qapp) -> None:
    """닫은 창을 바로 없앤다. 남아 있으면 글꼴을 바꿀 때마다 그 창들까지 다시 꾸민다."""
    qapp.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture(autouse=True)
def _tidy(qapp):
    yield
    _free(qapp)


class _Limiter:
    paused = False


class FakeBridge(QObject):
    """설정 창이 묻는 것만 답한다."""
    changed = Signal()

    def __init__(self, shared="none", marks=True):
        super().__init__()
        self.limiter = _Limiter()
        self.shared, self.marks, self.resumed = shared, marks, 0

    def host_marks(self):
        return self.marks

    def shared_level(self):
        return self.shared

    def resume(self):
        self.resumed += 1
        self.limiter.paused = False
        self.changed.emit()


def _safe_accept(monkeypatch):
    """'저장'이 실제 레지스트리와 설정 파일을 쓰지 않게 한다."""
    monkeypatch.setattr(AppSettings, "save", lambda self, path=None: None)
    monkeypatch.setattr("app.ui.settings_dialog.set_windows_autostart", lambda on: True)
    monkeypatch.setattr("app.ui.settings_dialog.shell_menu.set_registered",
                        lambda *a, **k: None)


# ── 설정 ──

def test_the_agent_is_off_until_the_user_turns_it_on():
    s = AppSettings()
    assert (s.agent_enabled, s.agent_level, s.agent_shared) == (False, "write", "none")


def test_sharing_pc_page_saves_the_three_choices(qapp, monkeypatch):
    _safe_accept(monkeypatch)
    s = AppSettings()
    dlg = SettingsDialog(s, role="host")
    dlg.show_page(AGENT_PAGE)
    assert dlg._nav.button(AGENT_PAGE).text() == i18n.t("settings.tab_agent")
    assert not dlg._agent_enabled.isChecked()
    # 꺼져 있으면 범위와 안내문은 고를 수 없다. 공유 메모의 범위는 참여한 PC 의 에이전트에도
    # 적용되므로 이 PC 의 스위치와 따로 고른다.
    assert not dlg._agent_level.isEnabled() and not dlg._agent_copy.isEnabled()
    assert dlg._agent_shared.isEnabled()
    assert [dlg._agent_shared.itemData(i) for i in range(dlg._agent_shared.count())] == [
        "none", "read", "write"]
    dlg._agent_enabled.setChecked(True)
    assert dlg._agent_level.isEnabled() and dlg._agent_copy.isEnabled()
    dlg._agent_level.setCurrentIndex(dlg._agent_level.findData("read"))
    dlg._agent_shared.setCurrentIndex(dlg._agent_shared.findData("write"))
    dlg._on_accept()
    assert (s.agent_enabled, s.agent_level, s.agent_shared) == (True, "read", "write")
    dlg.deleteLater()


def test_joined_pc_page_shows_what_the_sharing_pc_allows(qapp, monkeypatch):
    _safe_accept(monkeypatch)
    s = AppSettings()
    s.agent_shared = "none"
    dlg = SettingsDialog(s, role="guest")
    bridge = FakeBridge(shared="read")
    dlg.set_agent_state(bridge)
    assert dlg._agent_shared is None                 # 고르는 상자가 없다
    assert dlg._agent_shared_value.text() == i18n.t("settings.agent_read")
    bridge.shared = "write"
    bridge.changed.emit()
    assert dlg._agent_shared_value.text() == i18n.t("settings.agent_write")
    # 에이전트를 모르는 옛 공유 PC.
    bridge.marks = False
    bridge.changed.emit()
    assert dlg._agent_shared_value.text() == i18n.t("settings.agent_none")
    texts = " ".join(label.text() for label in dlg.findChildren(type(dlg._agent_shared_value)))
    assert i18n.t("settings.note_agent_old_host") in texts
    dlg._agent_enabled.setChecked(True)
    dlg._on_accept()
    assert s.agent_enabled is True and s.agent_shared == "none"      # 참여한 PC 는 바꾸지 않는다
    dlg.deleteLater()


def test_solo_page_has_no_shared_row(qapp):
    dlg = SettingsDialog(AppSettings(), role="host", solo=True)
    assert dlg._agent_shared is None and dlg._agent_shared_value is None
    page = dlg._pages.widget(AGENT_PAGE)
    assert len(page.findChildren(QComboBox)) == 1
    dlg.deleteLater()


def test_paused_row_appears_and_resumes(qapp):
    dlg = SettingsDialog(AppSettings(), role="host")
    dlg.show()
    dlg.show_page(AGENT_PAGE)
    bridge = FakeBridge()
    dlg.set_agent_state(bridge)
    assert not dlg._agent_paused_row.isVisible()
    bridge.limiter.paused = True
    bridge.changed.emit()
    assert dlg._agent_paused_row.isVisible()
    dlg._resume_agent()
    assert bridge.resumed == 1 and not dlg._agent_paused_row.isVisible()
    dlg.close()
    dlg.deleteLater()


def test_copy_puts_the_instructions_on_the_clipboard(qapp, monkeypatch):
    class Clip:
        text = ""

        def setText(self, value):  # noqa: N802
            Clip.text = value

    monkeypatch.setattr(QApplication, "clipboard", staticmethod(lambda: Clip()))
    monkeypatch.setattr(QGuiApplication, "clipboard", staticmethod(lambda: Clip()))
    s = AppSettings()
    s.agent_enabled = True
    dlg = SettingsDialog(s, role="host")
    dlg._agent_copy.click()
    assert Clip.text.startswith("## MemilMemo notes") and " guide" in Clip.text
    assert dlg._agent_copy.text() == i18n.t("me.copied")
    # 소스에서 띄운 실행은 PATH 에 없으므로 전체 경로로 알려 준다.
    assert "memil.py" in Clip.text and Clip.text == guide.snippet(
        __import__("app.agent.install", fromlist=["command"]).command())
    dlg._agent_mcp.click()
    server = json.loads(Clip.text)["mcpServers"]["memil"]
    assert server["args"][-1] == "mcp" and dlg._agent_mcp.text() == i18n.t("me.copied")
    dlg.deleteLater()


def test_the_extension_file_is_saved_from_the_bottom_of_the_list(qapp, monkeypatch, tmp_path):
    s = AppSettings()
    s.agent_enabled = True
    dlg = SettingsDialog(s, role="host")
    page = dlg._pages.widget(AGENT_PAGE)
    rows = page.findChildren(settings_dialog._Row)
    assert rows[-1].isAncestorOf(dlg._agent_extension)          # 사용자가 정한 자리
    button, told, asked = dlg._agent_extension, [], []
    path = tmp_path / "내 파일.mcpb"
    answers = ["", str(path), str(tmp_path / "없는 폴더" / "x.mcpb")]

    def ask(_parent, title, start, kinds):
        asked.append((title, os.path.basename(start), kinds))
        return answers.pop(0), ""

    monkeypatch.setattr(settings_dialog.QFileDialog, "getSaveFileName", staticmethod(ask))
    monkeypatch.setattr("app.ui.confirm.notify", lambda _p, title, text: told.append(text))
    button.click()                                              # 취소
    assert list(tmp_path.iterdir()) == [] and button.text() == i18n.t("settings.btn_save_file")
    button.click()
    assert path.read_bytes()[:2] == b"PK" and button.text() == i18n.t("settings.file_saved")
    assert not told
    button.click()                                              # 쓰지 못하는 자리
    assert told == [i18n.t("attach.save_failed")]
    assert asked[0] == ("Claude Desktop 확장 파일", "MemilMemo.mcpb",
                        "Claude Desktop 확장 파일 (*.mcpb)")
    dlg._agent_enabled.setChecked(False)
    assert not button.isEnabled()
    dlg.deleteLater()


def test_instructions_and_registration_are_saved(qapp, monkeypatch):
    _safe_accept(monkeypatch)
    s = AppSettings()
    dlg = SettingsDialog(s, role="host")
    assert not dlg._agent_notes.isEnabled() and not dlg._agent_register.isEnabled()
    dlg._agent_enabled.setChecked(True)
    assert dlg._agent_notes.isEnabled() and not dlg._agent_register.isChecked()
    dlg._agent_notes.setPlainText("  \n짧게 작성  \n\n요일도 표시\n\n")
    dlg._agent_register.setChecked(True)
    dlg._on_accept()
    assert s.agent_notes == "짧게 작성\n\n요일도 표시" and s.agent_register is True
    dlg.deleteLater()
    again = SettingsDialog(s, role="host")
    assert again._agent_notes.toPlainText() == s.agent_notes
    again._agent_notes.setPlainText("가" * 5000)
    again._on_accept()
    assert len(s.agent_notes) == 2000
    again.deleteLater()


def test_agent_page_fits_in_every_language(qapp):
    """멈춤 줄까지 보이는 상태에서 단추와 상자의 글이 잘리지 않는다. 줄 밖으로 나가는 것은
    ``test_ux_stage7`` 의 시험이 모든 쪽에서 본다."""
    _free(qapp)
    # 중국어 글꼴을 등록하면 글꼴 차례가 바뀐다. 뒤의 시험이 같은 글꼴로 그리도록 되돌린다.
    kept = theme._han_families
    try:
        for lang in ("ko", "en", "ja", "es", "zh-Hans", "zh-Hant"):
            i18n.set_language(lang)
            # 앱이 쓰는 글꼴로 잰다. 글꼴 없이 재면 글자 폭이 실제와 다르다.
            theme.apply_theme(qapp, theme.load_application_fonts(lang))
            for role, solo in (("host", False), ("guest", False), ("host", True)):
                s = AppSettings()
                s.agent_enabled = True
                dlg = SettingsDialog(s, role=role, solo=solo)
                bridge = FakeBridge(shared="write")
                bridge.limiter.paused = True
                dlg.set_agent_state(bridge)
                dlg.setAttribute(Qt.WA_DontShowOnScreen)
                dlg.show()
                dlg.show_page(AGENT_PAGE)
                qapp.processEvents()
                page = dlg._pages.widget(AGENT_PAGE)
                assert dlg._agent_paused_row.isVisible()
                for button in page.findChildren(QPushButton):
                    if button.isVisible() and button.text():
                        need = button.fontMetrics().horizontalAdvance(button.text())
                        assert need <= button.width() - 8, (lang, role, button.text())
                for box in page.findChildren(QComboBox):
                    longest = max(box.fontMetrics().horizontalAdvance(box.itemText(i))
                                  for i in range(box.count()))
                    assert longest <= box.width() - 40, (lang, role, box.currentText())
                dlg.close()
                dlg.deleteLater()
                _free(qapp)
    finally:
        theme._han_families = kept
        i18n.set_language("ko")
        theme.apply_theme(qapp, "")


# ── 트레이 ──

@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    monkeypatch.setattr(toast, "user_is_busy", lambda: False)
    w = World(qapp, tmp_path)
    yield w
    w.win._settings.agent_enabled = False
    w.win._apply_agent_settings()
    w.close()


def _tray_texts(win) -> list[str]:
    menu = QMenu()
    win._fill_tray_menu(menu)
    out = [a.text() for a in menu.actions() if a.text()]
    menu.deleteLater()
    return out


def test_tray_has_a_way_to_cut_the_agent_off(world):
    win = world.win
    label = i18n.t("main.tray_agent_off")
    assert label not in _tray_texts(win)             # 꺼져 있으면 항목이 없다
    win._settings.agent_enabled = True
    win._apply_agent_settings()
    assert win._agent_channel is not None and win._agent_channel.is_listening()
    assert label in _tray_texts(win)
    win._disconnect_agent()
    assert win._settings.agent_enabled is False
    assert win._agent_channel is None or not win._agent_channel.is_listening()
    assert label not in _tray_texts(win)


def test_quitting_closes_the_channel(world):
    from app.agent import pipe
    win = world.win
    win._settings.agent_enabled = True
    win._apply_agent_settings()
    assert pipe.pipe_exists(pipe.agent_pipe_name())
    win.prepare_quit()
    assert win._agent_channel is None
    assert world.wait(lambda: not pipe.pipe_exists(pipe.agent_pipe_name()), 3)
    win.prepare_quit()                       # 여러 번 불러도 된다


def test_pause_tells_the_user_and_offers_to_go_on(world, monkeypatch):
    win = world.win
    monkeypatch.setattr(policy, "MAX_CHANGES", 0)
    assert not win._agent.limiter.admit() and win._agent.limiter.paused
    made = []
    real = win._toasts.show_actions

    def spy(*args, **kwargs):
        made.append((args, real(*args, **kwargs)))
        return made[-1][1]

    monkeypatch.setattr(win._toasts, "show_actions", spy)
    win._on_agent_paused()
    (args, shown), = made
    assert args[0] == i18n.t("agent.paused")
    assert args[2] == [(i18n.t("agent.btn_resume"), "resume", True)]
    if shown is None:                        # 알림을 띄울 수 없으면 아래 줄에 알린다
        assert win._status.currentMessage() == i18n.t("agent.paused")
        win._agent.resume()
    else:
        shown.action.emit("resume")          # '계속 허용'을 누른 것
    assert not win._agent.limiter.paused


# ── 이력 창 ──

def _note(nid, text):
    return {"id": nid, "version": 1, "color": "#FFE066", "width": 280, "height": 220,
            "content": text, "created_by": "지우", "updated_by": "지우",
            "updated_at": int(time.time() * 1000)}


def _entry(nid, action, who, eid, before, after):
    at = int(time.time() * 1000) - (10 - eid) * 60_000
    return {"note_id": nid, "user": who, "action": action, "content_before": before,
            "content_after": after, "color_before": "#FFE066", "color_after": "#FFE066",
            "session_start": at - 30_000, "session_end": at, "id": eid}


@pytest.fixture
def viewer(qapp):
    v = HistoryViewer()
    v.set_origin_lookup(lambda eid: {2: "claude", 3: "codex"}.get(eid, ""))
    v.set_notes([_note("n1", "<p>오늘 할 일</p><p>보고서 제출</p>")])
    v.set_entries([
        _entry("n1", "create", "지우", 1, None, ""),
        _entry("n1", "update", "지우", 2, "", "<p>오늘 할 일</p>"),
        _entry("n1", "update", "지우", 3, "<p>오늘 할 일</p>",
               "<p>오늘 할 일</p><p>보고서 제출</p>"),
    ])
    v.setAttribute(Qt.WA_DontShowOnScreen)
    v.resize(820, 520)
    v.show()
    qapp.processEvents()
    yield v
    v.close()
    v.deleteLater()


def _marks(v) -> list[tuple[int, str]]:
    return [(v._list.item(i).data(Qt.UserRole)["id"],
             v._list.item(i).data(history_viewer._ORIGIN_ROLE) or "")
            for i in range(v._list.count())]


def test_history_rows_carry_who_did_it(viewer):
    assert _marks(viewer) == [(3, "codex"), (2, "claude"), (1, "")]


def test_history_detail_names_the_agent(viewer, qapp):
    viewer._list.setCurrentRow(1)
    qapp.processEvents()
    assert viewer._meta.text().endswith(i18n.t("history.meta_agent", start="", end="",
                                               agent="claude").rsplit(",", 1)[-1])
    assert "claude" in viewer._meta.text()
    viewer._list.setCurrentRow(2)
    qapp.processEvents()
    assert "AI" not in viewer._meta.text()           # 사람이 한 일에는 붙지 않는다


def test_history_search_finds_ai_changes(viewer, qapp):
    def find(text):
        viewer._search_input.setText(text)
        viewer._apply_search()               # 치고 잠깐 뒤에 찾는다. 기다리지 않고 부른다.

    find("AI")
    assert _marks(viewer) == [(3, "codex"), (2, "claude")]
    find("codex")
    assert _marks(viewer) == [(3, "codex")]
    find("")
    assert len(_marks(viewer)) == 3


def test_history_row_draws_the_ai_tag(viewer, qapp):
    """AI 가 한 줄에만 오른쪽 끝에 표시가 그려진다(같은 줄을 표시 없이 그린 것과 다르다)."""
    def row_image(row: int) -> QImage:
        rect = viewer._list.visualItemRect(viewer._list.item(row))
        return viewer._list.viewport().grab(rect).toImage()

    def right_end_ink(image: QImage) -> int:
        width, height = image.width(), image.height()
        base = image.pixelColor(width - 4, 4)
        return sum(1 for x in range(width - 10 - history_viewer.AI_BADGE_WIDTH, width - 10)
                   for y in range(8, min(height, 32))
                   if image.pixelColor(x, y) != base)

    viewer._list.setCurrentRow(-1)
    qapp.processEvents()
    assert right_end_ink(row_image(0)) > 20          # AI
    assert right_end_ink(row_image(2)) == 0          # 사람
