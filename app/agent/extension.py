"""Claude Desktop 에 끌어다 놓아 설치하는 확장 파일(.mcpb)을 만든다.

MCP 설정 파일을 손으로 고치지 않고 ``memil mcp`` 를 등록하는 길이다. .mcpb 는 ``manifest.json`` 이
든 zip 이다(https://github.com/modelcontextprotocol/mcpb). 프로그램을 담지 않고 이 PC 에 설치된
memil 의 자리만 적으므로, 앱을 새 버전으로 올려도 다시 만들 필요가 없다. 메모의 내용은 들어가지
않는다. 이름과 설명은 앱의 언어로 적는다."""
from __future__ import annotations

import io
import json
import sys
import zipfile

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from .. import config, i18n
from . import install

FILE_NAME = "MemilMemo.mcpb"
_ICON_SIDE = 512                    # 규격이 권하는 크기
# 규격은 entry_point 로 묶음 안의 파일 하나를 적게 한다. 실제로 켜는 것은 mcp_config 의 명령이다.
_ENTRY = "memil.txt"
_ENTRY_TEXT = "This extension starts the memil command installed with MemilMemo.\n"


def manifest() -> dict:
    return {
        "manifest_version": "0.3",
        "name": "memilmemo",
        "display_name": i18n.t("app.name"),
        "version": config.APP_VERSION,
        "description": i18n.t("agent.extension_about"),
        "author": {"name": "MemilMemo"},
        "icon": "icon.png",
        "server": {"type": "binary", "entry_point": _ENTRY, "mcp_config": install.mcp_launch()},
        "tools": [{"name": f"memil_{tool}", "description": i18n.t(f"agent.tool_{tool}")}
                  for tool in ("guide", "look", "change", "snapshot")],
        "compatibility": {"platforms": [sys.platform]},
    }


def _icon() -> bytes:
    image = QImage(str(config.ICON_PATH)).scaled(
        _ICON_SIDE, _ICON_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    image.save(out, "PNG")
    return bytes(out.data())


def build() -> bytes:
    """확장 파일의 내용."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(), ensure_ascii=False, indent=2))
        z.writestr("icon.png", _icon())
        z.writestr(_ENTRY, _ENTRY_TEXT)
    return out.getvalue()
