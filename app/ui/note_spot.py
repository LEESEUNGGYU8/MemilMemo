"""새 메모 창을 놓을 빈 자리 찾기(에이전트가 만든 메모).

화면의 좌표만 다루고 창을 모른다. 사람이 만드는 메모는 늘 같은 자리에서 조금씩 비켜
놓지만(main_window._new_note_position), 에이전트는 여러 개를 잇달아 만들고 글도 길어서
그렇게 하면 이미 있는 메모를 덮는다.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize

# 이웃한 창과 이만큼 띄운다.
GAP = 20
# 창이 이보다 많으면 창의 모서리마다 맞춰 보지 않고 일정한 간격으로만 살핀다.
_MANY = 24
_GRID = 40


def free_spot(area: QRect, size: QSize, taken: list[QRect], start: QPoint) -> QPoint | None:
    """``start`` 에서 가장 가까운 빈 자리. 다른 창과 ``GAP`` 만큼 떨어지고 화면 안에 다
    들어온다. 없으면 None."""
    near = [r.adjusted(-GAP, -GAP, GAP, GAP) for r in taken if r.intersects(area)]
    for spot in _spots(area, size, taken, start):
        rect = QRect(spot, size)
        if area.contains(rect) and not any(rect.intersects(r) for r in near):
            return spot
    return None


def least_covered(area: QRect, size: QSize, taken: list[QRect], start: QPoint) -> QPoint:
    """빈 자리가 없을 때: 이미 있는 창을 가장 적게 덮는 자리. 작은 창을 통째로 덮는 것보다
    큰 창을 조금 덮는 편이 낫도록, 덮는 넓이를 그 창의 넓이로 나누어 잰다."""
    here = [r for r in taken if r.intersects(area) and not r.isEmpty()]
    best, least = _inside(area, size, start), None
    for spot in _spots(area, size, taken, start):
        rect = QRect(spot, size)
        if not area.contains(rect):
            continue
        cost = 0.0
        for r in here:
            both = rect.intersected(r)
            if not both.isEmpty():
                cost += both.width() * both.height() / (r.width() * r.height())
        if least is None or cost < least - 1e-6:
            best, least = spot, cost
    return best


def _inside(area: QRect, size: QSize, p: QPoint) -> QPoint:
    return QPoint(max(area.left(), min(p.x(), area.right() - size.width() + 1)),
                  max(area.top(), min(p.y(), area.bottom() - size.height() + 1)))


def _spots(area: QRect, size: QSize, taken: list[QRect], start: QPoint) -> list[QPoint]:
    """살펴볼 자리. 이웃한 창과 왼쪽 변과 윗변이 맞는 자리를 먼저, 이웃한 창의 왼쪽이나
    위에 바짝 붙는 자리를 그다음에, 저마다 ``start`` 에서 가까운 차례로 살핀다. 그래서
    여러 개를 만들어도 가지런히 놓인다."""
    here = [r for r in taken if r.intersects(area)]
    start = _inside(area, size, start)
    more_lefts, more_tops = set(), set()
    if len(here) > _MANY:
        lefts = set(range(area.left() + GAP, area.right(), _GRID))
        tops = set(range(area.top() + GAP, area.bottom(), _GRID))
    else:
        lefts, tops = {area.left() + GAP}, {area.top() + GAP}
        for r in here:
            lefts |= {r.left(), r.right() + 1 + GAP}
            tops |= {r.top(), r.bottom() + 1 + GAP}
            more_lefts.add(r.left() - GAP - size.width())
            more_tops.add(r.top() - GAP - size.height())

    def near(p: QPoint):
        return (p.x() - start.x()) ** 2 + (p.y() - start.y()) ** 2, p.y(), p.x()

    lined = {(x, y) for x in lefts for y in tops}
    rest = {(x, y) for x in lefts | more_lefts for y in tops | more_tops} - lined
    return [start, *sorted((QPoint(x, y) for x, y in lined), key=near),
            *sorted((QPoint(x, y) for x, y in rest), key=near)]
