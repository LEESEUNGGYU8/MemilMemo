"""RichEdit 가 만든 RTF 를 문단과 글 조각으로 푼다(옛 스티커 메모 SNT 의 글).

스티커 메모가 쓰는 만큼만 읽는다: 굵게, 기울임, 밑줄, 취소선, 글자 크기, 위 아래 첨자,
모두 대문자, 정렬, 줄 간격, 글머리와 번호 목록. 그림, 표, 글꼴 이름, 글자 색처럼
메모로 옮기지 않는 것은 건너뛰고 글은 남긴다. 모르는 제어어도 건너뛴다.

목록은 종류 이름을 하나하나 보지 않고 구조로 나눈다. ``\\pnlvlblt`` 는 글머리,
``\\pnlvlbody`` 와 ``\\pnlvlN`` 은 번호 목록, ``\\pnlvlcont`` 는 번호 없이 이어지는 줄이다.
(RichEdit 의 목록 23종이 모두 이 셋 가운데 하나로 적힌다.)"""
from __future__ import annotations

import codecs
from dataclasses import dataclass, field, replace

from .model import (
    ALIGN_CENTER, ALIGN_JUSTIFY, ALIGN_LEFT, ALIGN_RIGHT, LIST_BULLET, LIST_NONE, LIST_NUMBER,
    MAX_LEVEL, Paragraph, Run, trim_paragraphs,
)

# 스티커 메모의 기본 글자 크기(반 포인트). 이 크기를 메밀메모의 기본 크기로 본다.
BASE_HALF_POINTS = 20

_CHARSET_CODEPAGE = {
    77: "mac_roman", 128: "cp932", 129: "cp949", 130: "johab", 134: "gbk", 136: "cp950",
    161: "cp1253", 162: "cp1254", 163: "cp1258", 177: "cp1255", 178: "cp1256",
    186: "cp1257", 204: "cp1251", 222: "cp874", 238: "cp1250", 255: "cp437",
}

# 글을 보이지 않는 곳(머리, 표, 그림 등). 여기 안의 글은 버린다.
_SKIP_DESTINATIONS = frozenset({
    "colortbl", "stylesheet", "info", "pict", "object", "objdata", "header", "headerl",
    "headerr", "headerf", "footer", "footerl", "footerr", "footerf", "footnote",
    "annotation", "listtable", "listoverridetable", "revtbl", "rsidtbl", "xmlnstbl",
    "themedata", "colorschememapping", "latentstyles", "datastore", "generator",
    "fldinst", "bkmkstart", "bkmkend", "nonshppict", "shppict", "shp", "shpinst",
    "mmathPr", "pgdsctbl", "filetbl", "template", "userprops", "docvar",
    "xe", "tc", "atnid", "atnauthor", "comment", "falt", "panose", "fname",
})

_UNDERLINE_ON = frozenset({
    "ul", "uld", "uldash", "uldashd", "uldashdd", "uldb", "ulhwave", "ulldash", "ulth",
    "ulthd", "ulthdash", "ulthdashd", "ulthdashdd", "ulthldash", "ululdbwave", "ulw", "ulwave",
})

_SYMBOLS = {
    "tab": "\t", "line": "\u2028", "emdash": "\u2014", "endash": "\u2013",
    "emspace": "\u2003", "enspace": "\u2002", "qmspace": "\u2005", "bullet": "\u2022",
    "lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c", "rdblquote": "\u201d",
    "zwj": "\u200d", "zwnj": "\u200c", "ltrmark": "", "rtlmark": "",
}


@dataclass
class _Char:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    half_points: int = 0      # 0 은 정하지 않음
    valign: str = ""
    caps: bool = False
    hidden: bool = False
    font: int = 0
    uc: int = 1
    dest: str = ""            # "" 은 본문


@dataclass
class _Para:
    align: str = ALIGN_LEFT
    pn: str = ""              # "blt" | "body" | "cont" | ""
    ls: int = 0
    ilvl: int = -1
    li: int = 0
    sl: int = 0
    slmult: int = 0


@dataclass
class RtfResult:
    paragraphs: list[Paragraph] = field(default_factory=list)
    complete: bool = True     # 괄호가 다 닫혔는가(조각이면 False)


def _codec(name: str) -> str:
    try:
        return codecs.lookup(name).name
    except LookupError:
        return "cp1252"


def size_ratio(half_points: int) -> float:
    """글자 크기를 기본 크기에 대한 배율로. 기본에 가까우면 1(옛 판의 기본 11pt 도)."""
    if half_points <= 0:
        return 1.0
    ratio = half_points / BASE_HALF_POINTS
    return 1.0 if 0.9 <= ratio <= 1.1 else round(ratio, 3)


