"""에이전트에 자동 등록(스킬 파일)과 사용자의 지침, 스토어판이 숨기는 파일."""
# ruff: noqa: F811
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app import config, packaging  # noqa: E402
from app.agent import bridge as bridge_module  # noqa: E402
from app.agent import install, register  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from tests.test_agent_bridge import allow, ask, make, ok, qapp, world  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _forget():
    """어디에 만들었는지 적어 둔 것이 다음 시험으로 넘어가지 않게 한다."""
    record = config.app_data_dir() / register.DONE_FILE
    record.unlink(missing_ok=True)
    yield record
    record.unlink(missing_ok=True)


def skill(home, where):
    return home / where / "skills" / register.NAME / "SKILL.md"


# ── 스킬 파일 ──

def test_only_agents_on_this_pc_get_the_skill(tmp_path):
    assert register.sync(True, tmp_path) == [] and list(tmp_path.iterdir()) == []
    (tmp_path / ".claude").mkdir()
    assert register.sync(True, tmp_path) == [skill(tmp_path, ".claude")]
    assert not (tmp_path / ".agents").exists()
    (tmp_path / ".codex").mkdir()
    assert register.sync(True, tmp_path) == [skill(tmp_path, ".claude"), skill(tmp_path, ".agents")]
    text = skill(tmp_path, ".claude").read_text(encoding="utf-8")
    head = text.split("---")[1]
    assert text.startswith("---\n") and f"name: {register.NAME}\n" in head
    assert "description: " in head and len(head) < 700 and ": " not in head.split(
        "description: ")[1]                         # 따옴표 없이 적은 YAML 이 깨지지 않는다
    assert " status" in text and " guide" in text and register.MARK in text
    # 끄면 지운다. 다른 스킬과 폴더는 그대로 있다.
    other = tmp_path / ".claude" / "skills" / "mine" / "SKILL.md"
    other.parent.mkdir()
    other.write_text("내 스킬", encoding="utf-8")
    assert register.sync(False, tmp_path) == []
    assert not skill(tmp_path, ".claude").parent.exists()
    assert not skill(tmp_path, ".agents").parent.exists() and other.exists()


def test_a_file_the_user_deleted_is_not_made_again(tmp_path, _forget):
    (tmp_path / ".claude").mkdir()
    register.sync(True, tmp_path)
    ours = skill(tmp_path, ".claude")
    ours.unlink()
    for _start in range(3):                 # 앱을 다시 켜거나 설정을 저장해도
        assert register.sync(True, tmp_path) == [] and not ours.exists()
    # 나중에 설치한 에이전트에는 만들고, 만든 것이 옛 글이면 새로 쓴다.
    (tmp_path / ".codex").mkdir()
    shared = skill(tmp_path, ".agents")
    assert register.sync(True, tmp_path) == [shared]
    shared.write_text(f"<!-- {register.MARK} -->\nold", encoding="utf-8")
    register.sync(True, tmp_path)
    assert shared.read_text(encoding="utf-8") == register.text() and not ours.exists()
    # 껐다가 켜면 모두 다시 만든다.
    register.sync(False, tmp_path)
    assert not _forget.exists() and not shared.exists()
    assert register.sync(True, tmp_path) == [ours, shared]
    # 적어 둔 것이 깨졌어도 하던 일을 한다.
    _forget.write_text("{broken", encoding="utf-8")
    assert register.sync(True, tmp_path) == [ours, shared]


def test_an_agent_that_reads_both_places_gets_one_file(tmp_path):
    """Cursor 의 창은 두 곳을 모두 읽고, 터미널판은 ~/.agents/skills 만 읽는다."""
    only = tmp_path / "cursor"
    (only / ".cursor").mkdir(parents=True)
    assert register.sync(True, only) == [skill(only, ".agents")]
    register.sync(False, only)
    both = tmp_path / "both"
    for name in (".claude", ".cursor"):
        (both / name).mkdir(parents=True)
    assert register.sync(True, both) == [skill(both, ".claude")]
    (both / ".grok").mkdir()
    assert register.sync(True, both) == [skill(both, ".claude"), skill(both, ".agents")]


def test_a_file_someone_else_wrote_is_left_alone(tmp_path):
    path = skill(tmp_path, ".claude")
    path.parent.mkdir(parents=True)
    for content in (b"my own skill", b"\xff\xfe\x00broken"):
        path.write_bytes(content)
        assert register.sync(True, tmp_path) == [] and register.sync(False, tmp_path) == []
        assert path.read_bytes() == content
    # 우리 파일이 옛 글이면 새로 쓴다. 곁에 둔 다른 파일은 지우지 않는다.
    path.write_text(f"<!-- {register.MARK} -->\nold", encoding="utf-8")
    beside = path.parent / "notes.txt"
    beside.write_text("x", encoding="utf-8")
    register.sync(True, tmp_path)
    assert path.read_text(encoding="utf-8") == register.text()
    register.sync(False, tmp_path)
    assert not path.exists() and beside.exists()


