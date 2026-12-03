"""스티커 메모에서 읽은 메모 한 장의 모양(Qt 없이).

SNT(Windows 7, 8)와 plum.sqlite(Windows 10, 11)를 읽는 쪽이 모두 이 모양으로
내놓고, 화면 쪽(``app/ui/sticky_import_dialog.py``)이 메밀메모 HTML 로 바꾼다."""
from __future__ import annotations

import datetime as _dt
import difflib
import hashlib
import re
from dataclasses import dataclass, field

ALIGN_LEFT, ALIGN_CENTER, ALIGN_RIGHT, ALIGN_JUSTIFY = "left", "center", "right", "justify"
LIST_NONE, LIST_BULLET, LIST_NUMBER = "", "bullet", "number"
MAX_LEVEL = 3

SOURCE_SNT, SOURCE_PLUM = "snt", "plum"

# 스티커 메모의 색 → 메밀메모 색(app/config.py 의 COLORS). 이름은 plum 의 Theme,
# 숫자는 SNT Metafile 의 색 번호.
COLOR_YELLOW = "#FFE066"
COLOR_BY_THEME = {
    "yellow": COLOR_YELLOW,
    "blue": "#BAE1FF",
    "green": "#BAFFC9",
    "pink": "#FFB3BA",
    "purple": "#E0BBE4",
    "white": "#F5F5F5",
    "gray": "#CFD8DC",
    "grey": "#CFD8DC",
    "lightgray": "#CFD8DC",
    "charcoal": "#3A3A3A",
}
COLOR_BY_SNT = {0: COLOR_YELLOW, 1: "#BAE1FF", 2: "#E0BBE4", 3: "#BAFFC9",
                4: "#FFB3BA", 5: "#F5F5F5"}


@dataclass
class Run:
    """같은 글자 서식이 이어지는 글."""
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    # 기본 글자 크기에 대한 배율(1.0 이 기본). 메밀메모의 기본 크기에 곱한다.
    size: float = 1.0
    # "", "super", "sub"
    valign: str = ""

    def same_format(self, other: "Run") -> bool:
        return (self.bold, self.italic, self.underline, self.strike, self.size, self.valign) == (
            other.bold, other.italic, other.underline, other.strike, other.size, other.valign)


@dataclass
class Paragraph:
    runs: list[Run] = field(default_factory=list)
    align: str = ALIGN_LEFT
    list_kind: str = LIST_NONE
    level: int = 0
    # 줄 간격(줄 수, 1.0 이 한 줄). 읽어만 두고 메밀메모에 기능이 생기면 쓴다.
    line_spacing: float | None = None

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)

    def add(self, run: Run) -> None:
        if not run.text:
            return
        if self.runs and self.runs[-1].same_format(run):
            self.runs[-1].text += run.text
        else:
            self.runs.append(run)


@dataclass
class Image:
    data: bytes
    mime: str = ""
    alt: str = ""


@dataclass
class ImportedNote:
    source: str                       # SOURCE_SNT | SOURCE_PLUM
    key: str                          # 다시 가져오지 않도록 적어 두는 열쇠
    paragraphs: list[Paragraph] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)
    color: str = COLOR_YELLOW
    # 창의 왼쪽 위 자리와 크기. 모르면 None. 자리는 ``monitor`` 가 있으면 그 모니터의
    # 왼쪽 위 기준(plum), 없으면 바탕화면 전체의 좌표(SNT)다.
    pos: tuple[int, int] | None = None
    size: tuple[int, int] | None = None
    monitor: str = ""
    hidden: bool = False
    created: _dt.datetime | None = None
    modified: _dt.datetime | None = None
    deleted: bool = False             # 지운 메모를 되살린 것
    partial: bool = False             # 끝까지 못 읽었을 수 있다

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.paragraphs)

    def title(self) -> str:
        for p in self.paragraphs:
            line = p.text.strip()
            if line:
                return line
        return ""

    def is_empty(self) -> bool:
        return not self.images and not normalize(self.text)


def normalize(text: str) -> str:
    """같은 글인지 견줄 때 쓰는 꼴: 빈칸을 하나로, 앞뒤 빈칸 없이."""
    return re.sub(r"\s+", " ", text.replace(" ", " ")).strip()


def text_key(prefix: str, text: str) -> str:
    return f"{prefix}:{hashlib.sha1(normalize(text).encode('utf-8')).hexdigest()[:16]}"


def plain_paragraphs(text: str) -> list[Paragraph]:
    return [Paragraph([Run(line)] if line else []) for line in text.replace("\r\n", "\n").split("\n")]


def trim_paragraphs(paragraphs: list[Paragraph]) -> list[Paragraph]:
    """앞뒤의 빈 줄을 뺀다(가운데 빈 줄은 둔다)."""
    start, end = 0, len(paragraphs)
    while start < end and not paragraphs[start].text.strip():
        start += 1
    while end > start and not paragraphs[end - 1].text.strip():
        end -= 1
    return paragraphs[start:end]


def _similar(a: str, b: str) -> bool:
    """두 글이 사실상 같은 메모인가: 하나가 다른 것의 일부이거나 아주 비슷하다."""
    if not a or not b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if short in long_:
        return True
    if len(long_) > 4000:
        return False
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9


def drop_duplicates(active: list[ImportedNote], recovered: list[ImportedNote]) -> list[ImportedNote]:
    """되살린 메모에서 찌꺼기를 거른다.

    - 빈 글(그림도 없음)은 뺀다.
    - 지금 있는 메모의 글과 같거나 그 일부이면 뺀다(고치기 전 글이나 조각이다).
    - 되살린 것끼리 같거나 하나가 다른 것의 일부이면 긴 것(같으면 나중 것)만 둔다."""
    current = [normalize(n.text) for n in active]
    kept: list[tuple[str, ImportedNote]] = []
    for note in recovered:
        body = normalize(note.text)
        if not body and not note.images:
            continue
        if body and any(body in cur or _similar(body, cur) for cur in current if cur):
            continue
        replaced = False
        for i, (other, other_note) in enumerate(kept):
            if body and other and (body in other or other in body or _similar(body, other)):
                if len(body) > len(other) or (len(body) == len(other) and _newer(note, other_note)):
                    kept[i] = (body, note)
                replaced = True
                break
        if not replaced:
            kept.append((body, note))
    return [n for _b, n in kept]


def _newer(a: ImportedNote, b: ImportedNote) -> bool:
    ta = a.modified or a.created
    tb = b.modified or b.created
    if ta is None or tb is None:
        return False
    return ta > tb
