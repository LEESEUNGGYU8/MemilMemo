"""Claude Desktop 확장 파일(.mcpb): 규격에 맞는 내용과, 적힌 대로 켜면 도구가 답하는가."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config, i18n  # noqa: E402
from app.agent import extension, install, mcp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    yield app
    i18n.set_language("ko")


def opened() -> tuple[zipfile.ZipFile, dict]:
    z = zipfile.ZipFile(io.BytesIO(extension.build()))
    assert z.testzip() is None
    return z, json.loads(z.read("manifest.json").decode("utf-8"))


def test_the_file_follows_the_format():
    """mcpb-manifest-v0.3.schema.json 은 모르는 열쇠를 받지 않는다."""
    z, m = opened()
    assert set(m) == {"manifest_version", "name", "display_name", "version", "description",
                      "author", "icon", "server", "tools", "compatibility"}
    assert m["manifest_version"] == "0.3" and m["version"] == config.APP_VERSION
    assert m["author"] == {"name": "MemilMemo"} and m["display_name"] == "메밀메모"
    assert set(m["server"]) == {"type", "entry_point", "mcp_config"}
    assert m["server"]["type"] == "binary"
    assert set(m["server"]["mcp_config"]) <= {"command", "args", "env"}
    assert m["compatibility"] == {"platforms": [sys.platform]}
    # 적힌 파일이 모두 들어 있고, 그 밖의 것은 없다.
    assert sorted(z.namelist()) == sorted(["manifest.json", m["icon"], m["server"]["entry_point"]])
    icon = QImage.fromData(z.read(m["icon"]))
    assert (icon.width(), icon.height()) == (512, 512) and icon.hasAlphaChannel()
    # 도구의 이름은 실제로 주는 것과 같다.
    assert [t["name"] for t in m["tools"]] == [t["name"] for t in mcp.TOOLS]
    assert len(extension.build()) < 200_000


@pytest.mark.parametrize("lang", ["ko", "en", "ja", "zh-Hans", "zh-Hant", "es"])
def test_the_names_are_in_the_language_of_the_app(lang):
    i18n.set_language(lang)
    try:
        _z, m = opened()
        texts = [m["display_name"], m["description"], *(t["description"] for t in m["tools"])]
        assert m["display_name"] == i18n.t("app.name") and m["display_name"] in m["description"]
        assert all(t and not t.startswith("agent.") for t in texts)
        assert len(set(texts)) == len(texts)
    finally:
        i18n.set_language("ko")


def test_an_installed_app_writes_only_where_memil_is(monkeypatch, tmp_path):
    """설치판의 파일에는 memil 의 자리만 있고 사용자의 폴더나 메모는 없다."""
    exe = str(tmp_path / "Program Files" / "memil.exe")
    monkeypatch.setattr(install, "program", lambda: exe)
    monkeypatch.setattr(config, "isolated_run", lambda: False)
    _z, m = opened()
    assert m["server"]["mcp_config"] == {"command": exe, "args": ["mcp"]}


def test_starting_it_as_written_gives_the_tools():
    start = opened()[1]["server"]["mcp_config"]
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                  "protocolVersion": "2025-06-18", "capabilities": {},
                  "clientInfo": {"name": "local-agent-mode-메밀메모", "version": "1"}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    done = subprocess.run([start["command"], *start["args"]], cwd=ROOT, timeout=60,
                          capture_output=True, env={**os.environ, **start.get("env", {})},
                          input="".join(json.dumps(x) + "\n" for x in lines).encode())
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert done.returncode == 0 and [a["id"] for a in answers] == [1, 2]
    assert [t["name"] for t in answers[1]["result"]["tools"]] == [
        t["name"] for t in opened()[1]["tools"]]
