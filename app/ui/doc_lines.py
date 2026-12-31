"""문서에서 줄 하나를 통째로 지운다. 사람이 지우는 것(체크한 항목 삭제)과 에이전트의 수정이
같이 쓴다."""
from __future__ import annotations

from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor


def in_table(block) -> bool:
    return block.isValid() and QTextCursor(block).currentTable() is not None


def _same_area(a, b) -> bool:
    """이웃한 두 줄이 이어진 곳에 있는가(둘 다 표 밖이거나 같은 칸 안)."""
    if not (a.isValid() and b.isValid()):
        return False
    ta, tb = QTextCursor(a).currentTable(), QTextCursor(b).currentTable()
    if ta is None or tb is None:
        return ta is tb
    ca, cb = ta.cellAt(a.position()), tb.cellAt(b.position())
    return ta == tb and (ca.row(), ca.column()) == (cb.row(), cb.column())


def make_plain(cur: QTextCursor) -> None:
    cur.setBlockFormat(QTextBlockFormat())
    cur.setBlockCharFormat(QTextCharFormat())


def delete_block(doc, block) -> None:
    """줄 하나를 지운다. 앞뒤 줄의 글과 서식은 바뀌지 않는다."""
    cur = QTextCursor(doc)
    prev, nxt = block.previous(), block.next()
    start = block.position()
    end = start + block.length() - 1
    if _same_area(prev, block):
        # 앞줄이 빈 줄이면 Qt 가 지운 줄의 서식을 앞줄에 남긴다. 앞줄의 것을 다시 적는다.
        bf, cf, keep = prev.blockFormat(), prev.charFormat(), prev.position()
        cur.setPosition(start - 1)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        cur.removeSelectedText()
        cur.setPosition(keep)
        cur.setBlockFormat(bf)
        cur.setBlockCharFormat(cf)
        return
    if (not prev.isValid() or in_table(block)) and _same_area(block, nxt):
        # 문서나 칸의 첫 줄: 다음 줄을 이 자리로 올린다.
        bf, cf = nxt.blockFormat(), nxt.charFormat()
        cur.setPosition(start)
        cur.setPosition(nxt.position(), QTextCursor.KeepAnchor)
        cur.removeSelectedText()
        cur.setPosition(start)
        cur.setBlockFormat(bf)
        cur.setBlockCharFormat(cf)
        return
    # 표의 앞이나 바로 뒤에 있어야 하는 줄, 문서나 칸에 하나뿐인 줄: 줄은 남기고 비운다.
    cur.setPosition(start)
    cur.setPosition(end, QTextCursor.KeepAnchor)
    cur.removeSelectedText()
    cur.setPosition(start)
    make_plain(cur)
