from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any

from . import config


def now_ms() -> int:
    return int(time.time() * 1000)


def new_id() -> str:
    return uuid.uuid4().hex


# 메모 창의 폭과 높이로 받는 가장 큰 값. 남이 보낸 터무니없는 크기로 창을 만들면 앱이
# 메모를 하나도 띄우지 못한다.
MAX_SIDE = 8000
MAX_FOLDER_NAME = 200
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}\Z")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def valid_id(value: Any) -> bool:
    return isinstance(value, str) and _ID.match(value) is not None


def clean_color(value: Any, default: str = config.DEFAULT_COLOR) -> str:
    return value if isinstance(value, str) and _COLOR.match(value) else default


def clean_side(value: Any, default: int) -> int:
    """창의 폭이나 높이. 수가 아니면 ``default``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if not 1 <= value <= MAX_SIDE:          # NaN 도 여기서 걸린다
        return MAX_SIDE if value > MAX_SIDE else default
    return int(value)


def clean_note(raw: Any) -> dict[str, Any] | None:
    """받은 메모(dict)에서 모양이 틀린 값을 바로잡는다. 없던 값은 채우지 않고, 메모로 볼
    수 없으면 None."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        return None
    note = dict(raw)
    if "color" in note:
        note["color"] = clean_color(note["color"])
    for key, default in (("width", config.DEFAULT_NOTE_WIDTH),
                         ("height", config.DEFAULT_NOTE_HEIGHT)):
        if key in note:
            note[key] = clean_side(note[key], default)
    for key in ("content", "created_by", "updated_by"):
        if key in note and not isinstance(note[key], str):
            note[key] = ""
    for key in ("folder_id", "private_owner"):
        if key in note and not isinstance(note[key], str):
            note[key] = None
    for key in ("version", "created_at", "updated_at"):
        if key in note and (isinstance(note[key], bool) or not isinstance(note[key], int)):
            note[key] = 1 if key == "version" else 0
    return note


def clean_folder(raw: Any) -> dict[str, Any] | None:
    """받은 폴더(dict)에서 모양이 틀린 값을 바로잡는다."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        return None
    folder = dict(raw)
    if "color" in folder:
        folder["color"] = clean_color(folder["color"])
    if "name" in folder:
        name = folder["name"]
        folder["name"] = name[:MAX_FOLDER_NAME] if isinstance(name, str) else ""
    if "private_owner" in folder and not isinstance(folder["private_owner"], str):
        folder["private_owner"] = None
    for key in ("created_at", "updated_at"):
        if key in folder and (isinstance(folder[key], bool) or not isinstance(folder[key], int)):
            folder[key] = 0
    return folder


def clean_all(raw: Any, clean) -> list[dict[str, Any]]:
    found = (clean(item) for item in raw) if isinstance(raw, list) else ()
    return [item for item in found if item is not None]


@dataclass
class Note:
    id: str
    content: str = ""
    color: str = config.DEFAULT_COLOR
    width: int = config.DEFAULT_NOTE_WIDTH
    height: int = config.DEFAULT_NOTE_HEIGHT
    created_by: str = ""
    created_at: int = 0
    updated_by: str = ""
    updated_at: int = 0
    version: int = 1
    deleted: int = 0
    # None이면 '미분류'.
    folder_id: str | None = None
    # None이면 공개 메모, 닉네임이 있으면 그 참가자에게만 보이는 비공개 메모.
    private_owner: str | None = None

    @classmethod
    def new(cls, user: str, color: str | None = None,
            folder_id: str | None = None,
            private_owner: str | None = None) -> "Note":
        t = now_ms()
        return cls(
            id=new_id(),
            color=color or config.DEFAULT_COLOR,
            created_by=user,
            created_at=t,
            updated_by=user,
            updated_at=t,
            folder_id=folder_id,
            private_owner=private_owner,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Note":
        # 모르는 키를 무시해 구버전 서버가 보낸 dict와도 호환된다.
        known = {k: v for k, v in data.items()
                 if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class Folder:
    """폴더는 중첩되지 않는 평면 구조다. ``private_owner`` 가 지정되면
    폴더와 그 안의 모든 메모가 해당 참가자에게만 보인다."""
    id: str
    name: str
    color: str = config.DEFAULT_COLOR
    created_by: str = ""
    created_at: int = 0
    updated_at: int = 0
    private_owner: str | None = None
    deleted: int = 0

    @classmethod
    def new(cls, user: str, name: str,
            color: str | None = None,
            private_owner: str | None = None) -> "Folder":
        t = now_ms()
        return cls(
            id=new_id(),
            name=name or "새 폴더",
            color=color or config.DEFAULT_COLOR,
            created_by=user,
            created_at=t,
            updated_at=t,
            private_owner=private_owner,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Folder":
        known = {k: v for k, v in data.items()
                 if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class HistoryEntry:
    note_id: str
    user: str
    action: str  # 'create' / 'update' / 'delete'
    content_before: str | None
    content_after: str | None
    color_before: str | None
    color_after: str | None
    session_start: int
    session_end: int
    id: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HistoryEntry":
        return cls(**data)


@dataclass
class UserSession:
    nickname: str
    connected_at: int = field(default_factory=now_ms)
