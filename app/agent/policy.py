"""에이전트에게 무엇을 맡기는가: 권한 단계, 메모마다의 범위, 한도. 순수 함수다.

- 기능은 기본으로 꺼져 있다. 켜면 '읽기만' 또는 '읽기와 쓰기'다.
- 나만 보는 메모는 그 사람의 에이전트가 다룬다. 모두가 보는 메모는 공유 PC 가 정한
  데까지만(기본은 허용하지 않음) 다룬다. 혼자 쓰는 중이면 모든 메모가 자기 것이다.
- 에이전트가 하는 일은 되돌릴 수 있는 것뿐이다(만들기, 고치기, 서식과 색, 위젯 넣기와
  설정, 파일 첨부, 폴더, 공지, 공개 범위, 휴지통으로 보내기, 되살리기, 알림). 창 조작은
  이 PC 의 화면만 바꾼다. 완전히 지우기, 앱 설정, 공유 시작과 중지, 링크와 파일 열기는
  명령에 없다.
- 사람을 대신하지 않는다: 투표하기, 주문하기, 사다리 시작, 오목 두기는 명령에 없고,
  이미 받은 표와 주문이 없어지는 변경과 익명을 푸는 변경은 거절한다.
- 그림과 파일을 남에게 내보내지 않는다: 첨부는 나만 보는 메모에만 하고, 그림이나 파일이
  든 나만 보는 메모를 에이전트가 공유로 바꾸거나 공유 폴더로 옮기지 않는다.
- 짧은 동안 너무 많이 바꾸면 멈추고, 사용자가 앱에서 허용해야 다시 한다.
"""
from __future__ import annotations

import time
from collections import deque

NONE, READ, WRITE = "none", "read", "write"
LEVELS = (READ, WRITE)
_ORDER = {NONE: 0, READ: 1, WRITE: 2}

# 한도: 이 시간 안에 이만큼 넘게 바꾸면 멈춘다.
WINDOW_SECONDS = 600
MAX_CHANGES = 60
MAX_TRASHED = 20


def lower(a: str, b: str) -> str:
    return a if _ORDER.get(a, 0) <= _ORDER.get(b, 0) else b


def clean_level(value) -> str:
    return value if value in LEVELS else WRITE


def clean_shared(value) -> str:
    return value if value in _ORDER else NONE


def scope(*, level: str, private: bool, solo: bool, host_marks: bool,
          shared: str) -> str:
    """이 메모를 에이전트가 어디까지 다뤄도 되는가(none, read, write).

    ``level`` 은 이 PC 의 설정, ``private`` 은 나만 보는 메모인가, ``solo`` 는 혼자 쓰는
    중인가, ``host_marks`` 는 공유 PC 가 에이전트가 한 일을 이력에 표시할 줄 아는가,
    ``shared`` 는 공유 PC 가 모두가 보는 메모에 허용한 범위다."""
    level = clean_level(level)
    if solo:
        return level
    if not host_marks:
        # 옛 버전의 공유 PC: 에이전트가 고쳐도 사람이 고친 것과 가릴 수 없다.
        return READ if private else NONE
    if private:
        return level
    return lower(level, clean_shared(shared))


def allows(scope_value: str, need: str) -> bool:
    return _ORDER.get(scope_value, 0) >= _ORDER.get(need, 0)


class Limiter:
    """짧은 동안의 변경 수를 센다. 넘으면 멈추고 사용자가 풀어야 한다."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._changes: deque[float] = deque()
        self._trashed: deque[float] = deque()
        self.paused = False

    def _trim(self) -> None:
        edge = self._clock() - WINDOW_SECONDS
        for q in (self._changes, self._trashed):
            while q and q[0] < edge:
                q.popleft()

    def admit(self, changes: int = 1, trashed: int = 0) -> bool:
        """이만큼 더 바꿔도 되는가. 안 되면 멈춘 상태가 된다."""
        if self.paused:
            return False
        self._trim()
        if (len(self._changes) + changes > MAX_CHANGES
                or len(self._trashed) + trashed > MAX_TRASHED):
            self.paused = True
            return False
        return True

    def record(self, changes: int = 1, trashed: int = 0) -> None:
        now = self._clock()
        self._changes.extend([now] * changes)
        self._trashed.extend([now] * trashed)

    def counts(self) -> tuple[int, int]:
        self._trim()
        return len(self._changes), len(self._trashed)

    def resume(self) -> None:
        """사용자가 계속하라고 했다. 처음부터 다시 센다."""
        self._changes.clear()
        self._trashed.clear()
        self.paused = False
