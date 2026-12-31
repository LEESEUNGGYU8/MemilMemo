"""메모의 지난 글: ``memil history`` 와 ``memil revert``(메모의 '수정 이력' 창과 같다).

:class:`~app.agent.bridge.AgentBridge` 가 물려받는다. 에이전트가 한 일은 ``undo`` 로 되돌리고,
여기 것은 사람이 고친 것을 포함해 이력에 남은 어느 때의 글로든 되돌리는 데 쓴다."""
from __future__ import annotations

import hashlib

from . import notation, policy
from .common import AgentError, when_text


def _objects(content: str) -> set[str]:
    """본문에 든 그림과 위젯을 가리키는 표시(체크 상자와 글머리표는 뺀다)."""
    from .. import widgets
    from ..ui.rich_text import is_marker_url
    return {wid or hashlib.sha256(src.encode("utf-8")).hexdigest()
            for wid, src in widgets.images_in_html(content or "") if not is_marker_url(src)}


class PastCommands:
    def _with_history(self, ctx, note: dict, then) -> None:
        """그 메모의 이력을 받아 ``then(이력들)`` 을 부른다(새것부터)."""
        self._need_online()
        note_id = note["id"]

        def got(entries: list) -> bool:
            then([e for e in entries if isinstance(e, dict) and e.get("note_id") == note_id])
            return True

        self._wait("history", note_id, got, ctx)
        self._client.get_history(note_id)

    @staticmethod
    def _entry(entries: list[dict], number) -> dict:
        entry = next((e for e in entries if int(e.get("id") or 0) == int(number)), None)
        if entry is None:
            raise AgentError("not_found", f"this note has no history entry {number}",
                             "`memil history ID` lists the entries")
        if entry.get("content_after") is None:
            raise AgentError("not_found", f"history entry {number} holds no text")
        return entry

    def _cmd_history(self, ctx) -> None:
        note = self._resolve(ctx.args.get("id"))
        limit = max(1, min(200, int(ctx.args.get("limit") or 20)))
        number = ctx.args.get("entry")

        def got(entries: list[dict]) -> None:
            if number is not None:
                self._show_entry(ctx, note, self._entry(entries, number))
                return
            rows = []
            for entry in entries:
                origin = self._client.history_origin(entry.get("id"))
                rows.append({"id": entry.get("id"), "when": when_text(entry.get("session_end")),
                             "user": entry.get("user", ""), "action": entry.get("action", ""),
                             "by": "agent" if origin else "person", "agent": origin})
            shown = rows[:limit]
            text = ["entry | when | user | action | by"] + [
                f"{r['id']} | {r['when']} | {r['user']} | {r['action']} | "
                + (f"AI ({r['agent']})" if r["agent"] else "person") for r in shown]
            if shown:
                text.append("(`--entry N` shows the text as entry N left it)")
            else:
                text = ["no history"]
            ctx.ok({"history": shown, "total": len(rows)}, "\n".join(text))

        self._with_history(ctx, note, got)

    def _show_entry(self, ctx, note: dict, entry: dict) -> None:
        lines = notation.lines_of(entry["content_after"], self._font_pt())
        origin = self._client.history_origin(entry.get("id"))
        when, version = when_text(entry.get("session_end")), int(note.get("version", 0))
        data = {"id": note["id"], "version": version, "entry": entry.get("id"), "when": when,
                "user": entry.get("user", ""), "agent": origin,
                "body": [line.to_dict() for line in lines]}
        text = [f"note: {note['id'][:8]}, version now: {version}",
                f"entry: {entry.get('id')}, {when} by {entry.get('user', '')}"
                + (f" (AI: {origin})" if origin else "")]
        trust = self._trust_note(note)
        if trust:
            data["trust"] = trust
            text.append(f"trust: {trust}")
        text += [f"put it back: memil revert {note['id'][:8]} {entry.get('id')} "
                 f"--if-version {version}", "---",
                 notation.render(lines, 1, len(lines)) or "(empty)"]
        ctx.ok(data, "\n".join(text))

    def _cmd_revert(self, ctx) -> None:
        note = self._resolve(ctx.args.get("id"), policy.WRITE)
        self._check_version(ctx, note, True)

        def got(entries: list[dict]) -> None:
            entry = self._entry(entries, ctx.args.get("entry"))
            content = entry["content_after"]
            now = self._win._notes.get(note["id"]) or note
            self._check_version(ctx, now, True)         # 이력을 받는 사이에 바뀌었을 수 있다
            self._check_revert(ctx, now, content)

            def apply(widget) -> bool:
                widget._apply_content_to_view(content)
                self._keep_media(widget)
                return True

            self._edit(ctx, now, apply,
                       f"put back the text of {when_text(entry.get('session_end'))} "
                       f"(history entry {entry.get('id')})",
                       lambda: {"new_lines": [line.to_dict() for line in notation.lines_of(
                           content, self._font_pt())]})

        self._with_history(ctx, note, got)

    def _check_revert(self, ctx, note: dict, content: str) -> None:
        """지금 있는 그림과 위젯을 말없이 없애지 않고, 지운 그림과 파일을 남에게 다시
        보이지 않는다."""
        lost = _objects(note.get("content")) - _objects(content)
        if lost and not ctx.args.get("with_objects"):
            raise AgentError("locked_line", f"the note now has {len(lost)} picture(s) or "
                             "widget(s) that the earlier text does not have",
                             "add --with-objects to drop them, or change single lines instead")
        if self._win._solo or self._win._note_is_private(note):
            return
        old = {**note, "content": content}
        if set(self._file_marks(old)) - set(self._file_marks(note)):
            raise AgentError("not_allowed", "the earlier text holds pictures or files that the "
                             "note no longer has, and agents do not show those to other people",
                             "tell the user; they can restore it in the note's history")
