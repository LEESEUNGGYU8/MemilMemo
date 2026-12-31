"""본문 안의 것을 다루는 명령: 글 서식, 위젯, 파일 첨부.

:class:`~app.agent.bridge.AgentBridge` 가 물려받는다. 위젯은 새로 넣고 설정을 바꾸는 데까지
하고, 투표나 주문처럼 사람을 대신하는 일은 하지 않는다. 파일은 나만 보는 메모에만 넣는다."""
from __future__ import annotations

import os

from .. import i18n
from .. import reminders as rm
from . import edits, markup, policy, widget_view
from .common import AgentError

MAX_WIDGETS = 40            # 공유 PC 의 한도(host_server.MAX_WIDGETS_PER_NOTE)
MAX_ATTACH = 10             # 한 번에 첨부하는 파일 수


class ObjectCommands:
    # ── 글 서식 ──────────────────────────────────────────────────────────

    def _cmd_format(self, ctx) -> None:
        args = ctx.args
        note = self._resolve(args.get("id"), policy.WRITE)
        match, line = args.get("match"), args.get("line")
        if not match and not line:
            raise AgentError("usage", "give --match TEXT, --line N[-M], or both")
        self._check_version(ctx, note, bool(line))
        rows = self._range(line, len(self._lines(note))) if line else None
        style: dict = {key: True for key in ("bold", "italic", "underline", "strike", "plain")
                       if args.get(key)}
        for key, names in (("color", markup.TEXT_COLORS), ("highlight", markup.HIGHLIGHTS)):
            if args.get(key):
                value = str(args[key]).strip()
                style[key] = ("" if value.lower() in ("default", "none")
                              else markup.color_code(value, names))
        if args.get("size"):
            value = str(args["size"]).strip()
            style["size"] = 0.0 if value.lower() == "default" else markup.size_value(value)
        if not style:
            raise AgentError("usage", "say which format to apply",
                             "for example --bold, --color red, --highlight yellow, --size 14")

        def apply(widget) -> dict:
            changed = edits.restyle(widget._text, style, match=match, rows=rows,
                                    every=bool(args.get("all")))
            return {"changed": bool(changed), "changed_lines": changed}

        if ctx.dry and match:
            self._count_matches(note, match, "--match", rows, bool(args.get("all")))
        self._edit(ctx, note, apply, "format text")

    # ── 위젯 보기 ────────────────────────────────────────────────────────

    def _widget_rows(self, note: dict) -> list[tuple[str, dict | None]]:
        """본문에 놓인 차례의 위젯들: (id, 데이터). 데이터를 모르면 None."""
        from .. import widgets
        out = []
        for wid in widgets.ids_in_html(note.get("content") or ""):
            entry = self._win._widget_store.get(wid)
            data = entry[1] if entry is not None and entry[0] == note["id"] else None
            if wid not in [w for w, _d in out]:
                out.append((wid, data if widgets.usable_kind(data or {}) else None))
        return out

    def _find_widget(self, note: dict, ref) -> tuple[str, dict]:
        ref = str(ref or "").strip().lower()
        rows = self._widget_rows(note)
        found = [(w, d) for w, d in rows if ref and w.startswith(ref)]
        if not found:
            raise AgentError("not_found", f"no widget `{ref}` in this note",
                             f"run `memil widget {note['id'][:8]}`")
        if len(found) > 1:
            raise AgentError("ambiguous", f"`{ref}` matches {len(found)} widgets")
        if found[0][1] is None:
            raise AgentError("unavailable", "the contents of this widget are not known here",
                             "the app may be older than the one that made it")
        return found[0]

    def _cmd_widget(self, ctx) -> None:
        note = self._resolve(ctx.args.get("id"))
        rows = self._widget_rows(note)
        if ctx.args.get("widget"):
            rows = [self._find_widget(note, ctx.args["widget"])]
        today = self._win._now().date()
        shown, text = [], [f"note: {note['id']}, widgets: {len(rows)}"]
        for wid, data in rows:
            if data is None:
                shown.append({"id": wid, "kind": None})
                text.append(f"widget {wid[:8]}: contents not known here")
                continue
            info, lines = widget_view.describe(data, today)
            shown.append({"id": wid, **info})
            text.append(f"widget {wid[:8]}: {info['kind']}, made by {info['made_by'] or '?'}")
            text += [f"    {row}" for row in lines]
        if not rows:
            text = [f"note: {note['id']}", "no widgets"]
        data = {"id": note["id"], "widgets": shown}
        trust = self._trust_note(note)
        if trust:
            data["trust"] = trust
            text.insert(1, f"trust: {trust}")
        ctx.ok(data, "\n".join(text))

    # ── 위젯 넣기와 바꾸기 ───────────────────────────────────────────────

    def _spot(self, ctx, note: dict) -> int | None:
        """``--at`` 의 줄 번호. 없으면 None(메모의 끝)."""
        at = ctx.args.get("at")
        self._check_version(ctx, note, at is not None)
        if at is None:
            return None
        count = len(self._lines(note))
        if not 1 <= int(at) <= count + 1:
            raise AgentError("bad_line", f"--at must be within 1..{count + 1}", lines=count)
        return int(at)

    def _cmd_widget_add(self, ctx) -> None:
        from .. import widgets
        win, args = self._win, ctx.args
        note = self._resolve(args.get("id"), policy.WRITE)
        kind = str(args.get("kind") or "")
        at = self._spot(ctx, note)
        data = widget_view.build(kind, args, self._me())
        if widgets.get(kind).is_game and not win._settings.widget_games:
            raise AgentError("not_allowed", "games are turned off in the settings",
                             "tell the user")
        if not win._widgets_ok:
            raise AgentError("old_host", "the sharing PC does not know widgets")
        if sum(1 for nid, _d in win._widget_store.values() if nid == note["id"]) >= MAX_WIDGETS:
            raise AgentError("too_many", f"a note holds at most {MAX_WIDGETS} widgets")
        wid = widgets.new_id()
        info, lines = widget_view.describe(data, win._now().date())

        def apply(widget) -> dict:
            edits.put_widget(widget._text, at, wid)
            widget.set_widget_data(wid, data)
            widget.widgetCreated.emit(widget.note_id, wid, data)
            widget._widget_room.add(wid)
            widget._widget_timer.start()
            return {"changed": True, "widget": {"id": wid, **info}}

        self._edit(ctx, note, apply, f"add a {kind} widget",
                   lambda: {"widget": info, "new_lines": [{"text": t} for t in lines]})

    def _cmd_widget_set(self, ctx) -> None:
        win, args = self._win, ctx.args
        note = self._resolve(args.get("id"), policy.WRITE)
        wid, data = self._find_widget(note, args.get("widget"))
        if win._notices.get(note["id"]) not in (None, self._me()):
            raise AgentError("notice", "this note is a notice; only its author changes it")
        target = widget_view.wanted(data, args)
        ops, after = widget_view.plan(data, target, self._me(), rm.to_ms(win._now()))
        what = f"change the {data['kind']} widget {wid[:8]}"
        info, lines = widget_view.describe(after, win._now().date())
        if not ops:
            ctx.ok({"id": note["id"], "changed": False, "widget": {"id": wid, **info}},
                   "nothing to change")
            return
        if ctx.dry:
            ctx.ok({"id": note["id"], "dry_run": True, "would": what,
                    "widget": {"id": wid, **info}},
                   f"dry run: would {what}\n" + "\n".join(f"    {t}" for t in lines))
            return
        self._need_online()
        self._admit(1)

        def done() -> None:
            op = self._simple(ctx, note, "widget", what, widget=wid,
                              settings_before=widget_view.settings_of(data),
                              settings_after=widget_view.settings_of(after))
            self._tell(i18n.t("agent.status_edited", name=win._note_title(note)))
            ctx.ok({"id": note["id"], "changed": True, "op": op, "widget": {"id": wid, **info}},
                   f"done: {what} (operation {op})\n" + "\n".join(f"    {t}" for t in lines))

        self._send_ops(ctx, wid, ops, widget_view.settings_of(after), done)

    def _send_ops(self, ctx, wid: str, ops: list[dict], goal: dict, done) -> None:
        """위젯의 동작들을 보내고, 설정이 ``goal`` 이 되면 마친다."""
        def changed(data: dict) -> bool:
            if widget_view.settings_of(data) != goal:
                return False
            done()
            return True

        def refused(error: str) -> bool:
            raise widget_view.refusal(error)

        self._wait("widget-error", wid, refused, ctx)
        self._wait("widget", wid, changed, ctx)
        for op in ops:
            self._client.widget_op(wid, op, agent=ctx.agent)

    # ── 파일 첨부 ────────────────────────────────────────────────────────

    def _cmd_attach(self, ctx) -> None:
        from .. import file_insert, media_files
        from .. import file_links as fl
        win, args = self._win, ctx.args
        note = self._resolve(args.get("id"), policy.WRITE)
        at = self._spot(ctx, note)
        if self._scope_name(win._note_is_private(note)) != "private":
            raise AgentError("not_allowed", "agents attach files only to notes that nobody "
                             "else sees", "attach it to a private note; the user can share "
                             "that note in the app")
        paths = [str(p) for p in args.get("paths") or []]
        if len(paths) > MAX_ATTACH:
            raise AgentError("too_many", f"at most {MAX_ATTACH} files per command")
        mode = args.get("mode")
        for path in paths:
            if not fl.is_full_path(path):
                raise AgentError("usage", f"`{path}` is not a full path")
            if not fl.is_unc(path) and not os.path.exists(path):
                # Windows 는 패키지로 설치한 프로그램이 AppData 에 만든 파일을 그 프로그램에게만
                # 보인다. 에이전트가 그런 프로그램이면 자기에게 보이는 파일이 여기서는 없다.
                hidden = "\\appdata\\" in path.lower().replace("/", "\\")
                raise AgentError(
                    "not_found", f"there is no file `{path}`",
                    "if you can see it, the program you run in keeps its AppData files to "
                    "itself; copy the file to another folder, such as Documents, and attach "
                    "that" if hidden else "")
            modes = file_insert.modes_for(file_insert.kind_of_path(path))
            if mode and mode not in modes:
                raise AgentError("usage", f"{os.path.basename(path)} cannot be attached as "
                                 f"{mode}", "it can be: " + ", ".join(modes))
        names = [fl.base_name(p) or p for p in paths]
        used: list[dict] = []

        def apply(widget) -> dict:
            text = widget._text
            started: list[str] = []
            try:
                text.setTextCursor(edits.open_line(text, at))
                for path, name in zip(paths, names):
                    if used:
                        # 파일마다 한 줄씩 차지한다.
                        text.setTextCursor(edits.next_line(text))
                    att, span = text.attach_one(path, mode)
                    if span is None:
                        raise AgentError("failed", f"{name} could not be read, so nothing "
                                         "was attached")
                    used.append({"name": name, "as": att.mode if att else file_insert.M_LINK})
                    if att is not None and att.error:
                        used[-1]["note"] = att.error
                    if att is not None and att.mode in file_insert.MEDIA_MODES:
                        started.append(att.widget)
                        self._media_agents[att.widget] = ctx.agent
            except Exception:
                for wid in started:
                    text.media_cancel(wid)
                    self._media_agents.pop(wid, None)
                raise
            finally:
                text._hide_attach_button()
            return {"changed": True, "attached": used}

        slow = mode in (None, file_insert.M_SLIDES) and any(
            media_files.ext_of(p) in media_files.PPT_EXTS for p in paths)
        what = "attach " + ", ".join(names)
        self._edit(ctx, note, apply, what,
                   lambda: {"new_lines": [{"text": n} for n in names],
                            "needs_powerpoint": bool(slow)}, changes=len(paths))

    # ── 되돌리기 ─────────────────────────────────────────────────────────

    def _undoable_object(self, entry: dict) -> str:
        if entry.get("kind") != "widget":
            return ""
        stored = self._win._widget_store.get(entry.get("widget", ""))
        if stored is None or widget_view.settings_of(stored[1]) != entry.get("settings_after"):
            return "the widget was changed again after that"
        return ""

    def _undo_object(self, ctx, entry: dict, note: dict, record) -> bool:
        if entry["kind"] != "widget":
            return False
        wid, before = entry["widget"], entry["settings_before"]
        data = self._win._widget_store[wid][1]
        ops, _after = widget_view.plan(data, before, self._me(), rm.to_ms(self._win._now()))
        self._need_online()
        self._admit(1)
        self._send_ops(ctx, wid, ops, before,
                       lambda: record(f"put back the settings of the widget {wid[:8]}"))
        return True
