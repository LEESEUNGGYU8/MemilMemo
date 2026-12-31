"""에이전트가 적어 보낸 글을 메모 본문의 저장 형식으로 바꾼다.

글은 줄 단위다. 받은 한 줄이 본문의 한 줄이 된다(마크다운처럼 이어진 줄을 한 문단으로
합치지 않는다). 읽을 때 보여 주는 꼴(:mod:`app.agent.notation`)과 같아서, 읽은 글을
그대로 다시 보내면 같은 본문이 된다.

    # 제목                 크고 굵은 줄(#, ##, ###)
    - [ ] 할 일            체크 상자(- [x] 는 끝낸 것)
    - 글머리               글머리 기호
    1. 번호                번호 목록(번호는 앱이 다시 매긴다)
        - 딸린 줄          들여쓰기로 단계(세 단계까지)
    | 칸 | 칸 |            표의 행(이어진 행이 표 하나)
    **굵게** *기울임* ~~취소선~~ [글](https://주소)
    [글]{color=red highlight=yellow size=14 underline}

화면 부품을 쓰지 않는 순수 함수다(파일 링크를 확인하려고 file_insert 만 쓴다).
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field, replace

TEXT, EMPTY, CHECK, BULLET, NUMBER, TABLE, HEADING = (
    "text", "empty", "check", "bullet", "number", "table", "heading")
MAX_LEVEL = 3
MAX_LINES = 2000
MAX_LINE_CHARS = 8000
TABLE_MAX_ROWS = 50
TABLE_MAX_COLS = 12
HEADING_SCALE = {1: 1.5, 2: 1.3, 3: 1.15}

# 글자 색의 이름. 글자 색 견본(app/ui/font_colors.py)의 여섯째 줄과 흑백이다.
TEXT_COLORS = {
    "gray": "#525252", "red": "#DC2626", "orange": "#EA580C", "yellow": "#CA8A04",
    "green": "#16A34A", "teal": "#0D9488", "sky": "#0284C7", "blue": "#2563EB",
    "purple": "#9333EA", "pink": "#DB2777", "black": "#000000", "white": "#FFFFFF",
}
# 형광펜의 이름. 형광펜 단추의 여섯 색(sticky_note.HIGHLIGHT_COLORS)과 같다.
HIGHLIGHTS = {
    "yellow": "#FFF59D", "green": "#C5E1A5", "blue": "#B3E5FC", "pink": "#F8BBD0",
    "orange": "#FFCC80", "purple": "#D1C4E9",
}
MIN_SIZE, MAX_SIZE = 6, 96
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SPAN_WORD = re.compile(r"^(?:(color|highlight|size)=(\S+)|(underline))$")
_SPAN_KEYS = ("color=", "highlight=", "size=", "underline")

# 글머리의 그림: 줄 머리에 적는 글자와 이름(rich_text 의 글머리 이름과 같다). 네모가 기본이다.
BULLET_SIGNS = {"•": "circle", "→": "arrow", "ⓘ": "info"}
SIGN_OF = {"square": "-", **{name: sign for sign, name in BULLET_SIGNS.items()}}
_ESCAPABLE = "\\*~`[]{}()|#-+.!_<>" + "".join(BULLET_SIGNS)
_HEADING = re.compile(r"^(#{1,3})[ \t]+(.*)$")
_CHECK = re.compile(r"^([ \t]*)[-*+][ \t]\[([ xX])\](?:[ \t](.*))?$")
_BULLET = re.compile(r"^([ \t]*)([-*+•→ⓘ])[ \t](.*)$")
_NUMBERED = re.compile(r"^([ \t]*)(\d{1,4})[.)][ \t](.*)$")
_TABLE_ROW = re.compile(r"^[ \t]*\|(.*)\|[ \t]*$")
_TABLE_RULE = re.compile(r"^[ \t]*\|?[ \t]*:?-{2,}:?[ \t]*(\|[ \t]*:?-{2,}:?[ \t]*)*\|?[ \t]*$")
_URL = re.compile(r"https?://[^\s<>\"']+")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufeff\ufffc\u2028\u2029]")

_P_STYLE = "margin-top:0px; margin-bottom:0px; white-space:pre-wrap;"
_EMPTY_P = ('<p style="-qt-paragraph-type:empty; margin-top:0px; margin-bottom:0px;">'
            '<br /></p>')
_BULLET_IMG = '<img src="x-sticky-bullet:{}" />'
_NUMBER_ANCHOR = '<a name="memil-num"></a>'


class MarkupError(ValueError):
    """받을 수 없는 글(너무 길다 등). ``code`` 는 답에 적는 까닭이다."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    strike: bool = False
    href: str = ""
    color: str = ""                 # 글자 색(#RRGGBB). 빈 글이면 기본 색
    highlight: str = ""             # 형광펜 색
    size: float = 0.0               # 글자 크기(pt). 0 이면 기본 크기
    underline: bool = False

    def style(self) -> tuple:
        return (self.bold, self.italic, self.strike, self.href, self.color,
                self.highlight, self.size, self.underline)


