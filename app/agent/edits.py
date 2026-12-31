"""줄 번호로 받은 수정을 메모 편집기의 문서에 적용한다.

메모 창이 잠금을 받은 뒤(사람이 고칠 때와 같은 길) 이 함수들이 문서를 고치고, 메모 창이
저장한다. 글자는 사람이 서식 단추로 넣는 것과 같은 서식으로 넣는다(굵게는 글자 굵기,
목록은 줄의 목록 종류와 단계, 링크는 링크 넣기와 같은 꼴). HTML 을 거치지 않는다.

줄 번호는 :func:`app.agent.notation.outline` 의 차례다. 에이전트가 읽은 본문과 줄이
어긋나지 않게, 부르는 쪽이 먼저 저장된 본문으로 편집기를 다시 채운다.
"""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextFormat, QTextFrameFormat, QTextLength,
                           QTextTableFormat)

from ..ui.doc_lines import delete_block as _delete_block
from ..ui.doc_lines import make_plain as _plain
from . import markup
from .notation import Spot, _cell_text, outline


class EditError(Exception):
    """적용할 수 없는 수정. ``code`` 는 답에 적는 까닭이다."""

    def __init__(self, code: str, message: str, **extra) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


CHECKBOX = re.compile(r"\s*(?:- )?\[[ xX]?\] *(\S.*)")


_STYLED = re.compile(r"\*\*(?P<bold>[^*\s](?:[^*]{0,200}[^*\s])?)\*\*|~~(?P<strike>[^~\s][^~]{0,200})~~"
                     r"|<(?P<tag>b|strong|i|em|u|s)>(?P<text>[^<]{1,200})</(?P=tag)>", re.I)
_TAGS = {"b": "bold", "strong": "bold", "i": "italic", "em": "italic", "u": "underline", "s": "strike"}


def styled(new: str, old: str) -> tuple[str, str] | None:
    """새 글에 적은 서식 표시(``**굵게**``, ``<b>굵게</b>``)의 (글, 서식). 원래 글에 이미 있던
    표시는 메모의 내용이다."""
    for m in _STYLED.finditer(new):
        if m.group(0) not in old:
            if m.group("tag"):
                return m.group("text"), _TAGS[m.group("tag").lower()]
            return (m.group("bold"), "bold") if m.group("bold") else (m.group("strike"), "strike")
    return None


def plain_hint(wanted: str) -> str:
    """찾는 글을 표기째로 적었을 때 무엇이 잘못됐는지."""
    box = CHECKBOX.match(wanted)
    if box:
        return ("give the text as people see it, without `- [ ]`. To tick the box, use "
                f'check ID --match "{box.group(1).strip()[:60]}"')
    if re.search(r"\||\*\*|~~|^#+ |^- |\]\(|\]\{", wanted):
        return ("give the text as people see it, without `|`, `**`, `- [ ]` or other marks; "
                "`memil set` replaces a whole line or table row")
    return ""


def _rt():
    from ..ui import rich_text
    return rich_text


def _has_object(block) -> bool:
    """줄에 그림이나 위젯이 들었는가(에이전트가 다시 만들 수 없는 것)."""
    from ..ui import widget_object as wobj
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        it += 1
        if not frag.isValid():
            continue
        fmt = frag.charFormat()
        if fmt.isImageFormat() or wobj.is_widget_format(fmt) or "\ufffc" in frag.text():
            return True
    return False


def _table_blocks(doc, table):
    block = doc.findBlock(table.firstPosition())
    while block.isValid() and block.position() <= table.lastPosition():
        yield block
        block = block.next()


def _spot_has_object(doc, spot: Spot) -> bool:
    if spot.table is not None:
        return any(_has_object(b) for b in _table_blocks(doc, spot.table))
    return _has_object(doc.findBlockByNumber(spot.block))


def _same_table(x: Spot, y: Spot) -> bool:
    return (x.table is not None and y.table is not None
            and x.table.firstPosition() == y.table.firstPosition())


# ── 줄 넣기 ──────────────────────────────────────────────────────────────

