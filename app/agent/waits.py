"""공유 PC 의 답을 기다리는 일. 그 사이에 연결이 느려지거나 끊겨도 반드시 답한다.

:class:`~app.agent.bridge.AgentBridge` 가 물려받는다. 에이전트는 답을 보고 다음 일을 정하므로
답이 없거나 틀리면 같은 일을 두 번 하거나 되지 않은 일을 됐다고 사용자에게 말한다. 그래서

- 됐다고 답하는 것은 공유 PC 가 알려 준 내용이 하려던 것과 같을 때뿐이다.
- 끊겼다가 곧 다시 붙으면, 새로 받은 메모에서 됐는지 확인하고 답한다.
- 할 수 없다고 답한 수정은 뒤늦게 하지 않는다. 됐는지 알 수 없으면 그렇다고 답한다.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer

from . import edits, policy
from .common import AgentError

WAIT_MS = 8000              # 공유 PC 의 답을 기다리는 시간

_CHECK = "check it with `memil read` or `memil list`"
# 붙지 못하는 까닭이 사용자가 답해야 풀리는 것일 때(MainWindow._gate).
_GATES = {
    "password": "the sharing PC asks for its password; the user has to enter it in MemilMemo",
    "open": "the sharing PC no longer has a password; the user has to confirm it in MemilMemo",
    "unverified": "the sharing PC could not be verified; the user has to check it in MemilMemo",
}


UNCONFIRMED = ("this PC has not been allowed yet on the user's other PC or on the sharing PC")


def _lost() -> AgentError:
    return AgentError("offline", "the connection to the sharing PC was lost before it made "
                      "this change", _CHECK + ", then run the command again")


class Wait:
    def __init__(self, kind: str, key: str, check, ctx, timer: QTimer) -> None:
        self.kind, self.key, self.check, self.ctx, self.timer = kind, key, check, ctx, timer
        self.cut = False            # 기다리는 사이에 연결이 끊겼다


class EditJob:
    """메모 창에 맡기는 수정 하나(StickyNoteWidget.agent_edit)."""

    def __init__(self, bridge, ctx, note_id: str, base_version: int, apply, finish) -> None:
        self.bridge, self.ctx, self.note_id = bridge, ctx, note_id
        self.base_version, self._apply, self._finish = base_version, apply, finish
        self.agent = ctx.agent
        self.before = ""
        self.color_before = self.color = ""
        self.info: dict = {}
        self.hint = ""              # 실패했을 때 무엇을 하면 되는지
        self.settled = False        # 잠금을 기다리는 단계를 지났다
        self.again = None           # 쓰기 전에 끊겼으면 다시 붙은 뒤에 할 일(만든 메모 채우기)

    def run(self, widget) -> bool:
        self.settled = True
        if widget.version != self.base_version:
            raise edits.EditError("version_changed", "the note changed just now")
        self.before = widget._content
        self.color_before = widget.color
        try:
            result = self._apply(widget)
        except edits.EditError as error:
            self.hint = error.extra.get("next", "")
            raise
        if isinstance(result, dict):
            self.info = result
            result = result.get("changed", True)
        if result:
            self.bridge._fit_window(widget)
        self.color = widget.color
        return bool(result)

    def sent(self, content: str, _version: int) -> None:
        self.bridge._await_update(self, content)

    def unchanged(self) -> None:
        self.bridge._forget_lock(self.note_id)
        self.finish(None)

    def finish(self, updated: dict | None) -> None:
        """답을 만든다. 메모 창의 신호 안에서 불리므로, 여기서 난 오류는 아무도 받지 않는다.
        답이 없으면 에이전트가 끝까지 기다리게 되므로 까닭을 답한다."""
        try:
            self._finish(self, updated)
        except AgentError as error:
            self.ctx.fail(error)
        except Exception as error:  # noqa: BLE001
            self.ctx.fail(AgentError("failed", f"{type(error).__name__}: {error}",
                                     "check the note with `memil read` before retrying"))

    def failed(self, code: str, message: str) -> None:
        self.settled = True
        self.bridge._forget_lock(self.note_id)
        if self.again is not None and code in ("offline", "timeout"):
            self.again()
            return
        nexts = {"version_changed": "run `memil read` again and retry with the new version",
                 "locked": "wait and retry, or tell the user the note is being edited",
                 "notice": "tell the user; only the person who posted it changes it",
                 "not_found": "tell the user; `memil list --trash` shows the trash",
                 "out_of_scope": "tell the user; do not retry",
                 "offline": "retry when `memil status` shows connected",
                 "timeout": "wait and retry"}
        self.ctx.fail(AgentError(code, message, nexts.get(code, self.hint)))


class WaitCommands:
    # ── 기다리기 ────────────────────────────────────────────────────────

    def _wait(self, kind: str, key: str, check, ctx,
              timeout: AgentError | None = None) -> Wait:
        timer = QTimer(self)
        timer.setSingleShot(True)
        wait = Wait(kind, key, check, ctx, timer)

        def expired() -> None:
            if wait in self._waits:
                self._waits.remove(wait)
            if timeout is not None:
                error = timeout
            elif wait.cut:
                error = AgentError(
                    "timeout", "the connection to the sharing PC was lost; it is not known "
                    "whether the change was saved",
                    "when `memil status` shows connected, " + _CHECK + " before retrying")
            else:
                error = AgentError(
                    "timeout", "the sharing PC did not answer in time",
                    _CHECK + " before retrying")
            ctx.fail(error)
            timer.deleteLater()

        timer.timeout.connect(expired)
        timer.start(WAIT_MS)
        self._waits.append(wait)
        return wait

    def _offer(self, wait: Wait, payload) -> None:
        """기다리던 답일 수 있는 것이 왔다."""
        if wait.ctx.done:
            consumed = True
        else:
            try:
                consumed = bool(wait.check(payload))
            except AgentError as error:
                wait.ctx.fail(error)
                consumed = True
            except Exception as error:  # noqa: BLE001
                wait.ctx.fail(AgentError("failed", f"{type(error).__name__}: {error}"))
                consumed = True
        if consumed:
            self._stop_wait(wait)

    def _stop_wait(self, wait: Wait) -> None:
        if wait in self._waits:
            wait.timer.stop()
            wait.timer.deleteLater()
            self._waits.remove(wait)

    def _fire(self, kind: str, key: str, payload) -> None:
        for wait in [w for w in self._waits if w.kind == kind and w.key in (key, "*")]:
            self._offer(wait, payload)

    # ── 끊김과 다시 붙음 ─────────────────────────────────────────────────

    def on_lost(self) -> None:
        """공유 PC 와 끊겼다. 이미 보낸 일은 됐을 수도 있으므로 잠시 더 기다린다."""
        for wait in self._waits:
            wait.cut = True

    def on_reloaded(self, resending) -> None:
        """다시 붙어 메모를 새로 받았다. 끊기기 전에 보낸 일이 됐는지 받은 것에서 확인한다.
        ``resending`` 은 저장되지 않아 지금 다시 보내는 메모들이다(그 답은 곧 온다)."""
        cut = [w for w in self._waits if w.cut]
        for note_id in [nid for nid in self._new if nid in self._win._notes]:
            self.note_ready(note_id)
        for wait in cut:
            found, payload = self._state_of(wait.kind, wait.key)
            if found and wait in self._waits:
                self._offer(wait, payload)
        for wait in cut:
            if wait in self._waits and not (wait.kind == "updated" and wait.key in resending):
                self._stop_wait(wait)
                wait.ctx.fail(_lost())
        for note_id in [nid for nid in self._new if nid not in self._win._notes]:
            del self._new[note_id]
            self.unfinished.end(note_id)
        self._finish_left()

    def _state_of(self, kind: str, key: str) -> tuple[bool, object]:
        """새로 받은 상태에서 그 일의 답이 될 만한 것: (있는가, 그것)."""
        win = self._win
        if kind in ("updated", "created"):
            return key in win._notes, win._notes.get(key)
        if kind == "deleted":
            return key not in win._notes, key
        if kind in ("folder-created", "folder-updated"):
            return key in win._folders, win._folders.get(key)
        if kind == "folder-deleted":
            return key not in win._folders, key
        if kind == "notice":
            return True, win._notices.get(key)
        if kind == "reminder":
            return True, win._local.state.shared_reminders.get(key)
        if kind == "widget":
            stored = win._widget_store.get(key)
            return stored is not None, stored[1] if stored else None
        return False, None

    def resend_refused(self, note_id: str, holder: str) -> None:
        """다시 보내려던 에이전트의 글을 공유 PC 가 받지 않았다. 새 메모로 남기지 않는다:
        에이전트가 메모를 다시 읽고 하면 된다."""
        for wait in [w for w in self._waits if w.kind == "updated" and w.key == note_id]:
            self._stop_wait(wait)
            wait.ctx.fail(AgentError(
                "locked", f"{holder or 'someone else'} is editing this note; nothing was changed",
                "wait, read the note again and retry"))

    # ── 공유 PC 가 거절했을 때 ───────────────────────────────────────────

    def why_denied(self, note_id: str) -> tuple[str, str]:
        """누가 편집 중이어서가 아닌데 잠금을 받지 못했다. 그 까닭: (오류의 이름, 글)."""
        win = self._win
        note = win._notes.get(note_id)
        if note is None or self._client.denied_reason == "not_found":
            return "not_found", "someone moved this note to the trash or made it private just now"
        if win._notices.get(note_id) not in (None, self._me()):
            return "notice", "this note is a notice; only its author changes it"
        if (self._client.denied_reason == "agent"
                or not policy.allows(self.scope(note), policy.WRITE)):
            return "out_of_scope", "the sharing PC does not let agents change this note any more"
        return "busy", "the note cannot be edited right now"

    def _on_note_deleted(self, note_id: str) -> None:
        self._fitted.pop(note_id, None)
        self._fire("deleted", note_id, note_id)
        gone = AgentError("not_found", self.why_denied(note_id)[1]
                          if note_id not in self._win._notes else "this note is gone",
                          "tell the user; `memil list --trash` shows the trash")
        job = self._jobs.pop(note_id, None)
        if job is not None and not job.settled:
            job.settled = True
            self._forget_lock(note_id)
            job.ctx.fail(gone)
        for wait in [w for w in self._waits if w.kind == "updated" and w.key == note_id]:
            self._stop_wait(wait)
            wait.ctx.fail(gone)

    def _on_refused(self, message: str) -> None:
        """공유 PC 가 보낸 거절. 어느 일의 답인지 적혀 있지 않으므로, 에이전트의 일이 하나만
        기다리고 있을 때 그 일의 답으로 안다. 아니면 시간이 지나 답한다."""
        if message.startswith("agent not allowed"):
            error = AgentError("out_of_scope", "the sharing PC does not let agents do this",
                               "tell the user; do not retry")
        elif message.startswith("device not confirmed"):
            error = self._unconfirmed()
        else:
            return
        waiting = {id(w.ctx): w for w in self._waits if not w.ctx.done}
        if len(waiting) == 1:
            wait = next(iter(waiting.values()))
            for each in [w for w in self._waits if w.ctx is wait.ctx]:
                self._stop_wait(each)
            self._new.pop(wait.key, None)
            wait.ctx.fail(error)

    @staticmethod
    def _unconfirmed() -> AgentError:
        return AgentError("not_allowed", UNCONFIRMED + ", so private notes cannot be made here",
                          "tell the user; do not make it shared instead unless they ask")

    def _need_confirmed(self, private: bool) -> None:
        """이 PC 를 아직 허용하지 않았으면 '나만 보기' 메모를 만들 수 없다."""
        if private and not self._win._solo and not self._win._pc_trusted:
            raise self._unconfirmed()

    def _why_offline(self) -> str:
        """붙지 못하는 까닭 가운데 사용자가 풀어야 하는 것. 없으면 빈 글."""
        return "" if self._win._connected else _GATES.get(self._win._gate, "")

    def _need_online(self) -> None:
        if not self._win._connected:
            why = self._why_offline()
            raise AgentError("offline", why or "the app is not connected to the sharing PC",
                             "tell the user; nothing was changed" if why
                             else "retry later; nothing was changed")

    # ── 메모 창에 맡긴 수정 ──────────────────────────────────────────────

    def _begin(self, widget, job: EditJob) -> bool:
        """메모 창에 수정을 맡긴다. 지금 할 수 없으면 False. 잠금의 답이 오지 않으면
        그만두고 그렇다고 답한다."""
        self._lock_names[job.note_id] = job.agent
        if not widget.agent_edit(job):
            self._forget_lock(job.note_id)
            return False
        if not job.settled:
            self._jobs[job.note_id] = job
            QTimer.singleShot(WAIT_MS, self, lambda: self._too_late(job))
        return True

    def _too_late(self, job: EditJob) -> None:
        if self._jobs.get(job.note_id) is job:
            del self._jobs[job.note_id]
        if job.settled:
            return
        widget = self._win._stickies.get(job.note_id)
        if widget is None or widget.give_up_agent_edit(job):
            job.failed("timeout", "the sharing PC did not answer in time; nothing was changed")

    def _await_update(self, job: EditJob, content: str) -> None:
        """보낸 본문이 공유 PC 에 저장됐는지 확인한다. 판 번호만 오른 것은 답이 아니다: 그 사이
        다른 사람이 폴더를 옮겨도 오른다."""
        note_id, win = job.note_id, self._win

        def mine(note: dict) -> bool:
            return (int(note.get("version", 0)) > job.base_version
                    and (note.get("content") or "") == content
                    and note.get("color", job.color) == job.color)

        def saved(note: dict) -> bool:
            if not mine(note):
                return False
            job.finish(note)
            return True

        current = win._notes.get(note_id)
        if current is not None and mine(current):
            job.finish(current)         # 공유 PC 에서는 답이 이미 왔다
            return
        wait = self._wait("updated", note_id, saved, job.ctx)
        wait.timer.timeout.connect(lambda: self._unanswered(note_id))

    def _unanswered(self, note_id: str) -> None:
        """붙어 있는데도 저장의 답이 오지 않았다(거절됐다). 답을 기다리는 상태를 풀어, 다음
        편집이 어긋난 판 번호로 나가지 않게 한다. 끊긴 동안이면 다시 붙어 보낸다."""
        widget = self._win._stickies.get(note_id)
        if self._win._connected and widget is not None and widget.unsent_agent():
            widget.drop_unsent()
            widget.apply_server_state(self._win._notes[note_id])      # 색도 되돌린다
