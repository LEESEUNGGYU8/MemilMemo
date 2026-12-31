"""@이름 찾기(공유 PC 가 메모를 저장할 때 새로 생긴 언급을 찾는다). Qt 없이 돈다."""
from __future__ import annotations

import html
import re
from collections import Counter

from .text_detect import find_mentions

# 닫히지 않은 태그는 글의 끝까지로 본다. 끝을 찾지 못해 되돌아가 다시 읽는 일이 없으므로
# 걸리는 시간은 글 길이에 비례한다(이 일은 공유 PC 가 화면을 그리는 스레드에서 한다).
_TAG = re.compile(r"<\s*(/?)\s*([a-zA-Z][a-zA-Z0-9]*)?[^>]*(?:>|\Z)")
_CLOSE_BREAKS = frozenset(("p", "li", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6"))


def plain_of(content: str) -> str:
    """메모 본문(HTML)의 글만. 줄 바꿈은 남긴다."""
    content = content or ""
    out: list[str] = []
    last, skipping = 0, ""
    for tag in _TAG.finditer(content):
        closing, name = tag.group(1), (tag.group(2) or "").lower()
        if skipping:
            if closing and name == skipping:
                skipping, last = "", tag.end()
            continue
        out.append(content[last:tag.start()])
        last = tag.end()
        if name in ("style", "script") and not closing:
            skipping = name
        elif name == "br" or (closing and name in _CLOSE_BREAKS):
            out.append("\n")
    if not skipping:
        out.append(content[last:])
    return html.unescape("".join(out))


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