def _char_format(run: markup.Run, heading: int, font_pt: float) -> QTextCharFormat:
    fmt = QTextCharFormat()
    if run.bold or heading:
        fmt.setFontWeight(QFont.Bold)
    if run.italic:
        fmt.setFontItalic(True)
    if run.strike:
        fmt.setFontStrikeOut(True)
    if heading:
        scale = markup.HEADING_SCALE.get(heading, 1.0)
        if scale != 1.0:
            fmt.setFontPointSize(markup.heading_pt(heading, font_pt))
    if run.color:
        fmt.setForeground(QBrush(QColor(run.color)))
    if run.highlight:
        fmt.setBackground(QBrush(QColor(run.highlight)))
    if run.size:
        fmt.setFontPointSize(run.size)
    if run.underline:
        fmt.setFontUnderline(True)
    return fmt


def _put_runs(edit, cur: QTextCursor, text: str, *, heading: int = 0, bold: bool = False,
              font_pt: float = 11.0) -> None:
    rt = _rt()
    for run in markup.parse_inline(text):
        if bold:
            run.bold = True
        fmt = _char_format(run, heading, font_pt)
        if run.href:
            spacer_fmt, link_fmt = edit._link_formats(run.href, fmt)
            cur.insertText(rt.LINK_SPACER, spacer_fmt)
            cur.insertText(run.text, link_fmt)
        else:
            cur.insertText(run.text, fmt)


def _table_format() -> QTextTableFormat:
    from ..ui.sticky_note import TABLE_BORDER
    fmt = QTextTableFormat()
    fmt.setBorder(1)
    fmt.setBorderStyle(QTextFrameFormat.BorderStyle_Solid)
    fmt.setBorderBrush(QBrush(QColor(TABLE_BORDER)))
    fmt.setBorderCollapse(True)
    fmt.setCellPadding(4)
    fmt.setCellSpacing(0)
    fmt.setWidth(QTextLength(QTextLength.PercentageLength, 100))
    return fmt


class _Writer:
    """새 줄을 차례로 넣는다. ``last`` 는 마지막으로 넣은(또는 그 앞의) 줄의 블록 자리,
    ``slot`` 은 다음 줄이 쓸 수 있는 빈 블록의 자리다."""

    def __init__(self, edit, font_pt: float) -> None:
        self.edit = edit
        self.doc = edit.document()
        self.font_pt = font_pt
        self.last: int | None = None
        self.slot: int | None = None
        self.slot_is_table_tail = False

    def _take_block(self):
        if self.slot is not None:
            block = self.doc.findBlock(self.slot)
            self.slot = None
            self.slot_is_table_tail = False
        else:
            prev = self.doc.findBlock(self.last)
            cur = QTextCursor(self.doc)
            cur.setPosition(prev.position() + prev.length() - 1)
            cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
            block = cur.block()
        self.last = block.position()
        return block

    def line(self, line: markup.PLine) -> None:
        rt = _rt()
        if (line.kind == markup.EMPTY and self.slot is not None
                and self.slot_is_table_tail):
            # 표 뒤에는 늘 빈 줄이 하나 있다. 받은 빈 줄을 그 줄로 처리한다.
            self.last, self.slot, self.slot_is_table_tail = self.slot, None, False
            return
        if self.slot is not None and self.slot_is_table_tail:
            # 표 바로 뒤에 글을 두면 다시 불러올 때 그 사이에 빈 줄이 생긴다. 처음부터
            # 빈 줄을 남겨 화면과 저장된 본문의 줄 수를 같게 한다.
            self.last, self.slot, self.slot_is_table_tail = self.slot, None, False
        block = self._take_block()
        pos = block.position()
        cur = QTextCursor(self.doc)
        cur.setPosition(pos)
        if line.kind == markup.HEADING:
            _put_runs(self.edit, cur, line.source, heading=line.heading, font_pt=self.font_pt)
        elif line.kind != markup.EMPTY:
            _put_runs(self.edit, cur, line.source, font_pt=self.font_pt)
        code = {markup.CHECK: rt.MARKER_CHECK1 if line.checked else rt.MARKER_CHECK0,
                markup.BULLET: rt.marker_code_for_url(rt.bullet_url_for(line.bullet)),
                markup.NUMBER: rt.MARKER_NUMBER}.get(line.kind)
        if code is not None:
            self.edit.set_block_marker(self.doc.findBlock(pos), code, line.level)

    def table(self, rows: list[markup.PLine]) -> None:
        if self.slot is not None:
            # 표 앞에는 줄이 하나 있어야 한다. 빈 줄을 그 줄로 처리한다.
            self.last, self.slot, self.slot_is_table_tail = self.slot, None, False
        prev = self.doc.findBlock(self.last)
        cur = QTextCursor(self.doc)
        cur.setPosition(prev.position() + prev.length() - 1)
        cols = max(len(r.cells) for r in rows)
        table = cur.insertTable(len(rows), cols, _table_format())
        for r, row in enumerate(rows):
            for c, cell in enumerate(row.cells):
                put = table.cellAt(r, c).firstCursorPosition()
                put.setBlockFormat(QTextBlockFormat())
                _put_runs(self.edit, put, cell, bold=row.header, font_pt=self.font_pt)
        tail = self.doc.findBlock(table.lastPosition() + 1)
        cur.setPosition(tail.position())
        _plain(cur)
        self.last = tail.position()
        self.slot = tail.position()
        self.slot_is_table_tail = True

    def write(self, lines: list[markup.PLine]) -> None:
        i = 0
        while i < len(lines):
            if lines[i].kind == markup.TABLE:
                j = i
                while j < len(lines) and lines[j].kind == markup.TABLE:
                    j += 1
                self.table(lines[i:j])
                i = j
            else:
                self.line(lines[i])
                i += 1


