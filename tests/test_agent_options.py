"""모든 명령을 선택 인자 하나씩만 주어 불러 본다. 인자를 빠뜨린 것이 내부 오류가 되면 안 된다.

값이 맞지 않아 거절하는 것은 괜찮다. 까닭 모를 실패(``failed``)와 답이 없는 것만 잡는다.
"""
# ruff: noqa: F811
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.agent import policy, spec  # noqa: E402
from cli import memil  # noqa: E402
from tests.test_agent_bridge import allow, make, ok, qapp, world  # noqa: E402,F401

VALUES = {
    "--query": "할", "--folder": "업무", "--limit": "3", "--since": "2h", "--lines": "1-2",
    "--color": "blue", "--remind": "18:30", "--if-version": "1", "--at": "2", "--line": "2",
    "--match": "하나", "--old": "하나", "--new": "둘", "--highlight": "yellow", "--size": "14",
    "--repeat": "daily", "--days": "mon,wed", "--lead": "10", "--for": "me", "--title": "제목",
    "--item": "가", "--date": "2027-02-10", "--country": "KR", "--show": "holidays",
    "--day-off": "2027-01-04 창립일", "--chart": "bar", "--labels": "가,나", "--series": "합=1,2",
    "--who": "민수", "--result": "당첨", "--add-item": "라", "--remove-day-off": "2027-01-04",
    "--name": "새 이름", "--move": "40,40", "--transparency": "20", "--wrap": "off",
    "--tally": "on", "--on-top": "on", "--as": "link",
    "--entry": "1", "--by": "weekday",
}
SPECIAL = {("window", "--size"): "320,360", ("remind", "--by"): "last"}


def options():
    for command in spec.COMMANDS:
        if command.get("local") or command["name"] in ("batch", "snapshot"):
            continue
        yield command["name"], None
        for arg in command["args"]:
            if arg["name"].startswith("--") and arg["name"] not in ("--file", "--dry-run", "--full"):
                yield command["name"], arg


GROUPS = {name: [arg for n, arg in options() if n == name] for name, _ in options()}


@pytest.mark.parametrize("name", list(GROUPS))
def test_each_option_alone(world, tmp_path, monkeypatch, name):
    monkeypatch.setattr(policy.Limiter, "admit", lambda *a, **k: True)
    win = world.win
    allow(win)
    opened = []
    monkeypatch.setattr(type(win), "_show_note_window", lambda self, *a: opened.append(a),
                        raising=False)
    folder = ok(world, win, "folder-new", name="업무")["folder"]
    note = make(world, win, "# 할 일\n- [ ] 하나\n- [x] 둘\n셋")["id"]
    widgets = {}
    for kind, args in {"vote": {"title": "제목", "item": ["가", "나", "다"]}, "calendar": {},
                       "dday": {"title": "제목", "date": "2027-02-10"},
                       "graph": {"title": "제목", "chart": "bar", "labels": "가,나", "series": ["합=1,2"]},
                       "ladder": {"who": ["민수", "지우"], "result": ["당첨", "꽝"]}}.items():
        if name == "widget-set":
            widgets[kind] = ok(world, win, "widget-add", id=note, kind=kind,
                               **args)["widget"]["id"]
    file = tmp_path / "자료.txt"
    file.write_text("자료", encoding="utf-8")
    fixed = {"id": note, "text": "새 줄", "query": "하나", "color": "blue", "name": "다른 폴더",
             "folder": folder, "ids": note, "scope": "private", "paths": str(file),
             "entry": str(ok(world, win, "history", id=note)["history"][0]["id"])}
    command = spec.BY_NAME[name]
    for arg in GROUPS[name]:
        kinds = (list(widgets) if name == "widget-set" else
                 ["vote", "order", "dday", "calendar", "graph", "ladder", "omok"]
                 if name == "widget-add" else [None])
        for kind in kinds:
            words = [name]
            for a in command["args"]:
                if a["name"].startswith("--"):
                    if a.get("required") and a is not arg:
                        words += [a["name"], VALUES[a["name"]]]
                elif a["name"] == "kind":
                    words.append(kind)
                elif a["name"] == "widget":
                    if kind:
                        words.append(widgets[kind])
                elif a["name"] in fixed:
                    words.append(fixed[a["name"]])
            if arg is not None:
                words.append(arg["name"])
                if not arg.get("flag"):
                    words.append(SPECIAL.get((name, arg["name"])) or VALUES[arg["name"]])
            for dry in (True, False):
                try:
                    step, = memil._steps([(1, words + ["--dry-run"] * dry)], chat=True)
                except memil.Fail as error:
                    assert error.code == "usage"
                    continue
                replies = []
                win._agent.handle({"v": spec.PROTOCOL, "cmd": step["cmd"], "args": step["args"],
                                   "agent": "claude"}, replies.append)
                assert world.wait(lambda: bool(replies), 12), words
                reply = replies[0]
                assert reply["ok"] or reply["error"]["code"] not in ("failed", "timeout"), (
                    words, reply)