@dataclass
class PLine:
    kind: str
    source: str = ""                # 줄의 글(표시 기호 뒤)
    level: int = 0
    checked: bool = False
    number: int = 1
    heading: int = 0
    bullet: str = "square"          # 글머리의 그림
    cells: list[str] = field(default_factory=list)   # 표의 행
    header: bool = False            # 표의 머리 행(굵게)


# ── 줄 안의 서식 ─────────────────────────────────────────────────────────

_MARKS = {"**": "bold", "~~": "strike", "*": "italic"}


def _find_close(text: str, mark: str, start: int) -> int:
    """``start`` 뒤에서 닫는 표시의 자리. 없으면 -1. 표시 앞이 빈칸이면 닫는 것이 아니다."""
    if start >= len(text) or text[start].isspace():
        return -1
    k = start
    while True:
        k = text.find(mark, k)
        if k < 0:
            return -1
        escaped = 0
        j = k - 1
        while j >= 0 and text[j] == "\\":
            escaped += 1
            j -= 1
        if escaped % 2 == 0 and k > start and not text[k - 1].isspace():
            if mark == "*" and (text[k + 1:k + 2] == "*" or text[k - 1] == "*"):
                k += 1
                continue
            return k
        k += 1


def _bracket_end(text: str, i: int) -> int:
    """``text[i]`` 의 '[' 를 닫는 ']' 의 자리. 없으면 -1."""
    depth = 0
    j = i
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def heading_pt(level: int, font_pt: float) -> float:
    """제목 줄의 글자 크기."""
    return float(round(font_pt * HEADING_SCALE.get(level, 1.0)))


def color_code(value: str, names: dict[str, str]) -> str:
    """색 이름이나 #RRGGBB 를 색상 코드로. 모르는 값이면 MarkupError."""
    if value.lower() in names:
        return names[value.lower()]
    if _HEX.match(value):
        return value.upper()
    raise MarkupError("usage", f"unknown color `{value}`; use one of "
                      + ", ".join(names) + ", or #RRGGBB")


def size_value(value: str) -> float:
    try:
        size = float(value)
    except ValueError:
        size = 0.0
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise MarkupError("usage", f"text size `{value}` must be a number of points from "
                          f"{MIN_SIZE} to {MAX_SIZE}")
    return size


def _span_at(text: str, i: int) -> tuple[str, dict, int] | None:
    """``text[i]`` 가 '[' 일 때 ``[글]{color=red …}`` 이면 ``(글, 서식, 끝 자리)``.

    중괄호 안이 서식의 꼴이 아니면 None(글자 그대로다). 꼴은 맞는데 값이 틀렸으면
    MarkupError 를 낸다. 조용히 글자로 남기면 잘못 적은 것을 알 수 없다."""
    j = _bracket_end(text, i)
    if j < 0 or text[j + 1:j + 2] != "{":
        return None
    end = text.find("}", j + 2)
    words = text[j + 2:end].split() if end > 0 else []
    if not words or not words[0].startswith(_SPAN_KEYS):
        return None
    style: dict = {}
    for word in words:
        m = _SPAN_WORD.match(word)
        if m is None:
            raise MarkupError("usage", f"cannot read `{word}` in `{{{' '.join(words)}}}`; "
                              "use color=, highlight=, size= and underline")
        if m.group(3):
            style["underline"] = True
        elif m.group(1) == "size":
            style["size"] = size_value(m.group(2))
        else:
            style[m.group(1)] = color_code(
                m.group(2), TEXT_COLORS if m.group(1) == "color" else HIGHLIGHTS)
    return text[i + 1:j], style, end + 1