def _open_slot_before(doc, block) -> int:
    """``block`` 앞에 서식 없는 빈 줄을 하나 만들고 그 자리를 돌려준다."""
    pos = block.position()
    cur = QTextCursor(doc)
    cur.setPosition(pos)
    cur.insertBlock(block.blockFormat(), block.charFormat())
    cur.setPosition(pos)
    _plain(cur)
    return pos


# ── 줄 지우기 ────────────────────────────────────────────────────────────

# ── 표의 행 ──────────────────────────────────────────────────────────────

def _row_target(spots: list[Spot], a: int, b: int, new: list[markup.PLine],
                at_end: bool) -> tuple | None:
    """표의 행만 다루는 수정이면 ``(표, 첫 행, 바꿀 행 수)``. 아니면 None.

    이어진 행은 표 하나이므로, 표의 앞이나 뒤에 넣는 행은 그 표의 행이 된다. 머리 행
    (``|---|``)이 있는 행은 새 표다. ``at_end`` 는 본문 끝에 덧붙이는 것이고, 그때는 표 뒤에
    앱이 남긴 빈 줄을 건너뛴다."""
    n = len(spots)
    if a < b:
        first = spots[a - 1]
        if (first.table is None or not _same_table(first, spots[b - 2])
                or b - a == first.table.rows()):
            return None
        return first.table, first.row, b - a
    if not new or new[0].kind != markup.TABLE or new[0].header:
        return None
    if a <= n and spots[a - 1].table is not None:
        return spots[a - 1].table, spots[a - 1].row, 0
    if a >= 2 and spots[a - 2].table is not None:
        return spots[a - 2].table, spots[a - 2].row + 1, 0
    if at_end and n >= 2 and spots[n - 2].table is not None:
        return spots[n - 2].table, spots[n - 2].row + 1, 0
    return None


def _same_runs(x: str, y: str) -> bool:
    return ([(r.text, r.style()) for r in markup.parse_inline(x)]
            == [(r.text, r.style()) for r in markup.parse_inline(y)])


