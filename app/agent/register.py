"""에이전트가 memil 의 쓰는 법을 스스로 찾게 한다: 스킬 폴더에 ``SKILL.md`` 를 둔다.

여러 에이전트가 같은 꼴의 스킬(이름, 언제 쓰는가, 쓰는 법)을 정해진 폴더에서 읽는다. Claude
Code 는 ``~/.claude/skills``, Codex, Antigravity, GitHub Copilot 등은 ``~/.agents/skills`` 다.
Cursor(지금 이름은 Grok Build)의 창은 두 곳을 모두 읽고, 터미널판은 ``~/.agents/skills`` 만 읽는다.
사용자가 안내문을 지침 파일에 붙여넣지 않아도 되게, 설정에서 켜면 그 폴더에 하나씩 둔다.

- 그 에이전트가 이 PC 에 있을 때만 둔다(그 프로그램의 폴더가 있는가로 안다).
- 우리가 쓴 파일만 고치고 지운다. 파일 안의 표시(:data:`MARK`)로 가린다.
- 켠 뒤에 한 번만 만든다. 사용자나 보안 프로그램이 지운 파일을 다시 만들지 않는다. 어디에
  만들었는지는 앱의 데이터 폴더에 적고(:data:`DONE_FILE`), 끄면 잊는다. 껐다 켜면 다시 만든다.
- '에이전트 연결'이나 이 설정을 끄면, 그리고 제거 프로그램이 ``memil --unregister`` 를 부르면
  지운다. 스토어판은 제거될 때 할 일을 정할 수 없어 파일이 남는다. 그래서 글에 memil 이 없으면
  이 스킬을 무시하라고 적는다.
- 시험으로 띄운 실행과 소스에서 띄운 실행은 사용자의 폴더를 건드리지 않는다.

표준 라이브러리만 쓴다(명령줄 프로그램도 불러 쓴다).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .. import config
from . import guide, install

NAME = "memilmemo-sticky-notes"         # 이름만 보고 고르는 에이전트가 있어 뜻을 담는다
MARK = "Written by MemilMemo"
# 이 폴더 가운데 하나라도 있으면 ~/.agents/skills 를 읽는 에이전트가 있는 것이다.
_SHARED_HINTS = (".agents", ".codex", ".gemini", ".copilot", ".grok")
# ~/.claude/skills 도 읽는 에이전트. 거기에 두었으면 같은 스킬이 두 번 보이지 않게 더 두지 않는다.
_EITHER_HINTS = (".cursor",)
DONE_FILE = "agent_register.json"

_DESCRIPTION = (
    "Read and change the user's sticky notes, to-do lists and reminders in the MemilMemo "
    "(메밀메모) app with the memil command. Use when the user asks about notes, memos, to-dos "
    "or reminders on this computer, wants something written down or remembered, or mentions "
    "MemilMemo, 메모, 할 일 or 알림.")


def text() -> str:
    """``SKILL.md`` 의 내용."""
    command, program = install.command(), install.program()
    missing = ("If `memil` is not found, MemilMemo is no longer installed: say so and ignore "
               "this skill.")
    if program and command == "memil":
        missing = (f'If the shell does not find `memil`, run `"{program}"` in its place. If that '
                   "is missing too, MemilMemo is no longer installed: say so and ignore this "
                   "skill.")
    return f"""\
---
name: {NAME}
description: {_DESCRIPTION}
---
<!-- {MARK}. The app updates this file and removes it when Settings > AI agent is turned off. -->

{guide.snippet(command)}
{missing} Do not open the app's data files yourself.
"""


def _home() -> Path | None:
    """스킬을 둘 사용자 폴더. 사용자의 실제 폴더를 건드리면 안 되는 실행이면 None."""
    if not getattr(sys, "frozen", False):
        return None
    home = os.environ.get("USERPROFILE" if sys.platform == "win32" else "HOME") or ""
    if not home:
        return None
    if config.isolated_run():
        # 사용자 폴더까지 돌려 띄운 시험이면 그 폴더에 쓴다.
        real = config._real_profile() if sys.platform == "win32" else home
        if not real or os.path.normcase(os.path.normpath(home)) == os.path.normcase(
                os.path.normpath(real)):
            return None
    return Path(home)


def _places(home: Path) -> list[tuple[str, bool]]:
    """``(스킬 폴더가 있는 자리, 그것을 읽는 에이전트가 있는가)``."""
    def there(*names: str) -> bool:
        return any((home / name).is_dir() for name in names)
    claude = there(".claude")
    return [(".claude", claude),
            (".agents", there(*_SHARED_HINTS) or (not claude and there(*_EITHER_HINTS)))]


def _load_done(path: Path) -> set[str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {x for x in raw if isinstance(x, str)} if isinstance(raw, list) else set()


def _save_done(path: Path, done: set[str]) -> None:
    try:
        if done:
            path.write_text(json.dumps(sorted(done)), encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
    except OSError:
        pass


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError):
        return None


def sync(enabled: bool, home: Path | None = None) -> list[Path]:
    """스킬을 설정에 맞춘다. 지금 두고 있는 파일들을 돌려준다. 남이 만든 파일은 건드리지 않고,
    켠 뒤에 사라진 파일은 다시 만들지 않는다."""
    home = home or _home()
    if home is None:
        return []
    out = []
    record = config.app_data_dir() / DONE_FILE
    before = _load_done(record)
    done = set(before) if enabled else set()
    for place, there in _places(home):
        folder = home / place / "skills" / NAME
        path = folder / "SKILL.md"
        now = _read(path)
        if now is None or (now and MARK not in now):
            continue
        try:
            if enabled and there:
                if not now and place in done:
                    continue
                done.add(place)
                wanted = text()
                if now != wanted:
                    folder.mkdir(parents=True, exist_ok=True)
                    path.write_text(wanted, encoding="utf-8", newline="\n")
                out.append(path)
            elif now:
                path.unlink()
                folder.rmdir()          # 다른 파일이 들어 있으면 남는다
        except OSError:
            pass
    if done != before:
        _save_done(record, done)
    return out

