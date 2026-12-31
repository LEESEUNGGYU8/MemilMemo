"""에이전트가 읽고 쓰는 본문의 꼴(markup, notation)과 메모 창에 적용하는 수정(edits)."""
from __future__ import annotations

import os
import random
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n  # noqa: E402
from app.agent import edits, markup, notation  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui import theme  # noqa: E402
from app.ui.rich_text import checkbox_url  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402

@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def stored(text: str) -> str:
    """에이전트의 글을 저장 형식으로."""
    # 체크 그림은 QApplication 이 있어야 만든다. 모듈을 읽을 때가 아니라 쓸 때 만든다.
    urls = (checkbox_url(False), checkbox_url(True))
    return markup.to_html(markup.parse(text), urls) if text else ""


def read(content: str) -> list[str]:
    return [line.text for line in notation.lines_of(content)]


_OPEN: list[StickyNoteWidget] = []


def note(text: str = "") -> StickyNoteWidget:
    w = StickyNoteWidget({"id": "b1", "version": 1, "color": "#FFE066", "width": 300,
                          "height": 320, "content": stored(text)}, "지우",
                         settings=AppSettings())
    _OPEN.append(w)
    return w


def _close(w: StickyNoteWidget) -> None:
    """메모 창을 닫고 바로 없앤다. 편집기가 미뤄 둔 일(링크 맞추기)은 창이 있는 동안 끝낸다."""
    app = QApplication.instance()
    app.processEvents()
    w._teardown = True
    w.close()
    app.processEvents()
    w.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture(autouse=True)
def _close_notes(qapp):
    """시험이 만든 메모 창을 닫고 없앤다. 남아 있으면 뒤의 시험이 테마를 바꿀 때 죽는다."""
    yield
    while _OPEN:
        _close(_OPEN.pop())


def shown(w: StickyNoteWidget) -> list[str]:
    """지금 메모 창의 본문을 저장했다가 읽은 줄."""
    return read(w._current_content())


def settle(w: StickyNoteWidget) -> list[str]:
    """저장하고 다시 열어도 같은가. 화면의 줄 수와 저장된 줄 수도 같아야 한다."""
    lines = shown(w)
    assert edits.line_count(w._text) == len(lines)
    content = w._current_content()
    w._content = content
    w._apply_content_to_view(content)
    assert shown(w) == lines and edits.line_count(w._text) == len(lines)
    return lines


def P(text: str):  # noqa: N802
    return markup.parse(text)


# ── 읽은 그대로 쓴다 ──

ROUND_TRIP = [
    "글 한 줄", "- [ ] 할 일", "- [x] 끝낸 일", "- 글머리", "    - 딸린 글머리",
    "        - 셋째", "1. 번호", "# 제목", "## 작은 제목", "### 더 작은 제목",
    "**굵게** 와 *기울임*", "~~취소~~ 글", "[링크](https://example.com/a) 뒤 글",
    "  앞에 빈칸", "\\- 목록 아님", "1\\. 번호 아님", "\\# 제목 아님", "a < b & c > d",
    "가격은 3\\*4", "\\[글](주소 아님)",
    "[마감]{color=red} 뒤 글", "앞 [글]{color=#123456 highlight=yellow size=14 underline}",
    "[**굵게** 이어서]{highlight=green}", "- [ ] [할 일]{size=16}", "# [제목]{color=blue}",
    "[[링크](https://example.com)]{size=16}", "\\[글]{color=red} 아님", "{color=red} 그냥 글",
    "[메일](mailto:a@example.com?subject=hi)",
]


@pytest.mark.parametrize("line", ROUND_TRIP)
def test_what_read_prints_is_what_write_accepts(line):
    once = read(stored(line + "\n"))
    assert read(stored("\n".join(once) + "\n")) == once
    assert once == [line]


