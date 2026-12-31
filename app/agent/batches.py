"""여러 명령을 한 번에: ``memil batch``. 그리고 묶음을 한 번에 되돌리기.

:class:`~app.agent.bridge.AgentBridge` 가 물려받는다. 묶음은 새 권한을 주지 않는다. 단계마다
따로 부른 것과 같은 길을 지나고(권한, 한도, 잠금, 기록), 달라지는 것은 프로그램을 여러 번
띄우지 않는 것과 되돌리기가 하나라는 것뿐이다. 한 단계가 실패하면 거기서 멈춘다. 앞의
단계는 남기고 무엇이 됐는지 알린다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from PySide6.QtCore import QTimer

from . import markup, policy, spec
from .common import AgentError, step_weight

RETRY_MS, RETRIES = 100, 30         # 메모가 바쁘면 잠깐 기다린다(모두 3 초)
_REF = re.compile(r"^@(\d{1,3})$")
_MAKES_FOLDER = ("folder-new", "folder-edit")
_MAKES_WIDGET = ("widget-add", "widget-set")
_CREATES = ("new", "duplicate", "folder-new", "widget-add")     # 시험 삼아 돌릴 때는 생기지 않는다
_NOT_DRY = ("open", "snapshot")


@dataclass
class Step:
    n: int
    line: int
    cmd: str
    args: dict


@dataclass
class Batch:
    """돌고 있는 묶음 하나."""
    number: int = 0                                     # 첫 일의 번호가 묶음의 번호다
    ops: list[int] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)   # 끝난 단계: step, data, text
    notes: dict[str, dict] = field(default_factory=dict)

    def knows(self, note: dict, given, fingerprint) -> bool:
        """이 묶음이 마지막으로 다룬 뒤로 아무도 고치지 않은 메모이고, 에이전트가 읽은 판이
        맞는가. 묶음이 만든 메모는 읽은 적이 없어도 된다."""
        seen = self.notes.get(note["id"])
        if seen is None:
            return False
        if int(note.get("version", 0)) != seen["version"] and fingerprint(note) != seen["print"]:
            return False
        return seen["asked"] if given is None else int(given) == seen["read"]


def _refs(args: dict):
    """인자에 든 ``@N`` 들: (인자 이름, N)."""
    for key in ("id", "ids", "folder", "widget"):
        value = args.get(key)
        for item in value if isinstance(value, list) else [value]:
            m = _REF.match(item) if isinstance(item, str) else None
            if m:
                yield key, int(m.group(1))


def _spans(ops: list[int]) -> str:
    """번호들을 짧게: 41-43, 45."""
    out: list[list[int]] = []
    for op in ops:
        if out and op == out[-1][1] + 1:
            out[-1][1] = op
        else:
            out.append([op, op])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


class BatchCommands:
    # ── 묶음 읽기 ────────────────────────────────────────────────────────

    @staticmethod
    def _batch_steps(raw) -> list[Step]:
        if not isinstance(raw, list) or not raw:
            raise AgentError("usage", "a batch needs commands", "run `memil guide batch`")
        if len(raw) > spec.MAX_BATCH:
            raise AgentError("too_many", f"at most {spec.MAX_BATCH} commands per batch",
                             "split it; nothing was changed")
        steps: list[Step] = []
        for n, item in enumerate(raw, 1):
            item = item if isinstance(item, dict) else {}
            args = item.get("args")
            step = Step(n, int(item.get("line") or n), str(item.get("cmd") or ""),
                        dict(args) if isinstance(args, dict) else {})
            command = spec.BY_NAME.get(step.cmd)
            where = f"command {n} (line {step.line})"
            if command is None or step.cmd in spec.NOT_IN_BATCH:
                raise AgentError("usage", f"{where}: `{step.cmd}` cannot be used in a batch",
                                 "nothing was changed")
            for key, ref in _refs(step.args):
                if not 1 <= ref < n:
                    raise AgentError("usage", f"{where}: @{ref} must name an earlier command",
                                     "nothing was changed; commands are counted from 1")
                source = steps[ref - 1].cmd
                fits = (source in _MAKES_FOLDER if key == "folder"
                        else source in _MAKES_WIDGET if key == "widget"
                        else source == "new" or any(
                            a["name"] == "id" for a in spec.BY_NAME[source]["args"]))
                if not fits:
                    kind = {"folder": "folder", "widget": "widget"}.get(key, "note")
                    raise AgentError("usage", f"{where}: command {ref} (`{source}`) has no "
                                     f"{kind} to refer to", "nothing was changed")
            steps.append(step)
        return steps

    @staticmethod
    def _step_args(step: Step, run: Batch) -> dict:
        """``@N`` 을 그 단계가 다룬 메모, 폴더, 위젯의 id 로 바꾼 인자."""
        def real(key: str, value):
            m = _REF.match(value) if isinstance(value, str) else None
            if m is None:
                return value
            done = run.results[int(m.group(1)) - 1]
            data = done["data"]
            if key == "folder":
                found = data.get("folder")
            elif key == "widget":
                found = (data.get("widget") or {}).get("id")
            else:
                found = data.get("id") or done["args"].get("id")
            if not found:
                raise AgentError("usage", f"{value} has nothing to refer to")
            return found

        args = dict(step.args)
        for key in ("id", "folder", "widget"):
            if key in args:
                args[key] = real(key, args[key])
        if isinstance(args.get("ids"), list):
            args["ids"] = [real("ids", value) for value in args["ids"]]
        return args

    def _cmd_batch(self, ctx) -> None:
        steps = self._batch_steps(ctx.args.get("steps"))
        weights = [step_weight(s.cmd, s.args) for s in steps if spec.BY_NAME[s.cmd]["writes"]]
        changes, trashed = (sum(w[i] for w in weights) for i in (0, 1))
        if trashed > spec.MAX_TRASH_PER_COMMAND:
            raise AgentError("too_many", f"at most {spec.MAX_TRASH_PER_COMMAND} notes per batch "
                             "go to the trash", "nothing was changed; trash only what the user "
                             "asked for")
        if changes > policy.MAX_CHANGES:
            raise AgentError("too_many", f"this batch makes {changes} changes; at most "
                             f"{policy.MAX_CHANGES} are allowed in "
                             f"{policy.WINDOW_SECONDS // 60} minutes", "nothing was changed")
        if changes and not ctx.dry:
            self._need_write_level()
            self._admit(changes, trashed)       # 한도 때문에 하다가 멈추지 않게 먼저 본다
        run = Batch()

        def finish() -> None:
            head = f"done: {len(steps)} command(s)"
            if ctx.dry:
                head = f"dry run: {len(steps)} command(s) checked, nothing was changed"
            elif run.ops:
                head += (f" (operation {run.ops[0]}, `memil undo` reverts it)"
                         if len(run.ops) == 1 else
                         f" (operations {_spans(run.ops)}, `memil undo` takes them back "
                         "together)")
            data = {"batch": run.number, "ops": run.ops, "results": self._batch_data(run)}
            if ctx.dry:
                data["dry_run"] = True
            ctx.ok(data, "\n".join([head, *self._batch_text(run)]))

        def failed(step: Step, error: dict) -> None:
            state = ("nothing was changed" if not run.ops else
                     ("command 1 is done and stays" if step.n == 2
                      else f"commands 1-{step.n - 1} are done and stay")
                     + ", the rest did not run; `memil undo` takes back what is "
                     "done")
            more = {k: v for k, v in error.items() if k not in ("code", "message", "next")}
            ctx.fail(AgentError(
                error["code"], f"command {step.n} (`{step.cmd}`, line {step.line}) failed: "
                f"{error['message']}; {state}", error.get("next", ""),
                **{**more, "failed": step.n, "line": step.line, "batch": run.number,
                   "ops": run.ops, "completed": self._batch_data(run)}),
                "\n".join(self._batch_text(run)))

        self._run_steps(ctx, steps, run, finish, failed)

    @staticmethod
    def _batch_data(run: Batch) -> list[dict]:
        return [{"n": r["step"].n, "line": r["step"].line, "command": r["step"].cmd, **r["data"]}
                for r in run.results]

    @staticmethod
    def _batch_text(run: Batch) -> list[str]:
        return [f"[{r['step'].n}] {r['text']}" for r in run.results]

    # ── 차례로 하기 ──────────────────────────────────────────────────────

    def _run_steps(self, ctx, steps: list[Step], run: Batch, finish, failed) -> None:
        """단계들을 차례로 한다. 앞 단계의 답이 온 뒤에 다음 것을 새 차례에서 시작한다(저장을
        알리는 신호 안에서 다음 수정을 시작하지 않는다)."""
        tries = 0

        def start() -> None:
            """타이머가 부르므로, 여기서 난 오류는 아무도 받지 않는다. 답 없이 끝내지 않는다."""
            try:
                advance()
            except Exception as error:  # noqa: BLE001
                ctx.fail(AgentError(
                    "failed", f"{type(error).__name__}: {error}",
                    "check the result with `memil log` before retrying"))

        def advance() -> None:
            if len(run.results) == len(steps):
                finish()
                return
            step = steps[len(run.results)]
            args: dict = {}

            def answered(answer: dict) -> None:
                nonlocal tries
                if answer.get("ok"):
                    tries = 0
                    self._batch_seen(run, step, args, answer["data"])
                    run.results.append({"step": step, "args": args, "data": answer["data"],
                                        "text": answer["text"]})
                    QTimer.singleShot(0, self, start)
                    return
                error = answer["error"]
                if error["code"] in ("busy", "locked") and tries < RETRIES:
                    tries += 1
                    QTimer.singleShot(RETRY_MS, self, start)
                    return
                failed(step, error)

            sub = type(ctx)(step.cmd, args, ctx.agent, answered)
            sub.batch = run
            try:
                if ctx.dry and self._only_checked(sub, step, steps):
                    return
                args.update(self._step_args(step, run))
            except AgentError as error:
                sub.fail(error)
                return
            except markup.MarkupError as error:
                sub.fail(AgentError(error.code, str(error)))
                return
            if ctx.dry and spec.BY_NAME[step.cmd]["writes"]:
                args["dry_run"] = sub.dry = True
            sub.dry = bool(args.get("dry_run"))
            note = self._win._notes.get(str(args.get("id") or ""))
            if note is None and args.get("id"):
                note = next((n for nid, n in self._win._notes.items()
                             if nid.startswith(str(args["id"]).lower())), None)
            if note is not None and note["id"] not in run.notes:
                run.notes[note["id"]] = {"read": int(note.get("version", 0)), "asked": False,
                                         "version": int(note.get("version", 0)),
                                         "print": self._fingerprint(note)}
            self._run(sub)

        start()

    def _batch_seen(self, run: Batch, step: Step, args: dict, data: dict) -> None:
        """고치는 단계를 마쳤다. 답에 적힌 판까지가 이 묶음이 고친 것이다. 판을 적지 않는
        명령(폴더로 옮기기 등)은 글을 바꾸지 않으므로 글이 같은지로 가린다."""
        note = self._win._notes.get(str(data.get("id") or ""))
        if note is None or "version" not in data or not spec.BY_NAME[step.cmd]["writes"]:
            return
        version = int(data["version"])
        seen = run.notes.setdefault(note["id"], {"read": version, "asked": False})
        seen.update(version=version, print=self._fingerprint(note)
                    if int(note.get("version", 0)) == version else None)
        if step.cmd in ("new", "duplicate") or args.get("if_version") is not None:
            seen["asked"] = True

    def _only_checked(self, sub, step: Step, steps: list[Step]) -> bool:
        """시험 삼아 돌리는 묶음에서, 아직 없는 메모나 폴더에 하는 일은 글만 확인한다."""
        waits = [ref for _key, ref in _refs(step.args) if steps[ref - 1].cmd in _CREATES]
        if step.cmd not in _NOT_DRY and not waits:
            return False
        if step.args.get("text"):
            sub.args.update(step.args)
            self._body(sub)
        what = f"dry run: `{step.cmd}`"
        sub.ok({"dry_run": True, "skipped": True}, what + (
            f" uses what command {waits[0]} makes, so only its form was checked" if waits
            else " was not run"))
        return True

    # ── 묶음 되돌리기 ────────────────────────────────────────────────────

    def _undo_batch(self, ctx, entry: dict) -> bool:
        """묶음으로 한 일이면 모두 되돌리고 True. 하나뿐이면 False(그 하나를 되돌리면 된다)."""
        number = entry.get("batch")
        entries = self.journal.batch(number) if number else []
        if not entries or entries == [entry]:
            return False
        made = {e["note"]: e for e in entries if e["kind"] == "new"}
        gone = {nid for nid in made if nid not in self._win._notes}     # 만들고 이미 지웠다
        left = [e for e in entries if e["kind"] == "restore" and e["note"] not in made]
        self._check_batch_undo(number, entries, made, gone)
        # 만든 메모는 휴지통으로 보내면 그 메모에 한 나머지는 되돌릴 것이 없다. 폴더보다 먼저
        # 보내야 폴더가 빈다.
        plan = [e for e in made.values() if e["note"] not in gone]
        plan += [e for e in entries if e.get("note", "") not in made and e not in left]
        ops = [e["op"] for e in plan]
        skipped = [f"operation {e['op']} is not undone: {self._undoable(e)}" for e in left]
        if ctx.dry:
            rows = [f"    {e['op']} | {e.get('what', '')} | "
                    f"{(e.get('note') or e.get('folder') or '')[:8]}" for e in plan]
            ctx.ok({"dry_run": True, "batch": number, "ops": ops, "would": "undo the batch"},
                   "\n".join([f"dry run: would undo batch {number}:", *rows, *skipped]))
            return True
        if not plan and not gone:
            raise AgentError("not_found", f"nothing in batch {number} can be undone",
                             "; ".join(skipped))
        self._admit(len(plan), sum(1 for e in plan if e["kind"] == "new"))
        run = Batch()

        def settle() -> None:
            """휴지통으로 간 메모에 한 나머지 일도 되돌린 것으로 적는다."""
            for e in entries:
                if e.get("note") in made and (e["note"] in gone
                                              or made[e["note"]].get("undone")):
                    self.journal.update(e["op"], undone=True)

        def finish() -> None:
            settle()
            rows = [f"    {r['text'].removeprefix('done: ')}" for r in run.results]
            ctx.ok({"changed": True, "batch": number, "ops": run.ops,
                    "undid": sorted(e["op"] for e in entries if e.get("undone"))},
                   "\n".join([f"done: took back batch {number}", *rows, *skipped]))

        def failed(step: Step, error: dict) -> None:
            settle()
            done = [r["step"].args["op"] for r in run.results]
            state = (f"operation(s) {_spans(sorted(done))} are undone" if done
                     else "nothing was undone")
            ctx.fail(AgentError(
                error["code"], f"operation {step.args['op']} was not undone: "
                f"{error['message']}; {state}", error.get("next", ""), batch=number,
                undid=done))

        self._run_steps(ctx, [Step(n, n, "undo", {"op": op}) for n, op in enumerate(ops, 1)],
                        run, finish, failed)
        return True

    def _check_batch_undo(self, number: int, entries: list[dict], made: dict,
                          gone: set) -> None:
        """시작하기 전에 본다: 묶음을 마친 뒤로 누가 고친 것이 있으면 하나도 되돌리지 않는다.
        같은 것을 여러 번 고쳤으면 마지막 것만 견준다."""
        seen, trashed = set(), set()
        for e in entries:
            text = e["kind"] in ("edit", "new")
            if e["kind"] == "trash":
                trashed.add(e["note"])      # 되살린 뒤에 그 메모의 나머지를 견준다
            elif e.get("note") in trashed:
                continue
            if (e.get("folder") or e["kind"] == "restore" or e["note"] in gone
                    or (e["note"] in made and not text)):
                continue
            key = (e["note"], "text" if text else e["kind"], e.get("widget"))
            if key in seen:
                continue
            seen.add(key)
            why = self._undoable(e)
            if why:
                raise AgentError(
                    "changed_since", f"batch {number} cannot be undone as a whole: operation "
                    f"{e['op']}: {why}", "undo single operations with `memil undo OP`; "
                    "`memil log` lists them")
            if text and e["note"] in made:
                # 만든 뒤에 이 묶음이 더 고친 것까지가 만든 것이다.
                self.journal.update(made[e["note"]]["op"], version_after=e.get("version_after"),
                                    text_after=e.get("text_after"))