def _edit_rows(edit, table, row: int, count: int, new: list[markup.PLine], font_pt: float,
               objects: bool) -> None:
    """표의 ``row`` 행부터 ``count`` 행을 새 행으로 바꾼다. 글이 같은 칸은 건드리지 않는다."""
    doc = edit.document()
    cols = table.columns()
    if any(line.kind != markup.TABLE for line in new):
        raise EditError("locked_line", "only table rows such as `| a | b |` can go inside a "
                        "table; put other text before or after the table")
    wide = max((len(line.cells) for line in new), default=0)
    if wide > cols:
        raise EditError("usage", f"the table has {cols} columns, but a new row has {wide}")
    if table.rows() - count + len(new) > max(markup.TABLE_MAX_ROWS, table.rows()):
        raise EditError("too_long", f"a table holds at most {markup.TABLE_MAX_ROWS} rows")
    cells = [table.cellAt(r, c) for r in range(table.rows()) for c in range(cols)]
    if any(cell.rowSpan() > 1 or cell.columnSpan() > 1 for cell in cells):
        raise EditError("locked_line", "the table has merged cells; its rows can only be "
                        "changed in the app, or replace the whole table")
    base_pt = doc.defaultFont().pointSizeF()
    todo: list[tuple[int, int, str, bool]] = []         # (행, 열, 글, 굵게)
    for i, line in enumerate(new):
        for c in range(cols):
            text = line.cells[c] if c < len(line.cells) else ""
            if i < count:
                old, has_object = _cell_text(doc, table.cellAt(row + i, c), base_pt)
                if _same_runs(old, text) and not line.header:
                    continue
                if has_object:
                    raise EditError("locked_line", "a table cell holds an image or a widget; "
                                    f"send `{old}` for it unchanged")
            todo.append((row + i, c, text, line.header and row + i == 0))
    if not objects:
        for r in range(row + len(new), row + count):
            if any(_cell_text(doc, table.cellAt(r, c), base_pt)[1] for c in range(cols)):
                raise EditError("locked_line", "a table row holds an image or a widget; delete "
                                "it with `memil remove ID --line N --with-objects`")
    if len(new) > count:
        # 새 행의 정렬은 이웃한 행(머리 행이 아닌 행)을 따른다.
        near = row + count - 1 if row + count >= 2 else row + count
        aligns = [table.cellAt(near, c).firstCursorPosition().blockFormat().alignment()
                  for c in range(cols)] if 0 < near < table.rows() else []
        table.insertRows(row + count, len(new) - count)
        for r in range(row + count, row + len(new)):
            for c, align in enumerate(aligns):
                fmt = QTextBlockFormat()
                fmt.setAlignment(align)
                table.cellAt(r, c).firstCursorPosition().setBlockFormat(fmt)
    elif len(new) < count:
        table.removeRows(row + len(new), count - len(new))
    for r, c, text, bold in todo:
        cell = table.cellAt(r, c)
        cur = cell.firstCursorPosition()
        fmt = QTextBlockFormat()
        fmt.setAlignment(cur.blockFormat().alignment())
        cur.setPosition(cell.lastCursorPosition().position(), QTextCursor.KeepAnchor)
        cur.removeSelectedText()
        cur.setBlockFormat(fmt)
        cur.setBlockCharFormat(QTextCharFormat())
        _put_runs(edit, cur, text, bold=bold, font_pt=font_pt)


# ── 바깥에서 부르는 것 ───────────────────────────────────────────────────

def refuse_objects(edit, numbers: list[int]) -> None:
    """이 블록들 가운데 그림이나 위젯이 든 줄이 있으면 EditError 를 낸다."""
    doc = edit.document()
    if any(_has_object(doc.findBlockByNumber(number)) for number in numbers):
        raise EditError("locked_line", "a ticked line holds an image or a widget; add "
                        "--with-objects if the user wants it deleted too")


def line_count(edit) -> int:
    return len(outline(edit.document()))