def test_kinds_and_levels():
    lines = notation.lines_of(stored(
        "# 제목\n- [ ] 할 일\n    - [x] 딸린 일\n- 글머리\n1. 하나\n1. 둘\n\n글"))
    assert [(line.kind, line.level, line.checked) for line in lines] == [
        (notation.HEADING, 0, None), (notation.CHECK, 0, False), (notation.CHECK, 1, True),
        (notation.BULLET, 0, None), (notation.NUMBER, 0, None), (notation.NUMBER, 0, None),
        (notation.EMPTY, 0, None), (notation.TEXT, 0, None)]
    # 번호는 메모 창이 다시 매긴다(test_agent_bridge 에서 본다). 저장 형식에는 쓴 대로다.
    assert [line.text for line in lines][4:6] == ["1. 하나", "1. 둘"]
    assert notation.title_of(lines) == "제목"
    assert notation.todo_counts(lines) == (1, 2)
    assert notation.render(lines, 2, 3) == "2| - [ ] 할 일\n3|     - [x] 딸린 일"


def test_indent_is_relative_and_capped():
    assert read(stored("- 하나\n  - 둘\n      - 셋\n          - 넷\n- 다시")) == [
        "- 하나", "    - 둘", "        - 셋", "            - 넷", "- 다시"]
    assert read(stored("- 하나\n\t- 탭")) == ["- 하나", "    - 탭"]


def test_links_are_checked():
    html = stored("[사이트](https://example.com/a?b=1) [나쁜 것](javascript:alert(1))")
    # 위험한 주소는 링크가 되지 않고 글자로 남는다.
    assert 'href="https://example.com/a?b=1"' in html and 'href="javascript' not in html
    # 주소만 써도 링크가 되고, 읽을 때는 주소만 보인다.
    bare = stored("https://example.com/x 를 보세요")
    assert 'href="https://example.com/x"' in bare
    assert read(bare) == ["https://example.com/x 를 보세요"]
    # 주소에 괄호가 있으면 꺾쇠로 감싼다.
    assert read(stored("[양식](<https://example.com/a(b)>)")) == [
        "[양식](<https://example.com/a(b)>)"]


def test_plain_text_notes_read_with_escapes():
    # 서식 없이 저장된 옛 메모. 줄 앞의 기호가 목록으로 읽히지 않게 막아 보여 준다.
    lines = read("- 그냥 글\n# 그냥 글\n1. 그냥 글\n| 그냥 | 글 |")
    assert lines == ["\\- 그냥 글", "\\# 그냥 글", "1\\. 그냥 글", "\\| 그냥 | 글 |"]
    assert read(stored("\n".join(lines))) == lines


def test_empty_and_limits():
    assert markup.parse("") == [] and len(markup.parse("\n")) == 1
    assert read("") == [] and read(stored("")) == []
    with pytest.raises(markup.MarkupError) as err:
        markup.parse("줄\n" * (markup.MAX_LINES + 1))
    assert err.value.code == "too_long"
    with pytest.raises(markup.MarkupError):
        markup.parse("가" * (markup.MAX_LINE_CHARS + 1))
    # 제어 문자는 버린다.
    assert read(stored("글\x00\x07자")) == ["글자"]


def test_table_notation():
    lines = notation.lines_of(stored("위\n| 이름 | 수량 |\n|---|---|\n| 사과 | 3 |\n끝"))
    assert [line.text for line in lines] == ["위", "| **이름** | **수량** |", "| 사과 | 3 |", "",
                                       "끝"]
    assert [line.kind for line in lines][1:3] == [notation.TABLE, notation.TABLE]
    assert all(line.locked for line in lines[1:3]) and not lines[0].locked


# ── 메모 창에 적용 ──

POOL = ["글 한 줄", "- [ ] 할 일", "- [x] 끝낸 일", "- 글머리", "    - 딸린 글머리",
        "        - 셋째", "1. 번호", "    1. 딸린 번호", "", "# 제목", "## 작은 제목",
        "**굵게** 와 *기울임*", "~~취소~~ 글", "[링크](https://example.com/a) 뒤 글",
        "https://example.com/b", "  앞에 빈칸", "\\- 목록 아님", "    - [ ] 딸린 할 일",
        "a < b & c > d", "끝 빈칸  "]


def _numbers_aside(lines):
    return [re.sub(r"^(\s*)\d+\.", r"\1N.", x) for x in lines]


