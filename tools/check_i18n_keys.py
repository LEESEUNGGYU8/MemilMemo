"""i18n 키 정합성 검사.

코드에서 t("...") 로 참조한 모든 키가 app/locales/ko.py(기준 언어)에
존재하는지, 그리고 다른 언어 사전이 ko 와 같은 키 집합을 갖는지 확인한다.
누락 시 0이 아닌 종료 코드를 반환한다(CI/사전 점검용)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIRS = [ROOT / "app", ROOT / "main.py"]

# i18n.t("key") 호출의 첫 인자(문자열 리터럴) 추출.
# 번역은 항상 i18n.t(...) 형태로 호출하므로 그 패턴만 매칭한다. 리터럴 뒤에 `+` 가 오면
# `"hotkey.act_" + action` 처럼 이어 붙여 만드는 키의 머리말이다.
_CALL = re.compile(r"""i18n\.t\(\s*(['"])(?P<key>[^'"]+)\1(?P<joined>\s*\+)?""")
# f"attach.kind_{kind}" 꼴의 머리말.
_FCALL = re.compile(r"""i18n\.t\(\s*[fF](['"])(?P<key>[^'"{]+)\{""")
# 표에 적어 두었다가 나중에 i18n.t 로 넘기는 키("main.size_compact" 등)를 찾는 데 쓴다.
_LITERAL = re.compile(r"""(['"])(?P<key>[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)\1""")


def _sources() -> list[Path]:
    files: list[Path] = []
    for p in SRC_DIRS:
        if p.is_file():
            files.append(p)
        else:
            files += [f for f in p.rglob("*.py")
                      if "__pycache__" not in f.parts and "locales" not in f.parts]
    return files


def used_keys() -> tuple[set[str], set[str], set[str]]:
    """``(i18n.t 에 그대로 넘긴 키, 이어 붙여 만드는 키의 머리말, 코드에 적힌 모든 키 꼴
    리터럴)`` 을 돌려준다."""
    keys: set[str] = set()
    prefixes: set[str] = set()
    literals: set[str] = set()
    for f in _sources():
        text = f.read_text(encoding="utf-8")
        for m in _CALL.finditer(text):
            (prefixes if m.group("joined") else keys).add(m.group("key"))
        for m in _FCALL.finditer(text):
            prefixes.add(m.group("key"))
        for m in _LITERAL.finditer(text):
            literals.add(m.group("key"))
    return keys, prefixes, literals


def dict_keys(lang: str) -> set[str]:
    from importlib import import_module
    mod = import_module(f"app.locales.{lang.lower().replace('-', '_')}")
    return set(mod.STRINGS.keys())


def main() -> int:
    sys.path.insert(0, str(ROOT))
    used, prefixes, literals = used_keys()
    ko = dict_keys("ko")
    from app.i18n import SUPPORTED_LANGUAGES
    others = {lang: dict_keys(lang) for lang in SUPPORTED_LANGUAGES if lang != "ko"}

    problems = 0
    missing_in_ko = sorted(used - ko)
    # 머리말은 그것으로 시작하는 키가 하나라도 있으면 된다.
    missing_in_ko += sorted(p + "…" for p in prefixes
                            if not any(k.startswith(p) for k in ko))
    if missing_in_ko:
        problems += len(missing_in_ko)
        print(f"[코드에서 쓰였으나 ko 사전에 없음] {len(missing_in_ko)}개")
        for k in missing_in_ko:
            print("  -", k)

    for lang, ks in others.items():
        miss = sorted(ko - ks)
        extra = sorted(ks - ko)
        if miss:
            problems += len(miss)
            print(f"[{lang} 사전에 누락(ko 기준)] {len(miss)}개")
            for k in miss:
                print("  -", k)
        if extra:
            print(f"[{lang} 사전에 ko 에 없는 잉여 키] {len(extra)}개")
            for k in extra:
                print("  -", k)

    unused = sorted(k for k in ko - used - literals
                    if not any(k.startswith(p) for p in prefixes))
    if unused:
        print(f"[ko 사전에 있으나 코드에서 안 쓰임] {len(unused)}개 (경고)")
        for k in unused:
            print("  -", k)

    sizes = " / ".join(f"{lang} {len(ks)}" for lang, ks in others.items())
    print(f"\n요약: 코드 사용 키 {len(used)} / ko {len(ko)} / {sizes}")
    if problems:
        print(f"문제 {problems}건")
        return 1
    print("정합성 OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