def splice(edit, a: int, b: int, new: list[markup.PLine], *, font_pt: float = 11.0,
           objects: bool = False, at_end: bool = False) -> None:
    """줄 ``a`` 부터 ``b`` 앞까지(1 부터, ``b`` 는 포함하지 않는다)를 새 줄로 바꾼다.

    ``a == b`` 면 그 자리에 넣기만 한다. 새 줄이 없으면 지우기만 한다. 그림이나 위젯이 든
    줄은 ``objects`` 일 때만 지운다. ``at_end`` 는 줄 번호 없이 끝에 덧붙이는 것이다."""
    doc = edit.document()
    spots = outline(doc)
    n = len(spots)
    if not 1 <= a <= b <= n + 1:
        raise EditError("bad_line", f"line numbers must be within 1..{n + 1}", lines=n)
    target = _row_target(spots, a, b, new, at_end)
    if target is not None:
        table, row, count = target
        lead = len(new)
        if a == b and not (row and row < table.rows()):
            # 표의 끝에 행을 더하고 이어서 다른 줄도 쓴다.
            lead = next((i for i, x in enumerate(new) if x.kind != markup.TABLE), len(new))
        cur = QTextCursor(doc)
        cur.beginEditBlock()
        try:
            _edit_rows(edit, table, row, count, new[:lead], font_pt, objects)
        finally:
            cur.endEditBlock()
        edit.sync_link_icons()
        if lead < len(new):
            after = line_count(edit) + 1 if at_end else a + lead
            splice(edit, after, after, new[lead:], font_pt=font_pt, objects=objects)
        return
    for edge in {a, b}:
        if 2 <= edge <= n and _same_table(spots[edge - 2], spots[edge - 1]):
            raise EditError("locked_line", f"line {edge} is inside a table; change rows of "
                            "the table and lines outside it with separate commands", line=edge)
    for k in range(a, b):
        if not objects and _spot_has_object(doc, spots[k - 1]):
            raise EditError("locked_line", f"line {k} holds an image or a widget; leave it in "
                            "place, or delete the line with `memil remove ID --line N "
                            "--with-objects`", line=k)
    if a == b and not new:
        return
    # 지울 줄은 넣는 동안 자리가 밀린다. 커서와 표 객체로 기억한다.
    doomed: list = []
    for k in range(a, b):
        spot = spots[k - 1]
        if spot.table is not None:
            if not any(d is spot.table for d in doomed):
                doomed.append(spot.table)
        else:
            doomed.append(QTextCursor(doc.findBlockByNumber(spot.block)))
    cur = QTextCursor(doc)
    cur.beginEditBlock()
    try:
        if new:
            writer = _Writer(edit, font_pt)
            if n == 0:
                cur.setPosition(0)
                _plain(cur)
                writer.slot = 0
            elif a == 1 or spots[a - 2].table is not None:
                # 맨 앞이나 표 바로 뒤: 그 자리의 줄 앞에 빈 줄을 연다.
                writer.slot = _open_slot_before(doc, doc.findBlockByNumber(spots[a - 1].block))
                writer.slot_is_table_tail = a > 1
            else:
                writer.last = doc.findBlockByNumber(spots[a - 2].block).position()
            writer.write(new)
        for item in reversed(doomed):
            if isinstance(item, QTextCursor):
                _delete_block(doc, item.block())
            else:
                item.removeRows(0, item.rows())
    finally:
        cur.endEditBlock()
    edit.restyle_lists()
    edit.sync_link_icons()


def set_checks(edit, numbers: list[int] | None, checked: bool) -> list[int]:
    """체크 상자를 켜거나 끈다. ``numbers`` 가 None 이면 모든 체크 상자다.
    바뀐 줄 번호를 돌려준다."""
    rt = _rt()
    doc = edit.document()
    spots = outline(doc)
    want = rt.MARKER_CHECK1 if checked else rt.MARKER_CHECK0
    targets: list[tuple[int, int]] = []
    if numbers is None:
        numbers = list(range(1, len(spots) + 1))
        strict = False
    else:
        strict = True
    for k in numbers:
        if not 1 <= k <= len(spots):
            raise EditError("bad_line", f"line {k} does not exist (1..{len(spots)})",
                            lines=len(spots))
        spot = spots[k - 1]
        code = (rt.MARKER_NONE if spot.table is not None else
                doc.findBlockByNumber(spot.block).blockFormat().intProperty(rt.MARKER_PROP))
        if code not in (rt.MARKER_CHECK0, rt.MARKER_CHECK1):
            if strict:
                raise EditError("not_a_checkbox", f"line {k} is not a checkbox line", line=k)
            continue
        if code != want:
            targets.append((k, spot.block))
    if not targets:
        return []
    cur = QTextCursor(doc)
    cur.beginEditBlock()
    try:
        for _k, number in targets:
            edit.set_block_marker(doc.findBlockByNumber(number), want)
    finally:
        cur.endEditBlock()
    edit.restyle_lists()
    edit.viewport().update()
    return [k for k, _n in targets]