def test_splice_matches_a_list_splice_on_random_documents():
    rng = random.Random(7)
    for _trial in range(250):
        base = [rng.choice(POOL) for _ in range(rng.randint(0, 8))]
        w = note("\n".join(base) + "\n" if base else "")
        before = shown(w)
        assert edits.line_count(w._text) == len(before)
        n = len(before)
        a = rng.randint(1, n + 1)
        b = rng.randint(a, n + 1)
        new = [rng.choice(POOL) for _ in range(rng.randint(0, 4))]
        edits.splice(w._text, a, b, P("\n".join(new) + "\n") if new else [])
        after = shown(w)
        fresh = read(stored("\n".join(new) + "\n")) if new else []
        if new and all(x == "" for x in new):
            fresh = [""] * len(new)
        expect = before[:a - 1] + fresh + before[b - 1:]
        if expect == [""] * len(expect):
            expect = after if not any(after) else expect      # 빈 줄뿐인 문서
        assert _numbers_aside(after) == _numbers_aside(expect), (base, a, b, new)
        assert edits.line_count(w._text) == len(after)
        _close(_OPEN.pop())


def test_tables_are_inserted_kept_whole_and_removed():
    w = note("위\n- [ ] 할 일\n끝")
    edits.splice(w._text, 2, 2, P(
        "| 이름 | 수량 |\n|---|---|\n| 사과 | 3 |\n| [배](https://example.com) | **4** |"))
    assert settle(w) == ["위", "| **이름** | **수량** |", "| 사과 | 3 |",
                         "| [배](https://example.com) | **4** |", "", "- [ ] 할 일", "끝"]
    # 표 안에는 행만 넣는다. 표의 일부와 바깥 줄을 함께 바꿀 수 없다.
    for a, b, text in ((3, 4, "x"), (3, 3, "| a | b |\nx"), (1, 3, "| a | b |"), (4, 6, "")):
        with pytest.raises(edits.EditError) as err:
            edits.splice(w._text, a, b, P(text))
        assert err.value.code == "locked_line"
    # 표 칸 안의 글은 바꿀 수 있다.
    assert edits.substitute(w._text, "사과", "포도") == [3]
    assert settle(w)[2] == "| 포도 | 3 |"
    # 표 바로 뒤에 쓴다.
    # 표 바로 뒤에 쓴다. 표 다음에는 늘 빈 줄 하나가 남는다(Qt 가 다시 열 때 만든다).
    edits.splice(w._text, 5, 5, P("표 바로 뒤"))
    assert settle(w)[3:8] == ["| [배](https://example.com) | **4** |", "", "표 바로 뒤", "",
                              "- [ ] 할 일"]
    lines = settle(w)
    first = lines.index("| **이름** | **수량** |") + 1
    edits.splice(w._text, first, first + 3, [])
    assert not any(line.startswith("|") for line in settle(w))
    # 끝에 표를 붙이고 그 뒤에 더 쓴다.
    end = edits.line_count(w._text) + 1
    edits.splice(w._text, end, end, P("| a | b |"))
    end = edits.line_count(w._text) + 1
    edits.splice(w._text, end, end, P("- 마지막"))
    lines = settle(w)
    assert lines[-1] == "- 마지막" and "| a | b |" in lines
    # 표로 시작하는 본문, 표 두 개, 모두 지우기.
    edits.splice(w._text, 1, edits.line_count(w._text) + 1, P("| x | y |\n\n뒤"))
    assert settle(w) == ["", "| x | y |", "", "뒤"]
    edits.splice(w._text, 1, edits.line_count(w._text) + 1, P("앞\n| x |\n\n| y |\n뒤"))
    assert settle(w) == ["앞", "| x |", "", "| y |", "", "뒤"]
    edits.splice(w._text, 1, edits.line_count(w._text) + 1, [])
    assert settle(w) == []
    empty = note("")
    edits.splice(empty._text, 1, 1, P("| x | y |"))
    assert [line for line in settle(empty) if line] == ["| x | y |"]