def _link_at(text: str, i: int) -> tuple[str, str, int] | None:
    """``text[i]`` 가 '[' 일 때 ``(글, 주소, 끝 자리)``. 링크가 아니면 None."""
    j = _bracket_end(text, i)
    if j < 0 or text[j + 1:j + 2] != "(":
        return None
    start = j + 2
    if text[start:start + 1] == "<":
        end = text.find(">)", start)
        if end < 0:
            return None
        return text[i + 1:j], text[start + 1:end], end + 2
    depth = 1
    k = start
    while k < len(text):
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            depth -= 1
            if depth == 0:
                break
        k += 1
    if k >= len(text):
        return None
    return text[i + 1:j], text[start:k].strip(), k + 1


def safe_href(href: str) -> str:
    """메모에 걸 수 있는 주소(웹, 파일)만 돌려준다. 아니면 빈 글."""
    from .. import file_insert
    return file_insert._safe_href(href, "")


def parse_inline(text: str) -> list[Run]:
    runs: list[Run] = []

    def add(piece: str, style: Run) -> None:
        if not piece:
            return
        if runs and runs[-1].style() == style.style():
            runs[-1].text += piece
        else:
            runs.append(replace(style, text=piece))

    def walk(s: str, style: Run) -> None:
        buf: list[str] = []

        def flush() -> None:
            add("".join(buf), style)
            buf.clear()

        i = 0
        while i < len(s):
            ch = s[i]
            if ch == "\\" and i + 1 < len(s) and s[i + 1] in _ESCAPABLE:
                buf.append(s[i + 1])
                i += 2
                continue
            if ch == "`":
                j = s.find("`", i + 1)
                if j > i + 1:
                    buf.append(s[i + 1:j])
                    i = j + 1
                    continue
            mark = next((m for m in ("**", "~~", "*") if s.startswith(m, i)), "")
            if mark:
                j = _find_close(s, mark, i + len(mark))
                if j > 0:
                    flush()
                    walk(s[i + len(mark):j], replace(style, **{_MARKS[mark]: True}))
                    i = j + len(mark)
                    continue
            if ch == "[":
                span = _span_at(s, i)
                if span is not None:
                    inner, changes, end = span
                    flush()
                    walk(inner, replace(style, **changes))
                    i = end
                    continue
            if ch == "[" and not style.href:
                hit = _link_at(s, i)
                if hit is not None:
                    label, target, end = hit
                    good = safe_href(target)
                    if good:
                        flush()
                        linked = replace(style, href=good)
                        before = len(runs)
                        walk(label, linked)
                        if len(runs) == before:         # 글이 빈 링크: 주소를 글로
                            add(target, linked)
                        i = end
                        continue
            if ch == "h" and not style.href and (i == 0 or not s[i - 1].isalnum()):
                m = _URL.match(s, i)
                if m:
                    url = m.group(0).rstrip(".,;:!?")
                    while url.endswith(")") and url.count("(") < url.count(")"):
                        url = url[:-1]
                    good = safe_href(url)
                    if good:
                        flush()
                        add(url, replace(style, href=good))
                        i += len(url)
                        continue
            buf.append(ch)
            i += 1
        flush()

    walk(text, Run(""))
    return runs


def plain_of(text: str) -> str:
    """서식 표시를 뺀 글자."""
    return "".join(run.text for run in parse_inline(text))


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def inline_html(text: str, *, heading: bool = False) -> str:
    parts = []
    for run in parse_inline(text):
        s = _esc(run.text)
        if run.bold and not heading:
            s = f"<b>{s}</b>"
        if run.italic:
            s = f"<i>{s}</i>"
        if run.strike:
            s = f"<s>{s}</s>"
        css = "; ".join(part for part in (
            f"color:{run.color}" if run.color else "",
            f"background-color:{run.highlight}" if run.highlight else "",
            f"font-size:{run.size:g}pt" if run.size else "",
            "text-decoration:underline" if run.underline else "") if part)
        if css:
            s = f'<span style="{css};">{s}</span>'
        if run.href:
            s = f'<a href="{_esc(run.href)}">{s}</a>'
        parts.append(s)
    return "".join(parts)


