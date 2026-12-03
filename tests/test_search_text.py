"""메모 찾기의 글 맞추기(app/search_text.py)와 이름 정렬(app/sort_key.py).

접기(전각, 대소문자, 가나, 악센트), 빈칸으로 나눈 AND, 기호 * ?, 한글 첫소리,
입력기가 조합 중인 한글, 영문 자판으로 친 한글. 메인 창과 어디서나 찾기에서도
같은 규칙으로 찾는지 본다(offscreen)."""
from __future__ import annotations

import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QInputMethodEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402

from app import i18n  # noqa: E402
from app import search_text as st  # noqa: E402
from app.sort_key import natural_key, sort_key  # noqa: E402


def hit(query: str, text: str, *, open_tail: bool = False, names=(), tags=None) -> bool:
    q = st.Query.parse(query, open_tail)
    return q.matches((st.fold(text),), [st.fold(n) for n in names], tags)


# ── 접기 ──

def test_fold_ignores_width_case_kana_and_latin_accents():
    assert st.fold("ＡＢＣ①") == "abc1"
    assert st.fold("ﾊﾟｿｺﾝ さくら") == "パソコン サクラ"
    assert st.fold("Café Straße") == "cafe strasse"
    assert st.fold("안녕\n하세요") == "안녕\n하세요"          # 줄은 그대로


def test_fold_keeps_spanish_enye_and_japanese_voicing_marks():
    assert st.fold("AÑO") == "año"
    assert st.fold("パ ガ") == "パ ガ"
    assert not hit("ano", "año nuevo") and hit("año", "AÑO NUEVO")
    assert not hit("ハ", "パン") and hit("さくら", "サクラ咲く")


def test_fold_leaves_bare_hangul_consonants_alone():
    # NFKC 는 ㅋ 을 첫소리 자모(U+110F)로 바꾼다. 첫소리 찾기에 쓰므로 그대로 둔다.
    assert st.fold("ㅋㅋ 회의") == "ㅋㅋ 회의"


# ── 찾는 말 ──

def test_words_split_by_spaces_must_all_be_there():
    assert hit("회의 견적", "견적 보내기\n주간 회의")
    assert not hit("회의 없는", "견적 보내기\n주간 회의")
    assert not st.Query.parse("   ")


def test_star_and_question_mark_match_within_a_line():
    assert hit("회*록", "회의록") and hit("회*록", "회의 기록")
    assert not hit("회*록", "회의\n기록")                     # 줄을 넘지 않는다
    assert hit("회?록", "회의록") and not hit("회?록", "회록")
    assert hit("견적?.pdf", "견적2.pdf") and not hit("견적?.pdf", "견적2xpdf")


def test_wildcards_also_match_as_written():
    assert hit("왜?", "왜?") and hit("？", "왜?")              # 전각 물음표도
    assert hit("*", "별*표") and not hit("*", "아무거나")      # 기호만이면 글 그대로


def test_bare_consonants_find_names_by_their_first_sounds():
    assert hit("ㅎㄱㄷ", "본문", names=["홍길동 연락처"])
    assert not hit("ㅎㄱㄷ", "홍길동")                        # 본문은 첫소리로 찾지 않는다
    assert hit("ㅋㅋ", "ㅋㅋㅋ 웃김")                         # 자음 그대로도 찾는다
    assert st.initials("홍길동 A") == "ㅎㄱㄷ A"


def test_tags_match_whole_tags_when_the_note_tags_are_given():
    assert hit("#회의", "", tags=["회의"]) and not hit("#회", "", tags=["회의"])
    assert hit("#회*", "", tags=["회의"])
    assert hit("#회", "#회의 메모")                           # 태그를 모르면 글로


# ── 조합 중인 한글 ──

@pytest.mark.parametrize("query, text, found", [
    ("안", "아니요", True),     # 모음이 오면 받침이 다음 글자로
    ("안", "않다", True),       # 겹받침
    ("안", "아무", False),
    ("안녀", "안녕하세요", True),
    ("오", "와요", True),       # 겹모음
    ("오", "어요", False),
    ("ㄴ", "나무", True),
    ("앉", "안자", True),       # 겹받침의 뒤 자음이 넘어간다
    ("닭", "달기", True),
])
def test_the_syllable_being_composed_matches_what_it_can_become(query, text, found):
    assert hit(query, text, open_tail=True) is found
    assert hit(query, query, open_tail=True)


def test_only_the_last_syllable_is_open():
    assert not hit("안녀", "아녀", open_tail=True)
    assert not hit("안 ", "아니", open_tail=True)             # 빈칸 뒤면 조합 중이 아니다


# ── 영문 자판으로 친 한글 ──