def test_checks():
    w = note("- [ ] 하나\n- [x] 둘\n글\n- [ ] 셋")
    assert edits.set_checks(w._text, [1], True) == [1]
    assert edits.set_checks(w._text, [1], True) == []          # 이미 되어 있다
    assert settle(w)[:2] == ["- [x] 하나", "- [x] 둘"]
    with pytest.raises(edits.EditError) as err:
        edits.set_checks(w._text, [3], True)
    assert err.value.code == "not_a_checkbox"
    with pytest.raises(edits.EditError) as err:
        edits.set_checks(w._text, [9], True)
    assert err.value.code == "bad_line"
    assert edits.set_checks(w._text, None, False) == [1, 2]
    assert settle(w) == ["- [ ] 하나", "- [ ] 둘", "글", "- [ ] 셋"]


def test_substitute_keeps_formatting():
    w = note("글 **굵은 글** 과 [링크](https://example.com/a) 그리고 글\n- [ ] 셋")
    assert edits.substitute(w._text, "굵은", "아주 굵은") == [1]
    assert edits.substitute(w._text, "링크", "연결") == [1]
    assert settle(w)[0] == "글 **아주 굵은 글** 과 [연결](https://example.com/a) 그리고 글"
    with pytest.raises(edits.EditError) as err:
        edits.substitute(w._text, "글", "문장")
    assert err.value.code == "ambiguous"
    with pytest.raises(edits.EditError) as err:
        edits.substitute(w._text, "없는 말", "x")
    assert err.value.code == "no_match"
    with pytest.raises(edits.EditError):
        edits.substitute(w._text, "과 연결", "x")              # 링크의 경계를 넘는다
    assert edits.substitute(w._text, "글", "문장", every=True) == [1]
    assert settle(w)[0] == ("문장 **아주 굵은 문장** 과 [연결](https://example.com/a) "
                            "그리고 문장")
    assert edits.substitute(w._text, "셋", "넷", line=2) == [2]
    with pytest.raises(edits.EditError):
        edits.substitute(w._text, "넷", "x", line=1)


def test_lines_with_pictures_are_locked():
    png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4"
           "2mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    w = note("")
    content = f'<p>위</p><p><img src="{png}" width="20" height="20" /></p><p>아래</p>'
    w._content = content
    w._apply_content_to_view(content)
    lines = notation.lines_of(w._current_content())
    assert [line.text for line in lines] == ["위", "{image}", "아래"] and lines[1].locked
    assert notation.has_objects(lines)
    with pytest.raises(edits.EditError) as err:
        edits.splice(w._text, 2, 3, P("x"))
    assert err.value.code == "locked_line"
    edits.splice(w._text, 1, 2, P("바꾼 위"))
    edits.splice(w._text, 4, 4, P("- [ ] 덧붙임"))
    assert shown(w) == ["바꾼 위", "{image}", "아래", "- [ ] 덧붙임"]


# ── 글자 서식, 위젯 자리, 색과 크기 ──

def test_bad_spans_are_refused_with_the_line_number():
    for text in ("[글]{color=없는색}", "[글]{size=3}", "[글]{color=red bold}"):
        with pytest.raises(markup.MarkupError) as err:
            markup.check(P("첫 줄\n" + text))
        assert err.value.code == "usage" and "line 2" in str(err.value)
    markup.check(P("[글] {color=red}\n{메모}\n[글]{메모}"))        # 서식의 꼴이 아니다


def test_plain_reading_leaves_out_colors():
    html = stored("[**마감**]{color=red size=20} 글")
    assert [x.text for x in notation.lines_of(html, styles=False)] == ["**마감** 글"]