# ── 읽을 때의 탈출 ───────────────────────────────────────────────────────

def escape_inline(text: str) -> str:
    """본문의 글자가 서식 표시로 읽히지 않게 역슬래시를 붙인다."""
    if not text:
        return text
    out = text.replace("\\", "\\\\")
    if "*" in out:
        chars = []
        for i, ch in enumerate(out):
            if ch == "*":
                left = out[i - 1] if i else " "
                right = out[i + 1] if i + 1 < len(out) else " "
                if not (left.isspace() and right.isspace()):
                    chars.append("\\")
            chars.append(ch)
        out = "".join(chars)
    if "~~" in out:
        out = out.replace("~~", "\\~\\~")
    if out.count("`") >= 2:
        out = out.replace("`", "\\`")
    if "](" in out or "]{" in out:
        out = out.replace("[", "\\[")
    return out


def escape_label(text: str) -> str:
    """대괄호 안에 넣을 글(링크의 글, 서식을 준 글). 짝이 맞지 않는 대괄호를 탈출한다."""
    out: list[str] = []
    depth, low, i = 0, 0, 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            out.append(text[i:i + 2])
            i += 2
            continue
        if ch in "[]":
            depth += 1 if ch == "[" else -1
            low = min(low, depth)
            ch = "\\" + ch
        out.append(ch)
        i += 1
    return text if depth == 0 and low == 0 else "".join(out)


def escape_lead(text: str) -> str:
    """서식 없는 줄이 목록, 제목, 표의 행으로 읽히지 않게 줄 머리를 탈출한다."""
    if not text or _classify(text) == TEXT:
        return text
    body = text.lstrip(" \t")
    pad = text[:len(text) - len(body)]
    m = re.match(r"\d{1,4}", body)
    if m:
        return pad + body[:m.end()] + "\\" + body[m.end():]
    return pad + "\\" + body


def _classify(line: str) -> str:
    if not line.strip():
        return EMPTY if not line else TEXT
    if _HEADING.match(line):
        return HEADING
    if _CHECK.match(line):
        return CHECK
    if _BULLET.match(line):
        return BULLET
    if _NUMBERED.match(line):
        return NUMBER
    if _TABLE_ROW.match(line):
        return TABLE
    return TEXT


# ── 줄 읽기 ──────────────────────────────────────────────────────────────

def _width(pad: str) -> int:
    return sum(4 if ch == "\t" else 1 for ch in pad)


