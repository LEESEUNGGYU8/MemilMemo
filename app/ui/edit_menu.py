"""글 입력칸과 글 상자의 우클릭 메뉴.

Qt 가 기본으로 띄우는 메뉴는 화면 언어와 무관하게 영어(Undo, Cut…)로 나오고
모양도 앱의 다른 메뉴와 다르다. 여기서 같은 일을 하는 메뉴를 앱의 모양으로
만든다. 메모 본문은 스티키 메모가 직접 부르고(그림이나 보기 상태에 따른 항목이
더 붙는다), 나머지(한 줄 입력칸, 숫자 칸, 미리 보기 같은 여러 줄 글 상자, 마우스로
고를 수 있는 글)는 :class:`EditMenuFilter` 가 맡는다. 마우스의 우클릭과 키보드의
메뉴 키(Shift+F10 도)가 같은 메뉴를 연다. 스크롤 막대의 기본 메뉴는 없앤다."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QScrollBar,
    QTextEdit,
    QWidget,
)

from .. import i18n
from .icons import svg_icon
from .menu_item import add_centered_menu_action
from .theme import ALIGNED_MENU_QSS

MENU_MIN_WIDTH = 168


def new_menu(parent=None) -> QMenu:
    menu = QMenu(parent)
    menu.setStyleSheet(ALIGNED_MENU_QSS)        # 하위 메뉴 줄도 다른 줄과 같은 그림 칸에
    menu.setMinimumWidth(MENU_MIN_WIDTH)
    return menu


def run_menu(menu: QMenu, global_pos) -> None:
    """메뉴를 띄우고 닫힐 때까지 기다린다(시험에서는 이 함수를 바꿔 끼운다)."""
    menu.exec(global_pos)


def _state(widget) -> dict:
    """입력칸의 지금 상태: 무엇을 할 수 있는가."""
    if isinstance(widget, QLineEdit):
        hidden = widget.echoMode() != QLineEdit.Normal
        read_only = widget.isReadOnly()
        selected = widget.hasSelectedText()
        return {
            "undo": widget.isUndoAvailable() and not read_only,
            "redo": widget.isRedoAvailable() and not read_only,
            "cut": selected and not read_only and not hidden,
            "copy": selected and not hidden,
            "paste": not read_only and bool(QApplication.clipboard().text()),
            "select_all": bool(widget.text()),
            "editable": not read_only,
        }
    doc = widget.document()
    read_only = widget.isReadOnly()
    selected = widget.textCursor().hasSelection()
    return {
        "undo": doc.isUndoAvailable() and not read_only,
        "redo": doc.isRedoAvailable() and not read_only,
        "cut": selected and not read_only,
        "copy": selected,
        "paste": not read_only and widget.canPaste(),
        "select_all": not doc.isEmpty(),
        "editable": not read_only,
    }


def add_edit_actions(menu: QMenu, widget) -> None:
    """실행 취소부터 모두 선택까지를 메뉴에 넣는다(``QLineEdit``·``QTextEdit``).

    읽기 전용 칸에는 고칠 수 없는 항목을 넣지 않는다."""
    s = _state(widget)
    ink = "#3A3A3A"
    off = "#B0B0B0"

    def icon(name: str, on: bool):
        return svg_icon(name, color=ink if on else off)

    if s["editable"]:
        add_centered_menu_action(menu, icon("undo", s["undo"]),
                                 i18n.t("edit.undo"), widget.undo, enabled=s["undo"])
        add_centered_menu_action(menu, icon("redo", s["redo"]),
                                 i18n.t("edit.redo"), widget.redo, enabled=s["redo"])
        menu.addSeparator()
        add_centered_menu_action(menu, icon("cut", s["cut"]),
                                 i18n.t("edit.cut"), widget.cut, enabled=s["cut"])
    add_centered_menu_action(menu, icon("copy", s["copy"]),
                             i18n.t("edit.copy"), widget.copy, enabled=s["copy"])
    if s["editable"]:
        add_centered_menu_action(menu, icon("paste", s["paste"]),
                                 i18n.t("edit.paste"), widget.paste, enabled=s["paste"])
    menu.addSeparator()
    add_centered_menu_action(menu, icon("select_all", s["select_all"]),
                             i18n.t("edit.select_all"), widget.selectAll,
                             enabled=s["select_all"])


def build_edit_menu(widget) -> QMenu:
    menu = new_menu(widget)
    add_edit_actions(menu, widget)
    return menu


def build_label_menu(label: QLabel) -> QMenu:
    """마우스로 고를 수 있는 글(주소, 합계 줄)의 메뉴: 복사와 모두 선택.

    고른 글이 없으면 '복사'는 글 전체를 복사한다(주소 한 줄을 복사하려고 먼저 끌어
    고르지 않아도 된다). 서식이 있는 글은 ``text()`` 가 HTML 이어서 고른 것만 복사한다."""
    menu = new_menu(label)
    ink = "#3A3A3A"
    off = "#B0B0B0"
    whole = label.text() if label.textFormat() == Qt.PlainText else ""
    can_copy = label.hasSelectedText() or bool(whole)
    add_centered_menu_action(
        menu, svg_icon("copy", color=ink if can_copy else off), i18n.t("edit.copy"),
        lambda: QApplication.clipboard().setText(
            label.selectedText() if label.hasSelectedText() else whole),
        enabled=can_copy)
    if label.textFormat() == Qt.PlainText:
        # 고르는 자리는 UTF-16 단위로 센다(이모지는 둘). 서식이 있는 글은 보이는 글자
        # 수를 알 수 없어 이 항목을 두지 않는다.
        length = len(label.text().encode("utf-16-le")) // 2
        menu.addSeparator()
        add_centered_menu_action(
            menu, svg_icon("select_all", color=ink if length else off),
            i18n.t("edit.select_all"), lambda: label.setSelection(0, length),
            enabled=bool(length))
    return menu


_OWN_MENU = "ownContextMenu"


def keep_own_menu(box: QWidget) -> None:
    """이 글 상자는 우클릭 메뉴를 스스로 띄운다(메모 본문). :class:`EditMenuFilter`
    가 건너뛴다."""
    box.setProperty(_OWN_MENU, True)


def caret_spot(widget) -> tuple[QPoint, QPoint]:
    """키보드의 메뉴 키로 메뉴를 열 자리. ``(글자 커서의 가운데, 메뉴를 띄울 화면
    자리)`` 를 돌려준다. 앞의 것은 한 줄 입력칸이면 그 칸, 여러 줄 글 상자면 뷰포트의
    좌표다. 메뉴는 커서가 있는 줄을 가리지 않게 그 바로 아래에 뜬다.

    읽기만 하는 글 상자는 커서가 화면 밖으로 밀려나 있을 수 있어 안쪽으로 당긴다."""
    inside = widget.viewport() if isinstance(widget, (QTextEdit, QPlainTextEdit)) else widget
    area, caret = inside.rect(), widget.cursorRect()
    pos = QPoint(max(area.left(), min(caret.center().x(), area.right())),
                 max(area.top(), min(caret.center().y(), area.bottom())))
    below = QPoint(pos.x(), max(area.top(), min(caret.bottom() + 1, area.bottom())))
    return pos, inside.mapToGlobal(below)


def _menu_owner(obj):
    """우클릭 메뉴를 앱의 것으로 바꿀 위젯. 맡지 않는 것이면 None.

    여러 줄 글 상자는 마우스의 우클릭이 뷰포트로, 키보드의 메뉴 키가 글 상자로 온다.
    숫자 칸은 우클릭이 안의 입력칸으로, 메뉴 키가 숫자 칸으로 온다."""
    if isinstance(obj, QLineEdit):
        return obj
    if isinstance(obj, QAbstractSpinBox):
        return obj.lineEdit()
    if isinstance(obj, QLabel):
        # 고를 수 없는 글은 Qt 도 메뉴를 띄우지 않는다. 받지 않고 부모(카드, 목록)로
        # 넘겨야 그쪽의 메뉴가 뜬다.
        picks = Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        return obj if obj.textInteractionFlags() & picks else None
    box = obj
    if not isinstance(box, (QTextEdit, QPlainTextEdit)):
        box = obj.parent() if isinstance(obj, QWidget) else None
        if not isinstance(box, (QTextEdit, QPlainTextEdit)) or box.viewport() is not obj:
            return None
    return None if box.property(_OWN_MENU) else box


class EditMenuFilter(QObject):
    """글을 치거나 고를 수 있는 모든 자리의 우클릭 메뉴를 앱의 메뉴로 바꾼다. 앱
    전체에 건다.

    한 줄 입력칸(검색, 닉네임, 주소…), 숫자 칸, 여러 줄 글 상자(이력과 휴지통의 미리
    보기, 업데이트 내역…), 마우스로 고를 수 있는 글이 여기에 든다. 메모 본문만은
    스티키 메모가 직접 다룬다(:func:`keep_own_menu`).

    스크롤 막대의 Qt 기본 메뉴(Scroll here, Top…)는 없앤다. 영어이고, 같은 일을 막대를
    누르거나 끌어서 한다."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() != QEvent.ContextMenu:
            return False
        if isinstance(obj, QScrollBar):
            # 받은 것으로 친다. 넘기면 막대를 품은 목록이나 창의 메뉴가 막대 위에서 뜬다.
            event.accept()
            return True
        owner = _menu_owner(obj)
        if owner is None:
            return False
        at = event.globalPos()
        if isinstance(owner, QLabel):
            menu = build_label_menu(owner)
        else:
            if event.reason() == QContextMenuEvent.Keyboard:
                at = caret_spot(owner)[1]
            menu = build_edit_menu(owner)
        run_menu(menu, at)
        menu.deleteLater()
        return True
