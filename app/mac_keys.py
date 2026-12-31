"""단축키를 macOS 가 적는 꼴로: 'Ctrl+Shift+S' 는 '⇧⌘S'.

Qt 는 Mac 에서 Command 를 Ctrl 로, Control 을 Meta 로 바꿔 알려 준다. 앱의 단축키도 그
이름으로 적혀 있으므로 보일 때만 기호로 바꾼다."""
from __future__ import annotations

import re
import sys

from PySide6.QtCore import Qt

# macOS 가 적는 차례대로.
_SYMBOLS = (("Win", "⌃"), ("Alt", "⌥"), ("Shift", "⇧"), ("Ctrl", "⌘"))
_KEYS = {"Enter": "↩", "Delete": "⌦", "Backspace": "⌫", "Esc": "⎋", "Tab": "⇥",
         "Left": "←", "Right": "→", "Up": "↑", "Down": "↓", "PageUp": "⇞",
         "PageDown": "⇟", "Home": "↖", "End": "↘"}
_COMBO = re.compile(r"(?:(?:Ctrl|Alt|Shift|Win)\+)+(?P<key>[A-Za-z]+\d*|\d|)")


def symbols(mods, key: str) -> str:
    """조합 키 이름들과 키 이름을 기호로. 키 이름이 낱말이면 '-' 로 잇는다('⌘-클릭')."""
    head = "".join(sign for name, sign in _SYMBOLS if name in mods)
    key = _KEYS.get(key, key)
    joined = len(key) == 1 or re.fullmatch(r"F\d+", key) is not None or not head
    return head + key if joined else f"{head}-{key}"


def is_delete(key: int, modifiers) -> bool:
    """고른 것을 지우는 글쇠인가. Mac 은 Command 와 지우기 글쇠를 함께 누르는 것이 관례이고
    (Qt 는 Command 를 Control 로 알린다), 노트북 글쇠판에는 Delete 가 따로 없다."""
    if key == Qt.Key_Delete:
        return True
    return (sys.platform == "darwin" and key == Qt.Key_Backspace
            and bool(modifiers & Qt.ControlModifier))


def in_text(text: str) -> str:
    """글 안에 적힌 단축키를 모두 바꾼다."""
    if "+" not in text:
        return text

    def swap(found: re.Match) -> str:
        whole, key = found.group(0), found["key"]
        mods = whole[:len(whole) - len(key)].rstrip("+").split("+")
        return symbols(mods, key)

    return _COMBO.sub(swap, text)