def test_a_test_run_never_writes_to_the_real_home(tmp_path, monkeypatch):
    assert register._home() is None                     # 소스에서 띄운 실행
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert register._home() is None                     # APPDATA 만 돌린 실행
    if sys.platform == "win32":
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
        assert register._home() == tmp_path


def test_the_app_registers_and_takes_it_back(world, tmp_path, monkeypatch):
    (tmp_path / "home" / ".claude").mkdir(parents=True)
    home = tmp_path / "home"
    monkeypatch.setattr(register, "_home", lambda: home)
    win = world.win
    win._settings.agent_enabled = True
    win._apply_agent_settings()
    assert not skill(home, ".claude").exists()          # 스위치를 켜야 둔다
    win._settings.agent_register = True
    win._apply_agent_settings()
    assert skill(home, ".claude").exists()
    win._disconnect_agent()
    assert not skill(home, ".claude").exists()


def test_everything_is_off_until_the_user_turns_it_on(world, tmp_path, monkeypatch):
    """새로 설치했을 때도, 이 설정이 없던 버전에서 올라왔을 때도 꺼진 채 시작하고, 그동안
    사용자의 폴더에도 PATH 에도 손대지 않는다."""
    old = tmp_path / "settings.json"
    old.write_text('{"language": "ko", "new_note_private": true}', encoding="utf-8")
    for s in (AppSettings(), AppSettings.load(tmp_path / "none.json"), AppSettings.load(old)):
        assert s.agent_enabled is False and s.agent_register is False
        assert s.agent_shared == "none" and s.agent_notes == ""
    home = tmp_path / "home"
    for name in (".claude", ".codex"):
        (home / name).mkdir(parents=True)
    asked = []
    monkeypatch.setattr(register, "_home", lambda: home)
    monkeypatch.setattr(install, "sync_path", asked.append)
    win = world.win
    win._settings.agent_enabled = AppSettings().agent_enabled       # 시험 틀이 켜 둔 것을 되돌린다
    assert win._settings.agent_register is False
    win._apply_agent_settings()
    assert win._agent_channel is None and asked == [False]
    assert sorted(p.name for p in home.rglob("*")) == [".claude", ".codex"]


# ── 사용자의 지침 ──

def test_instructions_reach_the_agent_once(world, monkeypatch):
    win = world.win
    allow(win)
    assert "instructions" not in ask(world, win, "list")["data"]
    assert ok(world, win, "status")["instructions"] == ""
    win._settings.agent_notes = "짧게 작성하세요.\n요일도 표시하세요."
    # status 를 부르지 않고 시작한 에이전트에게는 첫 답에 붙인다. 두 번 붙이지 않는다.
    first = ask(world, win, "list")
    assert first["data"]["instructions"] == win._settings.agent_notes
    assert first["text"].endswith(
        "the user's instructions for you (Settings > AI agent):\n  짧게 작성하세요.\n  요일도 표시하세요.")
    assert "instructions" not in ask(world, win, "list")["data"]
    assert "instructions" not in make(world, win, "# 메모")
    # status 는 늘 알린다.
    assert "  요일도 표시하세요." in ask(world, win, "status")["text"]
    # 지침이 바뀌거나 한동안 말이 없었으면 다시 알린다.
    win._settings.agent_notes = "새 지침"
    assert ask(world, win, "list")["data"]["instructions"] == "새 지침"
    assert "instructions" not in ask(world, win, "list")["data"]
    monkeypatch.setattr(bridge_module, "TELL_AGAIN_SECONDS", 0)
    assert ask(world, win, "list")["data"]["instructions"] == "새 지침"


def test_a_broken_settings_file_does_not_matter(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"agent_notes": ["x"], "agent_register": "yes"}', encoding="utf-8")
    s = AppSettings.load(path)
    assert s.agent_notes == "" and s.agent_register is False


# ── 스토어판이 숨기는 파일 ──

@pytest.mark.skipif(sys.platform != "win32", reason="MSIX 는 Windows 의 것이다")
def test_files_the_store_edition_hides(monkeypatch, tmp_path):
    hidden = (r"C:\Users\x\AppData\Local\Packages\MemilMemo.Test_abc123\LocalCache\Local\a"
              r"\note.png")
    monkeypatch.setattr(packaging.os.path, "realpath", lambda _p: hidden)
    monkeypatch.setattr(packaging, "package_full_name", lambda: "")
    assert not packaging.keeps_to_itself("x")                   # 설치판
    monkeypatch.setattr(packaging, "package_full_name", lambda: "Other.App_1.0.0.0_x64__zz")
    assert not packaging.keeps_to_itself("x")                   # 부른 쪽 패키지의 자리다
    monkeypatch.setattr(packaging, "package_full_name", lambda: "MemilMemo.Test_1.0.0.0_x64__zz")
    assert packaging.keeps_to_itself("x")

    from cli import memil
    path = tmp_path / "out.txt"
    with pytest.raises(memil.Fail) as caught:
        memil._write(str(path), b"x")
    assert "AppData" in caught.value.message and "Documents" in caught.value.next
    assert not path.exists()                                    # 남기지 않는다
