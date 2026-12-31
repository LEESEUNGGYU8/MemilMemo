"""두 글의 다른 곳을 낱말 단위로 찾는다(수정 이력).

파이썬의 ``SequenceMatcher`` 는 같은 낱말이 되풀이되는 글에서 길이의 세제곱까지 느려진다.
1KB 짜리 메모 하나로 이력 창이 10초 멈춘다. 먼저 앞뒤의 같은 부분을 떼고, 줄로 비교한 다음,
달라진 줄만 낱말로 비교한다. 정한 시간이 지나면 남은 부분은 통째로 바뀐 것으로 본다."""
from __future__ import annotations

import difflib
import re
import time
from collections import Counter

EQUAL, DELETE, INSERT = "equal", "delete", "insert"
TIME_LIMIT = 0.4
# 한 번의 비교가 볼 짝의 수. 이보다 많으면 시작하지 않는다(시간은 그 사이에만 잴 수 있다).
PAIR_LIMIT = 1_500_000

_WORDS = re.compile(r"[^\W_]+|[\W_]")
_LINES = re.compile(r"[^\n]*\n|[^\n]+")


def words(text: str) -> list[str]:
    return _WORDS.findall(text)


def diff(before: str, after: str, *, limit: float = TIME_LIMIT) -> list[tuple[str, str]]:
    """``(종류, 글)`` 의 목록. 지운 글과 같은 자리의 새 글은 지운 것이 먼저다."""
    until = time.monotonic() + limit
    out: list[tuple[str, str]] = []

    def put(kind: str, items: list[str]) -> None:
        text = "".join(items)
        if not text:
            return
        if out and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + text)
        else:
            out.append((kind, text))

    for same, a, b in _parts(_LINES.findall(before), _LINES.findall(after), until):
        if same:
            put(EQUAL, a)
            continue
        for same_words, x, y in _parts(words("".join(a)), words("".join(b)), until):
            if same_words:
                put(EQUAL, x)
            else:
                put(DELETE, x)
                put(INSERT, y)
    return out


def parts(a: list[str], b: list[str], *, limit: float = TIME_LIMIT):
    """줄이나 낱말의 두 목록을 차례대로 (같은가, 앞의 것, 뒤의 것)으로 나눈다."""
    return _parts(a, b, time.monotonic() + limit)


def _parts(a: list[str], b: list[str], until: float):
    """차례대로 (같은가, 앞의 것, 뒤의 것)."""
    head = 0
    for x, y in zip(a, b):
        if x != y:
            break
        head += 1
    tail = 0
    for x, y in zip(reversed(a[head:]), reversed(b[head:])):
        if x != y:
            break
        tail += 1
    if head:
        yield True, a[:head], a[:head]
    mid_a, mid_b = a[head:len(a) - tail], b[head:len(b) - tail]
    i = j = 0
    for m, n, size in _matches(mid_a, mid_b, until):
        if m > i or n > j:
            yield False, mid_a[i:m], mid_b[j:n]
        yield True, mid_a[m:m + size], mid_a[m:m + size]
        i, j = m + size, n + size
    if i < len(mid_a) or j < len(mid_b):
        yield False, mid_a[i:], mid_b[j:]
    if tail:
        yield True, a[len(a) - tail:], a[len(a) - tail:]


def _matches(a: list[str], b: list[str], until: float) -> list[tuple[int, int, int]]:
    if not a or not b:
        return []
    count = Counter(b)
    if sum(n * count[x] for x, n in Counter(a).items()) > PAIR_LIMIT:
        return []
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    found = []
    todo = [(0, len(a), 0, len(b))]
    while todo and time.monotonic() < until:
        alo, ahi, blo, bhi = todo.pop()
        i, j, size = matcher.find_longest_match(alo, ahi, blo, bhi)
        if not size:
            continue
        found.append((i, j, size))
        if alo < i and blo < j:
            todo.append((alo, i, blo, j))
        if i + size < ahi and j + size < bhi:
            todo.append((i + size, ahi, j + size, bhi))
    return sorted(found)
