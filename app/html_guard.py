"""메모 본문(HTML)에서, 받는 PC 가 바깥 자원을 열게 만드는 조각을 걷어 낸다.

메모 본문은 다른 참가자가 보낸다. 본문이 ``<img src="\\\\서버\\공유\\a.png">`` 나
``<link rel="stylesheet" href="...">`` 를 담고 있으면 그것을 화면에 그리는 PC 가
그 경로를 연다. 네트워크 경로라면 Windows 가 그 서버에 로그인 정보를 보낸다.

이 앱이 만드는 본문에는 그런 조각이 없다. 그림은 본문 안에 ``data:`` 로 들어 있고
글머리와 체크 상자는 앱 안의 그림이다. 그래서 그 밖의 것은 모두 걷어 내도 정상
메모는 한 글자도 달라지지 않는다.

화면 코드가 없는 순수 로직이다. 공유 PC 는 받은 본문을 저장하기 전에, 각 PC 는
화면에 그리기 전에 거친다(공유 PC 에서 걸러 두면 아직 옛 버전인 PC 도 보호된다).
"""
from __future__ import annotations

import html
import re

# Qt 의 HTML 읽기(QTextHtmlParser)와 같은 자리에서 낱말을 나눈다. 규칙이 하나라도 다르면
# 여기서는 글로 보이는 것이 Qt 에서는 태그가 된다. 아래 빈칸은 QChar::isSpace 의 것이다.
_SP = "\t-\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
_SPACES = re.compile(f"[{_SP}]*")
# 따옴표로 시작하지 않는 낱말. 가운데 든 따옴표는 글자다('a"b').
_WORD = re.compile(f"(?:[^{_SP}<>=/]|/(?!>))*")
# 겹친 표는 한 겹마다 그리는 시간이 두 배가 된다(열아홉 겹이면 300자도 안 되는 메모
# 하나가 모두의 앱을 10초 넘게 멈춘다). 다른 태그는 겹의 제곱으로 는다.
MAX_TABLES = 8
MAX_DEPTH = 400
_VOID = frozenset(("br", "img", "hr", "meta", "input", "link", "col", "area", "base", "wbr"))
_TABLE_PARTS = frozenset(("table", "tr", "td", "th", "tbody", "thead", "tfoot", "caption"))
# 이름과 값에 끼워 넣어 눈속임하는 제어 문자.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_CSS_NOISE = re.compile(r"[\s\\]")
_CSS_ESCAPE = re.compile(r"\\([0-9a-f]{1,6})\s?")

# 통째로 버리는 태그. 바깥 자원을 불러오거나 문서의 기준 주소를 바꾼다.
_DROP_TAGS = frozenset((
    "link", "base", "object", "embed", "applet", "iframe", "frame",
    "frameset", "script"))
# 값이 주소인 속성. Qt 는 img 의 src 를 source 라고 적어도 받는다.
_URL_ATTRS = frozenset((
    "src", "source", "background", "lowsrc", "dynsrc", "poster", "data",
    "codebase"))
# 본문 안에 든 그림과 앱 안의 글머리 그림만 허용한다.
_ALLOWED_PREFIXES = ("data:image/", "x-sticky-bullet:")


def _plain(text: str) -> str:
    """엔티티로 적은 글자를 풀고(Qt 는 태그 이름과 속성 이름의 엔티티도 푼다)
    제어 문자를 뺀 소문자."""
    return _CONTROL.sub("", html.unescape(text)).lower()


def _url_allowed(value: str) -> bool:
    # 그림 본문은 수 MB 일 수 있다. 앞부분만 본다.
    head = _plain(value[:96])
    return head.startswith(_ALLOWED_PREFIXES)


def _css_is_safe(css: str) -> bool:
    """스타일 안에 바깥 자원을 부르는 구문이 없는가."""
    text = _without_css_comments(_plain(css))
    for shown in (text, _CSS_ESCAPE.sub(_css_char, text)):
        flat = _CSS_NOISE.sub("", shown)
        if "url(" in flat or "@import" in flat:
            return False
    return True


def _css_char(m) -> str:
    """CSS 의 ``\\75`` 같은 글자 표기를 글자로 바꾼다."""
    code = int(m.group(1), 16)
    return chr(code).lower() if 0 < code < 0xD800 else ""


def _without_css_comments(text: str) -> str:
    """``/* ... */`` 를 뺀 글. 닫히지 않은 주석은 그대로 둔다.

    정규식으로 찾으면 닫히지 않는 ``/*`` 가 줄줄이 있을 때 하나마다 끝까지
    훑는다. 앞에서부터 한 번만 훑는다."""
    if "/*" not in text:
        return text
    out: list[str] = []
    pos = 0
    while True:
        start = text.find("/*", pos)
        end = text.find("*/", start + 2) if start >= 0 else -1
        if end < 0:
            out.append(text[pos:])
            return "".join(out)
        out.append(text[pos:start])
        pos = end + 2


def _word(text: str, pos: int) -> tuple[str, int]:
    """``pos`` 에서 시작하는 낱말과 그 다음 자리(Qt 의 parseWord)."""
    quote = text[pos:pos + 1]
    if quote in ('"', "'"):
        end = text.find(quote, pos + 1)
        if end < 0:
            return text[pos + 1:], len(text)
        return text[pos + 1:end], end + 1
    end = _WORD.match(text, pos).end()
    return text[pos:end], end


def _skip(text: str, pos: int) -> int:
    return _SPACES.match(text, pos).end()


