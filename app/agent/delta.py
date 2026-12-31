"""고친 뒤의 답: 메모 전체가 아니라 달라진 줄만 돌려준다.

에이전트가 읽는 글이 곧 비용이다. 자기가 방금 보낸 줄을 그대로 되읽게 하지 않고, 앱이
다르게 적은 줄(번호를 새로 매긴 목록 등)과 줄 번호가 밀린 곳만 알린다.
"""
from __future__ import annotations

from .. import text_diff

SHOW_LINES = 20         # 달라진 줄을 이만큼까지 보여 준다
ECHO_LINES = 3          # 보낸 그대로 들어간 줄도 이만큼까지는 되풀이해 보여 준다
SHOW_MOVES = 5          # 번호가 밀린 곳이 이보다 많으면 다시 읽게 한다


def compare(old: list[str], new: list[str]) -> tuple[list[int], list[tuple[int, int, int]]]:
    """``(새 글에서 달라진 줄 번호들, 번호가 밀린 곳들)``. 밀린 곳은 (옛 첫 줄, 옛 끝 줄,
    새 첫 줄)이고 모두 1 부터 센다."""
    changed: list[int] = []
    moved: list[tuple[int, int, int]] = []
    i = j = 0
    for same, x, y in text_diff.parts(old, new):
        if same:
            if i != j:
                moved.append((i + 1, i + len(x), j + 1))
            i, j = i + len(x), j + len(x)
        else:
            changed.extend(range(j + 1, j + len(y) + 1))
            i, j = i + len(x), j + len(y)
    return changed, moved


def sent_lines(text) -> list[str]:
    """에이전트가 보낸 본문의 줄들(끝의 빈 줄은 뺀다)."""
    if isinstance(text, list):
        text = "\n".join(str(t) for t in text)
    lines = [line.rstrip() for line in str(text or "").replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _span(a: int, b: int) -> str:
    return f"{a}" if a == b else f"{a}-{b}"


def report(old: list[str], new: list[str], sent: list[str] | None = None) -> dict:
    """달라진 것의 요약.

    ``changed_lines`` 는 달라진 줄 번호, ``show`` 는 그 가운데 글까지 보여 줄 번호,
    ``as_sent`` 는 보낸 그대로 들어간 줄의 (첫 줄, 끝 줄) 또는 None, ``moved`` 는 번호가
    밀린 곳, ``text`` 는 사람이 읽는 글의 줄들(보여 줄 줄 자체는 빼고)이다."""
    changed, moved = compare(old, new)
    as_sent = None
    if sent:
        if [row.rstrip() for row in new] == sent:
            as_sent = (1, len(new))
        elif changed and changed[-1] - changed[0] + 1 == len(changed) \
                and [new[n - 1].rstrip() for n in changed] == sent:
            as_sent = (changed[0], changed[-1])
    text: list[str] = []
    show = changed
    if as_sent and as_sent[1] - as_sent[0] + 1 > ECHO_LINES:
        show = []
        text.append(f"lines {_span(*as_sent)} are as you sent them")
    elif len(changed) > SHOW_LINES:
        show = changed[:SHOW_LINES]
        text.append(f"({len(changed) - SHOW_LINES} more changed lines, up to line "
                    f"{changed[-1]}; `memil read ID --lines A-B` shows them)")
    if len(moved) > SHOW_MOVES:
        text.append("the numbers of many lines changed; read the note again before you use "
                    "line numbers")
    elif moved:
        text.append("renumbered: " + ", ".join(
            f"old {_span(a, b)} is now {_span(c, c + b - a)}" for a, b, c in moved))
    return {"changed_lines": changed, "show": show, "as_sent": as_sent, "moved": moved,
            "text": text}
