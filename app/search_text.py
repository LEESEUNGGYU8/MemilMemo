"""메모 찾기의 글 맞추기. 메인 창, 어디서나 찾기, 휴지통이 함께 쓴다(Qt 없음).

- 접기(``fold``): 찾는 말과 글을 같은 모양으로 맞춘다. 전각·반각과 호환 글자(NFKC),
  대소문자(casefold), 히라가나와 가타카나, 라틴 글자의 악센트(café = cafe)를 가리지
  않는다. 스페인어 ñ 와 일본어 탁점(パ, ガ)은 다른 글자로 둔다. 한글 자음만 쓴 글자
  (ㅋㅋ, ㅎㄱㄷ)는 NFKC 로 바꾸지 않는다(첫소리 찾기에 쓴다). 화면 글은 건드리지 않는다.
- 찾는 말은 빈칸으로 나눈다. 나눈 말이 모두 있어야 맞는다(AND).
- ``*`` 는 한 줄 안의 아무 글자들, ``?`` 는 아무 글자 하나다. 같은 말이 글 그대로
  있어도 맞는다('왜?' 는 '왜?' 를 찾는다). 기호만으로 된 말은 글 그대로 찾는다.
- 한글 자음만 쓴 말(ㅎㄱㄷ)은 이름 쪽(제목, 폴더, 태그, @이름)의 첫소리로도 찾는다.
- 입력기가 조합 중인 마지막 글자(``open_tail``)는 자모 단위로 맞춘다. '안' 은 '안',
  '않', '아니' 를, '오' 는 '와', '왜' 를 찾는다(다음 키에 될 수 있는 글자).
- 영문 자판으로 친 한글(dkssud → 안녕)은 ``hangul_from_keys`` 로 바꾼다. 부르는 쪽이
  결과가 없을 때만 두 번째로 쓴다.
- 앱 언어가 중국어일 때만 영문 소문자로 된 말을 이름 쪽의 병음 첫 글자로도 찾는다
  (zg → 中国). 한자를 쓰는 한국어, 일본어 화면에서는 하지 않는다.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable

# ── 접기 ──

_NOT_COMPAT_JAMO = re.compile(r"[^\u3131-\u318e]+")
_LATIN_MARKS = re.compile(r"([a-z])([\u0300-\u036f]+)")
_TILDE = "\u0303"
# 히라가나 → 가타카나(ぁ..ゖ, ゝ, ゞ).
_KANA = {c: c + 0x60 for c in range(0x3041, 0x3097)}
_KANA.update({0x309D: 0x30FD, 0x309E: 0x30FE})


def _strip_latin_mark(m: re.Match) -> str:
    base, marks = m.group(1), m.group(2)
    if base == "n" and _TILDE in marks:
        return "n" + _TILDE           # ñ 는 n 이 아니다
    return base


def fold(text: str) -> str:
    """찾기용 사본. 줄 나눔(\\n)은 그대로 둔다."""
    if not text:
        return ""
    if text.isascii():
        return text.casefold()
    s = _NOT_COMPAT_JAMO.sub(lambda m: unicodedata.normalize("NFKC", m.group()), text)
    s = unicodedata.normalize("NFD", s.casefold())
    s = _LATIN_MARKS.sub(_strip_latin_mark, s)
    return unicodedata.normalize("NFC", s).translate(_KANA)


# ── 한글 ──

_S_BASE, _S_END = 0xAC00, 0xD7A3
_N_MEDIAL, _N_FINAL = 21, 28
_PER_INITIAL = _N_MEDIAL * _N_FINAL   # 588

# 첫소리(19), 가운뎃소리(21), 끝소리(28, 0 은 없음)를 호환 자모로.
_INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_MEDIALS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_FINALS = ("", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ",
           "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ")
_INITIAL_SET = frozenset(_INITIALS)

# 두 자모가 하나가 되는 것(두벌식).
_VOWEL_PAIRS = {("ㅗ", "ㅏ"): "ㅘ", ("ㅗ", "ㅐ"): "ㅙ", ("ㅗ", "ㅣ"): "ㅚ",
                ("ㅜ", "ㅓ"): "ㅝ", ("ㅜ", "ㅔ"): "ㅞ", ("ㅜ", "ㅣ"): "ㅟ", ("ㅡ", "ㅣ"): "ㅢ"}
_FINAL_PAIRS = {("ㄱ", "ㅅ"): "ㄳ", ("ㄴ", "ㅈ"): "ㄵ", ("ㄴ", "ㅎ"): "ㄶ", ("ㄹ", "ㄱ"): "ㄺ",
                ("ㄹ", "ㅁ"): "ㄻ", ("ㄹ", "ㅂ"): "ㄼ", ("ㄹ", "ㅅ"): "ㄽ", ("ㄹ", "ㅌ"): "ㄾ",
                ("ㄹ", "ㅍ"): "ㄿ", ("ㄹ", "ㅎ"): "ㅀ", ("ㅂ", "ㅅ"): "ㅄ"}
_FINAL_SPLIT = {v: k for k, v in _FINAL_PAIRS.items()}
_VOWEL_GROW: dict[str, list[str]] = {}
for (_a, _b), _v in _VOWEL_PAIRS.items():
    _VOWEL_GROW.setdefault(_a, []).append(_v)
_FINAL_GROW: dict[str, list[str]] = {}
for (_a, _b), _v in _FINAL_PAIRS.items():
    _FINAL_GROW.setdefault(_a, []).append(_v)


def _split(ch: str) -> tuple[int, int, int] | None:
    """완성형 한 글자를 (첫, 가운데, 끝) 번호로. 완성형이 아니면 None."""
    code = ord(ch) - _S_BASE
    if not 0 <= code <= _S_END - _S_BASE:
        return None
    return code // _PER_INITIAL, (code % _PER_INITIAL) // _N_FINAL, code % _N_FINAL


def _join(i: int, m: int, f: int = 0) -> str:
    return chr(_S_BASE + i * _PER_INITIAL + m * _N_FINAL + f)


def initials(text: str) -> str:
    """완성형 한글은 첫소리 자모로, 나머지는 그대로('홍길동 A' → 'ㅎㄱㄷ A')."""
    out = []
    for ch in text:
        parts = _split(ch)
        out.append(_INITIALS[parts[0]] if parts else ch)
    return "".join(out)


def _is_hangul(ch: str) -> bool:
    o = ord(ch)
    return (_S_BASE <= o <= _S_END or 0x3131 <= o <= 0x318E or 0x1100 <= o <= 0x11FF
            or 0xA960 <= o <= 0xA97F or 0xD7B0 <= o <= 0xD7FF)


def has_hangul(text: str) -> bool:
    return any(_is_hangul(ch) for ch in text or "")


def _syllables(i: int, medials: Iterable[int] | None = None,
               finals: Iterable[int] | None = None) -> str:
    """첫소리 ``i`` 의 글자 묶음을 정규식 글자 모음 안쪽으로."""
    if medials is None:
        lo = _join(i, 0)
        return f"{lo}-{chr(ord(lo) + _PER_INITIAL - 1)}"
    parts = []
    for m in medials:
        if finals is None:
            lo = _join(i, m)
            parts.append(f"{lo}-{chr(ord(lo) + _N_FINAL - 1)}")
        else:
            parts.extend(_join(i, m, f) for f in finals)
    return "".join(parts)


def _open_syllable(ch: str) -> str:
    """조합 중인 글자 ``ch`` 가 다음 키에 될 수 있는 모든 모양의 정규식."""
    if ch in _INITIAL_SET:
        # 자음 하나: 그 자음으로 시작하는 글자 또는 자음 그대로.
        return f"(?:[{_syllables(_INITIALS.index(ch))}]|{re.escape(ch)})"
    parts = _split(ch)
    if parts is None:
        return re.escape(ch)
    i, m, f = parts
    if f == 0:
        # 받침 없음: 겹모음이 될 수 있고, 받침은 무엇이든 붙을 수 있다.
        grow = [m] + [_MEDIALS.index(v) for v in _VOWEL_GROW.get(_MEDIALS[m], ())]
        return f"[{_syllables(i, grow)}]"
    final = _FINALS[f]
    alts = []
    # 받침이 겹받침으로 자라거나 그대로 남는다.
    same = [f] + [_FINALS.index(v) for v in _FINAL_GROW.get(final, ())]
    alts.append(f"[{_syllables(i, [m], same)}]")
    # 모음이 오면 (마지막) 받침이 다음 글자의 첫소리로 넘어간다.
    if final in _FINAL_SPLIT:
        keep, move = _FINAL_SPLIT[final]
        head = _join(i, m, _FINALS.index(keep))
    else:
        keep, move = "", final
        head = _join(i, m)
    if move in _INITIAL_SET:
        alts.append(f"{head}[{_syllables(_INITIALS.index(move))}]")
    return "(?:" + "|".join(alts) + ")"


# ── 영문 자판으로 친 한글 ──

_KEY_JAMO = {
    "r": "ㄱ", "R": "ㄲ", "s": "ㄴ", "e": "ㄷ", "E": "ㄸ", "f": "ㄹ", "a": "ㅁ", "q": "ㅂ",
    "Q": "ㅃ", "t": "ㅅ", "T": "ㅆ", "d": "ㅇ", "w": "ㅈ", "W": "ㅉ", "c": "ㅊ", "z": "ㅋ",
    "x": "ㅌ", "v": "ㅍ", "g": "ㅎ",
    "k": "ㅏ", "o": "ㅐ", "O": "ㅒ", "i": "ㅑ", "j": "ㅓ", "p": "ㅔ", "P": "ㅖ", "u": "ㅕ",
    "h": "ㅗ", "y": "ㅛ", "n": "ㅜ", "b": "ㅠ", "m": "ㅡ", "l": "ㅣ",
}
_NO_FINAL = frozenset("ㄸㅃㅉ")


def hangul_from_keys(text: str) -> str:
    """두벌식 자판에서 영문으로 친 글을 한글로('dkssud' → '안녕'). 영문자와 빈칸만
    있는 말이 아니면 빈 글을 돌려준다."""
    text = (text or "").strip()
    if not text or not all(("a" <= c.lower() <= "z") or c == " " for c in text):
        return ""
    out: list[str] = []
    cho = jung = jong = ""

    def flush() -> None:
        nonlocal cho, jung, jong
        if cho and jung:
            out.append(_join(_INITIALS.index(cho), _MEDIALS.index(jung),
                             _FINALS.index(jong)))
        else:
            out.append(cho + jung)
        cho = jung = jong = ""

    for c in text:
        if c == " ":
            flush()
            out.append(" ")
            continue
        jamo = _KEY_JAMO.get(c) or _KEY_JAMO[c.lower()]
        if jamo in _INITIAL_SET:
            if not jung:
                if cho:
                    flush()
                cho = jamo
            elif not cho:
                flush()
                cho = jamo
            elif not jong:
                if jamo in _NO_FINAL:
                    flush()
                    cho = jamo
                else:
                    jong = jamo
            elif (jong, jamo) in _FINAL_PAIRS:
                jong = _FINAL_PAIRS[(jong, jamo)]
            else:
                flush()
                cho = jamo
        else:
            if not jung:
                jung = jamo
            elif jong:
                if jong in _FINAL_SPLIT:
                    keep, move = _FINAL_SPLIT[jong]
                else:
                    keep, move = "", jong
                jong = keep
                flush()
                cho, jung = move, jamo
            elif (jung, jamo) in _VOWEL_PAIRS:
                jung = _VOWEL_PAIRS[(jung, jamo)]
            else:
                flush()
                jung = jamo
    flush()
    result = "".join(out).strip()
    return result if has_hangul(result) else ""


# ── 병음 첫 글자(중국어 화면에서만) ──
#
# 사전 없이 Windows 의 zh-CN 병음 정렬로 얻는다. 글자를 '그 소리로 시작하는 가장 앞
# 한자' 23개와 견줘 어느 구간에 드는지 본다(i, u, v 로 시작하는 음절은 없다).
# 소리가 둘인 글자는 틀릴 수 있다(重庆 을 zq 로, 银行 을 yx 로). 2026-12-02 실측에서
# 19개 중 17개가 맞았다(etc/plans/language-conveniences.md). Windows 가 아니면 쓰지 않는다.

_PINYIN_LETTERS = "abcdefghjklmnopqrstwxyz"
_PINYIN_BOUNDS = "阿八嚓哒妸发旮哈讥咔垃妈拏噢妑七呥仨他屲夕丫帀"
_LATIN_WORD = re.compile(r"[a-z]+")
_pinyin_keys: list[bytes] | None = None
_pinyin_char: dict[str, str] = {}
_pinyin_text: dict[str, str] = {}


def is_chinese(lang: str | None) -> bool:
    return bool(lang) and str(lang).startswith("zh")


def _is_han(ch: str) -> bool:
    o = ord(ch)
    return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF


def _bound_keys() -> list[bytes]:
    global _pinyin_keys
    if _pinyin_keys is None:
        from .sort_key import windows_key
        keys = [windows_key(ch, "zh-CN") for ch in _PINYIN_BOUNDS]
        _pinyin_keys = keys if all(keys) else []
    return _pinyin_keys


def _pinyin_letter(ch: str) -> str:
    got = _pinyin_char.get(ch)
    if got is None:
        bounds = _bound_keys()
        got = ch
        if bounds:
            from bisect import bisect_right
            from .sort_key import windows_key
            key = windows_key(ch, "zh-CN")
            n = bisect_right(bounds, key) if key else 0
            if n:
                got = _PINYIN_LETTERS[n - 1]
        _pinyin_char[ch] = got
    return got


def pinyin_initials(text: str) -> str:
    """한자는 병음 첫 글자로, 나머지는 그대로('中国 plan' → 'zg plan'). Windows 정렬을
    못 쓰면 한자도 그대로 남는다."""
    got = _pinyin_text.get(text)
    if got is None:
        if len(_pinyin_text) > 4000:
            _pinyin_text.clear()
        got = "".join(_pinyin_letter(ch) if _is_han(ch) else ch for ch in text)
        _pinyin_text[text] = got
    return got


# ── 찾는 말 ──

_WILD = frozenset("*?")


@dataclass(frozen=True)
class Term:
    """빈칸으로 나눈 찾는 말 하나(접은 모양)."""

    text: str
    pattern: re.Pattern | None = None     # 기호나 조합 중 글자가 있을 때
    chosung: str = ""                     # 한글 자음만 쓴 말
    tag: str = ""                         # '#태그' 의 태그(접은 모양)

    def found_in(self, folded: str) -> bool:
        if self.text in folded:
            return True
        return self.pattern is not None and self.pattern.search(folded) is not None

    def is_tag(self, folded_tag: str) -> bool:
        if folded_tag == self.tag:
            return True
        return self.pattern is not None and self.pattern.fullmatch("#" + folded_tag) is not None


def _term_pattern(text: str, open_tail: bool) -> re.Pattern | None:
    wild = any(c in _WILD for c in text) and not all(c in _WILD for c in text)
    if not wild and not open_tail:
        return None
    body = text[:-1] if open_tail else text
    out = []
    for c in body:
        if wild and c == "*":
            out.append("[^\\n]*?")
        elif wild and c == "?":
            out.append("[^\\n]")
        else:
            out.append(re.escape(c))
    if open_tail:
        out.append(_open_syllable(text[-1]))
    return re.compile("".join(out))


@dataclass
class Query:
    terms: list[Term] = field(default_factory=list)
    pinyin: bool = False                  # 중국어 화면에서만 병음 첫 글자로도 찾는다

    @classmethod
    def parse(cls, text: str, open_tail: bool = False, lang: str = "") -> "Query":
        """``open_tail`` 이면 마지막 글자가 입력기에서 조합 중인 한글이다. ``lang`` 이
        중국어(zh-Hans, zh-Hant)일 때만 영문 소문자로 된 말을 병음 첫 글자로도 찾는다.
        한국어, 일본어 화면에서는 한자 이름이 엉뚱하게 걸리지 않게 하지 않는다."""
        raw = (text or "")
        open_tail = open_tail and bool(raw) and not raw[-1].isspace() and _is_hangul(raw[-1])
        words = fold(raw).split()
        terms = []
        for n, word in enumerate(words):
            tail = open_tail and n == len(words) - 1
            chosung = word if all(c in _INITIAL_SET for c in word) else ""
            tag = word[1:] if word.startswith("#") and len(word) > 1 else ""
            terms.append(Term(word, _term_pattern(word, tail), chosung, tag))
        return cls(terms, pinyin=is_chinese(lang))

    def __bool__(self) -> bool:
        return bool(self.terms)

    @property
    def wants_initials(self) -> bool:
        return any(t.chosung for t in self.terms)

    def matches(self, texts: Iterable[str], names: Iterable[str] = (),
                tags: Iterable[str] | None = None) -> bool:
        """모든 말이 ``texts``(접은 글) 어딘가에 있는가. 자음만 쓴 말은 ``names``(접은
        이름, 제목) 의 첫소리로도 맞는다. ``tags``(접은 태그)를 주면 '#태그' 는 태그와
        같을 때만 맞는다. 주지 않으면 글로 찾는다. 모두 한 번만 읽는 것이어도 된다."""
        if not self.terms:
            return True
        texts = _Lazy(texts)
        names = _Lazy(names)
        tags = _Lazy(tags) if tags is not None else None
        for term in self.terms:
            if term.tag and tags is not None:
                if not any(term.is_tag(t) for t in tags):
                    return False
                continue
            if any(term.found_in(t) for t in texts):
                continue
            if term.chosung and any(term.chosung in initials(n) for n in names):
                continue
            if self.pinyin and _LATIN_WORD.fullmatch(term.text) and any(
                    term.text in pinyin_initials(n) for n in names):
                continue
            return False
        return True

    def line_in(self, folded_lines: list[str]) -> int:
        """찾는 말이 든 첫 줄의 번호(없으면 -1)."""
        for n, line in enumerate(folded_lines):
            if any(t.found_in(line) for t in self.terms if not t.tag):
                return n
        return -1


class _Lazy:
    """한 번만 읽히는 반복자를 여러 번 읽게 한다(필요할 때만 만든다)."""

    def __init__(self, source: Iterable[str]) -> None:
        self._source = iter(source)
        self._seen: list[str] = []
        self._done = False

    def __iter__(self):
        yield from self._seen
        if self._done:
            return
        for item in self._source:
            self._seen.append(item)
            yield item
        self._done = True


__all__ = ["Query", "Term", "fold", "has_hangul", "hangul_from_keys", "initials", "is_chinese",
           "pinyin_initials"]
