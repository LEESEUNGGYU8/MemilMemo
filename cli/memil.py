"""memil: 떠 있는 메밀메모에 요청을 넘기고 답을 보여 주는 명령줄 프로그램.

AI 에이전트가 쓴다. 메모 파일을 직접 열지 않고, 떠 있는 앱에 묻는다. 무엇을 해도 되는지는
앱이 정한다. 화면 프로그램의 라이브러리(Qt)를 싣지 않아 0.1 초 안에 끝난다.

    memil status
    memil guide
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import threading
import time

if not getattr(sys, "frozen", False) and not __package__:
    # 소스에서 ``python cli/memil.py`` 로 부를 때도 저장소의 app 패키지를 찾는다.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import packaging  # noqa: E402
from app.agent import guide, pipe, script, spec  # noqa: E402

CONNECT_TRIES = 100         # 파이프가 바쁠 때 다시 붙어 보는 횟수(0.05 초 간격)
ANSWER_SECONDS = 30.0       # 앱의 답을 기다리는 시간(앱은 8 초 안에 답한다)
BATCH_SECONDS = 3.0         # 묶음은 명령마다 이만큼 더 기다린다
_PNG = b"\x89PNG\r\n\x1a\n"


class Fail(Exception):
    def __init__(self, code: str, message: str, next: str = "") -> None:  # noqa: A002
        super().__init__(message)
        self.code, self.message, self.next = code, message, next


# ── 글자 ────────────────────────────────────────────────────────────────

def _setup_streams() -> None:
    """콘솔 창에는 유니코드로, 파이프와 파일에는 UTF-8 로 쓴다."""
    forced = os.environ.get("MEMIL_ENCODING", "").strip()
    for stream in (sys.stdout, sys.stderr):
        try:
            if forced:
                stream.reconfigure(encoding=forced, errors="backslashreplace", newline="\n")
            elif stream.isatty():
                stream.reconfigure(errors="backslashreplace")
            else:
                stream.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
        except (AttributeError, ValueError, LookupError, OSError):
            pass


def _decode(raw: bytes) -> str:
    """파일이나 표준 입력의 글. UTF-8 을 먼저 보고, 아니면 Windows 의 기본 글자표."""
    for encoding in ("utf-8-sig", "utf-16"):
        if encoding == "utf-16" and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    try:
        return raw.decode("mbcs")
    except (LookupError, UnicodeDecodeError):
        return raw.decode("utf-8", errors="replace")


def _body(args) -> str | None:
    """본문: 인자(한 인자가 한 줄) 또는 --file."""
    words = getattr(args, "text", None) or []
    path = getattr(args, "file", None)
    if path and words:
        raise Fail("usage", "give the text as arguments or with --file, not both")
    if path:
        try:
            if path == "-":
                raw = sys.stdin.buffer.read()
            else:
                with open(path, "rb") as f:
                    raw = f.read()
        except OSError as error:
            raise Fail("usage", f"cannot read {path}: {error.strerror or error}") from None
        return _decode(raw)
    if words:
        return "\n".join(words)
    return None


# ── 앱에 묻기 ───────────────────────────────────────────────────────────

def _connect(name: str):
    last: OSError | None = None
    strange = 0
    for _ in range(CONNECT_TRIES):
        try:
            return pipe.connect(name)
        except FileNotFoundError as error:
            last = error
            break
        except OSError as error:        # 파이프가 바쁘다(231). 잠깐 뒤에 다시.
            last = error
        except pipe.NotMine:
            # 앱이 막 꺼지는 중이면 주인을 물을 수 없다. 보낸 것이 없으므로 다시 붙어 본다.
            strange += 1
            if strange >= 3:
                raise Fail("unavailable", "the pipe with MemilMemo's name does not belong to "
                           "this user's MemilMemo, so nothing was sent",
                           "tell the user; do not retry") from None
        time.sleep(0.05)
    else:
        raise Fail("unavailable", "MemilMemo is busy and did not take the connection; "
                   "nothing was sent", "wait a few seconds and retry") from last
    if pipe.pipe_exists(pipe.app_pipe_name()):
        raise Fail("disabled", "MemilMemo is running, but agent access is turned off",
                   "tell the user to turn it on in Settings > AI agent") from last
    raise Fail("not_running", "MemilMemo is not running",
               "tell the user to start MemilMemo and turn on Settings > AI agent") from last


def ask(request: dict, seconds: float = ANSWER_SECONDS) -> dict:
    """요청 하나를 보내고 답을 받는다."""
    conn = _connect(pipe.agent_pipe_name())
    box: dict = {}

    def work() -> None:
        try:
            conn.write(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")
            data = bytearray()
            while not data.endswith(b"\n"):
                chunk = conn.read(65536)
                if not chunk:
                    break
                data += chunk
            box["data"] = bytes(data)
        except OSError as error:
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise Fail("timeout", "MemilMemo did not answer in time",
                   "check the result with `memil read` or `memil list` before retrying")
    try:
        conn.close()
    except OSError:
        pass
    if "error" in box or not box.get("data"):
        raise Fail("unavailable", "MemilMemo closed before it answered",
                   "run `memil status`; if you were changing something, check it with "
                   "`memil log` or `memil list` before retrying")
    try:
        answer = json.loads(box["data"].decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Fail("failed", "MemilMemo sent an answer that could not be read") from None
    if not isinstance(answer, dict):
        raise Fail("failed", "MemilMemo sent an answer that could not be read")
    return answer


# ── 보여 주기 ───────────────────────────────────────────────────────────

def _write(path: str, raw: bytes, rest: str = "") -> None:
    """파일을 쓴다. 스토어판이 AppData 아래에 새로 만드는 파일은 Windows 가 이 앱만 보는 자리로
    돌려놓는다. 부른 쪽에는 파일이 없는데 썼다고 답하게 되므로, 그런 자리면 지우고 알린다."""
    try:
        with open(path, "wb") as f:
            f.write(raw)
    except OSError as error:
        raise Fail("usage", f"cannot write {path}: {error.strerror or error}{rest}") from None
    if packaging.keeps_to_itself(path):
        try:
            os.remove(path)
        except OSError:
            pass
        raise Fail("usage", f"cannot write {path}: Windows hides files that this edition of "
                   f"MemilMemo makes under AppData from other programs{rest}",
                   "use a folder outside AppData, such as Documents, or the Temp folder")


def _emit(text: str, out_path: str | None) -> None:
    if not text.endswith("\n"):
        text += "\n"
    if out_path:
        _write(out_path, text.encode("utf-8"))
        return
    sys.stdout.write(text)
    sys.stdout.flush()


def _dump(obj: dict, ascii_only: bool) -> str:
    return json.dumps(obj, ensure_ascii=ascii_only, indent=2)


def _show_error(code: str, message: str, next_step: str, extra: dict | None,
                want_json: bool, ascii_only: bool, out_path: str | None) -> int:
    exit_code = spec.exit_code(code)
    if want_json:
        error = {"code": code, "message": message}
        if next_step:
            error["next"] = next_step
        error.update(extra or {})
        try:
            _emit(_dump({"schema": spec.SCHEMA, "ok": False, "exit": exit_code,
                         "error": error}, ascii_only), out_path)
        except Fail:
            pass
    sys.stderr.write(_error_text(code, message, next_step) + "\n")
    sys.stderr.flush()
    return exit_code


def _error_text(code: str, message: str, next_step: str) -> str:
    return f"error: {code}\nmessage: {message}" + (f"\nnext: {next_step}" if next_step else "")


def _request_args(args) -> dict:
    """앱에 보낼 인자. 앱은 이 명령의 작업 폴더를 모르므로 경로는 온전하게 바꾼다."""
    skip = {"cmd", "json", "ascii", "out", "agent", "want_help", "text", "file"}
    out = {key: value for key, value in vars(args).items()
           if key not in skip and value is not None and value is not False}
    if args.cmd == "attach":
        out["paths"] = [os.path.abspath(p) for p in args.paths]
    elif args.cmd == "snapshot":
        out["png"] = _picture_path(args.png)
    elif args.cmd == "batch":
        out["steps"] = _batch_steps(args)
        return out
    body = _body(args)
    if body is not None:
        out["text"] = body
    return out


# ── 묶음 ────────────────────────────────────────────────────────────────

def _batch_steps(args) -> list[dict]:
    """``memil batch`` 가 받은 명령들."""
    text = _body(args)
    if not (text or "").strip():
        raise Fail("usage", "a batch needs commands: one argument per command, or --file PATH",
                   "`--file -` reads them from standard input; see `memil guide batch`")
    try:
        rows = script.split(text)
    except script.ScriptError as error:
        raise Fail("usage", str(error), "nothing was changed") from None
    return _steps(rows)


def _steps(rows: list[tuple[int, list[str]]], *, chat: bool = False) -> list[dict]:
    """앱에 보낼 명령들. 하나라도 틀리면 아무것도 보내지 않는다. ``chat`` 은 MCP 로 받은
    것인가다: 파일을 읽고 쓰는 옵션을 받지 않는다(그 앱에 없는 권한을 주지 않는다)."""
    parser, steps = spec.build_parser(), []
    for line, words in rows:
        name, where = words[0], f"{'command' if chat else 'line'} {line}"
        # MCP 는 명령 하나도 이 길로 온다. 그때는 묶음에 못 넣는 명령(undo)도 된다.
        alone = chat and len(rows) == 1 and name in spec.BY_NAME
        if not alone and (name not in spec.BY_NAME or name in spec.NOT_IN_BATCH):
            near = spec.suggest(name) if name not in spec.BY_NAME else ""
            raise Fail("usage", f"{where}: `{name}` cannot be used in a batch"
                       + (f"; use `{near}`" if near else ""), "nothing was changed")
        try:
            if chat and (inner := _nested(words)):
                raise Fail("usage", f"`{inner}` is a command, not a line of the note; give it its "
                           f'own array: [["{name}", ...], ["{inner}", "@{len(steps) + 1}", ...]]')
            step = parser.parse_args(_apart(words) if chat else words)
            if chat:
                _only_chat(step)
            if step.want_help or step.json or step.ascii or step.out or step.agent:
                raise Fail("usage", "give --json, --ascii, --out and --agent to `memil batch` "
                           "itself")
            if getattr(step, "file", None) == "-":
                raise Fail("usage", "`--file -` cannot be used inside a batch")
            steps.append({"cmd": name, "args": _request_args(step), "line": line})
        except spec.UsageError as error:
            raise Fail("usage", f"{where}: {str(error).strip() or 'wrong arguments'}",
                       "nothing was changed; " + (
                           f"usage: {spec.usage_line(spec.BY_NAME[name], chat=True)}" if chat
                           else f"run `memil help {name}`")) from None
        except Fail as error:
            raise Fail(error.code, f"{where}: {error.message}", "nothing was changed") from None
    return steps


# ── 그림 ────────────────────────────────────────────────────────────────

def _picture_path(path: str) -> str:
    """메모의 그림을 쓸 파일. 그림이 아닌 파일은 덮어쓰지 않는다."""
    path = os.path.abspath(path)
    if not path.lower().endswith(".png"):
        raise Fail("usage", "the picture needs a file name that ends with .png")
    if not os.path.isdir(os.path.dirname(path)):
        raise Fail("usage", f"there is no folder {os.path.dirname(path)}")
    if os.path.lexists(path):
        try:
            with open(path, "rb") as f:
                same = f.read(len(_PNG)) == _PNG
        except OSError:
            same = False
        if not same:
            raise Fail("usage", f"{path} exists and is not a PNG picture",
                       "choose another file name")
    return path


def _save_pictures(steps: list[dict], results: list) -> None:
    """답에 든 그림을 파일로 쓰고, 답에는 파일의 경로만 남긴다."""
    rest = "; the other commands of the batch ran" if len(steps) > 1 else ""
    for step, data in zip(steps, results):
        if step["cmd"] != "snapshot" or not isinstance(data, dict) or not data.get("png"):
            continue
        path = step["args"]["png"]
        try:
            raw = base64.b64decode(data.pop("png"), validate=True)
            if not raw.startswith(_PNG):
                raise ValueError
        except ValueError:
            raise Fail("failed", "MemilMemo sent a picture that could not be read" + rest) from None
        _write(path, raw, rest)
        data["file"] = path


# ── MCP ─────────────────────────────────────────────────────────────────

def _apart(words: list[str]) -> list[str]:
    """``"--line 3"`` 처럼 옵션과 값을 한 글로 붙여 보낸 것을 나눈다. 그 명령의 값을 받는 옵션일
    때만이다. 그대로 두면 거절되거나, 글을 받는 명령에서는 메모에 그 글이 적힌다."""
    args = spec.BY_NAME[words[0]]["args"]
    known = {a["name"] for a in args if a["name"].startswith("--")}
    takes = {a["name"] for a in args if a["name"] in known and not a.get("flag")}
    plain = all(a["name"] != "text" for a in args)      # 글을 받지 않는 명령
    out: list[str] = []
    for word in words:
        name, space, value = word.partition(" ")
        if out and out[-1] in takes:
            out.append(word)                            # 앞 옵션의 값이다
        elif space and name in takes:
            out += [name, value.strip()]
        elif plain and known & set(word.split()):       # "monday 10:00 --repeat"
            out += word.split()
        else:
            out.append(word)
    return out


_ID_LIKE = re.compile(r"@?\d{1,2}|id|[0-9a-f]{8,32}", re.I)


def _nested(words: list[str]) -> str:
    """메모의 줄들 사이에 적은 다른 명령의 이름. ``["new", "# 할 일", "remind", "1", "09:00"]``
    을 그대로 하면 알림은 맞춰지지 않고 메모에 그 글이 적힌다. 이름 뒤에 메모 번호가 올 때만
    명령으로 친다(그 낱말 한 줄은 글일 수 있다)."""
    if words[0] not in ("new", "append", "insert", "write"):
        return ""
    for word, after in zip(words[1:], words[2:], strict=False):
        command = spec.BY_NAME.get(word)
        if command and command["writes"] and _ID_LIKE.fullmatch(after.strip()) and any(
                a["name"] == "id" for a in command["args"]):
            return word
    return ""


def _only_chat(step) -> None:
    """MCP 로 받은 명령에 쓸 수 없는 옵션."""
    if step.want_help or step.json or step.ascii or step.out or step.agent or getattr(
            step, "file", None):
        raise Fail("usage", "--file, --out, --json, --ascii, --agent and --help are not available "
                   "through MCP; give the text as strings")
    for path in getattr(step, "paths", None) or []:
        if not os.path.isabs(path):
            raise Fail("usage", f"`{path}` is not a full path")


def _serve(agent: str) -> int:
    """``memil mcp``: 입력이 닫힐 때까지 명령을 받는다."""
    from app import config
    from app.agent import mcp

    def told(request: dict, seconds: float) -> tuple[mcp.Answer, dict]:
        try:
            answer = ask(request, seconds)
        except Fail as error:
            return mcp.Answer(_error_text(error.code, error.message, error.next), False), {}
        text = str(answer.get("text") or "")
        if answer.get("ok"):
            data = answer.get("data")
            return mcp.Answer(text or "ok"), data if isinstance(data, dict) else {}
        error = answer.get("error") if isinstance(answer.get("error"), dict) else {}
        message = _error_text(str(error.get("code") or "failed"),
                              str(error.get("message") or "the command failed"),
                              str(error.get("next") or ""))
        return mcp.Answer(f"{text}\n{message}" if text else message, False), {}

    def run(commands: list[list[str]], name: str, dry: bool) -> mcp.Answer:
        try:
            steps = _steps(list(enumerate(commands, 1)), chat=True)
        except Fail as error:
            return mcp.Answer(_error_text(error.code, error.message, error.next), False)
        cmd, args = steps[0]["cmd"], steps[0]["args"]
        can_dry = any(a["name"] == "--dry-run" for a in spec.BY_NAME[cmd]["args"])
        if len(steps) > 1 or (dry and not can_dry):
            cmd, args = "batch", {"steps": steps}
        if dry:
            args["dry_run"] = True
        return told({"v": spec.PROTOCOL, "cmd": cmd, "args": args, "agent": name},
                    ANSWER_SECONDS + BATCH_SECONDS * (len(steps) - 1))[0]

    def snapshot(note: str, full: bool, name: str) -> mcp.Answer:
        answer, data = told({"v": spec.PROTOCOL, "cmd": "snapshot", "agent": name,
                             "args": {"id": note, "full": full}}, ANSWER_SECONDS)
        answer.png = str(data.get("png") or "")
        return answer

    mcp.Server(run, snapshot, config.APP_VERSION, agent).serve(sys.stdin.buffer,
                                                              sys.stdout.buffer)
    return spec.EXIT_OK


def main(argv: list[str] | None = None) -> int:
    _setup_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    want_json = "--json" in argv
    ascii_only = "--ascii" in argv
    out_path = None
    try:
        if not argv or argv[0] in ("-h", "--help"):
            _emit(spec.help_text(), None)
            return spec.EXIT_OK
        if argv[0] in ("-V", "--version"):
            from app import config
            _emit(f"memil {config.APP_VERSION} (protocol {spec.PROTOCOL})", None)
            return spec.EXIT_OK
        if argv[0] == "--unregister":
            # 제거 프로그램이 부른다: 앱이 사용자의 PATH 에 넣은 설치 폴더와 에이전트의 스킬
            # 폴더에 둔 파일을 뺀다.
            from app.agent import install, register
            install.sync_path(False)
            register.sync(False)
            return spec.EXIT_OK
        if not argv[0].startswith("-") and argv[0] not in spec.BY_NAME:
            near = spec.suggest(argv[0])
            raise Fail("usage", f"there is no command `{argv[0]}`"
                       + (f"; use `memil {near}`" if near else ""),
                       f"run `memil help {near}`" if near else "run `memil help`")
        try:
            args = spec.build_parser().parse_args(argv)
        except spec.UsageError as error:
            name = argv[0] if argv[0] in spec.BY_NAME else None
            hint = f"run `memil help {name}`" if name else "run `memil help`"
            if name == "batch" and "unrecognized" in str(error):
                hint = "options such as --full go on the commands inside the quotes; " + hint
            raise Fail("usage", str(error).strip() or "wrong arguments", hint) from None
        out_path = args.out
        if args.want_help:
            _emit(spec.help_text(args.cmd), out_path)
            return spec.EXIT_OK
        if args.cmd == "help":
            if args.command and args.command not in spec.BY_NAME:
                near = spec.suggest(args.command)
                raise Fail("usage", f"there is no command `{args.command}`",
                           f"run `memil help {near}`" if near else "run `memil help`")
            _emit(_dump(spec.table(), ascii_only) if want_json
                  else spec.help_text(args.command), out_path)
            return spec.EXIT_OK
        if args.cmd == "guide":
            text = guide.text(args.topic)
            if text is None:
                raise Fail("usage", f"unknown topic `{args.topic}`",
                           "topics: " + ", ".join([*guide.TOPICS, "all"]))
            _emit(_dump({"schema": spec.SCHEMA, "ok": True, "command": "guide",
                         "text": text}, ascii_only) if want_json else text, out_path)
            return spec.EXIT_OK

        if args.cmd == "mcp":
            return _serve(args.agent or os.environ.get("MEMIL_AGENT", ""))

        request_args = _request_args(args)
        steps = request_args.get("steps") or [{"cmd": args.cmd, "args": request_args}]
        agent = args.agent or os.environ.get("MEMIL_AGENT", "") or spec.DEFAULT_AGENT
        answer = ask({"v": spec.PROTOCOL, "cmd": args.cmd, "args": request_args,
                      "agent": agent}, ANSWER_SECONDS + BATCH_SECONDS * (len(steps) - 1))
        if not answer.get("ok"):
            error = answer.get("error") if isinstance(answer.get("error"), dict) else {}
            _save_pictures(steps, error.get("completed") or [])
            if answer.get("text") and not want_json:
                _emit(str(answer["text"]), out_path)        # 멈추기 전까지 한 일
            extra = {k: v for k, v in error.items() if k not in ("code", "message", "next")}
            return _show_error(str(error.get("code") or "failed"),
                               str(error.get("message") or "the command failed"),
                               str(error.get("next") or ""), extra,
                               want_json, ascii_only, out_path)
        data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
        _save_pictures(steps, data.get("results") or [] if args.cmd == "batch" else [data])
        if want_json:
            _emit(_dump({"schema": spec.SCHEMA, "ok": True, "command": args.cmd, **data},
                        ascii_only), out_path)
        else:
            _emit(str(answer.get("text") or "ok"), out_path)
        return spec.EXIT_OK
    except Fail as error:
        return _show_error(error.code, error.message, error.next, None,
                           want_json, ascii_only, out_path)
    except KeyboardInterrupt:
        return spec.EXIT_FAILED
    except BrokenPipeError:
        return spec.EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