def _visible_text(block) -> tuple[str, list[int]]:
    """줄의 글자와 글자마다의 문서 자리. 링크 아이콘 자리와 그림, 위젯은 뺀다."""
    rt = _rt()
    from ..ui import widget_object as wobj
    chars: list[str] = []
    places: list[int] = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        it += 1
        if not frag.isValid():
            continue
        fmt = frag.charFormat()
        if (fmt.hasProperty(rt.LINK_ICON_PROP) or fmt.isImageFormat()
                or wobj.is_widget_format(fmt)):
            continue
        for i, ch in enumerate(frag.text()):
            if ch == "\ufffc":
                continue
            chars.append(ch)
            places.append(frag.position() + i)
    return "".join(chars), places


def _blocks_of(doc, spot: Spot) -> list:
    """줄 하나의 블록들(표의 행이면 그 행의 칸마다)."""
    if spot.table is None:
        return [doc.findBlockByNumber(spot.block)]
    return [b for b in _table_blocks(doc, spot.table)
            if spot.table.cellAt(b.position()).row() == spot.row]


def _find(doc, wanted: str, name: str, rows: tuple[int, int] | None,
          every: bool) -> list[tuple[int, int, int]]:
    """본문에서 ``wanted`` 를 찾는다: (줄 번호, 시작 자리, 끝 자리 다음)들.

    한 줄 안에서만 찾는다. ``rows`` 는 볼 줄의 범위(처음, 끝)다. 찾은 곳이 여럿인데
    ``every`` 가 아니면 거절한다. ``name`` 은 오류에 적을 옵션 이름이다."""
    if not wanted:
        raise EditError("usage", f"{name} must not be empty")
    if "\n" in wanted:
        raise EditError("usage", f"{name} must stay within one line")
    spots = outline(doc)
    if rows is not None and not 1 <= rows[0] <= rows[1] <= len(spots):
        raise EditError("bad_line", f"line {rows[1]} does not exist (1..{len(spots)})",
                        lines=len(spots))
    hits: list[tuple[int, int, int]] = []
    for k, spot in enumerate(spots, start=1):
        if rows is not None and not rows[0] <= k <= rows[1]:
            continue
        for block in _blocks_of(doc, spot):
            text, places = _visible_text(block)
            at = text.find(wanted)
            while at >= 0:
                first, last = places[at], places[at + len(wanted) - 1]
                if last - first != len(wanted) - 1:
                    raise EditError("locked_line", f"the text on line {k} runs across a link "
                                    f"icon, an image or a widget; use a shorter {name}", line=k)
                hits.append((k, first, last + 1))
                at = text.find(wanted, at + len(wanted))
    if not hits:
        where = ("" if rows is None else f" on line {rows[0]}" if rows[0] == rows[1]
                 else f" on lines {rows[0]}-{rows[1]}")
        raise EditError("no_match", f"{name} was not found{where}", next=plain_hint(wanted))
    if len(hits) > 1 and not every:
        lines = sorted({k for k, _s, _e in hits})
        raise EditError("ambiguous", f"{name} matches {len(hits)} places (lines "
                        f"{', '.join(map(str, lines[:10]))}); add --line N or --all",
                        lines=lines)
    return hits


def substitute(edit, old: str, new: str, *, line: int | None = None,
               every: bool = False) -> list[int]:
    """본문에서 ``old`` 를 찾아 ``new`` 로 바꾼다. 글자 서식은 그 자리의 것을 따른다.
    바뀐 줄 번호를 돌려준다."""
    if "\n" in new:
        raise EditError("usage", "--new must stay within one line; "
                        "use `set` to rewrite whole lines")
    doc = edit.document()
    hits = _find(doc, old, "--old", None if line is None else (line, line), every)
    cur = QTextCursor(doc)
    cur.beginEditBlock()
    try:
        for _k, start, end in sorted(hits, key=lambda h: -h[1]):
            put = QTextCursor(doc)
            put.setPosition(start + 1)
            fmt = put.charFormat()              # 첫 글자의 서식
            put.setPosition(start)
            put.setPosition(end, QTextCursor.KeepAnchor)
            put.insertText(new, fmt)
    finally:
        cur.endEditBlock()
    edit.restyle_lists()
    edit.sync_link_icons()
    return sorted({k for k, _s, _e in hits})