def _split_cells(inner: str) -> list[str]:
    cells, buf = [], []
    i = 0
    while i < len(inner):
        ch = inner[i]
        if ch == "\\" and inner[i + 1:i + 2] == "|":
            buf.append("\\|")
            i += 2
            continue
        if ch == "|":
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def clean(text: str) -> str:
    """줄 끝 문자를 맞추고 넣을 수 없는 제어 문자를 뺀다."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return _CTRL.sub("", text)


def parse(text: str) -> list[PLine]:
    """받은 글을 줄 목록으로. 끝의 줄바꿈 하나는 줄로 세지 않는다."""
    text = clean(text)
    if not text:
        return []
    if text.endswith("\n"):
        text = text[:-1]            # "\n" 하나만 보내면 빈 줄 하나다
    raw = text.split("\n")
    if len(raw) > MAX_LINES:
        raise MarkupError("too_long", f"at most {MAX_LINES} lines per request")
    out: list[PLine] = []
    stack: list[tuple[int, int]] = []       # 목록의 (들여쓰기 폭, 단계)

    def level_for(pad: str) -> int:
        width = _width(pad)
        while stack and stack[-1][0] > width:
            stack.pop()
        if not stack:
            level = 0 if width == 0 else max(1, (width + 1) // 4)
        elif stack[-1][0] == width:
            return stack[-1][1]
        else:
            level = stack[-1][1] + max(1, (width - stack[-1][0] + 1) // 4)
        level = min(MAX_LEVEL, level)
        stack.append((width, level))
        return level

    i = 0
    while i < len(raw):
        line = raw[i]
        if len(line) > MAX_LINE_CHARS:
            raise MarkupError("too_long", f"line {i + 1} is longer than {MAX_LINE_CHARS} characters")
        i += 1
        if not line:
            stack.clear()
            out.append(PLine(EMPTY))
            continue
        m = _CHECK.match(line)
        if m:
            out.append(PLine(CHECK, m.group(3) or "", level_for(m.group(1)),
                             checked=m.group(2) in "xX"))
            continue
        m = _BULLET.match(line)
        if m:
            out.append(PLine(BULLET, m.group(3), level_for(m.group(1)),
                             bullet=BULLET_SIGNS.get(m.group(2), "square")))
            continue
        m = _NUMBERED.match(line)
        if m:
            out.append(PLine(NUMBER, m.group(3), level_for(m.group(1)),
                             number=int(m.group(2))))
            continue
        stack.clear()
        m = _HEADING.match(line)
        if m:
            out.append(PLine(HEADING, m.group(2).strip(), heading=len(m.group(1))))
            continue
        m = _TABLE_ROW.match(line)
        if m and not _TABLE_RULE.match(line):
            rows = [_split_cells(m.group(1))]
            header = False
            while i < len(raw):
                nxt = raw[i]
                if _TABLE_RULE.match(nxt) and "|" in nxt:
                    header = header or len(rows) == 1
                    i += 1
                    continue
                more = _TABLE_ROW.match(nxt)
                if not more:
                    break
                rows.append(_split_cells(more.group(1)))
                i += 1
            if len(rows) > TABLE_MAX_ROWS or max(len(r) for r in rows) > TABLE_MAX_COLS:
                raise MarkupError(
                    "too_long", f"a table holds at most {TABLE_MAX_ROWS} rows and "
                    f"{TABLE_MAX_COLS} columns")
            for n, cells in enumerate(rows):
                out.append(PLine(TABLE, cells=cells, header=header and n == 0))
            continue
        out.append(PLine(TEXT, line))
    return out


# ── 저장 형식으로 ────────────────────────────────────────────────────────

def _para(inner: str, level: int = 0) -> str:
    if not inner:
        return _EMPTY_P
    style = _P_STYLE + (f" -qt-block-indent:{level};" if level else "")
    return f'<p style="{style}">{inner}</p>'


def _table(rows: list[PLine]) -> str:
    from .. import file_insert
    cells = []
    for row in rows:
        line = []
        for cell in row.cells:
            inner = inline_html(cell, heading=row.header)
            line.append(f"<b>{inner}</b>" if row.header and inner else inner)
        cells.append(line)
    return file_insert._table_from_cells(cells)


def to_html(lines: list[PLine], checkbox_urls: tuple[str, str],
            font_pt: float = 11.0) -> str:
    """줄 목록을 메모 본문의 저장 형식(HTML)으로. 줄 하나가 문단 하나다."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.kind == TABLE:
            j = i
            while j < len(lines) and lines[j].kind == TABLE:
                j += 1
            out.append(_table(lines[i:j]))
            i = j
            continue
        i += 1
        if line.kind == EMPTY:
            out.append(_EMPTY_P)
        elif line.kind == CHECK:
            out.append(_para(f'<img src="{checkbox_urls[int(line.checked)]}" />  '
                             + inline_html(line.source), line.level))
        elif line.kind == BULLET:
            out.append(_para(_BULLET_IMG.format(line.bullet) + "  "
                             + inline_html(line.source), line.level))
        elif line.kind == NUMBER:
            out.append(_para(f"{_NUMBER_ANCHOR}{line.number}. " + inline_html(line.source),
                             line.level))
        elif line.kind == HEADING:
            inner = inline_html(line.source, heading=True)
            scale = HEADING_SCALE.get(line.heading, 1.0)
            size = f"font-size:{round(font_pt * scale)}pt; " if scale != 1.0 else ""
            out.append(_para(f'<span style="{size}font-weight:700;">{inner}</span>')
                       if inner else _EMPTY_P)
        else:
            out.append(_para(inline_html(line.source)))
    return "".join(out)


def check(lines: list[PLine]) -> None:
    """줄마다 서식을 읽어 본다. 틀린 값이 있으면 메모에 손대기 전에 MarkupError 를 낸다."""
    for n, line in enumerate(lines, start=1):
        try:
            for text in line.cells or [line.source]:
                parse_inline(text)
        except MarkupError as error:
            raise MarkupError(error.code, f"line {n} of the text: {error}") from None
