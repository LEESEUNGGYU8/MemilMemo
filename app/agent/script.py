"""``memil batch`` 가 받는 글을 명령들로 나눈다. 표준 라이브러리만 쓴다(cli/memil.py 가 쓴다).

한 줄에 명령 하나이고, 따옴표 안에서는 줄을 바꿀 수 있다. 셸마다 따옴표 규칙이 달라 여기
것은 하나로 정한다.

- 따옴표는 낱말의 처음이나 ``=`` 뒤에서 열리고, 뒤에 빈칸이나 줄 끝이 올 때 닫힌다.
- 큰따옴표 안에서 ``\\"`` 는 큰따옴표다. 다른 역슬래시는 글자 그대로다(Windows 경로를 그대로
  적을 수 있다).
- 작은따옴표 안의 don't 처럼 낱말 가운데의 작은따옴표는 글자다.
- 짝이 맞지 않는 따옴표는 오류다. 뜻을 짐작해 다른 글을 메모에 적지 않는다.
"""
from __future__ import annotations

_SPACE = (" ", "\t", "\n", "")


class ScriptError(Exception):
    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")
        self.line, self.message = line, message


def split(text: str) -> list[tuple[int, list[str]]]:
    """``(시작한 줄 번호, 낱말들)`` 의 목록. 빈 줄과 ``#`` 로 시작하는 줄은 건너뛴다."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out: list[tuple[int, list[str]]] = []
    words: list[str] = []
    word: list[str] | None = None       # None 이면 낱말 밖
    quote, quoted_at, line, start = "", 0, 1, 1
    i, n = 0, len(text)

    def end_word() -> None:
        nonlocal word
        if word is not None:
            words.append("".join(word))
            word = None

    def end_line() -> None:
        nonlocal words
        end_word()
        if words and words[0] == "memil":
            words = words[1:]
        if words:
            out.append((start, words))
        words = []

    while i < n:
        ch, after = text[i], text[i + 1:i + 2]
        if quote:
            if ch == "\\" and quote == '"' and after == '"':
                word.append('"')
                i += 1
            elif ch == quote and after in _SPACE:
                quote = ""
            elif ch == '"' == quote:
                raise ScriptError(line, 'a double quote inside "..." must be written as \\"')
            else:
                word.append(ch)
        elif ch == "\n":
            end_line()
            start = line + 1
        elif ch in _SPACE:
            end_word()
        elif ch == "#" and word is None and not words:
            while i + 1 < n and text[i + 1] != "\n":
                i += 1
        elif ch in "\"'" and (word is None or word[-1] == "="):
            quote, quoted_at = ch, line
            word = [] if word is None else word
        elif ch == '"' or (ch == "'" and after in _SPACE):
            raise ScriptError(line, f"the quote {ch} has no partner; put the whole text in "
                              'double quotes and write \\" for a double quote in it')
        else:
            word = [ch] if word is None else [*word, ch]
        if ch == "\n":
            line += 1
        i += 1
    if quote:
        raise ScriptError(quoted_at, f"the quote {quote} opened here is never closed")
    end_line()
    return out
