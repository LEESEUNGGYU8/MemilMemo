from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QRectF,
    QSize,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QSizePolicy,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QScrollArea,
)

from .. import config, i18n, packaging, shell_menu
from ..settings import (
    ANIMATION_SPEED_MAX,
    ANIMATION_SPEED_MIN,
    ANIMATION_SPEED_STEP,
    IMAGE_VIEWER_BUILTIN,
    IMAGE_VIEWER_SYSTEM,
    AppSettings,
    autostart_supported,
    clamp_animation_speed,
    clamp_transparency,
    clean_agent_notes,
    get_windows_autostart,
    set_windows_autostart,
)
from . import window_frame
from . import note_fold
from .icons import color_swatch_icon, svg_icon
from .number_field import DecimalField, IntField, with_unit
from .theme import COLOR_FOCUS, RoundedScrollBar, color_name, refresh_style


_DIALOG_BUTTON_WIDTH = 112
_NAV_WIDTH = 168
_FIELD_WIDTH = 184           # 고르는 칸과 숫자 칸의 폭. 줄마다 오른쪽 끝이 맞는다.
_ABOUT_ICON = 92
# '업데이트 확인' 단추가 결과를 알릴 때의 글.
_UPDATE_STATE_KEYS = {
    "checking": "settings.update_checking",
    "latest": "settings.update_latest",
    "failed": "settings.update_failed",
}

# 이 창 안에서만 쓰는 모양. 앱 전체 스타일 위에 덧입힌다.
_QSS = """
QPlainTextEdit#AgentNotes {
    background: #FFFFFF;
    border: 1px solid #8C8C8C;
    border-radius: 8px;
    padding: 5px 9px;
    font-size: 13px;
    color: #1F1F1F;
    selection-background-color: #E3E3E3;
    selection-color: #1F1F1F;
}
QPlainTextEdit#AgentNotes:focus {
    border: 2px solid #2563EB;
    padding: 4px 8px;
}
QPlainTextEdit#AgentNotes:disabled {
    background: #FAFAFA;
    border-color: #D5D5D5;
    color: #9CA3AF;
}
QWidget#SettingsNav {
    background: #FAFAFA;
    border-right: 1px solid #EAEAEA;
}
QPushButton#NavItem {
    background: transparent;
    color: #4A4A4A;
    border: none;
    border-radius: 8px;
    padding: 0 12px;
    min-height: 36px;
    font-size: 13px;
    font-weight: 400;
    text-align: left;
}
QPushButton#NavItem:hover {
    background: #F0F0F0;
    color: #1F1F1F;
}
QPushButton#NavItem:checked {
    background: #E9E9E9;
    color: #1F1F1F;
    font-weight: 700;
}
QPushButton#NavItem[kbFocus="true"] {
    border: 2px solid #2563EB;
    padding: 0 10px;
}
QLabel#PageTitle {
    font-size: 17px;
    font-weight: 700;
    color: #1F1F1F;
}
QLabel#PageNote, QLabel#RowHint {
    font-size: 11px;
    color: #707070;
}
QLabel#RowLabel {
    font-size: 13px;
    color: #1F1F1F;
}
QLabel#RowValue {
    font-size: 13px;
    color: #4A4A4A;
}
QFrame#RowLine {
    background: #EFEFEF;
    border: none;
}
QFrame#FootLine {
    background: #EAEAEA;
    border: none;
}
QLabel#AboutName {
    font-size: 20px;
    font-weight: 700;
    color: #1F1F1F;
}
QLabel#AboutVersion {
    font-size: 12px;
    color: #707070;
}
QLabel#AboutText {
    font-size: 13px;
    color: #1F1F1F;
}
"""


class Switch(QCheckBox):
    """켜고 끄는 스위치. 동작(글쇠, 상태, 신호)은 QCheckBox 그대로이고 모양만
    다르다. 글자는 옆의 줄 이름이 맡으므로 스위치에는 글자가 없다."""

    _W, _H, _PAD = 38, 22, 3

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self._knob = 0.0                      # 0 = 꺼짐 자리, 1 = 켜짐 자리
        self._anim: QVariantAnimation | None = None
        self.toggled.connect(self._on_toggled)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._W + 2 * self._PAD, self._H + 2 * self._PAD)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def _on_toggled(self, on: bool) -> None:
        if self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
            self._anim = None
        target = 1.0 if on else 0.0
        if not self.isVisible() or not note_fold.system_animations_enabled():
            self._knob = target
            self.update()
            return
        anim = QVariantAnimation(self)
        anim.setDuration(120)
        anim.setStartValue(float(self._knob))
        anim.setEndValue(target)
        anim.valueChanged.connect(self._on_step)
        self._anim = anim
        anim.start()

    def _on_step(self, value) -> None:
        self._knob = float(value)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        track = QRectF((self.width() - self._W) / 2.0,
                       (self.height() - self._H) / 2.0, self._W, self._H)
        if not self.isEnabled():
            fill = QColor("#D9DBDF")
        elif self.isChecked():
            fill = QColor("#1F1F1F")
        else:
            fill = QColor("#8C8C8C")          # 흰 바탕에서 3:1 을 넘는다
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(track, self._H / 2.0, self._H / 2.0)
        d = self._H - 6.0
        x = track.left() + 3.0 + self._knob * (self._W - self._H)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, track.top() + 3.0, d, d))
        if self.property("kbFocus"):
            # 글쇠로 옮겨 왔을 때만 두르는 초점 테두리(theme.KeyboardFocusMarker).
            p.setPen(QPen(QColor(COLOR_FOCUS), 2.0))
            p.setBrush(Qt.NoBrush)
            ring = track.adjusted(-2.0, -2.0, 2.0, 2.0)
            p.drawRoundedRect(ring, ring.height() / 2.0, ring.height() / 2.0)
        p.end()


