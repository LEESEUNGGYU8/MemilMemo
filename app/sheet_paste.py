"""Excel 같은 표 계산 프로그램에서 복사한 셀 범위를 읽는다. Qt 없이 돈다.

Excel 은 복사할 때 글(탭으로 나눈 것), HTML, 그림을 함께 둔다. 병합과 정렬은 HTML 에만 있어
그것을 읽는다. 값은 화면에 보이던 글자 그대로다(계산식이 아니라 결과, 표시 형식 그대로).

웹 쪽이나 문서에서 복사한 표는 다루지 않는다(지금처럼 글로 붙는다). 클립보드의 HTML 은 어느
프로그램이든 만들 수 있으므로 글자와 병합, 정렬, 굵게만 가져오고 나머지는 버린다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

# 메모의 표로 받는 한도. 이보다 크면 앞부분만 넣는다. Qt 는 글자를 하나 칠 때마다 표 전체를
# 다시 배치한다(잰 값: 600칸 35ms, 2000칸 120ms, 3000칸 200ms).
MAX_ROWS = 200
MAX_COLS = 30
MAX_CELLS = 2000
CELL_CHARS = 1000
# 이보다 큰 HTML 은 읽지 않는다(글로 붙는다).
MAX_HTML = 20_000_000

_ALIGN = {"left": "left", "center": "center", "right": "right", "center-across-selection":
          "center"}
_SPACES = re.compile(r"[ \t\r\n\f]+")
_RULE = re.compile(r"\.([\w-]+)\s*\{([^}]*)\}")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f﻿￼]")


@dataclass
class Cell:
    text: str = ""
    rows: int = 1               # 병합한 행과 열의 수
    cols: int = 1
    align: str = ""             # "", "center", "right"
    bold: bool = False


@dataclass
class Sheet:
    """``grid[r][c]`` 는 그 자리의 Cell, 병합한 칸에 가려진 자리는 None."""
    grid: list[list[Cell | None]] = field(default_factory=list)
    cut: bool = False           # 한도를 넘어 앞부분만 읽었다

    @property
    def rows(self) -> int:
        return len(self.grid)

    @property
    def cols(self) -> int:
        return len(self.grid[0]) if self.grid else 0

    def plain(self) -> str:
        return "\n".join("\t".join((c.text.replace("\n", " ") if c else "") for c in row)
                         for row in self.grid)


def is_sheet(html) -> bool:
    """표 계산 프로그램이 둔 HTML 인가."""
    if not isinstance(html, str) or "<table" not in html[:MAX_HTML].lower():
        return False
    head = html[:6000].lower()
    return ("excel.sheet" in head or "office:excel" in head             # Excel, 한셀
            or "google-sheets-html-origin" in head or "data-sheets-" in head
            or ('name="generator"' in head and ("libreoffice" in head or "openoffice" in head)
                and "<colgroup" in html.lower()))


def read(html) -> Sheet | None:
    """셀 범위. 표 계산 프로그램의 것이 아니거나 읽을 수 없으면 None."""
    if not is_sheet(html) or len(html) > MAX_HTML:
        return None
    reader = _Reader()
    try:
        reader.feed(html)
        reader.close()
    except (ValueError, RecursionError):
        return None
    return _lay_out(reader)


def _style(text: str) -> dict[str, str]:
    out = {}
    for part in (text or "").split(";"):
        name, _, value = part.partition(":")
        if value:
            out[name.strip().lower()] = value.strip().lower()
    return out


def _number(value, top: int) -> int:
    try:
        return max(1, min(int(str(value).strip()), top))
    except ValueError:
        return 1


def _is_bold(style: dict[str, str]) -> bool | None:
    weight = style.get("font-weight")
    if weight is None:
        return None
    return weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600)


@dataclass
class _Raw:
    cell: Cell
    spill: int = 0              # 글이 옆의 빈 칸으로 넘쳐 보였을 뿐인 칸의 수


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rules: dict[str, dict[str, str]] = {}
        self.rows: list[list[_Raw]] = []
        self.hidden_cols: set[int] = set()
        self.more = False                   # 읽지 않고 남긴 행이 있다
        self._col = 0
        self._depth = 0                     # 표 안의 표는 글로만 읽는다
        self._done = False                  # 첫 표까지만 읽는다
        self._in_style = False
        self._row: list[_Raw] | None = None
        self._raw: _Raw | None = None
        self._parts: list[str] = []
        self._value = ""                    # 좁은 열에서 #### 로 보인 수의 값
        self._bold = 0
        self._lead = False

    def _looks(self, attrs: dict) -> dict[str, str]:
        out: dict[str, str] = {}
        for name in (attrs.get("class") or "").split():
            out.update(self.rules.get(name, {}))
        out.update(_style(attrs.get("style") or ""))
        return out

    def handle_starttag(self, tag, pairs) -> None:  # noqa: C901
        attrs = dict(pairs)
        if tag == "style":
            self._in_style = True
            return
        if self._done:
            return
        if tag == "table":
            self._depth += 1
        elif self._depth != 1:
            if tag == "br" and self._raw is not None:
                self._parts.append("\n")
        elif tag == "col":
            span = _number(attrs.get("span", 1), 20_000)
            if _style(attrs.get("style") or "").get("display") == "none":
                self.hidden_cols.update(range(self._col, min(self._col + span, 20_000)))
            self._col += span
        elif tag == "tr":
            self._end_row()
            # 숨긴 행(필터로 가린 행)은 화면에 없던 것이다.
            if _style(attrs.get("style") or "").get("display") != "none":
                if len(self.rows) >= MAX_ROWS:
                    self.more = True
                else:
                    self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._end_cell()
            self._start_cell(tag, attrs)
        elif self._raw is not None:
            if tag == "br":
                self._parts.append("\n")
            elif tag in ("b", "strong"):
                self._bold += 1
            elif tag in ("font", "span") and _is_bold(self._looks(attrs)) \
                    and not "".join(self._parts).strip():
                self._raw.cell.bold = True      # 칸 글 전체를 감싼 굵게

    def handle_startendtag(self, tag, attrs) -> None:
        self.handle_starttag(tag, attrs)

    def _start_cell(self, tag: str, attrs: dict) -> None:
        look = self._looks(attrs)
        cols = _number(attrs.get("colspan", 1), 20_000)
        cell = Cell(rows=_number(attrs.get("rowspan", 1), 20_000), cols=cols)
        raw = _Raw(cell)
        if "colspan" in look.get("mso-ignore", ""):
            # 병합이 아니라 긴 글이 옆 칸까지 넘쳐 보인 것이다.
            raw.spill, cell.cols = cols - 1, 1
        align = _ALIGN.get(look.get("text-align", "") or (attrs.get("align") or "").lower(), "")
        if not align or look.get("text-align") == "general":
            align = _ALIGN.get((attrs.get("align") or "").lower(), "")
        cell.align = "" if align == "left" else align
        bold = _is_bold(look)
        cell.bold = bold if bold is not None else tag == "th"
        self._raw, self._parts, self._bold, self._lead = raw, [], 0, False
        value = attrs.get("x:num")
        self._value = value if isinstance(value, str) else ""

    def handle_endtag(self, tag) -> None:
        if tag == "style":
            self._in_style = False
        elif self._done:
            return
        elif tag == "table":
            self._depth -= 1
            if self._depth <= 0:
                self._end_row()
                self._done = True
        elif self._depth == 1:
            if tag == "tr":
                self._end_row()
            elif tag in ("td", "th"):
                self._end_cell()
            elif tag in ("b", "strong"):
                self._bold = max(0, self._bold - 1)

    def handle_data(self, data: str) -> None:
        if self._in_style:
            for name, body in _RULE.findall(data):
                self.rules.setdefault(name, {}).update(_style(body))
            return
        if self._raw is None or self._done:
            return
        text = _SPACES.sub(" ", data)
        if self._bold and text.strip() and not "".join(self._parts).strip():
            self._raw.cell.bold = True
        self._parts.append(text)

    def _end_cell(self) -> None:
        raw, self._raw = self._raw, None
        if raw is None or self._row is None:
            return
        text = _CTRL.sub("", "".join(self._parts)).replace(" ", " ")
        text = "\n".join(line.strip() for line in text.split("\n")).strip("\n")
        if text and not text.strip("#") and self._value:
            text = self._value
        raw.cell.text = text if len(text) <= CELL_CHARS else text[:CELL_CHARS] + "…"
        self._row.append(raw)

    def _end_row(self) -> None:
        self._end_cell()
        row, self._row = self._row, None
        if row is not None:
            self.rows.append(row)


def _lay_out(reader: _Reader) -> Sheet | None:
    """읽은 칸들을 격자에 놓는다. 병합한 칸은 첫 자리에만 있다."""
    rows = reader.rows
    if not rows:
        return None
    place: dict[tuple[int, int], Cell | None] = {}
    width = 0
    for r, row in enumerate(rows):
        c = 0
        for raw in row:
            while (r, c) in place:
                c += 1
            cell = raw.cell
            # 읽은 범위 밖으로 나가는 병합은 거기까지만.
            cell.rows = min(cell.rows, len(rows) - r)
            if c > 20_000:
                break
            place[(r, c)] = cell
            if cell.rows * cell.cols > 1:
                for dr in range(cell.rows):
                    for dc in range(min(cell.cols, 20_000 - c)):
                        if dr or dc:
                            place.setdefault((r + dr, c + dc), None)
            c += cell.cols
            for _ in range(raw.spill):
                place.setdefault((r, c), Cell())
                c += 1
        width = max(width, c)
    shown = [c for c in range(width) if c not in reader.hidden_cols]
    kept = shown[:MAX_COLS]
    if not kept:
        return None
    top = min(len(rows), MAX_ROWS, max(1, MAX_CELLS // len(kept)))
    sheet = Sheet(cut=reader.more or len(shown) > len(kept) or len(rows) > top)
    at = {c: i for i, c in enumerate(kept)}
    for r in range(top):
        line: list[Cell | None] = []
        for c in kept:
            cell = place.get((r, c), Cell())
            if cell is None:
                line.append(None)
                continue
            # 숨긴 열과 잘라 낸 자리를 뺀 만큼만 병합한다.
            cell.cols = sum(1 for k in range(c, c + cell.cols) if k in at)
            cell.rows = min(cell.rows, top - r)
            line.append(cell)
        sheet.grid.append(line)
    _fill_orphans(sheet)
    return _trim(sheet)


def _fill_orphans(sheet: Sheet) -> None:
    """병합의 첫 자리가 숨긴 열에 있으면 남은 자리를 빈 칸으로 채운다(격자에 구멍이 없게)."""
    covered: set[tuple[int, int]] = set()
    for r, row in enumerate(sheet.grid):
        for c, cell in enumerate(row):
            if cell is None:
                if (r, c) not in covered:
                    row[c] = Cell()
                continue
            for dr in range(cell.rows):
                for dc in range(cell.cols):
                    if dr or dc:
                        covered.add((r + dr, c + dc))


def _trim(sheet: Sheet) -> Sheet | None:
    """끝의 빈 행과 빈 열을 뺀다(열 전체를 골라 복사한 때). 다 비었으면 None."""
    def empty(cells) -> bool:
        return all(cell is not None and not cell.text and cell.rows == cell.cols == 1
                   for cell in cells)

    grid = sheet.grid
    while grid and empty(grid[-1]):
        grid.pop()
    while grid and grid[0] and empty(row[-1] for row in grid):
        for row in grid:
            row.pop()
    return sheet if grid and grid[0] else None


def to_html(sheet: Sheet, table_open: str) -> str:
    """메모 본문에 넣을 표. 모양은 메모의 표 넣기와 같다(``table_open`` 이 여는 태그)."""
    from html import escape
    out = [table_open]
    for row in sheet.grid:
        out.append("<tr>")
        for cell in row:
            if cell is None:
                continue
            text = "<br />".join(escape(line, quote=False) for line in cell.text.split("\n"))
            if cell.bold and text:
                text = f'<span style="font-weight:700;">{text}</span>'
            if cell.align:
                text = f'<p align="{cell.align}">{text}</p>'
            span = (f' rowspan="{cell.rows}"' if cell.rows > 1 else "") + (
                f' colspan="{cell.cols}"' if cell.cols > 1 else "")
            out.append(f"<td{span}>{text}</td>")
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)
