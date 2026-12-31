"""업데이트 내역: 버전마다 바뀐 점(설정 > 정보 > '업데이트 내역' 창).

글은 언어마다 ``ko.py``, ``en.py``, ``ja.py``, ``zh_hans.py``, ``zh_hant.py``, ``es.py`` 의
``TEXT`` 에 적는다. 형식::

    ## 1.1.0
    ### 메인 창
    - 바뀐 점 한 줄

``###`` 묶음 이름은 없어도 된다(그 버전의 줄이 한 묶음). 한국어는 GitHub 릴리스의 패치노트를
바탕으로 한국어 작성 규칙(저장소 CLAUDE.md)에 맞춰 다시 쓴 것이고, 다른 언어는 그것을 옮긴다.

새 버전을 낼 때: ``RELEASES`` 맨 앞에 (버전, 날짜)를 더하고, 모든 언어의 ``TEXT`` 맨 위에 같은
버전을 적는다. ``config.APP_VERSION`` 이 여기 없으면 시험이 실패한다(``tests/test_release_notes.py``).
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

# 새 버전이 앞. 날짜는 GitHub 릴리스를 낸 날(한국 시각).
RELEASES: tuple[tuple[str, str], ...] = (
    ("1.4.0", "2026-12-31"),
    ("1.3.0", "2026-12-17"),
    ("1.2.0", "2026-12-03"),
    ("1.1.0", "2026-11-26"),
    ("1.0.4", "2026-11-24"),
    ("1.0.3", "2026-11-24"),
    ("1.0.2", "2026-11-20"),
    ("1.0.1", "2026-11-19"),
    ("1.0.0", "2026-11-19"),
)

_FALLBACK = ("en", "ko")


@dataclass(frozen=True)
class Section:
    title: str                  # 비어 있으면 묶음 이름 없음
    items: tuple[str, ...]


@dataclass(frozen=True)
class Release:
    version: str
    date: _dt.date
    sections: tuple[Section, ...]


def parse(text: str) -> dict[str, tuple[Section, ...]]:
    """``TEXT`` 를 버전마다 묶음으로 나눈다."""
    out: dict[str, list[Section]] = {}
    version = None
    title, items = "", []

    def flush() -> None:
        if version is not None and items:
            out[version].append(Section(title, tuple(items)))

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            flush()
            version = line[3:].strip()
            out.setdefault(version, [])
            title, items = "", []
        elif line.startswith("### "):
            flush()
            title, items = line[4:].strip(), []
        elif line.startswith("- ") and version is not None:
            items.append(line[2:].strip())
    flush()
    return {v: tuple(s) for v, s in out.items()}


def _text(language: str) -> str:
    # 빌드(PyInstaller)가 모듈을 빠뜨리지 않게 이름을 그대로 적어 불러온다.
    if language == "ko":
        from .ko import TEXT
    elif language == "en":
        from .en import TEXT
    elif language == "ja":
        from .ja import TEXT
    elif language == "zh-Hans":
        from .zh_hans import TEXT
    elif language == "zh-Hant":
        from .zh_hant import TEXT
    elif language == "es":
        from .es import TEXT
    else:
        return ""
    return TEXT


def releases(language: str) -> list[Release]:
    """새 버전부터. 그 언어에 없는 버전은 영어, 그다음 한국어로 채운다."""
    parsed = {lang: parse(_text(lang)) for lang in dict.fromkeys((language, *_FALLBACK))}
    out = []
    for version, day in RELEASES:
        sections = next((p[version] for p in parsed.values() if p.get(version)), ())
        out.append(Release(version, _dt.date.fromisoformat(day), sections))
    return out


__all__ = ["RELEASES", "Release", "Section", "parse", "releases"]