def test_restyle_in_tables_and_lists():
    w = note("- [ ] 하나 [링크](https://example.com)\n| 가 | 나 |\n| 다 | 라 |\n끝")
    assert edits.restyle(w._text, {"color": "#DC2626"}, rows=(1, 3)) == [1, 2, 3]
    assert settle(w)[:3] == ["- [ ] [하나]{color=red} [링크](https://example.com)",
                             "| [가]{color=red} | [나]{color=red} |",
                             "| [다]{color=red} | [라]{color=red} |"]
    assert edits.restyle(w._text, {"color": "#DC2626"}, rows=(1, 3)) == []
    assert edits.restyle(w._text, {"color": "", "bold": True}, match="다") == [3]
    assert settle(w)[2] == "| **다** | [라]{color=red} |"
    assert edits.restyle(w._text, {"plain": True}, rows=(1, 5)) == [1, 2, 3]
    assert settle(w) == ["- [ ] 하나 [링크](https://example.com)", "| 가 | 나 |", "| 다 | 라 |",
                         "", "끝"]
    with pytest.raises(edits.EditError) as err:
        edits.restyle(w._text, {"bold": True}, match="끝", rows=(1, 2))
    assert err.value.code == "no_match"


@pytest.mark.parametrize("at, expect", [
    (1, ["W", "앞", "| 표 |", "", "뒤"]),
    (2, ["앞", "W", "| 표 |", "", "뒤"]),
    (3, ["앞", "| 표 |", "", "W", "뒤"]),
    (4, ["앞", "| 표 |", "", "W", "뒤"]),
    (None, ["앞", "| 표 |", "", "뒤", "W", ""]),
])
def test_a_widget_takes_its_own_line(at, expect):
    from app import widgets
    w = note("앞\n| 표 |\n뒤")
    wid = widgets.new_id()
    w._widget_data[wid] = widgets.get("omok").new_data("지우")
    edits.put_widget(w._text, at, wid)
    lines = settle(w)
    assert [("W" if x.startswith("{widget " + wid[:8]) else x) for x in lines] == expect


def test_a_widget_uses_the_empty_last_line():
    from app import widgets
    w = note("앞\n")
    for _ in range(2):
        wid = widgets.new_id()
        w._widget_data[wid] = widgets.get("omok").new_data("지우")
        edits.put_widget(w._text, None, wid)
    assert [x[:7] for x in settle(w)] == ["앞", "{widget", "{widget", ""]
    with pytest.raises(edits.EditError):
        edits.open_line(w._text, 99)


def test_plain_content_does_not_take_the_old_format():
    """서식 있던 본문이 서식 없는 글로 바뀌면 커서 자리의 서식이 남지 않는다."""
    from app import widgets
    w = note("")
    wid = widgets.new_id()
    w._widget_data[wid] = widgets.get("omok").new_data("지우")
    edits.put_widget(w._text, 1, wid)
    picture = w._current_content()
    for rich in (stored("**굵게**\n둘"), stored("[빨강]{color=red}\n둘"), picture):
        for plain in ("평문", ""):
            w._apply_content_to_view(rich)
            cursor = w._text.textCursor()
            cursor.setPosition(1)
            w._text.setTextCursor(cursor)
            w._apply_content_to_view(plain)
            assert shown(w) == ([plain] if plain else [])
            w._text.textCursor().insertText("새 글")
            assert w._current_content() == "새 글" + plain


