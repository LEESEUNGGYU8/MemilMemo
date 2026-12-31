"""macOS 의 앱다운 동작: 화면 맨 위의 앱 메뉴, Dock 아이콘, 창 닫기와 내리기 단축키.

다른 운영체제에서는 아무 일도 하지 않는다."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QTranslator
from PySide6.QtWidgets import QApplication, QMenu, QMenuBar, QWidget

from .. import i18n
from . import mac_frame

# macOS 의 앱 메뉴 글자. Qt 는 영어로 만들고 앱의 번역을 찾는다.
_APP_MENU = {
    "ko": ("설정…", "서비스", "%1 가리기", "기타 가리기", "모두 보기", "%1 종료"),
    "en": ("Settings…", "Services", "Hide %1", "Hide Others", "Show All", "Quit %1"),
    "ja": ("設定…", "サービス", "%1を非表示", "ほかを非表示", "すべてを表示", "%1を終了"),
    "zh-Hans": ("设置…", "服务", "隐藏%1", "隐藏其他", "全部显示", "退出%1"),
    "zh-Hant": ("設定…", "服務", "隱藏%1", "隱藏其他", "顯示全部", "結束%1"),
    "es": ("Ajustes…", "Servicios", "Ocultar %1", "Ocultar otros", "Mostrar todo",
           "Salir de %1"),
}
_SOURCES = ("Preferences…", "Services", "Hide %1", "Hide Others", "Show All", "Quit %1")


def prepare_environment() -> None:
    """QApplication 을 만들기 전에 부른다.

    macOS 는 1pt 를 1px 로 쳐서, 포인트로 정한 글자가 Windows(1pt 가 1.33px)보다 4분의 1
    작아진다. 메모의 글자 크기는 포인트로 저장되어 여러 PC 가 함께 보므로 같은 크기로
    보여야 한다. 글자를 재는 기준만 Windows 와 같은 96 으로 맞춘다. 두 번째 줄이 없으면
    Qt 는 그 차이만큼 화면 전체를 키운다(레티나 배율과는 상관이 없다)."""
    if sys.platform != "darwin":
        return
    os.environ.setdefault("QT_FONT_DPI", "96")
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")


class _AppMenuWords(QTranslator):
    """앱 메뉴의 글자만 옮기는 번역기."""

    _CONTEXTS = ("QMenuBar", "MAC_APPLICATION_MENU")

    def __init__(self, language: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._words = dict(zip(_SOURCES, _APP_MENU.get(language, _APP_MENU["en"])))
        self._words["Settings…"] = self._words["Preferences…"]

    def isEmpty(self) -> bool:  # noqa: N802
        return False

    def translate(self, context, source, _disambiguation=None, _n=-1) -> str | None:
        if context not in self._CONTEXTS or not source:
            return None
        return self._words.get(source.replace("...", "…"))


class MacApp(QObject):
    """앱이 도는 동안 하나. ``window`` 는 메인 창이다."""

    def __init__(self, app: QApplication, window) -> None:
        super().__init__(app)
        self._window = window
        self._words = _AppMenuWords(i18n.current_language(), self)
        app.installTranslator(self._words)
        # 주인 없는 메뉴 막대는 이 앱의 모든 창이 함께 쓴다.
        self._bar = QMenuBar(None)
        menu = self._bar.addMenu(i18n.t("app.name"))
        settings = menu.addAction(_APP_MENU.get(i18n.current_language(), _APP_MENU["en"])[0])
        settings.setMenuRole(settings.MenuRole.PreferencesRole)
        settings.setShortcut("Ctrl+,")
        settings.triggered.connect(self._open_settings)
        # Dock 아이콘의 메뉴에는 트레이 메뉴의 앞쪽 일을 둔다.
        self._dock = QMenu()
        for text, run in ((i18n.t("main.btn_new_note"), self._new_note),
                          (i18n.t("hotkey.act_find"), self._find),
                          (i18n.t("main.tray_show_main"), self._show)):
            self._dock.addAction(text).triggered.connect(run)
        self._dock.setAsDockMenu()
        self._was_active = False
        app.applicationStateChanged.connect(self._on_state)
        app.installEventFilter(self)

    def _ready(self) -> bool:
        """설정 같은 창이 답을 기다리는 동안에는 메인 창의 일을 시작하지 않는다."""
        return QApplication.activeModalWidget() is None

    def _show(self) -> None:
        self._window._show_main_window()

    def _new_note(self) -> None:
        if self._ready():
            self._window.handle_new_note_request(None)

    def _find(self) -> None:
        if self._ready():
            self._window.handle_find_request()

    def _open_settings(self) -> None:
        if self._ready():
            self._show()
            self._window._open_settings()

    def _on_state(self, state) -> None:
        """이미 앞에 있는데 '앞으로 왔다'가 또 오면 Dock 아이콘을 누른 것이다(Qt 가 그렇게
        알린다). 닫거나 내려 둔 메인 창을 다시 연다."""
        active = state == Qt.ApplicationActive
        if active and self._was_active and self._ready() and (
                not self._window.isVisible() or self._window.isMinimized()):
            self._show()
        self._was_active = active

    def eventFilter(self, _obj, event) -> bool:  # noqa: N802
        if event.type() != QEvent.ShortcutOverride and event.type() != QEvent.KeyPress:
            return False
        if event.modifiers() & ~Qt.KeypadModifier != Qt.ControlModifier:
            return False                        # Qt 는 Command 를 Control 로 알린다
        if event.key() not in (Qt.Key_W, Qt.Key_M):
            return False
        window = QApplication.activeWindow()
        if window is None:
            return False
        if event.type() == QEvent.ShortcutOverride:
            event.accept()                      # 이어서 누름으로 온다
            return True
        if event.key() == Qt.Key_W:
            window.close()
        elif self._can_minimize(window):
            window.showMinimized()
        return True

    @staticmethod
    def _can_minimize(window: QWidget) -> bool:
        from . import window_frame
        bar = window_frame.bar_of(window)
        return bar is not None and bar.min_button is not None and bar.min_button.isVisible()


def install(app: QApplication, window) -> MacApp | None:
    """메인 창을 만든 뒤에 부른다. 진짜 macOS 화면이 아니면 None."""
    if not mac_frame.active():
        return None
    return MacApp(app, window)
