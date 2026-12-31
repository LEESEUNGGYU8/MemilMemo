"""DESIGN.md 의 공통 규칙을 따르는지: 체크 상자 모양, 단추 차례, 굴러가는 칸의 둥근 막대,
먹색 고른 표시, 그림자 없음, 색 고르기 격자의 폭.

2026-12-02 에 규칙과 다르던 곳을 맞췄다(DESIGN.md '2026-12-02 에 맞춘 곳')."""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QFontMetrics, QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QToolButton  # noqa: E402

from app.ui import theme  # noqa: E402
from app.ui.pick_list import BAR_QSS, PREVIEW_QSS  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, "")
    yield app


def test_folder_dialog_checkbox_uses_the_app_look(qapp):
    from app.ui.folder_dialog import FolderEditDialog
    dlg = FolderEditDialog(private=True)
    # 운영체제의 강조색(파랑)이 아니라 먹색 체크 상자(theme.check_qss).
    assert theme.check_qss() in dlg.styleSheet()
    assert dlg._private_check.isChecked()
    dlg.deleteLater()


def test_update_dialog_puts_the_recommended_button_first(qapp):
    from app.ui.update_dialog import UpdateAvailableDialog
    dlg = UpdateAvailableDialog(current_version="1.0.4", info={"version": "1.0.5"})
    row = dlg._update_btn.parentWidget().layout()
    order = []
    for i in range(row.count()):
        found = row.itemAt(i).layout()
        if found is None:
            continue
        for j in range(found.count()):
            widget = found.itemAt(j).widget()
            if isinstance(widget, QPushButton):
                order.append(widget)
    # Mac 에서는 권하는 단추가 오른쪽 끝이다(test_mac_support 가 모든 창을 본다).
    first, last = ((dlg._later_btn, dlg._update_btn) if sys.platform == "darwin"
                   else (dlg._update_btn, dlg._later_btn))
    assert order.index(first) < order.index(last)
    assert not dlg._update_btn.property("secondary")
    assert dlg._later_btn.property("secondary")
    dlg.deleteLater()


def test_trash_preview_has_a_rounded_bar_apart_from_the_text(qapp):
    from app.ui.trash_dialog import _Preview
    dlg = _Preview()
    assert isinstance(dlg._text.verticalScrollBar(), theme.RoundedScrollBar)
    assert dlg._text.styleSheet() == PREVIEW_QSS
    dlg.deleteLater()


def test_window_list_has_a_rounded_bar_apart_from_the_rows(qapp):
    from app import window_attach as wa
    from app.ui.window_pick import WindowPickDialog
    windows = [wa.WindowInfo(1000 + i, f"창 {i}", "", (0, 0, 100, 100)) for i in range(12)]
    dlg = WindowPickDialog(windows)
    assert isinstance(dlg._list.verticalScrollBar(), theme.RoundedScrollBar)
    assert dlg._list.styleSheet().endswith(BAR_QSS)
    # 고르기 단추도 운영체제의 파랑이 아니라 먹색 동그라미(theme.check_qss).
    assert "QRadioButton::indicator:checked" in theme.check_qss()
    assert theme.check_qss() in dlg.styleSheet()
    dlg.deleteLater()


def test_graph_table_has_a_rounded_bar_apart_from_the_cells(qapp):
    from app.ui.widget_block import _GraphForm
    form = _GraphForm()
    assert isinstance(form.table.verticalScrollBar(), theme.RoundedScrollBar)
    assert BAR_QSS in form.table.styleSheet()
    form.resize(260, 400)
    for _ in range(10):
        form._add_row()
    form.show()
    for _ in range(3):
        qapp.processEvents()
    bar = form.table.verticalScrollBar()
    assert bar.maximum() > 0                       # 여섯 줄이 넘으면 굴러간다
    handle = bar._slider_rect()
    assert handle.width() == 8 and handle.left() >= 5
    form.close()
    form.deleteLater()


def test_reminder_monthly_choices_use_the_app_look(qapp):
    from app.ui.reminder_dialog import ReminderDialog
    dlg = ReminderDialog(None, None)
    assert dlg._by and theme.check_qss() in dlg.styleSheet()
    dlg.deleteLater()


def _buttons_in(layout) -> list:
    """``layout`` 안의 누름 단추를 놓인 차례대로."""
    found = []
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is not None and isinstance(item.widget(), QPushButton):
            found.append(item.widget())
        elif item.layout() is not None:
            found.extend(_buttons_in(item.layout()))
    return found


def _span(top, widgets) -> tuple[int, int]:
    rects = [QRect(w.mapTo(top, w.rect().topLeft()), w.size()) for w in widgets]
    return min(r.left() for r in rects), max(r.right() for r in rects)


def test_the_os_accent_is_ink(qapp):
    # 슬라이더와 펼침 칸 목록의 표시가 운영체제의 파랑이 아니다.
    assert qapp.palette().color(QPalette.Accent).name().upper() == theme.COLOR_ACCENT.upper()
    assert theme.COLOR_ACCENT.upper() == "#1F1F1F"