# ── 글 서식 바꾸기 ───────────────────────────────────────────────────────

_WEIGHT_STYLES = (QTextFormat.FontWeight, QTextFormat.FontItalic, QTextFormat.FontStrikeOut,
                  QTextFormat.FontPointSize, QTextFormat.FontPixelSize,
                  QTextFormat.FontSizeAdjustment, QTextFormat.BackgroundBrush)


def _look(fmt: QTextCharFormat, base_pt: float) -> tuple:
    """화면에 보이는 서식. 다시 불러온 글은 기본값(보통 굵기, 기본 크기)도 적고 있어서
    서식끼리 견주면 같은 모양이 다르다고 나온다."""
    def ink(prop, brush) -> str:
        return (brush.color().name(QColor.HexArgb)
                if fmt.hasProperty(prop) and brush.style() != Qt.NoBrush else "")
    return (fmt.fontWeight() >= 600, fmt.fontItalic(), fmt.fontUnderline(),
            fmt.fontStrikeOut(), round(fmt.fontPointSize() or base_pt, 1),
            fmt.intProperty(QTextFormat.FontSizeAdjustment),
            fmt.intProperty(QTextFormat.FontPixelSize),
            ink(QTextFormat.ForegroundBrush, fmt.foreground()),
            ink(QTextFormat.BackgroundBrush, fmt.background()))


def _restyled(old: QTextCharFormat, style: dict) -> QTextCharFormat:
    """``style`` 을 적용한 새 서식. 링크의 색과 밑줄은 앱이 정하므로 바꾸지 않는다."""
    fmt = QTextCharFormat(old)
    link = fmt.isAnchor()
    if style.get("plain"):
        for prop in _WEIGHT_STYLES:
            fmt.clearProperty(prop)
        if not link:
            fmt.clearProperty(QTextFormat.FontUnderline)
            fmt.clearProperty(QTextFormat.TextUnderlineStyle)
            fmt.clearProperty(QTextFormat.ForegroundBrush)
    if style.get("bold"):
        fmt.setFontWeight(QFont.Bold)
    if style.get("italic"):
        fmt.setFontItalic(True)
    if style.get("strike"):
        fmt.setFontStrikeOut(True)
    if style.get("underline") and not link:
        fmt.setFontUnderline(True)
    if "color" in style and not link:
        if style["color"]:
            fmt.setForeground(QBrush(QColor(style["color"])))
        else:
            fmt.clearProperty(QTextFormat.ForegroundBrush)
    if "highlight" in style:
        if style["highlight"]:
            fmt.setBackground(QBrush(QColor(style["highlight"])))
        else:
            fmt.clearProperty(QTextFormat.BackgroundBrush)
    if "size" in style:
        fmt.clearProperty(QTextFormat.FontSizeAdjustment)
        fmt.clearProperty(QTextFormat.FontPixelSize)
        if style["size"]:
            fmt.setFontPointSize(style["size"])
        else:
            fmt.clearProperty(QTextFormat.FontPointSize)
    return fmt