@pytest.mark.parametrize("keys, hangul", [
    ("dkssud", "안녕"), ("spdlqj", "네이버"), ("rnrwp", "국제"), ("dkswdk", "앉아"),
    ("Dkssud", "안녕"), ("rRk", "ㄱ까"), ("dkssud gktpdy", "안녕 하세요"),
])
def test_keys_typed_in_english_turn_into_hangul(keys, hangul):
    assert st.hangul_from_keys(keys) == hangul


def test_only_letters_and_spaces_turn_into_hangul():
    assert st.hangul_from_keys("a1") == "" and st.hangul_from_keys("회의") == ""
    assert st.hangul_from_keys("") == "" and st.hangul_from_keys("#tag") == ""


# ── 정렬 ──

def test_natural_key_puts_two_before_ten():
    assert sorted(["10월", "2월", "Apple", "apple"], key=natural_key)[:2] == ["2월", "10월"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 정렬")
@pytest.mark.parametrize("lang, words, order", [
    ("ko", ["하나", "10월", "가나다", "2월", "까치"], ["2월", "10월", "가나다", "까치", "하나"]),
    ("ja", ["さくら", "カメラ", "あいう", "かめ"], ["あいう", "かめ", "カメラ", "さくら"]),
    ("zh-Hans", ["张三", "李四", "阿姨", "中国", "北京"], ["阿姨", "北京", "李四", "张三", "中国"]),
    ("es", ["ñandú", "nube", "oso", "Árbol", "llama", "luz"],
     ["Árbol", "llama", "luz", "nube", "ñandú", "oso"]),
])
def test_names_sort_the_way_each_language_expects(lang, words, order):
    assert sorted(words, key=lambda w: sort_key(w, lang)) == order


# ── 병음 첫 글자(중국어 화면만) ──

@pytest.mark.skipif(sys.platform != "win32", reason="Windows 정렬")
def test_pinyin_initials_need_no_dictionary():
    assert st.pinyin_initials("中国 会议") == "zg hy"
    assert st.pinyin_initials("會議 臺灣") == "hy tw"           # 번체도
    assert st.pinyin_initials("メモ 1") == "メモ 1"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 정렬")
def test_pinyin_search_works_only_on_chinese_screens():
    def found(query, lang):
        q = st.Query.parse(query, lang=lang)
        return q.matches((st.fold("본문"),), [st.fold("中国 会议记录")])

    assert found("zg", "zh-Hans") and found("hyjl", "zh-Hant")
    # 한자를 쓰는 한국어, 일본어 화면에서는 병음으로 찾지 않는다.
    assert not found("zg", "ko") and not found("zg", "ja") and not found("zg", "en")
    assert not found("zg会", "zh-Hans")                         # 영문 소문자만
    from app.ui.quick_find import find_notes
    notes = [{"id": "a", "title": "中国 会议", "body": "中国 会议", "folder": "", "updated_at": 1}]
    assert [n["id"] for n in find_notes(notes, "zg", lang="zh-Hans")] == ["a"]
    assert find_notes(notes, "zg", lang="ja") == []


def test_sort_key_follows_the_app_language():
    i18n.set_language("ko")
    assert sorted(["나", "가"], key=sort_key) == ["가", "나"]


# ── 입력칸 ──

@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    yield app


def compose(edit: QLineEdit, preedit: str, commit: str = "") -> None:
    ev = QInputMethodEvent(preedit, [])
    if commit:
        ev.setCommitString(commit)
    QApplication.sendEvent(edit, ev)


def test_the_entry_hands_over_the_syllable_being_composed(qapp):
    from app.ui.search_entry import HangulPreedit
    edit = QLineEdit()
    ime = HangulPreedit(edit)
    seen = []
    edit.textChanged.connect(lambda _t: seen.append(ime.query()))
    ime.changed.connect(lambda: seen.append(ime.query()))
    compose(edit, "ㅇ")
    compose(edit, "아")
    compose(edit, "안")
    compose(edit, "ㄴ", "안")          # '안' 확정과 'ㄴ' 조합이 한 이벤트로
    compose(edit, "녀")
    assert seen == [("ㅇ", True), ("아", True), ("안", True), ("안ㄴ", True), ("안녀", True)]
    assert edit.text() == "안"
    edit.setText("회의")                # 다른 길로 바뀌면 지난 조합 글자는 버린다
    assert ime.query() == ("회의", False)


def test_the_entry_ignores_chinese_and_japanese_composition(qapp):
    from app.ui.search_entry import HangulPreedit
    edit = QLineEdit()
    ime = HangulPreedit(edit)
    compose(edit, "zhongguo")
    assert ime.query() == ("", False)
    compose(edit, "さく")
    assert ime.query() == ("", False)


def test_quick_find_uses_the_composing_syllable_and_typed_keys(qapp):
    from app.ui.quick_find import QuickFind, find_notes
    notes = [
        {"id": "a", "title": "안녕 인사", "body": "안녕 인사\n반갑습니다", "folder": "",
         "updated_at": 2},
        {"id": "b", "title": "홍길동 연락처", "body": "홍길동 연락처\n010", "folder": "거래처",
         "updated_at": 1},
        {"id": "c", "title": "Café 메뉴", "body": "Café 메뉴\n아메리카노 2잔", "folder": "",
         "updated_at": 3},
    ]
    assert [n["id"] for n in find_notes(notes, "dkssud")] == ["a"]
    assert [n["id"] for n in find_notes(notes, "ㅎㄱㄷ")] == ["b"]
    assert [n["id"] for n in find_notes(notes, "cafe 2잔")] == ["c"]
    assert find_notes(notes, "cafe 2잔")[0]["snippet"] == "아메리카노 2잔"
    win = QuickFind()
    win.open_at(notes)
    compose(win._input, "아")
    assert win.results() == ["a", "c"]          # 제목의 안녕이 먼저, 본문의 아메리카노
    compose(win._input, "안")
    assert win.results() == ["a"]
    win.hide()
    win.deleteLater()


# ── 메인 창 ──

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from app.local_state import LocalStateStore
    from app.network.client_base import ClientBase
    from app.settings import AppSettings
    from app.ui import theme
    from app.ui.main_window import MainWindow
    from app.ui.sticky_note import StickyNoteWidget

    theme.apply_theme(qapp, "")
    monkeypatch.setattr(StickyNoteWidget, "bring_to_front",
                        lambda self, *, start_editing=False: None)
    store = LocalStateStore(tmp_path / "local_state.json")
    for nid in "abcd":
        store.state.set_note_state(nid, x=40, y=40, hidden=True)

    class FakeClient(ClientBase):
        pass

    client = FakeClient("지우")
    win = MainWindow(client=client, local_state=store, role="guest", settings=AppSettings())
    client.connectionChanged.emit(True)
    now = int(time.time() * 1000)

    def note(nid, html, **more):
        return {"id": nid, "version": 1, "color": "#FFE066", "width": 300, "height": 240,
                "content": html, "created_by": "지우", "updated_at": now, **more}

    client._dispatch("welcome", {
        "users": ["지우"], "host": "지우", "locks": {}, "heartbeat_ms": 3000,
        "folders": [{"id": "f1", "name": "거래처", "color": "#BAFFC9", "private_owner": None}],
        "notes": [note("a", "<p>안녕 인사</p><p>반갑습니다</p>"),
                  note("b", "<p>연락처</p><p>다온유통 견적</p>", folder_id="f1"),
                  note("c", "<p>Café 메뉴</p><p>#회의 아메리카노</p>"),
                  note("d", "<p>회의록</p><p>@서연 확인</p>")]})
    qapp.processEvents()
    yield win
    win._force_quit = True
    win._teardown_stickies()
    win.close()
    win.deleteLater()
    qapp.processEvents()


def shown(win) -> set[str]:
    return {nid for nid, card in win._cards.items() if not card.isHidden()}


def test_main_search_folds_ands_and_uses_wildcards(window):
    window._search_input.setText("cafe 아메리카노")
    assert shown(window) == {"c"}
    window._search_input.setText("회*록")
    assert shown(window) == {"d"}
    window._search_input.setText("#회의")
    assert shown(window) == {"c"}                 # 태그만, '회의록' 은 아니다


def test_main_search_finds_first_sounds_in_folders_and_names(window):
    window._search_input.setText("ㄱㄹㅊ")
    assert shown(window) == {"b"}                 # 폴더 '거래처'
    window._search_input.setText("ㅅㅇ")
    assert shown(window) == {"d"}                 # @서연


def test_main_search_reads_the_composing_syllable(window):
    window._search_input.clear()
    compose(window._search_input, "아")
    assert shown(window) == {"a", "c"}            # 안녕, 아메리카노
    compose(window._search_input, "안")
    assert shown(window) == {"a"}


def test_main_search_tries_hangul_keys_only_when_nothing_matches(window):
    window._search_input.setText("dkssud")
    assert shown(window) == {"a"}
    assert window._status.currentMessage() == "한글로 바꿔 검색했습니다. 안녕"
    window._search_input.setText("cafe")
    assert shown(window) == {"c"} and window._status.currentMessage() == ""
    window._search_input.setText("zzzz")
    assert shown(window) == set() and window._empty_kind == "search"