def test_table_rows_are_lines():
    """행 하나를 넣고 바꾸고 지운다. 이어진 행은 표 하나다."""
    rows = "| 품목 | 수량 |\n|---|---|\n| 상자 | 20 |\n| 테이프 | 12 |"
    head, box, tape = "| **품목** | **수량** |", "| 상자 | 20 |", "| 테이프 | 12 |"
    w = note("# 주문\n" + rows + "\n발주는 월말")
    base = settle(w)
    assert base == ["# 주문", head, box, tape, "", "발주는 월말"]
    # 마지막 행 바로 뒤, 행 사이.
    edits.splice(w._text, 5, 5, P("| 라벨 | 200 |"))
    assert settle(w)[1:6] == [head, box, tape, "| 라벨 | 200 |", ""]
    edits.splice(w._text, 4, 4, P("| [끈](https://example.com) | **3** |\n| 풀 |"))
    assert settle(w)[2:6] == [box, "| [끈](https://example.com) | **3** |", "| 풀 |  |", tape]
    # 바꾸기: 행의 수가 달라도 된다. 지우기.
    edits.splice(w._text, 4, 6, P("| 풀 | 7 |"))
    assert settle(w)[2:6] == [box, "| 풀 | 7 |", tape, "| 라벨 | 200 |"]
    edits.splice(w._text, 4, 5, P("| 풀 | 8 |\n| 칼 | 1 |"))
    assert settle(w)[2:7] == [box, "| 풀 | 8 |", "| 칼 | 1 |", tape, "| 라벨 | 200 |"]
    edits.splice(w._text, 4, 6, [])
    edits.splice(w._text, 5, 6, [])
    assert settle(w) == base
    # 머리 행만 바꾼다.
    edits.splice(w._text, 2, 3, P("| 이름 | 개수 |\n|---|---|"))
    assert settle(w)[1:4] == ["| **이름** | **개수** |", box, tape]
    edits.splice(w._text, 2, 3, P(head))
    assert settle(w) == base
    # 칸이 더 많으면 거절하고, 바꾼 것이 없다.
    with pytest.raises(edits.EditError) as err:
        edits.splice(w._text, 5, 5, P("| 가 | 나 | 다 |"))
    assert err.value.code == "usage" and settle(w) == base
    # 머리 행이 있거나 빈 줄로 시작하면 새 표다.
    edits.splice(w._text, 5, 5, P("| 가 | 나 |\n|---|---|\n| 1 | 2 |"))
    assert settle(w)[3:8] == [tape, "", "| **가** | **나** |", "| 1 | 2 |", ""]


def test_appended_rows_join_the_table_at_the_end():
    w = note("| 가 | 나 |\n| 1 | 2 |")
    base = settle(w)
    assert base[-1] == ""
    end = edits.line_count(w._text) + 1
    edits.splice(w._text, end, end, P("| 3 | 4 |\n끝"), at_end=True)
    assert [x for x in settle(w) if x] == ["| 가 | 나 |", "| 1 | 2 |", "| 3 | 4 |", "끝"]
    end = edits.line_count(w._text) + 1
    edits.splice(w._text, end, end, P("| 5 | 6 |"), at_end=True)     # 끝이 글이면 새 표
    assert [x for x in settle(w) if x][-2:] == ["끝", "| 5 | 6 |"]
    # 줄 번호를 정해 넣은 것은 빈 줄 뒤의 새 표다.
    end = edits.line_count(w._text) + 1
    edits.splice(w._text, end, end, P("| 7 | 8 |"))
    lines = settle(w)
    assert lines[lines.index("| 5 | 6 |") + 1] == ""


def test_table_rows_keep_what_was_not_changed():
    """글이 같은 칸은 그대로다(문단이 여럿인 칸, 정렬, 그림)."""
    png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4"
           "2mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    w = note("")
    content = ("<p>표</p><table border='1'><tr><td>머리</td><td>값</td><td>그림</td></tr>"
               "<tr><td><p>한 줄</p><p>두 줄</p></td><td><p align='right'>1</p></td>"
               f"<td><img src='{png}' width='20' height='20' /></td></tr></table><p></p>")
    w._content = content
    w._apply_content_to_view(content)
    row = shown(w)[2]
    assert row == "| 한 줄 / 두 줄 | 1 | {image} |"
    edits.splice(w._text, 3, 4, P(row.replace("| 1 |", "| 2 |")))
    assert shown(w)[2] == row.replace("| 1 |", "| 2 |")
    table = notation.outline(w._text.document())[2].table
    assert table.cellAt(1, 0).firstCursorPosition().block().text() == "한 줄"
    right = table.cellAt(1, 1).firstCursorPosition().blockFormat().alignment()
    edits.splice(w._text, 4, 4, P("| 새 행 | 3 | |"))
    table = notation.outline(w._text.document())[2].table
    assert table.cellAt(2, 1).firstCursorPosition().blockFormat().alignment() == right
    assert right & Qt.AlignRight
    for text in ("| 한 줄 / 두 줄 | 2 | 없음 |", ""):
        with pytest.raises(edits.EditError) as err:
            edits.splice(w._text, 3, 4, P(text))
        assert err.value.code == "locked_line"
    edits.splice(w._text, 3, 4, [], objects=True)
    assert shown(w)[1:3] == ["| 머리 | 값 | 그림 |", "| 새 행 | 3 |  |"]
