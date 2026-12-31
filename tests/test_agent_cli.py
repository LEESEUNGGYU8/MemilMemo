"""명령줄 프로그램 memil 과 에이전트 통로: 실제 파이프로 처음부터 끝까지."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config, i18n, ipc  # noqa: E402
from app.agent import guide, install, pipe, policy, spec  # noqa: E402
from app.agent.journal import Journal  # noqa: E402
from app.ui import theme, toast  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402
from tests.two_pcs import World  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(sys.platform not in ("win32", "darwin"),
                                reason="Windows 의 파이프나 Mac 의 소켓을 쓴다")


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(StickyNoteWidget, "_edit_if_active", lambda self: None)
    monkeypatch.setattr(toast, "user_is_busy", lambda: False)
    w = World(qapp, tmp_path)
    w.win._settings.agent_enabled = True
    w.win._apply_agent_settings()
    yield w
    w.win._settings.agent_enabled = False
    w.win._apply_agent_settings()
    w.close()


def run(world, *args, stdin: bytes | None = None, env: dict | None = None):
    """memil 을 다른 프로세스로 띄운다. (종료 코드, 표준 출력, 표준 오류)."""
    box = {}

    def work():
        box["done"] = subprocess.run(
            [sys.executable, "-m", "cli.memil", *args], cwd=ROOT, input=stdin,
            capture_output=True, timeout=60, env={**os.environ, **(env or {})})

    thread = threading.Thread(target=work)
    thread.start()
    # 이 프로세스의 창이 요청을 처리해야 하므로 기다리는 동안 이벤트를 돌린다.
    assert world.wait(lambda: not thread.is_alive(), 60)
    thread.join()
    done = box["done"]
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")


def test_the_test_run_never_uses_the_real_pipe_names():
    # 시험은 데이터 폴더를 따로 쓴다. 실제로 쓰는 앱의 통로와 이름이 달라야 한다.
    assert config.isolated_run()
    assert pipe.agent_pipe_name() != pipe.app_pipe_name()
    assert pipe.app_pipe_name() == ipc.ipc_name()
    for name in (pipe.agent_pipe_name(), pipe.app_pipe_name()):
        assert len(name.rsplit("-", 1)[-1]) == 10       # APPDATA 로 만든 꼬리표


def test_status_and_a_todo_note_end_to_end(world):
    code, out, err = run(world, "status")
    assert code == 0 and err == ""
    assert "agent access: read and write" in out and "you are recorded as: agent" in out
    code, out, err = run(world, "new", "# 오늘 할 일", "- [ ] 보고서 제출", "- [ ] 견적 회신",
                         "--remind", "+2h", "--agent", "claude", "--json")
    assert code == 0, err
    data = json.loads(out)
    assert data["schema"] == "memil/1" and data["ok"] and data["command"] == "new"
    assert [line["text"] for line in data["body"]] == [
        "# 오늘 할 일", "- [ ] 보고서 제출", "- [ ] 견적 회신"]
    nid = data["id"]
    assert nid in world.win._local.state.reminders
    code, out, err = run(world, "check", nid[:8], "--match", "보고서", "--agent", "claude")
    assert code == 0 and "2| - [x] 보고서 제출" in out and out.startswith("done: ")
    code, out, err = run(world, "read", nid[:8])
    assert code == 0
    head, _, text = out.partition("---\n")
    assert f"note: {nid}" in head and "todo: 1/2 done" in head
    assert text.splitlines() == ["1| # 오늘 할 일", "2| - [x] 보고서 제출",
                                 "3| - [ ] 견적 회신"]
    marks = world.repo.history_origins()
    assert set(marks.values()) == {"claude"}


def test_errors_exit_codes_and_json(world):
    code, out, err = run(world, "read", "zzzzzzzz")
    assert code == 4 and out == ""
    assert err.splitlines()[0] == "error: not_found"
    assert err.splitlines()[1].startswith("message: ") and err.splitlines()[2].startswith("next: ")
    code, out, err = run(world, "read", "zzzzzzzz", "--json")
    data = json.loads(out)
    assert code == 4 and data == {"schema": "memil/1", "ok": False, "exit": 4,
                                  "error": data["error"]}
    assert data["error"]["code"] == "not_found"
    code, out, err = run(world, "frobnicate")
    assert code == 2 and "error: usage" in err
    code, out, err = run(world, "set", "abcdefgh")
    assert code == 2 and "next: run `memil help set`" in err
    # 줄 번호 명령에 옛 판 번호를 주면 6.
    _c, out, _e = run(world, "new", "하나", "--json")
    note = json.loads(out)
    run(world, "append", note["id"], "둘")
    code, out, err = run(world, "set", note["id"], "--line", "1", "셋",
                         "--if-version", str(note["version"]))
    assert code == 6 and "error: version_changed" in err


def test_body_from_a_file_stdin_and_output_file(world, tmp_path):
    src = tmp_path / "body.md"
    src.write_text("\ufeff# 회의록\n- 안건 하나\n- 안건 둘\n", encoding="utf-8")
    out_file = tmp_path / "out.json"
    code, out, err = run(world, "new", "--file", str(src), "--json", "--out", str(out_file))
    assert code == 0 and out == "", err
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert [line["text"] for line in data["body"]] == ["# 회의록", "- 안건 하나", "- 안건 둘"]
    code, out, err = run(world, "append", data["id"], "--file", "-",
                         stdin="- 안건 셋\n".encode("utf-8"))
    assert code == 0 and "4| - 안건 셋" in out
    # --ascii: 한글 없이도 같은 내용이다.
    code, out, err = run(world, "read", data["id"], "--json", "--ascii")
    assert code == 0 and out.isascii()
    assert json.loads(out)["title"] == "회의록"
    code, out, err = run(world, "new", "글", "--file", str(src))
    assert code == 2 and "not both" in err


def test_agent_name_from_the_environment(world):
    code, out, err = run(world, "new", "이름 시험", "--json", env={"MEMIL_AGENT": "codex  cli"})
    assert code == 0, err
    assert set(world.repo.history_origins().values()) == {"codex cli"}


def test_help_guide_and_version_need_no_app(tmp_path):
    def local(*args):
        done = subprocess.run([sys.executable, "-m", "cli.memil", *args], cwd=ROOT,
                              capture_output=True, timeout=60)
        return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")

    code, out, _err = local()
    assert code == 0 and "memil status" in out and "Exit codes:" in out
    code, out, _err = local("help", "remind")
    assert code == 0 and out.startswith("memil remind ID") and "--repeat" in out
    code, out, _err = local("help", "--json")
    table = json.loads(out)
    assert {c["name"] for c in table["commands"]} == set(spec.BY_NAME)
    assert table["exit_codes"]["7"]["name"] == "needs_user"
    code, out, _err = local("guide")
    assert code == 0 and out == guide.text()
    for topic in guide.TOPICS:
        code, out, _err = local("guide", topic)
        assert code == 0 and out == guide.text(topic)
    assert local("guide", "nothing")[0] == 2
    code, out, _err = local("--version")
    assert code == 0 and config.APP_VERSION in out
    # 앱이 떠 있지 않으면 5.
    code, out, err = local("status")
    assert code == 5 and err.splitlines()[0] == "error: not_running"


def test_turned_off_closes_the_pipe(world):
    assert pipe.pipe_exists(pipe.agent_pipe_name())
    world.win._disconnect_agent()
    assert world.win._settings.agent_enabled is False
    assert world.wait(lambda: not pipe.pipe_exists(pipe.agent_pipe_name()), 3)
    code, _out, err = run(world, "status")
    assert code == 5 and "error: not_running" in err


def test_app_running_but_agent_off_says_so(world, qapp):
    world.win._disconnect_agent()
    receiver = ipc.IpcReceiver(qapp)         # 앱의 평소 통로(시험용 이름)
    assert receiver.listen()
    try:
        code, _out, err = run(world, "status")
        assert code == 5 and err.splitlines()[0] == "error: disabled"
        assert "Settings > AI agent" in err
    finally:
        receiver.stop()


def test_memil_talks_only_to_a_pipe_of_this_user(world, monkeypatch, capsys):
    # 앱이 만든 통로의 주인은 이 사용자다.
    pipe.connect(pipe.agent_pipe_name()).close()
    # 파이프가 아닌 것, 닫힌 것은 확인하지 못하므로 아니라고 답한다.
    assert pipe.owned_by_me(-1) is False
    # 주인이 다르면 아무것도 보내지 않고 그만둔다.
    from cli import memil
    monkeypatch.setattr(pipe, "owned_by_me" if sys.platform == "win32" else "_mine",
                        lambda _target: False)
    asked = []
    monkeypatch.setattr(world.win._agent, "handle",
                        lambda request, reply: asked.append(request))
    assert memil.main(["status"]) == 5
    err = capsys.readouterr().err
    assert err.splitlines()[0] == "error: unavailable" and "does not belong" in err
    world.wait(lambda: False, 0.2)
    assert asked == []


def test_channel_rejects_garbage(world):
    box = {}

    def talk(payload: bytes):
        def work():
            conn = pipe.connect(pipe.agent_pipe_name())
            conn.write(payload)
            data = bytearray()
            while not data.endswith(b"\n"):
                chunk = conn.read(65536)
                if not chunk:
                    break
                data += chunk
            conn.close()
            box["answer"] = json.loads(data.decode("utf-8"))
        thread = threading.Thread(target=work)
        thread.start()
        assert world.wait(lambda: not thread.is_alive(), 15)
        thread.join()
        return box.pop("answer")

    assert talk(b"not json\n")["error"]["code"] == "usage"
    assert talk(b'{"v": 99, "cmd": "status"}\n')["error"]["code"] == "usage"
    assert talk(b'["status"]\n')["error"]["code"] == "usage"
    answer = talk(json.dumps({"v": 1, "cmd": "status", "args": "x"}).encode() + b"\n")
    assert answer["ok"] and answer["data"]["agent"] == "agent"


def test_many_commands_at_once_wait_for_their_turn(world, monkeypatch):
    """명령을 여럿 함께 부르는 에이전트가 있다. 자리보다 많이 와도 모두 답을 받는다."""
    from app.agent import channel
    from cli import memil
    monkeypatch.setattr(channel, "MAX_CLIENTS", 3)
    most, answers = [], []
    real = world.win._agent.handle

    def handle(request, reply):
        most.append(len(world.win._agent_channel._buffers))
        real(request, reply)

    monkeypatch.setattr(world.win._agent, "handle", handle)

    def work():
        for _ in range(3):
            try:
                answers.append(memil.ask({"v": 1, "cmd": "status", "args": {}, "agent": "a"}, 20))
            except memil.Fail as error:
                answers.append({"ok": False, "error": f"{error.code}: {error.message}"})

    threads = [threading.Thread(target=work) for _ in range(12)]
    for thread in threads:
        thread.start()
    assert world.wait(lambda: not any(t.is_alive() for t in threads), 40)
    assert len(answers) == 36 and [a for a in answers if not a["ok"]] == []
    assert max(most) <= 3
    # 끊긴 연결은 자리를 돌려준다.
    assert world.wait(lambda: not world.win._agent_channel._buffers, 5)


def test_a_program_that_only_opens_the_pipe_does_not_hold_a_place(world, monkeypatch):
    """멈춘 프로그램 몇이 자리를 모두 차지하면 다른 명령이 모두 답을 받지 못했다."""
    from app.agent import channel
    from cli import memil
    monkeypatch.setattr(channel, "MAX_CLIENTS", 2)
    monkeypatch.setattr(channel, "SILENT_MS", 300)
    chan = world.win._agent_channel
    box: dict = {}

    def work():
        quiet = [pipe.connect(pipe.agent_pipe_name()) for _ in range(2)]
        try:
            box["answer"] = memil.ask({"v": 1, "cmd": "status", "args": {}, "agent": "a"}, 20)
        finally:
            for conn in quiet:
                conn.close()

    began = time.monotonic()
    thread = threading.Thread(target=work)
    thread.start()
    assert world.wait(lambda: not thread.is_alive(), 15)
    assert box["answer"]["ok"] and time.monotonic() - began < 5
    assert world.wait(lambda: not chan._buffers and not chan._silent, 5)


def test_a_busy_pipe_is_not_reported_as_turned_off(monkeypatch, capsys):
    from cli import memil

    def busy(_name):
        raise OSError(22, "all pipe instances are busy")

    monkeypatch.setattr(pipe, "connect", busy)
    monkeypatch.setattr(memil, "CONNECT_TRIES", 3)
    assert memil.main(["status"]) == spec.EXIT_UNAVAILABLE
    err = capsys.readouterr().err
    assert "busy" in err and "turned off" not in err


def test_an_answer_that_cannot_be_written_is_still_an_answer(world, monkeypatch):
    monkeypatch.setattr(world.win._agent, "_cmd_list",
                        lambda ctx: ctx.ok({"odd": {1, 2}}, "done"))
    code, out, _err = run(world, "list", "--json")
    answer = json.loads(out)
    assert code == spec.EXIT_FAILED and answer["error"]["code"] == "failed"
    assert "could not be sent" in answer["error"]["message"]


def test_the_script_runs_from_any_folder(tmp_path):
    # 소스에서 띄운 앱이 알려 주는 명령은 ``python <저장소>/cli/memil.py`` 다.
    done = subprocess.run([sys.executable, str(ROOT / "cli" / "memil.py"), "--version"],
                          cwd=tmp_path, capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert done.stdout.decode("utf-8").startswith(f"memil {config.APP_VERSION}")
    # 제거 프로그램이 부르는 명령. 시험 실행에서는 사용자의 PATH 를 건드리지 않는다.
    done = subprocess.run([sys.executable, str(ROOT / "cli" / "memil.py"), "--unregister"],
                          cwd=tmp_path, capture_output=True, timeout=60)
    assert done.returncode == 0 and done.stdout == b""


# ── 표준 라이브러리만 쓰는 부분 ──

def test_memil_does_not_load_qt():
    code = ("import sys; import cli.memil; "
            "print(any(m.startswith('PySide6') for m in sys.modules))")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                          timeout=60)
    assert done.stdout.strip() == b"False", done.stderr


def test_every_command_has_a_handler_and_help():
    from app.agent.bridge import AgentBridge
    for command in spec.COMMANDS:
        assert command["summary"] and command["group"] in dict(spec.GROUPS)
        if not command.get("local"):
            handler = "_cmd_" + command["name"].replace("-", "_")
            assert hasattr(AgentBridge, handler), command["name"]
        assert spec.help_text(command["name"]).startswith(f"memil {command['name']}")
        assert f"memil {command['name']}" in guide.text("all")
    for code in spec.ERROR_EXIT.values():
        assert code in spec.EXIT_NAMES
    assert len(spec.COLOR_NAMES) == len(config.COLORS)


def test_the_guide_file_is_what_the_command_prints():
    """``cli/GUIDE.md`` 는 사람이 읽으라고 함께 두는 설명서다. ``memil guide all`` 과 같아야 한다.

    다르면 ``python -m cli.memil guide all --out cli/GUIDE.md`` 로 다시 만든다."""
    text = (ROOT / "cli" / "GUIDE.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert text == guide.text("all")
    # 설명서의 예시는 실제 명령 틀로 읽힌다.
    import re
    import shlex

    from cli import memil
    parser = spec.build_parser()
    seen = steps = 0
    for block in re.findall(r"```\n(.*?)```", guide.text() + guide.text("all"), flags=re.S):
        for line in block.splitlines():
            if not line.startswith("memil "):
                continue
            words = shlex.split(line.split("   #")[0].replace("\\", "/"))[1:]
            args = parser.parse_args(words)
            seen += 1
            if args.cmd == "batch" and args.text:
                steps += len(memil._batch_steps(args))
        if block.startswith("#") and "@1" in block:         # 파일로 주는 묶음
            steps += len(memil._batch_steps(parser.parse_args(["batch", block])))
    assert seen >= 40 and steps >= 10


def test_parser_reads_body_lines_that_start_with_a_dash():
    parser = spec.build_parser()
    args = parser.parse_args(["append", "abcdefgh", "- [ ] 하나", "- 둘", "| a | b |",
                              "# 제목", "--if-version", "3"])
    assert args.text == ["- [ ] 하나", "- 둘", "| a | b |", "# 제목"] and args.if_version == 3
    args = parser.parse_args(["remind", "abcdefgh", "2026-12-24", "09:00", "--for", "all"])
    assert args.when == ["2026-12-24", "09:00"] and args.audience == "all"
    with pytest.raises(spec.UsageError):
        parser.parse_args(["append", "abcdefgh", "--nope"])
    with pytest.raises(spec.UsageError):
        parser.parse_args(["insert", "abcdefgh", "글"])       # --at 이 없다


def test_policy_scope():
    def scope(**kw):
        base = dict(level="write", private=False, solo=False, host_marks=True, shared="none")
        return policy.scope(**{**base, **kw})

    assert scope() == "none" and scope(shared="read") == "read"
    assert scope(shared="write") == "write"
    assert scope(shared="write", level="read") == "read"
    assert scope(private=True) == "write" and scope(private=True, level="read") == "read"
    assert scope(solo=True) == "write"
    # 옛 공유 PC: 표시할 수 없으므로 내 메모도 읽기만, 남과 보는 메모는 다루지 않는다.
    assert scope(private=True, host_marks=False) == "read"
    assert scope(shared="write", host_marks=False) == "none"
    assert scope(shared="bogus") == "none"


def test_limiter_counts_a_window():
    now = [0.0]
    limiter = policy.Limiter(clock=lambda: now[0])
    for _ in range(policy.MAX_CHANGES):
        assert limiter.admit()
        limiter.record()
    assert not limiter.admit() and limiter.paused
    limiter.resume()
    assert limiter.admit() and limiter.counts() == (0, 0)
    for _ in range(policy.MAX_TRASHED):
        limiter.record(1, 1)
    assert not limiter.admit(1, 1)
    limiter.resume()
    limiter.record(5)
    now[0] = policy.WINDOW_SECONDS + 1
    assert limiter.counts() == (0, 0)


def test_journal_keeps_and_trims(tmp_path):
    path = tmp_path / "journal.jsonl"
    journal = Journal(path)
    first = journal.add({"kind": "edit", "note": "a", "before": "옛 글"})
    second = journal.add({"kind": "trash", "note": "b"})
    assert (first, second) == (1, 2)
    journal.update(first, undone=True)
    again = Journal(path)
    assert again.get(1)["undone"] is True and again.get(1)["before"] == "옛 글"
    assert again.last_undoable()["op"] == 2
    assert again.add({"kind": "edit", "note": "c", "before": "x" * (600 * 1024)}) == 3
    assert "before" not in again.get(3) and again.get(3)["trimmed"]
    for _ in range(250):
        again.add({"kind": "move", "note": "d"})
    assert len(Journal(path).recent(1000)) == 200
    path.write_text("깨진 줄\n" + json.dumps({"op": 7, "kind": "edit"}) + "\n", encoding="utf-8")
    assert [e["op"] for e in Journal(path).recent()] == [7]


def test_path_entry_is_added_and_removed_without_touching_the_rest():
    folder = r"C:\Program Files\SyncNotes"
    value = r"C:\Tools;%USERPROFILE%\bin;"
    added = install.with_entry(value, folder, True)
    assert added == r"C:\Tools;%USERPROFILE%\bin;C:\Program Files\SyncNotes"
    assert install.with_entry(added, folder, True) == added
    assert install.with_entry(added, folder.lower() + "\\", True) == added
    assert install.with_entry(added, folder, False) == r"C:\Tools;%USERPROFILE%\bin"
    assert install.with_entry("", folder, True) == folder
    assert install.with_entry(value, folder, False) == value
    # 시험과 소스 실행은 사용자의 PATH 를 건드리지 않는다.
    assert install.manages_path() is False and install.sync_path(True) is False


def test_options_that_can_be_repeated(monkeypatch, tmp_path):
    """--item 을 여러 번, 파일은 온전한 경로로."""
    from cli import memil
    parser = spec.build_parser()
    args = parser.parse_args(["widget-add", "abcdefgh", "vote", "--item", "가", "--item", "나",
                              "--title", "점심"])
    assert args.item == ["가", "나"] and args.kind == "vote" and args.multi is False
    with pytest.raises(spec.UsageError):
        parser.parse_args(["widget-add", "abcdefgh", "없는종류"])
    args = parser.parse_args(["window", "abcdefgh", "show", "--move=-300,40"])
    assert args.action == "show" and args.move == "-300,40"
    sent = []
    monkeypatch.setattr(memil, "ask", lambda request, seconds=0: sent.append(request) or {
        "ok": True, "data": {}, "text": "done"})
    monkeypatch.chdir(tmp_path)
    assert memil.main(["attach", "abcdefgh", "글.txt", "--as", "link"]) == 0
    assert sent[0]["args"] == {"id": "abcdefgh", "paths": [str(tmp_path / "글.txt")],
                               "mode": "link"}
    assert memil.main(["window", "abcdefgh", "--transparency", "0"]) == 0
    assert sent[1]["args"] == {"id": "abcdefgh", "transparency": 0}


def test_new_commands_end_to_end(world, tmp_path):
    made = run(world, "new", "# 송년회", "--json")
    nid = json.loads(made[1])["id"][:8]
    code, out, err = run(world, "widget-add", nid, "vote", "--title", "점심", "--item", "국밥",
                         "--item", "냉면", "--agent", "tester")
    assert code == 0, err
    assert '{widget ' in out and "투표: 점심" in out
    code, out, _err = run(world, "widget", nid)
    assert code == 0 and "- 국밥: 0" in out
    code, out, _err = run(world, "format", nid, "--match", "송년회", "--color", "blue")
    assert code == 0 and "# [송년회]{color=blue}" in out
    (tmp_path / "글.txt").write_text("파일의 글", encoding="utf-8")
    code, out, err = run(world, "attach", nid, str(tmp_path / "글.txt"))
    assert code == 0 and "파일의 글" in out, err
    code, _out, err = run(world, "color", nid, "없는색")
    assert code == 2 and "error: usage" in err
    code, out, _err = run(world, "undo")
    assert code == 0 and "파일의 글" not in out


def test_a_batch_end_to_end(world, tmp_path):
    """한 번 불러 메모, 위젯, 그림까지. 인자, 파일, 표준 입력으로 줄 수 있다."""
    picture = tmp_path / "메모 그림.png"
    code, out, err = run(world, "batch", "new '# 박람회' '- [ ] 부스 예약' --color cream",
                         "widget-add @1 dday --title 박람회 --date 2027-02-10",
                         f'snapshot @1 "{picture}"')
    assert code == 0, err
    assert out.startswith("done: 3 command(s)") and str(picture) in out
    assert picture.read_bytes().startswith(b"\x89PNG")
    nid = max(world.win._notes.values(), key=lambda n: n["updated_at"])["id"]
    assert len(out) < 700 and "iVBOR" not in out        # 그림의 내용이 글로 나가지 않는다

    lines = f'# 두 번째\n\nappend {nid[:8]} "- [ ] 전단 인쇄"\r\ncheck {nid[:8]} --match 전단\n'
    code, out, err = run(world, "batch", "--file", "-", "--json", stdin=lines.encode("utf-8"))
    assert code == 0, err
    data = json.loads(out)
    assert [r["command"] for r in data["results"]] == ["append", "check"]
    assert data["results"][1]["body"][0]["text"] == "- [x] 전단 인쇄"
    (tmp_path / "묶음.txt").write_bytes(b"\xef\xbb\xbf" + f"# 세 번째\n\nappend {nid[:8]} 끝\n"
                                       f"list\ntrash {nid[:8]}\nread {nid[:8]}\n".encode())
    code, out, err = run(world, "batch", "--file", str(tmp_path / "묶음.txt"))
    assert code == 4 and "command 4 (`read`, line 6) failed" in err
    assert "[3] done: moved" in out             # 멈추기 전까지 한 일
    code, _out, err = run(world, "undo")
    assert code == 0 and nid in world.win._notes, err


def test_a_batch_with_a_mistake_is_not_sent(monkeypatch, capsys, tmp_path):
    from cli import memil

    def never(*_a, **_k):
        raise AssertionError("보내면 안 된다")

    monkeypatch.setattr(memil, "ask", never)
    for commands, part in (
            (['new "닫지 않음'], "never closed"), (["new a", "delete @1"], "line 2: `delete` cannot"),
            (["new a", "undo"], "`undo` cannot be used in a batch"), (["append"], "line 1:"),
            (["new a --json"], "to `memil batch` itself"), (["new --file -"], "`--file -` cannot"),
            (["snapshot @1 a.jpg"], "ends with .png"), ([], "a batch needs commands")):
        assert memil.main(["batch", *commands]) == spec.EXIT_USAGE, commands
        assert part in capsys.readouterr().err, commands


def test_pictures_do_not_overwrite_other_files(monkeypatch, capsys, tmp_path):
    from cli import memil
    monkeypatch.chdir(tmp_path)
    png = b"\x89PNG\r\n\x1a\n"
    sent = []

    def answer(request, _seconds=0):
        sent.append(request["args"])
        return {"ok": True, "text": "done", "data": {
            "id": "a", "png": base64.b64encode(png + b"new").decode()}}

    monkeypatch.setattr(memil, "ask", answer)
    (tmp_path / "표.png").write_text("그림이 아니다", encoding="utf-8")
    assert memil.main(["snapshot", "abcdefgh", "표.png"]) == spec.EXIT_USAGE
    assert "is not a PNG picture" in capsys.readouterr().err and not sent
    assert memil.main(["snapshot", "abcdefgh", "없는폴더/a.png"]) == spec.EXIT_USAGE and not sent
    assert memil.main(["snapshot", "abcdefgh", "a.png", "--json"]) == 0
    assert sent[0]["png"] == str(tmp_path / "a.png")
    assert json.loads(capsys.readouterr().out)["file"] == str(tmp_path / "a.png")
    assert (tmp_path / "a.png").read_bytes() == png + b"new"
    assert memil.main(["snapshot", "abcdefgh", "a.png"]) == 0       # 앞서 만든 그림은 바꾼다
    # 앱이 아닌 것이 답해도 그림이 아닌 것은 쓰지 않는다.
    monkeypatch.setattr(memil, "ask", lambda *_a: {"ok": True, "text": "done", "data": {
        "png": base64.b64encode(b"MZ").decode()}})
    assert memil.main(["snapshot", "abcdefgh", "b.png"]) == spec.EXIT_FAILED
    assert not (tmp_path / "b.png").exists()


def test_wrong_command_names_get_a_suggestion(capsys):
    from cli import memil
    for wrong, right in (("delete", "trash"), ("create", "new"), ("serach", "search"),
                         ("folder_new", "folder-new")):
        assert memil.main([wrong, "x"]) == spec.EXIT_USAGE
        assert f"`memil {right}`" in capsys.readouterr().err
    assert memil.main(["zzz"]) == spec.EXIT_USAGE
    assert "run `memil help`" in capsys.readouterr().err
    # 다른 이름으로 적어 둔 것은 진짜 명령이 아니고, 가리키는 명령은 있다.
    for command, others in spec._OTHER_NAMES.items():
        assert command in spec.BY_NAME and not set(others) & set(spec.BY_NAME)
