"""앱의 모든 창(메인 창 빼고)이 앱이 그리는 상단바를 쓴다. 대화 상자는 닫기만,
큰 창은 최소화, 최대화, 닫기, 확인창은 제목 없이 닫기만."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui import confirm, mac_frame, mac_window, theme  # noqa: E402
from app.ui import window_frame as wf  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def _dialogs():
    from app.ui.connect_dialog import ConnectDialog
    from app.ui.copies_dialog import CopiesDialog
    from app.ui.drafts_dialog import DraftsDialog
    from app.ui.folder_dialog import FolderEditDialog
    from app.ui.font_colors import ColorPicker
    from app.ui.link_dialog import LinkDialog
    from app.ui.password_dialog import PasswordDialog, ShareStartDialog
    from app.ui.reminder_dialog import ReminderDialog
    from app.ui.sessions_dialog import SessionsDialog
    from app.ui.settings_dialog import SettingsDialog
    from app.ui.trash_dialog import _Preview
    from app.ui.update_dialog import UpdateAvailableDialog
    from app.offline_drafts import KIND_NEW
    return [
        lambda: ConnectDialog("지우"),
        lambda: CopiesDialog([], host_notes=None, can_takeover=False),
        lambda: DraftsDialog([(KIND_NEW, "끊긴 동안 쓴 글")]),
        lambda: FolderEditDialog(),
        lambda: ColorPicker("메모 색", QColor("#FFE066")),
        lambda: LinkDialog(text="", href="", editing=False),
        lambda: PasswordDialog(),
        lambda: ShareStartDialog(),
        lambda: ReminderDialog(None, None),
        lambda: SessionsDialog(),
        lambda: SettingsDialog(AppSettings()),
        lambda: _Preview(),
        lambda: UpdateAvailableDialog(current_version="1.0.4", info={"version": "1.0.5"}),
    ]


def test_dialogs_get_a_dialog_bar_with_their_title(qapp):
    for make in _dialogs():
        d = make()
        bar = wf.bar_of(d)
        assert bar is not None, type(d).__name__
        assert bar.kind == wf.DIALOG and bar.min_button is None and bar.max_button is None
        assert bar.title() == d.windowTitle()
        # 내용은 상단바 아래에서 시작한다.
        assert d.layout().contentsMargins().top() >= wf.HEIGHTS[wf.DIALOG], type(d).__name__
        d.deleteLater()


def _big_windows():
    from app.ui.folder_window import FolderWindow
    from app.ui.history_viewer import HistoryViewer
    from app.ui.image_viewer import ImageViewerWindow
    from app.ui.trash_dialog import TrashDialog
    return [lambda: FolderWindow("f1", AppSettings()), ImageViewerWindow,
            lambda: TrashDialog(30, AppSettings()), HistoryViewer]


def test_big_windows_get_minimize_and_maximize(qapp):
    for make in _big_windows():
        w = make()
        bar = wf.bar_of(w)
        assert bar is not None and bar.kind == wf.WINDOW, type(w).__name__
        assert bar.min_button is not None and bar.max_button is not None
        w.deleteLater()


def test_confirm_boxes_show_their_words_in_the_title_row(qapp):
    box, _act, _cancel = confirm.build_ask(None, "메모 삭제", "휴지통으로 옮길까요?",
                                           action="옮기기", detail="30일 뒤 지워집니다.")
    bar = wf.bar_of(box)
    assert bar is not None and bar.kind == wf.BARE and bar.title() == "메모 삭제"
    box.show()
    qapp.processEvents()
    assert not bar._title.isVisible()
    # 묻는 말이 상단바 자리에 있다. 상단바는 그 위에 겹쳐 있으므로 바탕을 칠하지 않고,
    # 글 위를 끌어도 창이 옮겨진다.
    assert box.head.mapTo(box, box.head.rect().bottomLeft()).y() < bar.height()
    left = box.head.mapTo(box, box.head.rect().topLeft())
    drawn = box.grab().toImage()
    ink = sum(drawn.pixelColor(x, y).lightness() < 120 for y in range(bar.height())
              for x in range(left.x(), left.x() + 100))
    assert ink > 50 and bar.is_drag_area(left)
    box.close()
    note = confirm.build_notify(None, "알림", "저장했습니다.")
    assert wf.bar_of(note).kind == wf.BARE
    box.deleteLater()
    note.deleteLater()


def test_round_mac_windows_paint_the_whole_background(qapp, monkeypatch):
    """macOS 에서는 창 바탕이 투명하다. 안쪽에 칠하지 않은 곳이 있으면 뒤가 비친다."""
    monkeypatch.setattr(mac_frame, "round_corners", lambda *_a: True)
    # 이 시험의 창은 운영체제의 창이 아니다. 진짜 Mac 에서 운영체제를 부르면 죽는다.
    monkeypatch.setattr(mac_window, "active", lambda: False)

    def drawn(make, on: bool) -> QImage:
        monkeypatch.setattr(mac_frame, "active", lambda: on)
        w = make()
        w.show()
        qapp.processEvents()
        qapp.processEvents()
        assert w.testAttribute(Qt.WA_TranslucentBackground) is on
        image = w.backingStore().paintDevice().copy()      # 창에 실제로 칠한 것
        w.close()
        w.deleteLater()
        return image

    asks = [lambda: confirm.build_ask(None, "메모 삭제", "삭제할까요?", action="삭제")[0],
            lambda: confirm.build_notify(None, "알림", "저장했습니다.")]
    for make in _dialogs() + _big_windows() + asks:
        plain, clear = drawn(make, False), drawn(make, True)
        assert not plain.isNull() and plain.size() == clear.size()
        # 투명한 곳은 검게 남는다. 깜박이는 커서만큼은 다를 수 있다.
        differ = sum(plain.pixel(x, y) != clear.pixel(x, y)
                     for y in range(0, plain.height(), 5) for x in range(0, plain.width(), 5))
        assert differ <= 12, (make, differ)