def test_combo_lists_get_the_rounded_bar(qapp):
    box = QComboBox()
    box.addItems([f"항목 {i}" for i in range(30)])
    box.ensurePolished()
    assert isinstance(box.view().verticalScrollBar(), theme.RoundedScrollBar)
    box.deleteLater()


def test_combo_lists_open_without_the_roll_effect(qapp):
    # Windows 가 켜 둔 '밀어 열기' 효과는 목록이 열리는 동안 뒤의 창을 비치게 한다.
    general = QApplication.isEffectEnabled(Qt.UI_General)
    QApplication.setEffectEnabled(Qt.UI_General, True)
    QApplication.setEffectEnabled(Qt.UI_AnimateCombo, True)
    try:
        assert QApplication.isEffectEnabled(Qt.UI_AnimateCombo)
        theme.apply_theme(qapp, "")
        assert not QApplication.isEffectEnabled(Qt.UI_AnimateCombo)
    finally:
        QApplication.setEffectEnabled(Qt.UI_General, general)


def test_selected_cards_are_marked_in_ink():
    from app.ui import note_card
    assert note_card.MARK_COLOR == "#1F1F1F"
    assert note_card.ROW_SELECTED == "#F0F0F0"


def test_link_dialog_puts_the_recommended_button_first(qapp):
    from app.ui.link_dialog import LinkDialog
    dlg = LinkDialog()
    row = _buttons_in(dlg._ok.parentWidget().layout())
    main, cancel = row[-2:] if sys.platform != "darwin" else row[:-3:-1]
    assert main is dlg._ok
    assert cancel.property("secondary") and cancel.minimumWidth() >= 96
    dlg.deleteLater()


def test_trash_buttons_follow_the_button_row_rule(qapp):
    from app.settings import AppSettings
    from app.ui.trash_dialog import TrashDialog
    dlg = TrashDialog(30, AppSettings())
    row = _buttons_in(dlg._restore_btn.parentWidget().layout())
    order = [b for b in row if b in (dlg._empty_btn, dlg._restore_btn, dlg._purge_btn)]
    assert order == [dlg._empty_btn, dlg._restore_btn, dlg._purge_btn]
    assert not dlg._restore_btn.property("secondary")
    dlg.deleteLater()


def test_participant_tags_are_text_on_the_name_baseline(qapp):
    from app.ui import sessions_dialog as sd
    card = sd._UserCard("지우", is_host=True, is_self=True, online=True)
    card.resize(360, 52)
    card.show()
    for _ in range(3):
        qapp.processEvents()
    tags = card.findChildren(sd._Tag)
    assert len(tags) == 2
    name = next(w for w in card.findChildren(sd.QLabel)
                if not isinstance(w, sd._Tag) and w.text() == "지우")

    def baseline(label) -> float:
        fm = QFontMetrics(label.font())
        box = label.contentsRect()
        return label.y() + box.top() + (box.height() - fm.height()) / 2 + fm.ascent()

    for tag in tags:
        # 칩(바탕과 둥근 테두리)이 아니라 글이다.
        assert "border-radius" not in tag.styleSheet()
        assert abs(baseline(tag) - baseline(name)) <= 1
    card.close()
    card.deleteLater()


def test_sessions_close_is_a_white_button(qapp):
    from app.ui.sessions_dialog import SessionsDialog
    dlg = SessionsDialog()
    close = [b for b in dlg.findChildren(QPushButton) if b.property("secondary")]
    assert close and all(b.minimumWidth() >= 96 for b in close)
    dlg.deleteLater()


def test_quick_find_draws_no_shadow(qapp):
    from PySide6.QtCore import Qt
    from app.ui.quick_find import QuickFind
    win = QuickFind()
    assert win._card.graphicsEffect() is None
    assert not win.testAttribute(Qt.WA_TranslucentBackground)
    win.deleteLater()


def test_folder_colors_fit_under_the_name_field(qapp):
    from app.ui import folder_dialog
    from app.ui.folder_dialog import FolderEditDialog
    dlg = FolderEditDialog(name="거래처")
    dlg.show()
    for _ in range(3):
        qapp.processEvents()
    edit = _span(dlg, [dlg._name_edit])
    colors = _span(dlg, list(dlg._color_buttons.values()))
    assert edit[0] <= colors[0] and colors[1] <= edit[1]
    assert colors[0] - edit[0] <= 1                       # 입력칸의 왼쪽 끝에서 시작
    assert folder_dialog.SWATCH_GAP <= 2
    dlg.close()
    dlg.deleteLater()


def test_default_note_colors_fit_the_field_width(qapp):
    from app.ui import settings_dialog
    picker = settings_dialog._ColorPicker("#FFE066")
    assert picker.sizeHint().width() <= settings_dialog._FIELD_WIDTH
    buttons = picker.findChildren(QToolButton)
    assert len(buttons) == 16
    picker.deleteLater()