class _Row(QWidget):
    """설정 한 줄: 왼쪽에 이름(과 덧붙이는 말), 오른쪽에 고르는 칸.

    스위치가 달린 줄은 줄 어디를 눌러도 스위치가 바뀐다."""

    def __init__(self, label: str, control: QWidget | None, hint: str = "",
                 *, below: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        # 줄이 많으면 쪽이 굴러가야 한다(줄을 눌러 칸을 찌그러뜨리지 않는다).
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._switch = control if isinstance(control, Switch) else None
        if self._switch is not None:
            self.setCursor(Qt.PointingHandCursor)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(3)
        # 부모를 주고 만든다. 부모 없는 위젯에 setVisible(True) 를 부르면 그
        # 위젯이 잠깐 독립된 창으로 뜬다(설정 창을 열 때 번쩍이던 것).
        self.label = QLabel(label, self)
        self.label.setObjectName("RowLabel")
        text.addWidget(self.label)
        self.hint = QLabel(hint, self)
        self.hint.setObjectName("RowHint")
        self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        text.addWidget(self.hint)

        if below:
            # 폴더 경로처럼 긴 칸은 이름 아래에 줄 전체로 놓는다.
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 11, 0, 11)
            outer.setSpacing(8)
            outer.addWidget(self.label)
            if control is not None:
                outer.addWidget(control)
            outer.addWidget(self.hint)
        else:
            outer = QHBoxLayout(self)
            outer.setContentsMargins(0, 9, 0, 9)
            outer.setSpacing(16)
            outer.addLayout(text, 1)
            if control is not None:
                outer.addWidget(control, 0, Qt.AlignVCenter | Qt.AlignRight)
            self.setMinimumHeight(50)
        if control is not None and not control.accessibleName():
            control.setAccessibleName(label)

    def set_hint(self, text: str) -> None:
        self.hint.setText(text)
        self.hint.setVisible(bool(text))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if (self._switch is not None and event.button() == Qt.LeftButton
                and self._switch.isEnabled()
                and self.rect().contains(event.position().toPoint())):
            self._switch.click()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _Page(QWidget):
    """설정 한 쪽: 제목 아래에 줄을 쌓는다. 줄 사이에는 가는 선이 놓인다."""

    def __init__(self, title: str, note: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        # 줄이 많으면 쪽이 굴러간다(줄을 눌러 줄이지 않는다).
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("PageScroll")
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBar(RoundedScrollBar())
        self._scroll.setStyleSheet("QScrollArea#PageScroll { background: transparent; }")
        content = QWidget()
        content.setObjectName("PageContent")
        content.setAttribute(Qt.WA_StyledBackground, False)
        self._scroll.setWidget(content)
        self._scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(self._scroll)
        self._v = QVBoxLayout(content)
        self._v.setContentsMargins(28, 22, 28, 12)
        self._v.setSpacing(0)
        # 굴러가는 칸은 내용을 보이는 높이까지 눌러 막대를 피하려 한다. 줄이 찌그러지지
        # 않게 내용의 가장 작은 높이를 원래 높이로 둔다(넘치면 굴러간다).
        self._content = content
        content.installEventFilter(self)
        heading = QLabel(title)
        heading.setObjectName("PageTitle")
        self._v.addWidget(heading)
        if note:
            sub = QLabel(note)
            sub.setObjectName("PageNote")
            sub.setWordWrap(True)
            self._v.addSpacing(4)
            self._v.addWidget(sub)
        self._v.addSpacing(8)
        self._rows = 0

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is getattr(self, "_content", None) and event.type() in (
                QEvent.LayoutRequest, QEvent.Resize, QEvent.Show):
            lay = self._v
            width = obj.width()
            need = (lay.totalHeightForWidth(width) if lay.hasHeightForWidth() and width > 0
                    else lay.sizeHint().height())
            if obj.minimumHeight() != need:
                obj.setMinimumHeight(need)
        return super().eventFilter(obj, event)

    def add_row(self, label: str, control: QWidget | None = None,
                hint: str = "", *, below: bool = False) -> _Row:
        line = None
        if self._rows:
            line = QFrame()
            line.setObjectName("RowLine")
            line.setFixedHeight(1)
            self._v.addWidget(line)
        row = _Row(label, control, hint, below=below)
        # 줄을 숨길 때 그 위의 선도 함께 숨긴다(set_row_visible).
        row.line = line
        self._v.addWidget(row)
        self._rows += 1
        return row

    @staticmethod
    def set_row_visible(row: _Row, visible: bool) -> None:
        row.setVisible(visible)
        if row.line is not None:
            row.line.setVisible(visible)

    def add_section(self, title: str) -> None:
        """뜻이 다른 줄들을 나누는 작은 회색 제목. 그 아래 첫 줄 위에는 선이 없다."""
        if self._rows:
            self._v.addSpacing(18)
        label = QLabel(title)
        label.setProperty("role", "sectionHeader")
        self._v.addWidget(label)
        self._v.addSpacing(2)
        self._rows = 0

    def add_layout(self, layout, top: int = 0) -> None:
        if top:
            self._v.addSpacing(top)
        self._v.addLayout(layout)

    def add_stretch(self) -> None:
        self._v.addStretch(1)


def _field(widget: QWidget) -> QWidget:
    widget.setFixedWidth(_FIELD_WIDTH)
    return widget


class _ColorPicker(QWidget):
    colorChanged = Signal(str)

    def __init__(self, current: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._current = current
        self._buttons: dict[str, QToolButton] = {}

        # 여덟 칸이 다른 줄의 입력칸 폭(_FIELD_WIDTH) 안에 든다.
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(1)
        for index, hex_color in enumerate(config.COLORS):
            btn = QToolButton()
            btn.setFixedSize(22, 22)
            btn.setIcon(color_swatch_icon(hex_color, 18))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setToolTip(color_name(hex_color))
            btn.setStyleSheet(
                "QToolButton { border: 1px solid transparent; padding: 0; "
                "border-radius: 6px; background: transparent; }"
                "QToolButton:hover { background: rgba(0,0,0,0.06); }"
                "QToolButton:checked { border: 2px solid #1F1F1F; }"
            )
            btn.clicked.connect(lambda _=False, c=hex_color: self._select(c))
            self._buttons[hex_color] = btn
            grid.addWidget(btn, *divmod(index, config.COLOR_COLUMNS))
        self._refresh()

    def _select(self, color: str) -> None:
        self._current = color
        self._refresh()
        self.colorChanged.emit(color)

    def _refresh(self) -> None:
        for c, b in self._buttons.items():
            b.setChecked(c == self._current)

    def value(self) -> str:
        return self._current


class SettingsDialog(QDialog):
    """전달받은 AppSettings 를 Accept 시 in-place 로 수정한 뒤 .save() 한다."""

    backupNowRequested = Signal()
    restoreRequested = Signal()
    stickyImportRequested = Signal(dict)    # 스티커 메모에서 인계(지금 고른 선택)
    resetConnectionRequested = Signal()     # 접속 정보 바꾸기
    shareRequested = Signal()               # 혼자 쓰던 메모의 공유 시작
    updateCheckRequested = Signal()         # 정보 쪽의 '업데이트 확인'

    def __init__(self, settings: AppSettings, role: str = "guest",
                 parent: QWidget | None = None, *, solo: bool = False):
        """``solo`` 는 공유하지 않고 혼자 쓰는 중인가(그때 ``role`` 은 "host" 다)."""
        super().__init__(parent)
        self.setWindowTitle(i18n.t("settings.window_title"))
        self.setMinimumSize(700, 560)
        self.setStyleSheet(_QSS)
        self._settings = settings
        self._role = role
        self._solo = bool(solo)
        self._agent_bridge = None

        nav = QWidget()
        nav.setObjectName("SettingsNav")
        nav.setAttribute(Qt.WA_StyledBackground, True)
        nav.setFixedWidth(_NAV_WIDTH)
        nav_v = QVBoxLayout(nav)
        nav_v.setContentsMargins(10, 18, 10, 12)
        nav_v.setSpacing(2)
        self._nav = QButtonGroup(self)
        self._nav.setExclusive(True)
        self._pages = QStackedWidget()

        for icon, title, build in (
            ("settings", i18n.t("settings.tab_general"), self._build_general_page),
            ("keyboard", i18n.t("settings.tab_hotkeys"), self._build_hotkey_page),
            ("note", i18n.t("settings.tab_memo"), self._build_memo_page),
            ("attach", i18n.t("settings.tab_attach"), self._build_attach_page),
            ("fold", i18n.t("settings.tab_fold"), self._build_fold_page),
            ("bell", i18n.t("settings.tab_notify"), self._build_notify_page),
            ("network", i18n.t("settings.tab_network"), self._build_network_page),
            ("archive", i18n.t("settings.tab_backup"), self._build_backup_page),
            ("handover", i18n.t("settings.tab_handover"), self._build_handover_page),
            ("agent", i18n.t("settings.tab_agent"), self._build_agent_page),
            ("info", i18n.t("settings.tab_about"), self._build_about_page),
        ):
            index = self._pages.addWidget(build(title))
            item = QPushButton(title)
            item.setObjectName("NavItem")
            item.setIcon(svg_icon(icon, color="#4A4A4A"))
            item.setIconSize(QSize(16, 16))
            item.setCheckable(True)
            item.setAutoDefault(False)
            item.setCursor(Qt.PointingHandCursor)
            self._nav.addButton(item, index)
            nav_v.addWidget(item)
        nav_v.addStretch(1)
        self._nav.idClicked.connect(self._pages.setCurrentIndex)
        self._nav.button(0).setChecked(True)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        ok_btn = buttons.button(QDialogButtonBox.Ok)
        cancel_btn = buttons.button(QDialogButtonBox.Cancel)
        ok_btn.setText(i18n.t("settings.btn_save"))
        cancel_btn.setText(i18n.t("settings.btn_cancel"))
        # setMinimumWidth 는 re-polish 뒤에 호출해야 한다. polish 가 크기 힌트를
        # 재계산하며 그 전에 지정한 폭을 덮어쓰기 때문이다.
        cancel_btn.setProperty("secondary", True)
        refresh_style(cancel_btn)
        ok_btn.setMinimumWidth(_DIALOG_BUTTON_WIDTH)
        cancel_btn.setMinimumWidth(_DIALOG_BUTTON_WIDTH)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        foot_line = QFrame()
        foot_line.setObjectName("FootLine")
        foot_line.setFixedHeight(1)
        foot = QHBoxLayout()
        foot.setContentsMargins(28, 12, 20, 14)
        foot.addWidget(buttons)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._pages, 1)
        right.addWidget(foot_line)
        right.addLayout(foot)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(nav)
        root.addLayout(right, 1)
        bar = window_frame.install(self, window_frame.DIALOG)
        # 내용의 최소 높이는 그대로 두고 상단바만큼 창을 늘린다.
        self.setMinimumHeight(560 + bar.height())

    def show_page(self, index: int) -> None:
        """``index`` 번째 구역을 보인다."""
        button = self._nav.button(index)
        if button is not None:
            button.setChecked(True)
            self._pages.setCurrentIndex(index)

    def _switch(self, on: bool) -> Switch:
        switch = Switch()
        switch.setChecked(bool(on))
        return switch

    # ── 구역 ────────────────────────────────────────────────────────────

    def _build_general_page(self, title: str) -> QWidget:
        page = _Page(title)

        self._language = QComboBox()
        for code in i18n.SUPPORTED_LANGUAGES:
            self._language.addItem(i18n.LANGUAGE_NAMES.get(code, code),
                                   userData=code)
        cur_lang = i18n.resolve_language(self._settings.language_code)
        idx = self._language.findData(cur_lang)
        self._language.setCurrentIndex(idx if idx >= 0 else 0)
        page.add_row(i18n.t("settings.language"), _field(self._language),
                     i18n.t("settings.language.restart_hint"))

        can_autostart = autostart_supported()
        self._autostart = self._switch(
            get_windows_autostart() if can_autostart or platform.system() == "Windows"
            else self._settings.autostart)
        self._autostart.setEnabled(can_autostart)
        store = packaging.is_packaged()
        # 스토어판에서 사용자가 Windows 설정의 시작 앱에서 꺼 두었으면 앱이 바꿀
        # 수 없다. 그때만 어디서 바꾸는지 적는다.
        page.add_row(i18n.t("settings.check_autostart"), self._autostart,
                     i18n.t("settings.note_autostart_windows")
                     if store and not can_autostart else "")

        self._tray_check = self._switch(self._settings.show_tray_icon)
        page.add_row(i18n.t("settings.check_tray"), self._tray_check)

        self._close_to_tray = self._switch(self._settings.close_main_to_tray)
        page.add_row(i18n.t("settings.check_close_to_tray"), self._close_to_tray)

        # 바탕 화면의 '새 메모'와 파일·폴더의 '새 메모에 링크로 넣기'. 상태는 설정
        # 파일이 아니라 레지스트리에 있다(설치 프로그램의 선택 항목과 같은 자리).
        self._desktop_menu_was = shell_menu.is_registered()
        self._desktop_menu = self._switch(self._desktop_menu_was)
        self._desktop_menu.setEnabled(shell_menu.is_supported())
        # 스토어판의 메뉴는 Windows 11 의 첫 화면 메뉴에 나오므로 덧붙일 말이 없다.
        # 스토어판의 바탕화면 항목은 Windows 11 22H2 부터 나온다. 그보다 옛
        # Windows 에서는 나오지 않는 것을 켠다고 적지 않는다.
        label = (i18n.t("settings.check_desktop_menu")
                 if shell_menu.desktop_item_available()
                 else i18n.t("settings.check_file_menu"))
        if platform.system() == "Windows":
            page.add_row(label, self._desktop_menu,
                         "" if store else i18n.t("settings.note_desktop_menu"))

        # 움직임은 접고 펴기, 폴더 아이콘, 메인 창 아래의 알림 줄이 모두 따른다.
        self._fold_animation = self._switch(self._settings.fold_animation)
        page.add_row(i18n.t("settings.check_fold_animation"),
                     self._fold_animation)
        self._animation_speed = DecimalField(
            ANIMATION_SPEED_MIN, ANIMATION_SPEED_MAX, ANIMATION_SPEED_STEP)
        self._animation_speed.setValue(
            clamp_animation_speed(self._settings.animation_speed))
        speed = with_unit(self._animation_speed, i18n.t("settings.unit_times"))
        speed.setEnabled(self._fold_animation.isChecked())
        self._fold_animation.toggled.connect(speed.setEnabled)
        page.add_row(i18n.t("settings.label_animation_speed"), _field(speed))
        page.add_stretch()
        return page

    # ── 단축키 ──

    def set_hotkey_probe(self, probe) -> None:
        """``probe(조합 글) -> bool``: 다른 프로그램이 쓰지 않는 키보드 조합인가."""
        self._hotkey_probe = probe
        self._check_hotkeys()

    def _build_hotkey_page(self, title: str) -> QWidget:
        from .. import hotkeys
        from .global_keys import HotkeyField
        page = _Page(title)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 2)
        head.setSpacing(8)
        head.addStretch(1)
        for key in ("hotkey.col_key", "hotkey.col_mouse"):
            label = QLabel(i18n.t(key))
            label.setObjectName("RowHint")
            label.setFixedWidth(HotkeyField.WIDTH)
            head.addWidget(label)
        page.add_layout(head, top=6)
        self._hotkey_probe = None
        self._hotkey_fields: dict = {}
        current = hotkeys.clean_bindings(self._settings.hotkeys)
        for action in hotkeys.ACTIONS:
            pair = QWidget()
            pair.setFixedWidth(2 * HotkeyField.WIDTH + 8)
            h = QHBoxLayout(pair)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            key = HotkeyField(False, current[action]["key"], pair)
            mouse = HotkeyField(True, current[action]["mouse"], pair)
            h.addWidget(key)
            h.addWidget(mouse)
            row = page.add_row(i18n.t("hotkey.act_" + action), pair)
            row.hint.setStyleSheet("color: #DC2626;")
            key.changed.connect(self._check_hotkeys)
            mouse.changed.connect(self._check_hotkeys)
            self._hotkey_fields[action] = (key, mouse, row)
        page.add_stretch()
        self._check_hotkeys()
        return page

    def hotkey_values(self) -> dict:
        return {a: {"key": k.value(), "mouse": m.value()}
                for a, (k, m, _row) in self._hotkey_fields.items()}

    def _check_hotkeys(self, *_args) -> None:
        """다른 프로그램이 쓰는 조합과 두 일에 겹친 조합을 칸 아래에 알린다."""
        from .. import hotkeys
        fields = getattr(self, "_hotkey_fields", None)
        if not fields:
            return
        dup = hotkeys.duplicates(self.hotkey_values())
        probe = getattr(self, "_hotkey_probe", None)
        for key, mouse, row in fields.values():
            busy = bool(key.value()) and probe is not None and not probe(key.value())
            key_dup = key.value() in dup
            mouse_dup = mouse.value() in dup
            key.set_problem(busy or key_dup)
            mouse.set_problem(mouse_dup)
            # 빨간 칸마다 까닭을 하나씩 적는다(둘 다면 두 줄).
            lines = []
            if busy:
                lines.append(i18n.t("hotkey.busy"))
            if key_dup or mouse_dup:
                lines.append(i18n.t("hotkey.dup"))
            row.hint.setText("\n".join(lines))
            row.hint.setVisible(bool(lines))

    # 설정에서 고를 수 있는 첨부 종류(방식이 둘 이상인 것).
    _ATTACH_KINDS = ("text", "markdown", "table", "folder", "document", "mail", "url", "image",
                     "video", "slides", "pdf", "other")

    def _build_attach_page(self, title: str) -> QWidget:
        page = _Page(title)
        page.add_section(i18n.t("settings.section_attach_files"))
        self._build_attach_rows(page)
        page.add_stretch()
        return page

    def _build_attach_rows(self, page) -> None:
        """'파일을 첨부할 때': 종류마다 기본 방식."""
        from .. import file_insert
        self._attach_boxes: dict = {}
        current = dict(self._settings.attach_modes or {})
        for kind in self._ATTACH_KINDS:
            modes = file_insert.modes_for(kind)
            if len(modes) < 2:
                continue
            box = QComboBox()
            for mode in modes:
                box.addItem(i18n.t("attach.mode_" + mode), userData=mode)
            index = box.findData(file_insert.default_mode(kind, current))
            box.setCurrentIndex(max(0, index))
            page.add_row(i18n.t("attach.kind_" + kind), _field(box))
            self._attach_boxes[kind] = box

    def attach_values(self) -> dict:
        """기본과 다르게 고른 종류만."""
        from .. import file_insert
        out = {}
        for kind, box in getattr(self, "_attach_boxes", {}).items():
            mode = box.currentData()
            if mode and mode != file_insert.default_mode(kind, None):
                out[kind] = mode
        return out

    def _build_memo_page(self, title: str) -> QWidget:
        page = _Page(title)
        # 새 메모의 기본값과 메모 창이 움직이는 방식을 나눈다.
        page.add_section(i18n.t("settings.section_new_note"))

        self._font_size = IntField(8, 48)
        self._font_size.setValue(self._settings.default_font_size)
        page.add_row(i18n.t("settings.label_font_size"),
                     _field(with_unit(self._font_size, "pt")))

        self._color_picker = _ColorPicker(self._settings.default_note_color)
        page.add_row(i18n.t("settings.label_note_color"), self._color_picker)

        # 새 메모를 누구에게 보일지. 만든 뒤에는 메모마다 바꿀 수 있다.
        self._new_note_scope = QComboBox()
        self._new_note_scope.addItem(
            i18n.t("settings.new_note_public"), userData=False)
        self._new_note_scope.addItem(
            i18n.t("settings.new_note_private"), userData=True)
        self._new_note_scope.setCurrentIndex(
            1 if self._settings.new_note_private else 0)
        page.add_row(i18n.t("settings.label_new_note_scope"),
                     _field(self._new_note_scope))

        page.add_section(i18n.t("settings.section_note_window"))
        self._transparency = IntField(0, 100 - config.MIN_NOTE_OPACITY)
        self._transparency.setValue(self._settings.note_transparency)
        page.add_row(i18n.t("settings.label_transparency"),
                     _field(with_unit(self._transparency, "%")))
        self._opacity_hover = self._switch(self._settings.opacity_hover_solid)
        page.add_row(i18n.t("settings.check_opacity_hover"), self._opacity_hover)

        self._move_checked_to_bottom = self._switch(
            self._settings.move_checked_to_bottom)
        page.add_row(i18n.t("settings.check_move_checked_to_bottom"),
                     self._move_checked_to_bottom)
        self._word_wrap = self._switch(self._settings.word_wrap)
        page.add_row(i18n.t("settings.check_word_wrap"), self._word_wrap)

        self._image_viewer = QComboBox()
        self._image_viewer.addItem(i18n.t("settings.image_viewer_builtin"),
                                   userData=IMAGE_VIEWER_BUILTIN)
        self._image_viewer.addItem(i18n.t("settings.image_viewer_system"),
                                   userData=IMAGE_VIEWER_SYSTEM)
        idx = self._image_viewer.findData(self._settings.image_viewer)
        self._image_viewer.setCurrentIndex(idx if idx >= 0 else 0)
        page.add_row(i18n.t("settings.label_image_viewer"),
                     _field(self._image_viewer))
        self._widget_games = self._switch(self._settings.widget_games)
        page.add_row(i18n.t("settings.check_widget_games"), self._widget_games)
        page.add_stretch()
        return page

    def _build_fold_page(self, title: str) -> QWidget:
        page = _Page(title)

        # 접힌 메모의 기본 모양. 메모마다 접힌 쪽지를 오른쪽 눌러 바꿀 수도 있다.
        self._fold_style = QComboBox()
        self._fold_style.addItem(i18n.t("settings.fold_style_slip"),
                                 userData="slip")
        self._fold_style.addItem(i18n.t("settings.fold_style_icon"),
                                 userData="icon")
        idx = self._fold_style.findData(self._settings.fold_style)
        self._fold_style.setCurrentIndex(idx if idx >= 0 else 0)
        page.add_row(i18n.t("settings.label_fold"), _field(self._fold_style))

        self._dock_on_top = self._switch(self._settings.dock_on_top)
        page.add_row(i18n.t("settings.check_dock_on_top"), self._dock_on_top)
        # 프로그램 창에 붙이기(실험): 메모를 둘 곳의 하나라 접기 쪽에 둔다.
        self._window_attach = self._switch(self._settings.window_attach)
        page.add_row(i18n.t("settings.check_window_attach"), self._window_attach)
        page.add_stretch()
        return page

    def _build_notify_page(self, title: str) -> QWidget:
        page = _Page(title)
        page.add_section(i18n.t("settings.section_notify_get"))
        self._notify_new_note = self._switch(self._settings.notify_new_note)
        page.add_row(i18n.t("settings.check_notify_new_note"),
                     self._notify_new_note)
        self._notify_note_edit = self._switch(self._settings.notify_note_edit)
        page.add_row(i18n.t("settings.check_notify_note_edit"),
                     self._notify_note_edit)
        self._notify_agent = self._switch(self._settings.notify_agent)
        page.add_row(i18n.t("settings.check_notify_agent"), self._notify_agent)
        self._reminder_sound = self._switch(self._settings.reminder_sound)
        page.add_row(i18n.t("settings.check_reminder_sound"), self._reminder_sound)
        page.add_section(i18n.t("settings.section_notify_send"))
        self._send_new_note = self._switch(self._settings.send_new_note)
        page.add_row(i18n.t("settings.check_send_new_note"), self._send_new_note)
        self._send_note_edit = self._switch(self._settings.send_note_edit)
        page.add_row(i18n.t("settings.check_send_note_edit"), self._send_note_edit)
        page.add_section(i18n.t("settings.section_read"))
        # 켜 두면 공지를 읽었다는 것을 만든 사람에게 알린다(설정 값은 '알리지 않기').
        self._send_read = self._switch(not self._settings.hide_read_receipts)
        page.add_row(i18n.t("settings.check_send_read"), self._send_read)
        page.add_stretch()
        return page

    def _build_network_page(self, title: str) -> QWidget:
        page = _Page(title, i18n.t("settings.note_network"))

        self._port = IntField(1, 65535)
        self._port.setValue(self._settings.default_port)
        page.add_row(i18n.t("settings.label_host_port"), _field(self._port))

        self._heartbeat = DecimalField(0.5, 60.0, 0.5)
        self._heartbeat.setValue(self._settings.default_heartbeat_ms / 1000)
        page.add_row(i18n.t("settings.label_heartbeat"), _field(with_unit(
            self._heartbeat, i18n.t("connect.unit_seconds"))))
        # '접속 정보 바꾸기'와 '공유 시작'은 메인 창 상단바의 본인 아이콘(접속 정보)과
        # 트레이 메뉴에 있다.
        page.add_stretch()
        return page

    def _build_backup_page(self, title: str) -> QWidget:
        is_host = self._role == "host"
        page = _Page(title, "" if is_host else i18n.t("settings.note_backup_guest"))

        self._backup_enabled = self._switch(self._settings.backup_enabled)
        page.add_row(i18n.t("settings.check_backup_enabled"), self._backup_enabled)

        dir_wrap = QWidget()
        dir_row = QHBoxLayout(dir_wrap)
        dir_row.setContentsMargins(0, 0, 0, 0)
        dir_row.setSpacing(6)
        self._backup_dir = QLineEdit(self._settings.backup_dir
                                      or str(config.default_backup_dir()))
        browse = QToolButton()
        browse.setIcon(svg_icon("folder"))
        browse.setIconSize(QSize(16, 16))
        browse.setCursor(Qt.PointingHandCursor)
        browse.setProperty("iconOnly", True)
        browse.setFixedSize(34, 34)
        browse.setToolTip(i18n.t("settings.btn_browse_folder"))
        browse.clicked.connect(self._pick_backup_dir)
        dir_row.addWidget(self._backup_dir, 1)
        dir_row.addWidget(browse)
        # 백업이 메모와 같은 디스크에 있으면 디스크가 고장 날 때 함께 잃는다.
        dir_line = page.add_row(i18n.t("settings.label_backup_dir"), dir_wrap,
                                i18n.t("settings.note_backup_same_disk"),
                                below=True)
        self._backup_dir_hint = dir_line.hint
        self._backup_dir.textChanged.connect(self._refresh_backup_dir_hint)
        self._refresh_backup_dir_hint()

        interval_wrap = QWidget()
        interval_row = QHBoxLayout(interval_wrap)
        interval_row.setContentsMargins(0, 0, 0, 0)
        interval_row.setSpacing(6)
        self._backup_interval = IntField(1, 999)
        self._backup_interval.setValue(self._settings.backup_interval_value)
        self._backup_unit = QComboBox()
        for label, key in (
            (i18n.t("settings.backup_unit_minutes"), "minutes"),
            (i18n.t("settings.backup_unit_hours"), "hours"),
            (i18n.t("settings.backup_unit_days"), "days"),
        ):
            self._backup_unit.addItem(label, userData=key)
        idx = self._backup_unit.findData(self._settings.backup_interval_unit)
        self._backup_unit.setCurrentIndex(idx if idx >= 0 else 1)
        # 두 칸의 폭을 합쳐 다른 줄의 칸과 같게 한다. 숫자 칸을 늘어나게 두면
        # 제 최소 폭을 고집해, 단위 칸이 줄 밖으로 밀려 오른쪽이 잘린다.
        self._backup_unit.ensurePolished()
        unit_width = max(92, self._backup_unit.sizeHint().width())
        self._backup_unit.setFixedWidth(unit_width)
        self._backup_interval.setFixedWidth(
            _FIELD_WIDTH - interval_row.spacing() - unit_width)
        interval_row.addWidget(self._backup_interval)
        interval_row.addWidget(self._backup_unit)
        self._backup_interval.setAccessibleName(
            i18n.t("settings.label_backup_interval"))
        page.add_row(i18n.t("settings.label_backup_interval"),
                     _field(interval_wrap))

        self._backup_keep = IntField(1, 1000)
        self._backup_keep.setValue(self._settings.backup_keep_count)
        page.add_row(i18n.t("settings.label_backup_keep"), _field(with_unit(
            self._backup_keep, i18n.t("settings.backup_keep_suffix"))))
        page.add_stretch()

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        actions.addStretch(1)
        # 백업과, 참여한 PC 가 받아 둔 메모 사본을 한 창에서 고른다. 공유 PC 가
        # 고장 났을 때 참여한 PC 도 여기서 메모를 꺼낸다.
        actions.addWidget(self._action_button(
            i18n.t("settings.btn_restore"), self.restoreRequested.emit))
        if is_host:
            actions.addWidget(self._action_button(
                i18n.t("settings.btn_backup_now"), self.backupNowRequested.emit))
        page.add_layout(actions, top=8)
        return page

    def _build_handover_page(self, title: str) -> QWidget:
        """다른 메모 프로그램의 메모를 가져온다. 지금은 Windows 스티커 메모."""
        page = _Page(title)
        page.add_section(i18n.t("settings.section_sticky"))
        s = self._settings
        self._sticky_recover = self._switch(s.sticky_recover)
        page.add_row(i18n.t("sticky.recover"), self._sticky_recover)
        # 혼자 쓰는 동안은 뜻이 없어 묻지 않는다(나만 보는 메모로 만든다). 줄을 숨기면
        # 그 위의 선이 남아 선이 겹치므로 줄을 넣지 않는다.
        self._sticky_private = self._switch(s.sticky_private)
        if not self._solo:
            page.add_row(i18n.t("folder.private_toggle"), self._sticky_private)
        self._sticky_folder = self._switch(s.sticky_folder)
        page.add_row(i18n.t("sticky.opt_folder"), self._sticky_folder)
        self._sticky_place = self._switch(s.sticky_place)
        page.add_row(i18n.t("sticky.opt_place"), self._sticky_place)
        page.add_stretch()

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        actions.addStretch(1)
        actions.addWidget(self._action_button(
            i18n.t("settings.btn_sticky_import"),
            lambda: self.stickyImportRequested.emit(self.handover_values())))
        page.add_layout(actions, top=8)
        return page

    def handover_values(self) -> dict:
        """'인계'에서 지금 고른 것(저장하기 전이라도)."""
        return {"recover": self._sticky_recover.isChecked(),
                "private": True if self._solo else self._sticky_private.isChecked(),
                "folder": self._sticky_folder.isChecked(),
                "place": self._sticky_place.isChecked()}

    # ── AI 에이전트 ──

    def _build_agent_page(self, title: str) -> QWidget:
        """AI 에이전트가 명령줄 프로그램 memil 로 메모를 다루게 할지와 그 범위."""
        page = _Page(title)
        s = self._settings
        self._agent_enabled = self._switch(s.agent_enabled)
        page.add_row(i18n.t("settings.check_agent"), self._agent_enabled,
                     i18n.t("settings.note_agent_on"))

        self._agent_level = QComboBox()
        self._agent_level.addItem(i18n.t("settings.agent_read"), userData="read")
        self._agent_level.addItem(i18n.t("settings.agent_write"), userData="write")
        self._agent_level.setCurrentIndex(
            max(0, self._agent_level.findData(s.agent_level)))
        level = _field(self._agent_level)
        page.add_row(i18n.t("settings.label_agent_level"), level)

        # 모두가 보는 메모는 공유 PC 가 정한다. 혼자 쓰는 동안에는 뜻이 없다.
        self._agent_shared = None
        self._agent_shared_value = None
        self._agent_shared_row = None
        if not self._solo and self._role == "host":
            self._agent_shared = QComboBox()
            for key, value in (("settings.agent_none", "none"),
                               ("settings.agent_read", "read"),
                               ("settings.agent_write", "write")):
                self._agent_shared.addItem(i18n.t(key), userData=value)
            self._agent_shared.setCurrentIndex(
                max(0, self._agent_shared.findData(s.agent_shared)))
            page.add_row(i18n.t("settings.label_agent_shared"),
                         _field(self._agent_shared),
                         i18n.t("settings.note_agent_shared_host"))
        elif not self._solo:
            self._agent_shared_value = QLabel(i18n.t("settings.agent_none"))
            self._agent_shared_value.setObjectName("RowValue")
            self._agent_shared_row = page.add_row(
                i18n.t("settings.label_agent_shared"), self._agent_shared_value,
                i18n.t("settings.note_agent_shared_guest"))

        self._agent_notes = QPlainTextEdit(s.agent_notes)
        self._agent_notes.setObjectName("AgentNotes")
        self._agent_notes.setPlaceholderText(i18n.t("settings.hint_agent_notes"))
        self._agent_notes.setTabChangesFocus(True)
        self._agent_notes.setVerticalScrollBar(RoundedScrollBar())
        self._agent_notes.setFixedHeight(76)
        page.add_row(i18n.t("settings.label_agent_notes"), self._agent_notes,
                     i18n.t("settings.note_agent_notes"), below=True)

        self._agent_register = self._switch(s.agent_register)
        page.add_row(i18n.t("settings.check_agent_register"), self._agent_register,
                     i18n.t("settings.note_agent_register"))

        self._agent_copy = self._copy_button(self._agent_guide_text)
        page.add_row(i18n.t("settings.label_agent_guide"), self._agent_copy,
                     i18n.t("settings.note_agent_guide"))
        self._agent_mcp = self._copy_button(self._agent_mcp_text)
        page.add_row(i18n.t("settings.label_agent_mcp"), self._agent_mcp,
                     i18n.t("settings.note_agent_mcp"))

        resume = self._action_button(i18n.t("agent.btn_resume"), self._resume_agent)
        self._agent_paused_row = page.add_row(
            i18n.t("settings.label_agent_paused"), resume)
        _Page.set_row_visible(self._agent_paused_row, False)

        # 사용자가 목록의 맨 아래로 정했다(2026-12-30).
        self._agent_extension = self._action_button(
            i18n.t("settings.btn_save_file"), self._save_agent_extension)
        page.add_row(i18n.t("settings.label_agent_extension"), self._agent_extension,
                     i18n.t("settings.note_agent_extension"))

        for control in (level, self._agent_notes, self._agent_register,
                        self._agent_copy, self._agent_mcp, self._agent_extension):
            control.setEnabled(self._agent_enabled.isChecked())
            self._agent_enabled.toggled.connect(control.setEnabled)
        page.add_stretch()
        return page

    def set_agent_state(self, bridge) -> None:
        """메인 창의 에이전트 중계(``AgentBridge``)를 받아 지금 상태를 보인다: 공유
        PC 가 허용한 범위(참여한 PC)와 멈춤."""
        self._agent_bridge = bridge
        bridge.changed.connect(self._refresh_agent_state)
        self._refresh_agent_state()

    def _refresh_agent_state(self) -> None:
        bridge = self._agent_bridge
        if bridge is None:
            return
        _Page.set_row_visible(self._agent_paused_row, bool(bridge.limiter.paused))
        if self._agent_shared_value is not None:
            old = not bridge.host_marks()
            shared = "none" if old else bridge.shared_level()
            self._agent_shared_value.setText(i18n.t(f"settings.agent_{shared}"))
            self._agent_shared_row.set_hint(i18n.t(
                "settings.note_agent_old_host" if old
                else "settings.note_agent_shared_guest"))

    def _resume_agent(self) -> None:
        if self._agent_bridge is not None:
            self._agent_bridge.resume()

    @staticmethod
    def _agent_guide_text() -> str:
        from ..agent import guide, install
        return guide.snippet(install.command())

    @staticmethod
    def _agent_mcp_text() -> str:
        from ..agent import install
        return install.mcp_config()

    def _save_agent_extension(self) -> None:
        """Claude Desktop 에 끌어다 놓는 설치 파일(.mcpb)을 저장한다."""
        from ..agent import extension
        folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        path, _ = QFileDialog.getSaveFileName(
            self, i18n.t("settings.label_agent_extension"),
            str(Path(folder) / extension.FILE_NAME),
            f"{i18n.t('settings.label_agent_extension')} (*.mcpb)")
        if not path:
            return
        try:
            Path(path).write_bytes(extension.build())
        except OSError:
            from . import confirm
            confirm.notify(self, i18n.t("settings.label_agent_extension"),
                           i18n.t("attach.save_failed"))
            return
        self._say_done(self._agent_extension, "settings.file_saved", "settings.btn_save_file")

    @staticmethod
    def _say_done(button: QPushButton, done: str, usual: str) -> None:
        """단추의 글을 잠시 끝났다는 글로 바꾼다."""
        button.setText(i18n.t(done))
        QTimer.singleShot(1600, button, lambda: button.setText(i18n.t(usual)))

    def _copy_button(self, make) -> QPushButton:
        """누르면 ``make()`` 의 글을 복사하고 잠시 '복사했습니다'가 되는 단추."""
        def copy() -> None:
            QApplication.clipboard().setText(make())
            self._say_done(button, "me.copied", "me.copy")
        button = self._action_button(i18n.t("me.copy"), copy)
        return button

    def _action_button(self, text: str, handler) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("secondary", True)
        refresh_style(button)
        button.setAutoDefault(False)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    def _build_about_page(self, title: str) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 30, 28, 12)
        v.setSpacing(0)

        icon = QLabel()
        icon.setAlignment(Qt.AlignHCenter)
        icon.setFixedHeight(_ABOUT_ICON)
        icon.setAccessibleName(i18n.t("app.name"))
        source = QPixmap(str(config.ICON_PATH))
        if not source.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            side = int(round(_ABOUT_ICON * dpr))
            scaled = source.scaled(side, side, Qt.KeepAspectRatio,
                                   Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            icon.setPixmap(scaled)
        v.addWidget(icon)
        v.addSpacing(12)

        name = QLabel(i18n.t("app.name"))
        name.setObjectName("AboutName")
        name.setAlignment(Qt.AlignHCenter)
        v.addWidget(name)
        v.addSpacing(4)
        version = QLabel(
            i18n.t("settings.about_version", version=config.APP_VERSION))
        version.setObjectName("AboutVersion")
        version.setAlignment(Qt.AlignHCenter)
        v.addWidget(version)
        v.addSpacing(10)
        credit = QLabel(i18n.t("settings.about_credit"))
        credit.setObjectName("RowHint")
        credit.setAlignment(Qt.AlignHCenter)
        credit.setWordWrap(True)
        v.addWidget(credit)
        v.addSpacing(12)
        desc = QLabel(i18n.t("settings.about_description"))
        desc.setObjectName("AboutText")
        desc.setAlignment(Qt.AlignHCenter)
        desc.setWordWrap(True)
        v.addWidget(desc)
        v.addSpacing(20)

        self._auto_update = self._switch(self._settings.auto_update)
        if packaging.updates_itself():
            # 스토어판은 스토어가 올리므로 이 줄이 없다.
            line = QFrame()
            line.setObjectName("RowLine")
            line.setFixedHeight(1)
            v.addWidget(line)
            v.addWidget(_Row(i18n.t("settings.check_auto_update"),
                             self._auto_update,
                             i18n.t("settings.note_auto_update")))
            line = QFrame()
            line.setObjectName("RowLine")
            line.setFixedHeight(1)
            v.addWidget(line)

        v.addStretch(1)
        # 다른 쪽처럼 창을 여는 흰 단추는 쪽 아래 오른쪽에 둔다.
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(12)
        self._check_update_btn = self._action_button(
            i18n.t("settings.btn_check_update"), self._ask_update_check)
        self._update_state_timer = QTimer(self)
        self._update_state_timer.setSingleShot(True)
        self._update_state_timer.setInterval(4000)
        self._update_state_timer.timeout.connect(lambda: self.set_update_state(""))
        # 스토어판은 스토어가 올리므로 확인할 것이 없다. 아직 부모가 없는 단추이므로
        # 숨기기만 한다(setVisible(True) 는 단추를 따로 뜬 창으로 잠깐 보이게 한다).
        if not packaging.updates_itself():
            self._check_update_btn.hide()
        bottom.addWidget(self._check_update_btn, 0, Qt.AlignBottom)
        # 평가는 스토어에서 받은 사람만 남길 수 있다. 설치판에는 보이지 않는다.
        self._rate_btn = self._action_button(
            i18n.t("settings.btn_rate"), self._open_store_review)
        if not packaging.is_packaged():
            self._rate_btn.hide()
        bottom.addWidget(self._rate_btn, 0, Qt.AlignBottom)
        self._release_notes_btn = self._action_button(
            i18n.t("settings.btn_release_notes"), self._open_release_notes)
        bottom.addWidget(self._release_notes_btn, 0, Qt.AlignBottom)
        self._level_about_buttons()
        bottom.insertStretch(0, 1)
        v.addLayout(bottom)
        return page

    def _level_about_buttons(self) -> None:
        """'정보' 쪽의 단추들을 같은 폭으로. 업데이트를 확인한 결과는 그 단추의 글로 잠깐
        보이므로('주소 복사' 단추와 같다), 글이 바뀌어도 폭이 그대로이게 그 글들까지 센다."""
        # 아직 부모가 없는 단추는 숨긴 것으로 나오므로 isHidden() 으로 가리지 않는다.
        shown = [self._release_notes_btn]
        if packaging.is_packaged():
            shown.append(self._rate_btn)
        elif packaging.updates_itself():
            shown.append(self._check_update_btn)
        widest = 0
        for button in shown:
            own = button.text()
            texts = [own]
            if button is self._check_update_btn:
                texts += [i18n.t(key) for key in _UPDATE_STATE_KEYS.values()]
            button.ensurePolished()
            for text in texts:
                button.setText(text)
                widest = max(widest, button.sizeHint().width())
            button.setText(own)
        for button in shown:
            button.setFixedWidth(widest)

    def _ask_update_check(self) -> None:
        self.set_update_state("checking")
        self.updateCheckRequested.emit()

    def set_update_state(self, state: str) -> None:
        """'업데이트 확인'의 결과를 단추에 보인다. ``state`` 는 ``checking``(확인하는
        중), ``latest``(최신), ``failed``(확인 실패), 빈 글(처음 모습)이다. 최신과 실패는
        잠깐 뒤 처음 모습으로 돌아간다."""
        self._update_state_timer.stop()
        self._check_update_btn.setText(
            i18n.t(_UPDATE_STATE_KEYS.get(state, "settings.btn_check_update")))
        self._check_update_btn.setEnabled(state != "checking")
        if state in ("latest", "failed"):
            self._update_state_timer.start()

    def _open_store_review(self) -> None:
        """스토어의 평가 창을 연다. 회사 정책으로 스토어를 막은 PC 에서는 알린다."""
        if not QDesktopServices.openUrl(QUrl(packaging.STORE_REVIEW_URL)):
            from . import confirm
            confirm.notify(self, i18n.t("settings.btn_rate"),
                           i18n.t("settings.rate_failed"))

    def _open_release_notes(self) -> None:
        from .release_notes_dialog import ReleaseNotesDialog
        ReleaseNotesDialog(self).exec()

    # ── 동작 ────────────────────────────────────────────────────────────

    def _refresh_backup_dir_hint(self) -> None:
        """백업 폴더가 메모 파일과 같은 드라이브면 안내를 보인다(호스트만)."""
        def drive(p: str):
            if sys.platform == "win32":
                return os.path.splitdrive(os.path.abspath(p))[0].lower()
            # Mac 에는 드라이브 글자가 없다. 폴더가 놓인 볼륨을 견준다.
            here = Path(os.path.abspath(p))
            for place in (here, *here.parents):
                try:
                    return place.stat().st_dev
                except OSError:
                    continue
            return None
        folder = self._backup_dir.text().strip() or str(config.default_backup_dir())
        same = drive(folder) == drive(str(config.default_db_path()))
        self._backup_dir_hint.setVisible(self._role == "host" and same)

    def backup_folder(self) -> Path:
        """지금 입력칸에 적힌 백업 폴더(아직 저장하지 않은 값 포함)."""
        raw = self._backup_dir.text().strip()
        return Path(raw) if raw else config.default_backup_dir()

    def _pick_backup_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, i18n.t("settings.dialog_pick_backup_dir"),
            self._backup_dir.text() or str(Path.home()))
        if path:
            self._backup_dir.setText(path)

    def _on_accept(self) -> None:
        s = self._settings
        s.language_code = self._language.currentData() or ""
        s.default_font_size = int(self._font_size.value())
        s.default_note_color = self._color_picker.value()
        s.show_tray_icon = self._tray_check.isChecked()
        s.close_main_to_tray = self._close_to_tray.isChecked()
        # 바뀌었을 때만 레지스트리를 건드린다.
        want_menu = self._desktop_menu.isChecked()
        if self._desktop_menu.isEnabled() and want_menu != self._desktop_menu_was:
            shell_menu.set_registered(
                want_menu, i18n.t("shell.new_note_title"),
                i18n.t("shell.link_note_title"),
                i18n.t("shell.new_folder_title"),
                i18n.t("shell.clip_note_title"))

        s.new_note_private = bool(self._new_note_scope.currentData())
        s.notify_new_note = self._notify_new_note.isChecked()
        s.notify_note_edit = self._notify_note_edit.isChecked()
        s.notify_agent = self._notify_agent.isChecked()
        s.send_new_note = self._send_new_note.isChecked()
        s.send_note_edit = self._send_note_edit.isChecked()
        s.reminder_sound = self._reminder_sound.isChecked()
        s.hide_read_receipts = not self._send_read.isChecked()
        s.hotkeys = self.hotkey_values()
        s.attach_modes = self.attach_values()
        s.window_attach = self._window_attach.isChecked()
        s.widget_games = self._widget_games.isChecked()
        s.move_checked_to_bottom = self._move_checked_to_bottom.isChecked()
        s.word_wrap = self._word_wrap.isChecked()
        s.note_transparency = clamp_transparency(self._transparency.value())
        s.opacity_hover_solid = self._opacity_hover.isChecked()
        s.image_viewer = self._image_viewer.currentData() or IMAGE_VIEWER_BUILTIN
        s.fold_style = self._fold_style.currentData() or "slip"
        s.fold_animation = self._fold_animation.isChecked()
        s.animation_speed = clamp_animation_speed(self._animation_speed.value())
        s.dock_on_top = self._dock_on_top.isChecked()

        s.autostart = self._autostart.isChecked()
        if self._autostart.isEnabled():
            set_windows_autostart(s.autostart)

        s.default_port = int(self._port.value())
        s.default_heartbeat_ms = int(round(self._heartbeat.value() * 1000))

        s.backup_enabled = self._backup_enabled.isChecked()
        raw_dir = self._backup_dir.text().strip()
        default_dir = str(config.default_backup_dir())
        s.backup_dir = "" if (not raw_dir or raw_dir == default_dir) else raw_dir
        s.backup_interval_value = int(self._backup_interval.value())
        s.backup_interval_unit = self._backup_unit.currentData() or "hours"
        s.backup_keep_count = int(self._backup_keep.value())
        s.sticky_recover = self._sticky_recover.isChecked()
        s.sticky_private = self._sticky_private.isChecked()
        s.sticky_folder = self._sticky_folder.isChecked()
        s.sticky_place = self._sticky_place.isChecked()
        s.agent_enabled = self._agent_enabled.isChecked()
        s.agent_level = self._agent_level.currentData() or "write"
        s.agent_notes = clean_agent_notes(self._agent_notes.toPlainText())
        s.agent_register = self._agent_register.isChecked()
        if self._agent_shared is not None:
            s.agent_shared = self._agent_shared.currentData() or "none"

        if s.auto_update != self._auto_update.isChecked():
            s.auto_update = self._auto_update.isChecked()
            # 다시 켰으면 지난번에 끝내지 못한 버전도 새로 시도한다.
            s.auto_update_tried = ""

        s.save()
        self.accept()