def restyle(edit, style: dict, *, match: str | None = None,
            rows: tuple[int, int] | None = None, every: bool = False) -> list[int]:
    """글은 그대로 두고 글자 서식만 바꾼다. 찾은 글(``match``)이나 줄 전체(``rows``)에
    적용하고, 바뀐 줄 번호를 돌려준다.

    ``style`` 은 bold, italic, underline, strike, plain(모두 지우고 시작), color 와
    highlight(색상 코드, 빈 글이면 지운다), size(포인트, 0 이면 기본 크기)다."""
    from ..ui import widget_object as wobj
    rt = _rt()
    doc = edit.document()
    base_pt = doc.defaultFont().pointSizeF()
    if match is not None:
        spans = _find(doc, match, "--match", rows, every)
    else:
        spans = []
        for k, spot in enumerate(outline(doc), start=1):
            if rows[0] <= k <= rows[1]:
                spans += [(k, b.position(), b.position() + b.length() - 1)
                          for b in _blocks_of(doc, spot)]
    todo: list[tuple[int, int, int, QTextCharFormat]] = []
    for k, start, end in spans:
        it = doc.findBlock(start).begin()
        while not it.atEnd():
            frag = it.fragment()
            it += 1
            if not frag.isValid():
                continue
            a = max(start, frag.position())
            b = min(end, frag.position() + frag.length())
            old = frag.charFormat()
            if (a >= b or old.hasProperty(rt.LINK_ICON_PROP) or old.isImageFormat()
                    or wobj.is_widget_format(old)):
                continue
            new = _restyled(old, style)
            if _look(new, base_pt) != _look(old, base_pt):
                todo.append((k, a, b, new))
    if not todo:
        return []
    cur = QTextCursor(doc)
    cur.beginEditBlock()
    try:
        for _k, a, b, fmt in todo:
            cur.setPosition(a)
            cur.setPosition(b, QTextCursor.KeepAnchor)
            cur.setCharFormat(fmt)
    finally:
        cur.endEditBlock()
    edit.restyle_lists()
    edit.sync_link_icons()
    return sorted({k for k, _a, _b, _f in todo})


# ── 위젯과 파일이 들어갈 자리 ────────────────────────────────────────────

def _new_line_after(doc, block) -> QTextCursor:
    cur = QTextCursor(doc)
    cur.setPosition(block.position() + block.length() - 1)
    cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
    return cur


def open_line(edit, at: int | None = None) -> QTextCursor:
    """줄 ``at`` 앞(없으면 메모의 끝)에 서식 없는 빈 줄을 열고 그 자리의 커서를 준다.
    메모의 끝이 이미 빈 줄이면 그 줄을 쓴다."""
    rt = _rt()
    doc = edit.document()
    spots = outline(doc)
    n = len(spots)
    if at is None:
        at = n + 1
    if not 1 <= at <= n + 1:
        raise EditError("bad_line", f"--at must be within 1..{n + 1}", lines=n)
    if n == 0:
        cur = QTextCursor(doc)
        cur.setPosition(0)
        _plain(cur)
        return cur
    if 2 <= at <= n and _same_table(spots[at - 2], spots[at - 1]):
        raise EditError("locked_line", f"line {at} is inside a table; choose a line before "
                        "or after the table", line=at)
    if at == 1:
        cur = QTextCursor(doc)
        cur.setPosition(_open_slot_before(doc, doc.findBlockByNumber(spots[0].block)))
        return cur
    before = spots[at - 2]
    if before.table is None:
        block = doc.findBlockByNumber(before.block)
        code = block.blockFormat().intProperty(rt.MARKER_PROP)
        if at == n + 1 and block.length() == 1 and code == rt.MARKER_NONE:
            cur = QTextCursor(block)
            _plain(cur)
            return cur
        return _new_line_after(doc, block)
    # 표 바로 뒤: 표에 딸린 빈 줄을 사이에 남긴다(_Writer.line 과 같은 까닭).
    tail = doc.findBlockByNumber(spots[at - 1].block)
    if tail.length() > 1:
        tail = doc.findBlock(_open_slot_before(doc, tail))
    return _new_line_after(doc, tail)


def next_line(edit) -> QTextCursor:
    """편집기의 커서가 있는 줄 다음의 빈 줄(커서의 줄이 비었으면 그 줄)."""
    block = edit.textCursor().block()
    return QTextCursor(block) if block.length() == 1 else _new_line_after(edit.document(), block)


def put_widget(edit, at: int | None, wid: str) -> None:
    """위젯 자리를 한 줄로 넣는다. 메모의 마지막 줄이 되면 그 아래에 빈 줄을 하나 더해
    사람이 이어서 쓸 수 있게 한다."""
    from ..ui import widget_object as wobj
    doc = edit.document()
    cur = QTextCursor(doc)
    cur.beginEditBlock()
    try:
        put = open_line(edit, at)
        put.insertText(wobj.CHAR, wobj.object_format(wid))
        if not put.block().next().isValid():
            put.insertBlock(QTextBlockFormat(), QTextCharFormat())
    finally:
        cur.endEditBlock()