def _tag_at(text: str, start: int) -> tuple[str, bool, list[tuple[str, str]], int]:
    """``start`` 의 '<' 로 시작하는 태그: (이름, 닫는 태그인가, 속성, 끝난 자리).

    주석과 선언('<!…')은 이름이 '!' 다."""
    size = len(text)
    pos = _skip(text, start + 1)
    if text.startswith("!", pos):
        if text.startswith("--", pos + 1):
            end = text.find("-->", pos + 3)
            return "!", False, [], end + 3 if end >= 0 else size
        end = text.find(">", pos)
        return "!", False, [], end + 1 if end >= 0 else size
    closing = text.startswith("/", pos)
    if closing:
        pos += 1
    raw, pos = _word(text, pos)
    name = _plain(raw).strip()
    attrs: list[tuple[str, str]] = []
    if not closing and _skip(text, pos) > pos:
        while pos < size:
            pos = _skip(text, pos)
            if text[pos:pos + 1] in (">", "/", ""):
                break
            key, pos = _word(text, pos)
            if not key:
                break
            value = ""
            pos = _skip(text, pos)
            if text.startswith("=", pos):
                value, pos = _word(text, _skip(text, pos + 1))
            attrs.append((_plain(key).strip(), value))
    end = text.find(">", pos)
    return name, closing, attrs, end + 1 if end >= 0 else size


def _tag_is_safe(name: str, attrs: list[tuple[str, str]]) -> bool:
    if name in _DROP_TAGS:
        return False
    for key, value in attrs:
        if key in _URL_ATTRS and not _url_allowed(value):
            return False
        if key == "style" and not _css_is_safe(value):
            return False
    return True


class _Nest:
    """열린 태그의 겹. 너무 깊어지는 태그는 빼고 그 안의 글만 남긴다."""

    def __init__(self) -> None:
        self._open: list[str] = []
        self._tables = 0
        self._flat = 0          # 빼낸 표의 겹. 그 안의 행과 칸도 뺀다

    def takes(self, name: str, closing: bool) -> bool:
        if name in _VOID or not name:
            return True
        return self._close(name) if closing else self._start(name)

    def _start(self, name: str) -> bool:
        if name == "table" and (self._flat or self._tables >= MAX_TABLES):
            self._flat += 1
            return False
        if self._flat and name in _TABLE_PARTS:
            return False
        if name == "p" and self._open and self._open[-1] == "p":
            return True         # 닫지 않은 문단은 다음 문단에서 저절로 닫힌다
        if len(self._open) >= MAX_DEPTH:
            return False
        self._open.append(name)
        self._tables += name == "table"
        return True

    def _close(self, name: str) -> bool:
        if self._flat and name in _TABLE_PARTS:
            self._flat -= name == "table"
            return False
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i] == name:
                self._tables -= self._open[i:].count("table")
                del self._open[i:]
                break
        return True


# 이 앱이 저장하는 서식(HTML)에 나오는 태그들. 이 가운데 하나라도 있어야 HTML 로 본다.
_KNOWN_TAG = re.compile(
    r"</?(?:!doctype|html|head|body|meta|title|style|p|br|span|div|a|img|"
    r"b|i|u|s|strong|em|ul|ol|li|table|tbody|thead|tr|td|th|font|h[1-6]|hr|pre|"
    r"blockquote|sub|sup|center)(?=[\s/>])[^<>]*>", re.I)


def is_markup(content) -> bool:
    """서식이 든 저장 형식(HTML)인가.

    서식이 없는 메모는 쓴 글자 그대로 저장된다. 그런 글에 꺾쇠가 들어 있다고
    HTML 로 읽으면('홍길동 <hong@example.com>', 'a < b 이고 c > d') 꺾쇠 사이의
    글이 태그로 읽혀 사라진다. 아는 태그가 있을 때만 HTML 로 본다."""
    return (isinstance(content, str) and "<" in content
            and _KNOWN_TAG.search(content) is not None)


def clean(content) -> str:
    """본문에서 바깥 자원을 부르는 조각을 걷어 낸 것. 그런 조각이 없으면 받은
    글자 그대로 돌려준다."""
    if not isinstance(content, str):
        return ""
    if "<" not in content:
        return content
    out: list[str] = []
    kept = 0                    # 여기까지는 out 에 옮겼다
    nest = _Nest()
    start = content.find("<")
    while start >= 0:
        name, closing, attrs, end = _tag_at(content, start)
        if closing:
            safe = nest.takes(name, True)
        else:
            safe = _tag_is_safe(name, attrs)
            if name == "style":
                # <style> 묶음은 닫는 태그까지 한 덩어리로 본다.
                plain, end = _style_block(content, end)
                safe = safe and plain
            elif safe and name != "!":
                safe = nest.takes(name, False)
        if not safe:
            out.append(content[kept:start])
            kept = end
        start = content.find("<", end)
    if not kept:
        return content
    out.append(content[kept:])
    return "".join(out)


def _style_block(content: str, start: int) -> tuple[bool, int]:
    """여는 태그 뒤의 스타일: (그대로 받아도 되는가, 읽은 자리).

    Qt 는 스타일 안의 태그도 태그로 읽는다. 닫는 ``</style>`` 앞에 다른 태그가 있으면
    스타일만 버리고, 그 태그부터는 본문과 똑같이 본다."""
    pos = content.find("<", start)
    if pos < 0:
        return False, len(content)
    name, closing, _attrs, end = _tag_at(content, pos)
    if closing and name == "style":
        return _css_is_safe(content[start:pos]), end
    return False, pos
