"""@이름 찾기(공유 PC 가 메모를 저장할 때 새로 생긴 언급을 찾는다). Qt 없이 돈다."""
from __future__ import annotations

import html
import re
from collections import Counter

from .text_detect import find_mentions

_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"(?i)<\s*(br|/p|/li|/div|/tr|/h[1-6])\b[^>]*>")
_STYLE = re.compile(r"(?is)<(style|script)\b.*?</\1\s*>")


def plain_of(content: str) -> str:
    """메모 본문(HTML)의 글만. 줄 바꿈은 남긴다."""
    text = _STYLE.sub("", content or "")
    text = _BREAK.sub("\n", text)
    text = _TAG.sub("", text)
    return html.unescape(text)


def mentioned(text: str, names) -> set[str]:
    """글에서 '@이름' 으로 부른 사람들. ``names`` 에 든 이름만 센다(규칙은
    text_detect.find_mentions: 긴 이름부터, 앞이 글자면 메일 주소로 본다)."""
    return {hit.name for hit in find_mentions(text or "", [n for n in names if n])}


def _counts(content: str, names) -> Counter:
    return Counter(hit.name for hit in find_mentions(plain_of(content), names))


def new_mentions(old_content: str, new_content: str, names) -> set[str]:
    """고친 뒤에 새로 부른 사람. 전에 부른 줄이 남아 있어도 한 번 더 적으면 다시 부른 것이다
    (할 일을 이어 적는 메모). 줄을 옮기거나 다른 글을 고친 것은 부른 것이 아니다."""
    names = [n for n in names if n]
    before = _counts(old_content, names)
    return {name for name, n in _counts(new_content, names).items() if n > before[name]}
