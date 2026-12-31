from __future__ import annotations

from dataclasses import dataclass

from ..database import SqliteRepository
from ..models import HistoryEntry, Note, now_ms


@dataclass
class _PendingSession:
    user: str
    content_before: str
    color_before: str
    session_start: int
    origin: str = ""        # 에이전트가 잡은 편집이면 그 이름


class HistoryTracker:
    def __init__(self, repo: SqliteRepository):
        self.repo = repo
        self._pending: dict[str, _PendingSession] = {}

    def begin_session(self, note: Note, user: str) -> None:
        self._pending[note.id] = _PendingSession(
            user=user,
            content_before=note.content,
            color_before=note.color,
            session_start=now_ms(),
        )

    def set_origin(self, note_id: str, user: str, origin: str) -> None:
        """방금 시작한 편집을 에이전트가 한다고 적는다."""
        p = self._pending.get(note_id)
        if p and p.user == user:
            p.origin = origin or ""

    def origin(self, note_id: str, user: str) -> str:
        """이 사람의 진행 중인 편집을 하는 에이전트. 사람의 편집이면 빈 글."""
        p = self._pending.get(note_id)
        return p.origin if p is not None and p.user == user else ""

    def _keep(self, entry: HistoryEntry, origin: str) -> HistoryEntry:
        entry = self.repo.insert_history(entry)
        if origin:
            self.repo.set_history_origin(entry.id, origin)
        return entry

    def clear(self) -> None:
        """진행 중이던 편집 세션을 모두 잊는다(저장소를 통째로 바꿨을 때)."""
        self._pending.clear()

    def cancel_session(self, note_id: str, user: str) -> None:
        p = self._pending.get(note_id)
        if p and p.user == user:
            del self._pending[note_id]

    def end_session(self, note: Note, user: str) -> HistoryEntry | None:
        p = self._pending.pop(note.id, None)
        if p is None or p.user != user:
            return None
        if p.content_before == note.content and p.color_before == note.color:
            return None
        entry = HistoryEntry(
            note_id=note.id,
            user=user,
            action="update",
            content_before=p.content_before,
            content_after=note.content,
            color_before=p.color_before,
            color_after=note.color,
            session_start=p.session_start,
            session_end=now_ms(),
        )
        return self._keep(entry, p.origin)

    def record_create(self, note: Note, user: str, origin: str = "") -> HistoryEntry:
        t = now_ms()
        entry = HistoryEntry(
            note_id=note.id,
            user=user,
            action="create",
            content_before=None,
            content_after=note.content,
            color_before=None,
            color_after=note.color,
            session_start=t,
            session_end=t,
        )
        return self._keep(entry, origin)

    def record_delete(self, note: Note, user: str, origin: str = "") -> HistoryEntry:
        t = now_ms()
        entry = HistoryEntry(
            note_id=note.id,
            user=user,
            action="delete",
            content_before=note.content,
            content_after=None,
            color_before=note.color,
            color_after=None,
            session_start=t,
            session_end=t,
        )
        return self._keep(entry, origin)

    def record_restore(self, note: Note, user: str, origin: str = "") -> HistoryEntry:
        """휴지통에서 되살린 기록."""
        t = now_ms()
        entry = HistoryEntry(
            note_id=note.id,
            user=user,
            action="restore",
            content_before=None,
            content_after=note.content,
            color_before=None,
            color_after=note.color,
            session_start=t,
            session_end=t,
        )
        return self._keep(entry, origin)