class _Parser:
    def __init__(self, data: str) -> None:
        self.s = data
        self.n = len(data)
        self.i = 0
        self.ansi = "cp1252"
        self.default_font = 0
        self.fonts: dict[int, str] = {}
        self._font_def = 0
        self.char = _Char()
        self.stack: list[_Char] = []
        self.para = _Para()
        self.pntext = ""
        self.cur = Paragraph()
        self.out: list[Paragraph] = []
        self.pending = bytearray()
        self.skip = 0
        self.high = 0

    # ── 글 쌓기 ──
    def _codepage(self) -> str:
        return self.fonts.get(self.char.font) or self.ansi

    def _flush_bytes(self) -> None:
        if not self.pending:
            return
        raw = bytes(self.pending)
        self.pending.clear()
        self._emit(raw.decode(self._codepage(), "replace"))

    def _emit(self, text: str) -> None:
        if not text:
            return
        c = self.char
        if c.dest == "pntext":
            self.pntext += text
            return
        if c.dest or c.hidden:
            return
        if c.caps:
            text = text.upper()
        self.cur.add(Run(text, bold=c.bold, italic=c.italic, underline=c.underline,
                         strike=c.strike, size=size_ratio(c.half_points), valign=c.valign))

    def _end_paragraph(self) -> None:
        p, para = self.cur, self.para
        p.align = para.align
        kind = LIST_NONE
        if para.pn == "blt":
            kind = LIST_BULLET
        elif para.pn == "body":
            kind = LIST_NUMBER
        elif para.pn == "" and para.ls > 0:
            # 워드식 목록(\ls)만 있고 옛 표시가 없으면 보이던 기호로 가른다.
            mark = self.pntext.strip()
            kind = LIST_NUMBER if any(ch.isalnum() for ch in mark) or not mark else LIST_BULLET
        p.list_kind = kind
        if kind != LIST_NONE:
            level = para.ilvl if para.ilvl >= 0 else round((para.li - 360) / 360)
            p.level = max(0, min(MAX_LEVEL, level))
        if para.slmult and para.sl > 0:
            p.line_spacing = round(para.sl / 240, 2)
        self.out.append(p)
        self.cur = Paragraph()
        self.pntext = ""

    # ── 제어어 ──
    def _word(self, word: str, param: int | None, starred: bool) -> None:
        c, para = self.char, self.para
        on = param is None or param != 0
        if starred and word not in ("pn",) and not c.dest:
            c.dest = "skip"
            return
        if word in _SKIP_DESTINATIONS:
            c.dest = "skip"
            return
        if word == "fonttbl":
            c.dest = "fonttbl"
            return
        if word in ("pntext", "listtext"):
            c.dest = "pntext"
            return
        if word == "pn":
            c.dest = "pn"
            return
        if c.dest == "skip":
            return
        if c.dest == "fonttbl":
            if word == "f" and param is not None:
                self._font_def = param
            elif word == "fcharset" and param is not None:
                cp = _CHARSET_CODEPAGE.get(param)
                if cp:
                    self.fonts[self._font_def] = _codec(cp)
            return
        if c.dest == "pn":
            if word == "pnlvlblt":
                para.pn = "blt"
            elif word == "pnlvlbody":
                para.pn = "body"
            elif word == "pnlvlcont":
                para.pn = "cont"
            elif word == "pnlvl" and param:
                para.pn = "body"
            return
        # 문서 머리
        if word == "ansicpg" and param:
            self.ansi = _codec(f"cp{param}")
        elif word == "mac":
            self.ansi = "mac_roman"
        elif word == "pc":
            self.ansi = "cp437"
        elif word == "pca":
            self.ansi = "cp850"
        elif word == "deff" and param is not None:
            self.default_font = param
            c.font = param
        # 문단
        elif word == "par":
            self._end_paragraph()
        elif word in ("page", "sect", "row"):
            self._end_paragraph()
        elif word == "pard":
            self.para = _Para()
        elif word == "ql":
            para.align = ALIGN_LEFT
        elif word == "qc":
            para.align = ALIGN_CENTER
        elif word == "qr":
            para.align = ALIGN_RIGHT
        elif word in ("qj", "qd"):
            para.align = ALIGN_JUSTIFY
        elif word == "li" and param is not None:
            para.li = param
        elif word == "ls" and param is not None:
            para.ls = param
        elif word == "ilvl" and param is not None:
            para.ilvl = param
        elif word == "sl" and param is not None:
            para.sl = param
        elif word == "slmult" and param is not None:
            para.slmult = param
        # 글자
        elif word == "plain":
            font = self.default_font
            self.char = replace(_Char(), font=font, uc=c.uc, dest=c.dest)
        elif word == "b":
            c.bold = on
        elif word == "i":
            c.italic = on
        elif word in _UNDERLINE_ON:
            c.underline = on
        elif word == "ulnone":
            c.underline = False
        elif word in ("strike", "striked"):
            c.strike = on
        elif word == "fs" and param is not None:
            c.half_points = param
        elif word == "super":
            c.valign = "super" if on else ""
        elif word == "sub":
            c.valign = "sub" if on else ""
        elif word == "nosupersub":
            c.valign = ""
        elif word == "up" and param:
            c.valign = "super"
        elif word == "dn" and param:
            c.valign = "sub"
        elif word in ("caps", "scaps"):
            c.caps = on
        elif word == "v":
            c.hidden = on
        elif word == "f" and param is not None:
            c.font = param
        elif word == "uc" and param is not None:
            c.uc = max(0, param)
        elif word == "u" and param is not None:
            self._unicode(param + 65536 if param < 0 else param)
            self.skip = c.uc
            return
        elif word == "cell":
            self._emit("\t")
        elif word in _SYMBOLS:
            self._emit(_SYMBOLS[word])

    def _unicode(self, code: int) -> None:
        """``\\uN`` 한 글자. 기본 다국어 평면 밖의 글자는 대리 쌍 둘로 오므로 합친다."""
        if 0xD800 <= code < 0xDC00:
            self.high = code
            return
        if 0xDC00 <= code < 0xE000:
            high, self.high = self.high, 0
            if high:
                self._emit(chr(0x10000 + ((high - 0xD800) << 10) + (code - 0xDC00)))
            return
        self.high = 0
        if 0 <= code < 0x110000:
            self._emit(chr(code))

    def parse(self) -> RtfResult:
        s, n = self.s, self.n
        starred = False
        while self.i < n:
            ch = s[self.i]
            if ch == "{":
                self._flush_bytes()
                self.skip = 0
                self.stack.append(replace(self.char))
                self.i += 1
                continue
            if ch == "}":
                self._flush_bytes()
                self.skip = 0
                if self.stack:
                    self.char = self.stack.pop()
                self.i += 1
                continue
            if ch == "\\":
                self.i += 1
                if self.i >= n:
                    break
                nxt = s[self.i]
                if nxt == "'":
                    hexs = s[self.i + 1:self.i + 3]
                    self.i += 3
                    try:
                        byte = int(hexs, 16)
                    except ValueError:
                        continue
                    if self.skip:
                        self.skip -= 1
                        continue
                    self.pending.append(byte)
                    continue
                self._flush_bytes()
                if nxt.isalpha():
                    start = self.i
                    while self.i < n and s[self.i].isalpha() and self.i - start < 32:
                        self.i += 1
                    word = s[start:self.i]
                    pstart = self.i
                    if self.i < n and s[self.i] == "-":
                        self.i += 1
                    while self.i < n and s[self.i].isdigit() and self.i - pstart < 11:
                        self.i += 1
                    digits = s[pstart:self.i]
                    param = int(digits) if digits not in ("", "-") else None
                    if self.i < n and s[self.i] == " ":
                        self.i += 1
                    if word != "u":
                        self.skip = 0
                    self._word(word, param, starred)
                    starred = False
                    continue
                self.i += 1
                if nxt == "*":
                    starred = True
                    continue
                self.skip = 0
                if nxt in "\\{}":
                    self._emit(nxt)
                elif nxt == "~":
                    self._emit("\u00a0")
                elif nxt == "_":
                    self._emit("\u2011")
                elif nxt in "\r\n":
                    self._word("par", None, False)
                continue
            if ch in "\r\n\0":
                self.i += 1
                continue
            # 보통 글. 8비트 바이트는 그 글꼴의 코드 페이지로 푼다.
            if self.skip:
                self.skip -= 1
                self.i += 1
                continue
            code = ord(ch)
            if code > 0x7F:
                self.pending.append(code & 0xFF)
                self.i += 1
                continue
            self._flush_bytes()
            start = self.i
            while self.i < n and s[self.i] not in "\\{}\r\n\0" and ord(s[self.i]) <= 0x7F:
                self.i += 1
            self._emit(s[start:self.i])
        self._flush_bytes()
        complete = not self.stack
        if self.cur.runs:
            self._end_paragraph()
        return RtfResult(trim_paragraphs(self.out), complete)


def parse_rtf(data: bytes | str) -> RtfResult:
    """RTF 바이트를 문단들로. 망가진 RTF 라도 읽은 데까지 돌려준다."""
    if isinstance(data, bytes):
        data = data.split(b"\0", 1)[0].decode("latin-1")
    return _Parser(data).parse()


def is_rtf(data: bytes) -> bool:
    return data.lstrip()[:5] == b"{\\rtf"
