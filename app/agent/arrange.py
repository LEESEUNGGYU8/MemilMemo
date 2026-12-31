"""메모를 다루는 명령 가운데 본문 밖의 것: 색, 폴더, 공지, 공개 범위, 체크 해제 예약,
복제, 창 조작.

:class:`~app.agent.bridge.AgentBridge` 가 물려받는다. 메모와 폴더를 찾는 것, 한도, 기록,
공유 PC 의 답을 기다리는 것은 모두 그쪽의 것을 쓴다."""
from __future__ import annotations

import hashlib
import re

from .. import config, i18n
from .. import reminders as rm
from ..models import new_id
from . import notation, policy, spec
from .common import AgentError, describe_rule, parse_when

_PAIR = re.compile(r"^\s*(-?\d{1,5})\s*[,xX]\s*(-?\d{1,5})\s*$")


class ArrangeCommands:
    # ── 함께 쓰는 것 ─────────────────────────────────────────────────────

    @staticmethod
    def _color_name(color) -> str:
        """메모 색의 이름. 이름이 없는 색이면 색상 코드."""
        color = str(color or config.DEFAULT_COLOR)
        for name, code in zip(spec.COLOR_NAMES, config.COLORS):
            if code.lower() == color.lower():
                return name
        return color.upper()

    def _check_reset_of(self, note_id: str) -> dict | None:
        entry = self._win._local.state.check_resets.get(note_id)
        rule = rm.Rule.from_dict(entry.get("rule")) if isinstance(entry, dict) else None
        if rule is None:
            return None
        nxt = rm.next_time(rule, self._win._now())
        return {"rule": rule.to_dict(), "text": describe_rule(rule),
                "next": nxt.strftime("%Y-%m-%d %H:%M") if nxt else ""}

    def _need_place(self, visible_to_others: bool, what: str) -> None:
        """새로 만들거나 고칠 것이 놓이는 자리에 에이전트가 손대도 되는가."""
        if self._win._solo:
            return
        if not self.host_marks():
            raise AgentError("old_host", "the sharing PC runs an older version that cannot "
                             "mark agent changes, so agents may only read",
                             "tell the user to update the sharing PC")
        if visible_to_others and self.shared_level() != policy.WRITE:
            raise AgentError("out_of_scope", f"the sharing PC does not let agents {what}",
                             "tell the user; do not retry")

    def _has_files(self, note: dict) -> bool:
        """메모에 그림, 동영상, 슬라이드, 파일이 들었는가."""
        from .. import widgets
        from ..widgets.media import KINDS
        if any("{image}" in line.text for line in self._lines(note) if line.locked):
            return True
        for wid in widgets.ids_in_html(note.get("content") or ""):
            entry = self._win._widget_store.get(wid)
            if entry is not None and entry[1].get("kind") in KINDS:
                return True
        return False

    def _file_marks(self, note: dict) -> list[str]:
        """메모에 든 그림과 파일을 가리키는 표시. 되돌릴 때 새로 들어온 것이 있는지 견준다."""
        from .. import widgets
        from ..ui.rich_text import is_marker_url
        from ..widgets.media import KINDS
        found = set()
        for wid, src in widgets.images_in_html(note.get("content") or ""):
            if is_marker_url(src):
                continue                    # 체크 상자와 글머리표도 본문에서는 그림이다
            data = (self._win._widget_store.get(wid) or ("", {}))[1] if wid else {}
            if not wid:
                found.add(hashlib.sha256(src.encode("utf-8")).hexdigest()[:20])
            elif data.get("kind") in KINDS:
                found.add(f"{wid}:{(data.get('file') or [''])[0]}")
        return sorted(found)

    def _refuse_files(self, note: dict, before: list | None = None) -> None:
        """그림이나 파일이 든 메모를 에이전트가 남에게 보이게 하지 않는다. ``before`` 는
        모두가 보던 때에 이미 있던 것들이다(되돌리는 중이면 준다)."""
        if before is not None and set(self._file_marks(note)) <= set(before):
            return
        if self._has_files(note):
            raise AgentError("not_allowed", "this note holds pictures or files, and agents do "
                             "not show those to other people",
                             "tell the user; they can share the note in the app")

    def _simple(self, ctx, note: dict | None, kind: str, what: str, *, folder: str = "",
                title: str = "", **entry) -> int:
        """한 일을 적고 번호를 돌려준다."""
        self.limiter.record(1)
        row = {"kind": kind, "cmd": ctx.cmd, "agent": ctx.agent,
               "note": note["id"] if note else "",
               "title": title or (notation.title_of(self._lines(note)) if note else ""),
               "what": what, "at": rm.to_ms(self._win._now()), **entry}
        if folder:
            row["folder"] = folder
        return self._log(ctx, row)

    def _nothing(self, ctx, note: dict, why: str) -> None:
        ctx.ok({"id": note["id"], "changed": False}, f"nothing to change: {why}")

    def _dry(self, ctx, what: str, **data) -> None:
        ctx.ok({"dry_run": True, "would": what, **data}, f"dry run: would {what}")

    # ── 메모 색 ──────────────────────────────────────────────────────────

    def _cmd_color(self, ctx) -> None:
        note = self._resolve(ctx.args.get("id"), policy.WRITE)
        self._check_version(ctx, note, False)
        color = self._color(ctx.args.get("color"))
        if color.lower() == str(note.get("color") or "").lower():
            self._nothing(ctx, note, f"the note is already {self._color_name(color)}")
            return

        def apply(widget) -> bool:
            widget._set_color(color)
            return True

        self._edit(ctx, note, apply, f"set the note color to {self._color_name(color)}")

    # ── 폴더 ─────────────────────────────────────────────────────────────

    def _folder_for_write(self, ref) -> dict:
        folder_id = self._folder_id(ref)
        if folder_id is None:
            raise AgentError("usage", "give a folder name or id", "run `memil folders`")
        folder = self._win._folders[folder_id]
        self._need_place(not folder.get("private_owner"), "change shared folders")
        return folder

    def _folder_title(self, raw) -> str:
        from ..ui.folder_icon import NAME_MAX_LENGTH
        name = " ".join(str(raw or "").split())
        if not name or name.lower() == "none":
            raise AgentError("usage", "a folder needs a name")
        if len(name) > NAME_MAX_LENGTH:
            raise AgentError("too_long", f"a folder name holds at most {NAME_MAX_LENGTH} "
                             "characters")
        if any(str(f.get("name", "")).lower() == name.lower()
               for f in self._win._folders.values()):
            raise AgentError("exists", f"there is already a folder named `{name}`",
                             "use it, or choose another name")
        return name

    def _cmd_folder_new(self, ctx) -> None:
        win = self._win
        name = self._folder_title(ctx.args.get("name"))
        private = (bool(getattr(self._settings(), "new_note_private", False)) if win._solo
                   else not ctx.args.get("shared"))
        self._need_place(not private, "create shared folders")
        self._need_confirmed(private)
        color = self._color(ctx.args["color"]) if ctx.args.get("color") else (
            config.DEFAULT_COLOR)
        scope = self._scope_name(private)
        if ctx.dry:
            self._dry(ctx, f"create the {scope} folder `{name}`", scope=scope)
            return
        self._need_online()
        self._admit(1)
        folder_id = new_id()

        def made(_folder: dict) -> bool:
            op = self._simple(ctx, None, "folder-new", "create a folder", folder=folder_id,
                              title=name)
            self._tell(i18n.t("agent.status_folder_created", name=name))
            ctx.ok({"folder": folder_id, "name": name, "scope": scope, "changed": True,
                    "op": op}, f"done: created the {scope} folder `{name}` "
                   f"{folder_id[:8]} (operation {op})")
            return True

        self._wait("folder-created", folder_id, made, ctx)
        self._client.create_folder(name, color, private, folder_id=folder_id, agent=ctx.agent)

    def _cmd_folder_edit(self, ctx) -> None:
        folder = self._folder_for_write(ctx.args.get("folder"))
        folder_id = folder["id"]
        old = {"name": folder.get("name", ""), "color": folder.get("color", "")}
        new: dict = {}
        if ctx.args.get("name") is not None:
            wanted = " ".join(str(ctx.args["name"]).split())
            if wanted != old["name"]:
                # 대소문자만 바꾸는 것은 같은 이름의 다른 폴더가 아니다.
                new["name"] = (wanted if wanted.lower() == old["name"].lower() and wanted
                               else self._folder_title(wanted))
        if ctx.args.get("color"):
            color = self._color(ctx.args["color"])
            if color.lower() != str(old["color"]).lower():
                new["color"] = color
        if ctx.args.get("name") is None and not ctx.args.get("color"):
            raise AgentError("usage", "give --name or --color")
        if not new:
            ctx.ok({"folder": folder_id, "changed": False}, "nothing to change")
            return
        parts = []
        if "name" in new:
            parts.append(f"name to `{new['name']}`")
        if "color" in new:
            parts.append(f"color to {self._color_name(new['color'])}")
        what = "change the folder " + ", ".join(parts)
        if ctx.dry:
            self._dry(ctx, what, folder=folder_id)
            return
        self._need_online()
        self._admit(1)

        def saved(updated: dict) -> bool:
            op = self._simple(ctx, None, "folder-edit", what, folder=folder_id,
                              title=updated.get("name", ""),
                              values_before={k: old[k] for k in new}, values_after=new)
            self._tell(i18n.t("agent.status_folder_edited", name=updated.get("name", "")))
            ctx.ok({"folder": folder_id, "changed": True, "op": op, **new},
                   f"done: {what} (operation {op})")
            return True

        self._wait("folder-updated", folder_id, saved, ctx)
        self._client.update_folder(folder_id, agent=ctx.agent, **new)

    def _notes_in(self, folder_id: str) -> list[dict]:
        return [n for n in self._win._notes.values() if n.get("folder_id") == folder_id]

    def _cmd_folder_delete(self, ctx) -> None:
        folder = dict(self._folder_for_write(ctx.args.get("folder")))
        folder_id, name = folder["id"], folder.get("name", "")
        inside = self._notes_in(folder_id)
        if len(inside) > spec.MAX_NOTES_IN_DELETED_FOLDER:
            raise AgentError("too_many", f"the folder holds {len(inside)} notes; agents delete "
                             f"folders of at most {spec.MAX_NOTES_IN_DELETED_FOLDER} notes",
                             "tell the user; they can delete it in the app")
        what = (f"delete the folder `{name}`; its {len(inside)} note(s) stay, outside any "
                "folder")
        if ctx.dry:
            self._dry(ctx, what, folder=folder_id, notes=len(inside))
            return
        self._need_online()
        self._admit(1)

        def gone(_id: str) -> bool:
            op = self._simple(
                ctx, None, "folder-delete", what, folder=folder_id, title=name,
                folder_was={"name": name, "color": folder.get("color", ""),
                            "private": bool(folder.get("private_owner"))},
                notes=[n["id"] for n in inside])
            self._tell(i18n.t("agent.status_folder_deleted", name=name))
            ctx.ok({"folder": folder_id, "deleted": True, "op": op,
                    "notes": [n["id"] for n in inside]},
                   f"done: deleted the folder `{name}`; {len(inside)} note(s) are now outside "
                   f"any folder (operation {op}, `memil undo` puts it back)")
            return True

        self._wait("folder-deleted", folder_id, gone, ctx)
        self._client.delete_folder(folder_id, agent=ctx.agent)

    def _undo_folder(self, ctx, entry: dict) -> None:
        win, kind, folder_id = self._win, entry["kind"], entry["folder"]
        number, title = entry["op"], entry.get("title", "")
        self._need_online()
        if kind == "folder-delete":
            was = entry.get("folder_was") or {}
            self._need_place(not was.get("private"), "create shared folders")
            self._admit(1)
            fresh = new_id()        # 지운 폴더의 id 는 다시 쓸 수 없다

            def back(_folder: dict) -> bool:
                ids = [nid for nid in entry.get("notes") or []
                       if nid in win._notes and not win._notes[nid].get("folder_id")
                       and policy.allows(self.scope(win._notes[nid]), policy.WRITE)]
                if ids:
                    win._move_notes_to_folder(ids, fresh, agent=ctx.agent)
                self._tell(i18n.t("agent.status_folder_created", name=title))
                self._record_undo(ctx, entry, f"put back the folder `{title}` with "
                                  f"{len(ids)} note(s), new folder id {fresh[:8]}",
                                  new_folder=fresh)
                return True

            self._wait("folder-created", fresh, back, ctx)
            self._client.create_folder(title, was.get("color") or config.DEFAULT_COLOR,
                                       bool(was.get("private")), folder_id=fresh,
                                       agent=ctx.agent)
            return
        folder = win._folders[folder_id]
        self._need_place(not folder.get("private_owner"), "change shared folders")
        self._admit(1)
        if kind == "folder-new":
            def gone(_id: str) -> bool:
                self._tell(i18n.t("agent.status_folder_deleted", name=title))
                self._record_undo(ctx, entry, f"deleted the created folder `{title}`")
                return True

            self._wait("folder-deleted", folder_id, gone, ctx)
            self._client.delete_folder(folder_id, agent=ctx.agent)
        elif kind == "folder-edit":
            def saved(updated: dict) -> bool:
                self._tell(i18n.t("agent.status_folder_edited", name=updated.get("name", "")))
                self._record_undo(ctx, entry, f"put back the folder `{updated.get('name')}`")
                return True

            self._wait("folder-updated", folder_id, saved, ctx)
            self._client.update_folder(folder_id, agent=ctx.agent,
                                       **(entry.get("values_before") or {}))
        else:
            raise AgentError("not_found", f"operation {number} cannot be undone")

    # ── 공지와 공개 범위 ─────────────────────────────────────────────────

    def _cmd_notice(self, ctx) -> None:
        win = self._win
        note = self._resolve(ctx.args.get("id"), policy.WRITE)
        on = not ctx.args.get("off")
        author = win._notices.get(note["id"])
        me = self._me()
        if not win._notices_ok:
            raise AgentError("old_host", "the sharing PC does not know notices")
        if win._solo or win._note_is_private(note):
            raise AgentError("usage", "only the user sees this note; a notice is a note that "
                             "everyone sees")
        if (author if author else note.get("created_by")) != me:
            raise AgentError("not_allowed", "only the person who wrote the note posts it as a "
                             "notice or takes the notice down", "tell the user")
        if on == bool(author):
            self._nothing(ctx, note, "it is already a notice" if on else "it is not a notice")
            return
        what = "post it as a notice" if on else "take the notice down"
        if ctx.dry:
            self._dry(ctx, f"{what}: {note['id'][:8]}", id=note["id"])
            return
        self._need_online()
        if win._locked_by_other(note["id"]):
            raise AgentError("locked", "someone is editing this note", "retry later")
        self._admit(1)

        def done(_owner) -> bool:
            op = self._simple(ctx, note, "notice", what, on=on)
            self._tell(i18n.t("agent.status_edited", name=win._note_title(note)))
            ctx.ok({"id": note["id"], "changed": True, "notice": on, "op": op},
                   f"done: {what}: {note['id'][:8]} (operation {op})")
            return True

        self._wait("notice", note["id"], done, ctx)
        self._client.set_notice(note["id"], on, agent=ctx.agent)

    def _cmd_privacy(self, ctx) -> None:
        win = self._win
        note = self._resolve(ctx.args.get("id"), policy.WRITE)
        private = ctx.args.get("scope") == "private"
        self._need_confirmed(private)
        self._check_privacy(note, private)
        if private == bool(note.get("private_owner")):
            self._nothing(ctx, note, f"the note is already {ctx.args.get('scope')}")
            return
        what = ("show the note only to the user" if private
                else "show the note to everyone on the share")
        if ctx.dry:
            self._dry(ctx, f"{what}: {note['id'][:8]}", id=note["id"])
            return
        self._need_online()
        self._admit(1)

        def done(_note: dict) -> bool:
            op = self._simple(ctx, note, "privacy", what, private=private,
                              files_before=self._file_marks(note))
            self._tell(i18n.t("agent.status_edited", name=win._note_title(note)))
            data = {"id": note["id"], "changed": True, "op": op,
                    "scope": "private" if private else "shared"}
            text = f"done: {what}: {note['id'][:8]} (operation {op})"
            missed, said = ({}, "") if private else self._missed_mentions(note)
            if missed:
                data["mentions"] = missed
                text += "\n" + said
            ctx.ok(data, text)
            return True

        self._set_privacy(ctx, note, private, done)

    def _check_privacy(self, note: dict, private: bool, *, back: bool = False,
                       before: list | None = None) -> None:
        """이 메모의 공개 범위를 에이전트가 이렇게 바꿔도 되는가. ``back`` 은 에이전트가
        바꾼 것을 되돌리는 중인가, ``before`` 는 그때 모두가 보던 그림과 파일이다."""
        win, me = self._win, self._me()
        if win._solo:
            raise AgentError("usage", "in solo mode only the user sees the notes")
        if win._locked_by_other(note["id"]):
            raise AgentError("locked", "someone is editing this note", "retry later")
        if win._notices.get(note["id"]):
            raise AgentError("notice", "this note is a notice",
                             "take it down first with `memil notice ID --off`")
        if private:
            if note.get("created_by") != me and not note.get("private_owner"):
                raise AgentError("not_allowed", "someone else wrote this note; agents do not "
                                 "take it away from other people", "tell the user")
            return
        folder = win._folders.get(note.get("folder_id") or "") or {}
        if folder.get("private_owner"):
            raise AgentError("usage", "the note is in a folder only the user sees",
                             "move it out first with `memil move ID --folder none`")
        self._need_place(True, "share notes")
        if note.get("private_owner"):
            self._refuse_files(note, before if back else None)

    def _set_privacy(self, ctx, note: dict, private: bool, done) -> None:
        self._wait("updated", note["id"], lambda n: bool(n.get("private_owner")) == private
                   and done(n), ctx)
        self._win._on_card_private_toggled(note["id"], private, agent=ctx.agent)

    # ── 체크 해제 예약 ───────────────────────────────────────────────────

    def _cmd_reset_checks(self, ctx) -> None:
        args, win = ctx.args, self._win
        note = self._resolve(args.get("id"), policy.WRITE)
        resets = win._local.state.check_resets
        before = resets.get(note["id"])
        rule = None
        if args.get("clear"):
            if args.get("when"):
                raise AgentError("usage", "--clear takes no time")
            if before is None:
                self._nothing(ctx, note, "no reset is scheduled")
                return
            what = "clear the checkbox reset"
        else:
            rule = parse_when(args.get("when") or [], win._now(), repeat=args.get("repeat"),
                              days=args.get("days"), by=args.get("by"))
            what = f"untick all checkboxes: {describe_rule(rule)}"
        if ctx.dry:
            self._dry(ctx, f"{what} on {note['id'][:8]}", id=note["id"])
            return
        self._admit(1)
        self._put_check_reset(note["id"], None if rule is None else {
            "rule": rule.to_dict(), "set_at": rm.to_ms(win._now())})
        op = self._simple(ctx, note, "reset", what, reset_before=before)
        self._tell(i18n.t("agent.status_edited", name=win._note_title(note)))
        data = {"id": note["id"], "changed": True, "op": op}
        text = f"done: {what} on {note['id'][:8]} {self._undo_hint(ctx, op)}"
        now = self._check_reset_of(note["id"])
        if now:
            data["check_reset"] = now
            text += f"\nnext: {now['next']}"
        ctx.ok(data, text)

    def _put_check_reset(self, note_id: str, entry: dict | None) -> None:
        resets = self._win._local.state.check_resets
        if entry is None:
            resets.pop(note_id, None)
        else:
            resets[note_id] = entry
        self._win._local.save()
        self._win._refresh_schedule_chips(note_id)

    # ── 복제 ─────────────────────────────────────────────────────────────

    def _cmd_duplicate(self, ctx) -> None:
        win = self._win
        note = self._resolve(ctx.args.get("id"))
        folder_id = note.get("folder_id") if note.get("folder_id") in win._folders else None
        private = bool(note.get("private_owner"))
        visible = not win._solo and not win._note_is_private(note)
        self._need_place(visible, "create shared notes")
        if ctx.dry:
            self._dry(ctx, f"duplicate {note['id'][:8]}", id=note["id"])
            return
        self._need_online()
        self._admit(1)
        fresh = new_id()
        state = win._local.state.get_note_state(note["id"])
        self._start_new(ctx, fresh, {"lines": [], "rule": None,
                                     "copy": win.copy_of_note(note["id"])},
                        {"id": note["id"]})
        self._wait("created", fresh, lambda _note: True, ctx)
        self._client.create_note(
            note.get("color") or config.DEFAULT_COLOR,
            int(state.w or note.get("width") or config.DEFAULT_NOTE_WIDTH),
            int(state.h or note.get("height") or config.DEFAULT_NOTE_HEIGHT), folder_id,
            self._me() if private else None, note_id=fresh, agent=ctx.agent)

    # ── 창 ───────────────────────────────────────────────────────────────

    @staticmethod
    def _pair(raw, name: str) -> tuple[int, int] | None:
        if raw is None:
            return None
        m = _PAIR.match(str(raw))
        if m is None:
            raise AgentError("usage", f"{name} takes two whole numbers, like 200,120")
        return int(m.group(1)), int(m.group(2))

    def _cmd_window(self, ctx) -> None:
        """이 PC 의 화면에서 보이는 모습만 바꾼다. 메모의 내용과 다른 사람의 화면은
        그대로이므로 한도에 세지 않고 되돌리기도 두지 않는다."""
        from ..settings import clamp_transparency
        from ..ui import note_fold as nf
        args, win = ctx.args, self._win
        note = self._resolve(args.get("id"))
        note_id = note["id"]
        widget = win._stickies.get(note_id)
        if widget is None:
            raise AgentError("unavailable", "the note window is not ready yet", "retry")
        action = args.get("action")
        spot, size = self._pair(args.get("move"), "--move"), self._pair(args.get("size"),
                                                                       "--size")
        clear = args.get("transparency")
        if clear is not None and clamp_transparency(clear) != int(clear):
            raise AgentError("usage", "--transparency takes 0 to 80 in steps of 5")
        if ctx.dry:
            self._dry(ctx, f"change the window of {note_id[:8]}", id=note_id)
            return
        if widget.is_editing() and (action or spot or size):
            raise AgentError("busy", "the user is editing this note right now",
                             "wait until they finish, then retry")
        if widget._fold_busy():
            raise AgentError("busy", "the note window is still moving", "retry in a moment")
        hidden = win._local.state.get_note_state(note_id).hidden
        folded = widget.is_folded()
        if action in ("show", "hide"):
            hidden = action == "hide"
            win._set_note_visibility(note_id, not hidden)
        elif action in ("fold", "icon", "unfold"):
            if hidden:
                raise AgentError("usage", "the note is hidden",
                                 f"run `memil window {note_id[:8]} show` first")
            folded = action != "unfold"
            if folded:
                widget.fold(style=nf.FOLD_ICON if action == "icon" else nf.FOLD_SLIP)
            else:
                widget.unfold()
        if spot is not None or size is not None:
            if folded or widget._fold_busy():
                raise AgentError("usage", "the note is folded",
                                 f"run `memil window {note_id[:8]} unfold` first")
            widget.place(spot, size)
        if clear is not None:
            widget.set_opacity(100 - int(clear))
            win._on_opacity_changed(note_id, 100 - int(clear))
        if args.get("wrap"):
            win._on_wrap_toggled(note_id, args["wrap"] == "on")
        if args.get("tally"):
            win._on_tally_toggled(note_id, args["tally"] == "on")
        if args.get("on_top"):
            win._on_top_toggled(note_id, args["on_top"] == "on")
        area = widget.screen().availableGeometry() if widget.screen() else widget.geometry()
        rect = widget._current_open_size()
        at = widget._open_pos if folded else widget.pos()
        data = {
            "id": note_id, "shown": not hidden, "folded": folded,
            "x": at.x(), "y": at.y(), "width": rect.width(), "height": rect.height(),
            "transparency": 100 - widget._opacity, "wrap": bool(widget._wrap_on),
            "tally": bool(widget._tally_on), "on_top": widget.keeps_top(),
            "screen": {"x": area.x(), "y": area.y(), "width": area.width(),
                       "height": area.height()}}
        # 창 조작은 기록하지 않으므로 되돌리기가 없다. 바꾼 것이 있으면 그렇게 알린다.
        changed = bool(action or spot or size or clear is not None or args.get("wrap")
                       or args.get("tally") or args.get("on_top"))
        data["changed"] = changed
        ctx.ok(data, "\n".join(["done: changed the note window (this PC only, no undo)"] * changed + [
            f"window of {note_id[:8]}: {'shown' if data['shown'] else 'hidden'}, "
            f"{'folded' if folded else 'open'}",
            f"position: {data['x']},{data['y']}, size: {data['width']}x{data['height']}",
            f"screen: {area.x()},{area.y()} {area.width()}x{area.height()}",
            f"transparency: {data['transparency']}, wrap: {'on' if data['wrap'] else 'off'}, "
            f"number total: {'on' if data['tally'] else 'off'}, "
            f"on top: {'on' if data['on_top'] else 'off'}"]))

    # ── 되돌리기 ─────────────────────────────────────────────────────────

    def _undoable_arrange(self, entry: dict) -> str:
        """여기의 일을 되돌릴 수 없으면 그 까닭(영문)."""
        kind, win = entry.get("kind"), self._win
        if kind in ("folder-new", "folder-edit"):
            folder = win._folders.get(entry.get("folder", ""))
            if folder is None:
                return "the folder is gone"
            if kind == "folder-new" and self._notes_in(folder["id"]):
                return "the folder holds notes now; it was changed after that"
            if kind == "folder-edit" and any(
                    folder.get(k) != v for k, v in (entry.get("values_after") or {}).items()):
                return "the folder was changed again after that"
        if kind == "notice" and bool(win._notices.get(entry["note"])) != entry.get("on"):
            return "the notice was changed again after that"
        if kind == "privacy" and bool(
                win._notes[entry["note"]].get("private_owner")) != entry.get("private"):
            return "who sees the note was changed again after that"
        return ""

    def _undo_arrange(self, ctx, entry: dict, note: dict, record) -> bool:
        """되돌리기를 시작했으면 True."""
        kind, note_id = entry["kind"], note["id"]
        if kind == "notice":
            on = not entry.get("on")
            self._need_online()
            self._admit(1)

            def done(_owner) -> bool:
                record(f"{'posted' if on else 'took down'} the notice {note_id[:8]}")
                return True

            self._wait("notice", note_id, done, ctx)
            self._client.set_notice(note_id, on, agent=ctx.agent)
            return True
        if kind == "privacy":
            private = not entry.get("private")
            self._check_privacy(note, private, back=True,
                                before=entry.get("files_before") or [])
            self._need_online()
            self._admit(1)

            def moved(_note: dict) -> bool:
                record(f"made {note_id[:8]} {'private' if private else 'shared'} again")
                return True

            self._set_privacy(ctx, note, private, moved)
            return True
        if kind == "reset":
            self._admit(1)
            self._put_check_reset(note_id, entry.get("reset_before"))
            record(f"put back the checkbox reset of {note_id[:8]}")
            return True
        return False
