"""에이전트에게 보이는 본문: 줄마다 번호가 붙은, 마크다운과 닮은 글.

저장된 본문(HTML 또는 평문)을 읽어 줄 목록으로 만든다. 화면 부품을 만들지 않는다
(QGuiApplication 은 떠 있어야 한다). 줄 번호는 문서의 맨 위 블록 차례이고 표는 행마다
한 줄이다. 메모 창의 편집기 문서도 같은 차례로 세므로(:func:`outline`), 여기서 본 줄
번호로 편집기의 그 줄을 찾을 수 있다.

적는 꼴:

- 할 일 ``- [ ] 글`` / ``- [x] 글``, 글머리 ``- 글``(원 ``• 글``, 화살표 ``→ 글``, 정보
  ``ⓘ 글``), 번호 ``1. 글``
- 단계는 한 단계에 빈칸 넷
- 제목 ``# 글``(크고 굵은 줄), 굵게 ``**글**``, 기울임 ``*글*``, 취소선 ``~~글~~``
- 글자 색, 형광펜, 크기, 밑줄 ``[글]{color=red highlight=yellow size=14 underline}``
- 링크 ``[글](주소)``, 표의 행 ``| 칸 | 칸 |``
- 그림 ``{image}``, 위젯 ``{widget 1a2b3c4d "투표: 점심"}``(id 의 앞 여덟 글자)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument, QTextFormat, QTextTable

from .. import html_guard
from . import markup

TEXT, EMPTY, CHECK, BULLET, NUMBER, TABLE, HEADING = (
    "text", "empty", "check", "bullet", "number", "table", "heading")
INDENT = "    "             # 단계 하나
MAX_LEVEL = 3
_NUMBER = re.compile(r"\d{1,4}\.")
_OBJECT = "\ufffc"
WIDGET_ID_CHARS = 8


@dataclass
class Line:
    n: int                      # 1 부터
    kind: str
    text: str                   # 에이전트에게 보이는 줄
    plain: str = ""             # 표시 기호와 서식 표시를 뺀 글
    checked: bool | None = None
    level: int = 0
    locked: bool = False        # 그림, 위젯, 표가 든 줄. 줄 단위 수정을 받지 않는다
    block: int = -1             # 문서의 블록 번호(표의 행은 -1)

    def to_dict(self) -> dict:
        out = {"n": self.n, "kind": self.kind, "text": self.text}
        if self.checked is not None:
            out["checked"] = self.checked
        if self.level:
            out["level"] = self.level
        if self.locked:
            out["locked"] = True
        return out


def _rich():
    # 화면 모듈을 늦게 가져온다(이 모듈을 읽는 것만으로 위젯 코드를 끌어오지 않게).
    from ..ui import rich_text
    return rich_text


def _document(content: str) -> QTextDocument:
    from ..ui.safe_text import SafeTextDocument
    doc = SafeTextDocument()
    doc.setHtml(html_guard.clean(content))
    return doc


# ── 문서의 줄 차례 ───────────────────────────────────────────────────────

@dataclass
class Spot:
    """줄 하나가 문서에서 차지하는 자리."""
    block: int = -1             # 블록 번호(표의 행은 -1)
    table: object = None        # 표의 행이면 그 표
    row: int = -1


def outline(doc: QTextDocument) -> list[Spot]:
    """문서를 줄 차례로. 맨 위의 블록이 한 줄, 표는 행마다 한 줄이다."""
    out: list[Spot] = []
    if doc.isEmpty():
        return out
    it = doc.rootFrame().begin()
    while not it.atEnd():
        frame = it.currentFrame()
        block = it.currentBlock()
        it += 1
        if frame is not None:
            if isinstance(frame, QTextTable):
                out.extend(Spot(table=frame, row=r) for r in range(frame.rows()))
            continue
        if block.isValid():
            out.append(Spot(block=block.blockNumber()))
    return out


# ── 줄 하나를 글로 ───────────────────────────────────────────────────────

def _lead(block) -> tuple[str, int, str]:
    """저장 형식의 줄 머리: ``(종류, 지울 글자 수, 번호 글이나 글머리의 글자)``.

    글머리와 체크 상자는 줄 앞의 그림과 빈칸, 번호는 표시가 붙은 '1.' 글자다
    (``sticky_note._convert_loaded_markers`` 와 같은 규칙)."""
    rt = _rich()
    it = block.begin()
    if it.atEnd():
        return "", 0, ""
    fmt = it.fragment().charFormat()
    text = block.text()
    if fmt.isImageFormat():
        code = rt.marker_code_for_url(fmt.toImageFormat().name())
        if code == rt.MARKER_NONE:
            return "", 0, ""
        length = 1
        while length < 3 and len(text) > length and text[length] == " ":
            length += 1
        if code == rt.MARKER_CHECK0:
            return "check0", length, ""
        if code == rt.MARKER_CHECK1:
            return "check1", length, ""
        name = rt.url_to_bullet_name(fmt.toImageFormat().name()) or ""
        return "bullet", length, markup.SIGN_OF.get(name, "-")
    if rt.NUMBER_ANCHOR in fmt.anchorNames():
        found = _NUMBER.match(text)
        if found:
            end = found.end() + (1 if text[found.end():found.end() + 1] == " " else 0)
            return "number", end, found.group(0)
    return "", 0, ""


_COLOR_NAMES = {code: name for name, code in markup.TEXT_COLORS.items()}
_HIGHLIGHT_NAMES = {code: name for name, code in markup.HIGHLIGHTS.items()}


def _span(fmt, link: bool, usual_pt: float) -> str:
    """글자 색, 형광펜, 크기, 밑줄을 ``color=red size=14`` 꼴로. 기본 서식이면 빈 글.

    ``usual_pt`` 는 이 줄에서 당연한 크기다(본문의 기본 크기나 제목의 크기). 링크의 색과
    밑줄은 앱이 정하므로 적지 않는다."""
    words = []
    if not link and fmt.hasProperty(QTextFormat.ForegroundBrush):
        brush = fmt.foreground()
        if brush.style() != Qt.NoBrush:
            code = brush.color().name().upper()
            words.append("color=" + _COLOR_NAMES.get(code, code))
    brush = fmt.background()
    if brush.style() != Qt.NoBrush and brush.color().alpha() > 0:
        code = brush.color().name().upper()
        words.append("highlight=" + _HIGHLIGHT_NAMES.get(code, code))
    size = fmt.fontPointSize()
    if size > 0 and usual_pt > 0 and abs(size - usual_pt) > 0.05:
        size = max(markup.MIN_SIZE, min(markup.MAX_SIZE, size))
        words.append(f"size={size:g}")
    if fmt.fontUnderline() and not link:
        words.append("underline")
    return " ".join(words)


def _wrap(text: str, fmt, heading: bool, usual_pt: float = 0.0,
          styles: bool = True) -> tuple[str, str]:
    """글 조각에 굵게 같은 표시를 붙인다: (글, 색과 크기의 서식). 앞뒤 빈칸은 표시 밖에
    둔다. 색과 크기는 :func:`_join` 이 이어진 조각을 모아 한 번에 적는다."""
    rt = _rich()
    href = fmt.anchorHref() if fmt.isAnchor() else ""
    if href and rt.NUMBER_ANCHOR in fmt.anchorNames():
        href = ""
    span = _span(fmt, bool(href), usual_pt) if styles else ""
    core = text.strip(" ")
    if not core:
        return text, span
    head = text[:len(text) - len(text.lstrip(" "))]
    tail = text[len(text.rstrip(" ")):]
    bare = bool(href) and core == href and markup.plain_of(core) == core
    if not bare:
        core = markup.escape_inline(core)
        if href or span:
            core = markup.escape_label(core)
    if fmt.fontStrikeOut():
        core = f"~~{core}~~"
    if fmt.fontItalic():
        core = f"*{core}*"
    if fmt.fontWeight() >= 600 and not heading:
        core = f"**{core}**"
    if href and not bare:
        target = f"<{href}>" if re.search(r"[()\s]", href) else href
        core = f"[{core}]({target})"
    return head + core + tail, span


def widget_text(wid: str, label: str) -> str:
    """위젯 자리를 적는 글: ``{widget 1a2b3c4d "투표: 점심"}``."""
    label = " ".join(label.replace('"', "'").split())
    return "{widget" + (f" {wid[:WIDGET_ID_CHARS]}" if wid else "") + (
        f' "{label}"' if label else "") + "}"


_WIDGET_AT = re.compile(r'(?<!\\)\{widget ([0-9a-f]+)(?: "[^"]*")?\}')


def relabel(lines: list[Line], labels: dict[str, str]) -> None:
    """위젯 자리의 이름을 ``labels``(id 의 앞 여덟 글자 → 이름)의 것으로 바꾼다."""
    def now(m) -> str:
        return widget_text(m.group(1), labels[m.group(1)]) if labels.get(m.group(1)) else m.group(0)

    for line in lines:
        if line.locked and "{widget " in line.text:
            line.text = _WIDGET_AT.sub(now, line.text)


def _object_text(fmt) -> str:
    """그림이나 위젯 자리를 적는 글."""
    rt = _rich()
    from ..ui import widget_object as wobj
    if wobj.is_widget_format(fmt):
        return widget_text(wobj.widget_id(fmt) or "", "")
    if fmt.isImageFormat():
        url = fmt.toImageFormat().name()
        if rt.is_widget_url(url):
            from ..widgets import id_from_data_url, label_from_data_url
            return widget_text(id_from_data_url(url) or "", label_from_data_url(url) or "")
        if rt.is_marker_url(url):
            return ""
        return "{image}"
    return ""


def _heading_level(block, skip: int, base_pt: float) -> int:
    """줄 전체가 굵고 큰 글자면 제목 단계(1~3), 아니면 0."""
    smallest = 0.0
    seen = False
    it = block.begin()
    start = block.position() + skip
    while not it.atEnd():
        frag = it.fragment()
        it += 1
        if not frag.isValid() or frag.position() + frag.length() <= start:
            continue
        fmt = frag.charFormat()
        if fmt.isImageFormat() or not frag.text().strip():
            continue
        if fmt.fontWeight() < 600:
            return 0
        size = fmt.fontPointSize()
        if size <= 0:
            return 0
        smallest = size if not seen else min(smallest, size)
        seen = True
    if not seen or base_pt <= 0:
        return 0
    ratio = smallest / base_pt
    if ratio >= 1.4:
        return 1
    if ratio >= 1.22:
        return 2
    if ratio >= 1.08:
        return 3
    return 0


def _join(parts: list[tuple[str, str]]) -> str:
    """글 조각들을 잇는다. 색과 크기가 같은 조각이 이어지면 한 묶음으로 적는다
    (``[**금요일** 보고]{size=14}``)."""
    out: list[str] = []
    i = 0
    while i < len(parts):
        text, span = parts[i]
        i += 1
        if not span:
            out.append(text)
            continue
        while i < len(parts) and parts[i][1] == span:
            text += parts[i][0]
            i += 1
        head = text[:len(text) - len(text.lstrip(" "))]
        tail = text[len(text.rstrip(" ")):] if text.strip(" ") else ""
        core = text.strip(" ")
        out.append(f"{head}[{core}]{{{span}}}{tail}" if core else text)
    return "".join(out)


def _inline(block, skip: int, heading: bool, usual_pt: float = 0.0,
            styles: bool = True) -> tuple[str, str, bool]:
    """줄의 글: ``(서식 표시가 붙은 글, 글자만, 그림이나 위젯이 들었는가)``."""
    rt = _rich()
    parts: list[tuple[str, str]] = []
    plain: list[str] = []
    has_object = False
    start = block.position() + skip
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        it += 1
        if not frag.isValid():
            continue
        text = frag.text()
        cut = start - frag.position()
        if cut >= len(text):
            continue
        if cut > 0:
            text = text[cut:]
        fmt = frag.charFormat()
        if fmt.hasProperty(rt.LINK_ICON_PROP):
            continue                    # 링크 아이콘 자리(화면에만 있다)
        note = _object_text(fmt)
        if note or _OBJECT in text:
            has_object = True
            parts.append((note or "{object}", ""))
            continue
        text = text.replace("\u2028", " ")
        parts.append(_wrap(text, fmt, heading, usual_pt, styles))
        plain.append(text)
    return _join(parts), "".join(plain), has_object


def _cell_text(doc: QTextDocument, cell, base_pt: float = 0.0,
               styles: bool = True) -> tuple[str, bool]:
    texts, has_object = [], False
    block = doc.findBlock(cell.firstPosition())
    while block.isValid() and block.position() <= cell.lastPosition():
        _lead_kind, skip, _num = _lead(block)
        text, _plain, obj = _inline(block, skip, False, base_pt, styles)
        has_object = has_object or obj
        if text.strip():
            texts.append(text.strip())
        block = block.next()
    return " / ".join(texts).replace("|", "\\|"), has_object


def block_line(block, n: int, base_pt: float, styles: bool = True) -> Line:
    """저장 형식 문서의 블록 하나를 줄로."""
    lead, skip, number = _lead(block)
    level = max(0, min(MAX_LEVEL, int(block.blockFormat().indent()))) if lead else 0
    heading = 0 if lead else _heading_level(block, skip, base_pt)
    usual = markup.heading_pt(heading, base_pt) if heading else base_pt
    text, plain, has_object = _inline(block, skip, bool(heading), usual, styles)
    pad = INDENT * level
    num = block.blockNumber()
    if lead in ("check0", "check1"):
        mark = "x" if lead == "check1" else " "
        return Line(n, CHECK, f"{pad}- [{mark}] {text}", plain, lead == "check1", level,
                    has_object, num)
    if lead == "bullet":
        return Line(n, BULLET, f"{pad}{number} {text}", plain, None, level, has_object, num)
    if lead == "number":
        return Line(n, NUMBER, f"{pad}{number} {text}", plain, None, level, has_object, num)
    if not text and not has_object:
        return Line(n, EMPTY, "", "", block=num)
    if heading:
        return Line(n, HEADING, "#" * heading + " " + text, plain, locked=has_object,
                    block=num)
    return Line(n, TEXT, markup.escape_lead(text), plain, locked=has_object, block=num)


def document_lines(doc: QTextDocument, base_pt: float = 11.0,
                   styles: bool = True) -> list[Line]:
    lines: list[Line] = []
    for spot in outline(doc):
        n = len(lines) + 1
        if spot.table is not None:
            cells = [_cell_text(doc, spot.table.cellAt(spot.row, c), base_pt, styles)[0]
                     for c in range(spot.table.columns())]
            lines.append(Line(n, TABLE, "| " + " | ".join(cells) + " |",
                              " ".join(cells), locked=True))
            continue
        lines.append(block_line(doc.findBlockByNumber(spot.block), n, base_pt, styles))
    return lines


def lines_of(content: str, base_pt: float = 11.0, styles: bool = True) -> list[Line]:
    """저장된 본문을 줄 목록으로. 빈 메모는 빈 목록이다. ``styles`` 가 거짓이면 글자 색,
    형광펜, 크기, 밑줄을 적지 않는다."""
    content = content or ""
    if not content:
        return []
    if not html_guard.is_markup(content):
        out = []
        for i, text in enumerate(content.split("\n")):
            shown = markup.escape_lead(markup.escape_inline(text))
            out.append(Line(i + 1, TEXT if text else EMPTY, shown, text, block=i))
        return out
    return document_lines(_document(content), base_pt, styles)


def render(lines: list[Line], first: int = 1, last: int | None = None) -> str:
    """줄 번호를 붙여 적는다. ``first``~``last`` 줄만(1 부터, 끝 포함)."""
    last = len(lines) if last is None else last
    return "\n".join(f"{line.n}| {line.text}" for line in lines
                     if first <= line.n <= last)


def plain_text(lines: list[Line]) -> str:
    return "\n".join(line.text for line in lines)


def todo_counts(lines: list[Line]) -> tuple[int, int]:
    """할 일의 ``(끝낸 수, 전체 수)``."""
    checks = [line for line in lines if line.kind == CHECK]
    return sum(1 for line in checks if line.checked), len(checks)


def title_of(lines: list[Line], limit: int = 60) -> str:
    """첫 번째 비어 있지 않은 줄의 글(표시 기호 없이)."""
    for line in lines:
        title = " ".join(line.plain.split())
        if not title and line.kind == TABLE:
            continue
        if not title and line.locked:
            title = " ".join(line.text.split())
        if title:
            return title[:limit] + ("..." if len(title) > limit else "")
    return ""


def has_objects(lines: list[Line]) -> bool:
    return any(line.locked for line in lines)
