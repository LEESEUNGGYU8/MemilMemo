"""확인창과 알림창의 줄 나눔(offscreen)."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont, QFontMetrics  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QWidget  # noqa: E402

from app import i18n  # noqa: E402
from app.ui import confirm, theme, window_frame  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def font(qapp):
    f = QFont(theme.load_application_fonts("ko"))
    f.setPixelSize(13)
    return f


def widths(text: str, font: QFont) -> list[int]:
    fm = QFontMetrics(font)
    return [fm.horizontalAdvance(line) for line in text.split("\n")]


def test_short_text_is_left_alone(font):
    assert confirm.break_lines("메모를 삭제합니다.", font) == "메모를 삭제합니다."
    assert confirm.break_lines("첫 줄\n둘째 줄", font) == "첫 줄\n둘째 줄"


def test_sentences_are_split_before_words(font):
    text = ("사본 메모를 기준으로 이 PC를 공유 PC로 설정합니다. "
            "프로그램을 종료 후 다시 시작합니다.")
    width = QFontMetrics(font).horizontalAdvance(text) - 10
    assert confirm.break_lines(text, font, width) == (
        "사본 메모를 기준으로 이 PC를 공유 PC로 설정합니다.\n"
        "프로그램을 종료 후 다시 시작합니다.")


def test_short_sentences_share_a_line_when_they_fit(font):
    text = "포트를 열 수 없습니다. 다른 포트를 고르세요. 그래도 안 되면 다시 켜 보세요."
    fm = QFontMetrics(font)
    width = fm.horizontalAdvance("포트를 열 수 없습니다. 다른 포트를 고르세요.") + 4
    assert confirm.break_lines(text, font, width) == (
        "포트를 열 수 없습니다. 다른 포트를 고르세요.\n그래도 안 되면 다시 켜 보세요.")


def test_long_sentence_does_not_leave_one_word_on_the_last_line(font):
    text = "원래 공유 PC를 다시 쓸 수 없을 때만 하세요."
    fm = QFontMetrics(font)
    # 마지막 낱말 하나만 넘치는 폭. Qt 에 맡기면 '하세요.' 만 다음 줄로 간다.
    width = fm.horizontalAdvance(text) - 6
    lines = confirm.break_lines(text, font, width).split("\n")
    assert len(lines) == 2 and lines[1] != "하세요."
    first, second = widths("\n".join(lines), font)
    assert max(first, second) <= width and min(first, second) > width * 0.3
    # 한글 낱말은 가운데서 끊기지 않는다.
    assert " ".join(lines) == text


def test_text_without_spaces_breaks_after_a_comma(font):
    text = "ダウンロードしたファイルを確認できないため、インストールしませんでした。"
    width = QFontMetrics(font).horizontalAdvance(text) - 10
    assert confirm.break_lines(text, font, width) == (
        "ダウンロードしたファイルを確認できないため、\nインストールしませんでした。")


def test_a_path_too_long_for_one_line_is_still_shown_whole(font):
    path = "C:\\Users\\someone\\Documents\\" + "아주긴폴더이름" * 12 + "\\notes.sqlite3"
    out = confirm.break_lines(path, font, 300)
    assert out.replace("\n", "") == path and max(widths(out, font)) <= 300


def test_boxes_are_wide_enough_for_their_lines(qapp):
    """나눈 줄이 창 안에서 다시 접히지 않는다."""
    for lang in ("en", "ja", "zh-Hans", "zh-Hant", "es", "ko"):
        i18n.set_language(lang)
        box, _act, _cancel = confirm.build_ask(
            None, i18n.t("copies.btn_takeover"), i18n.t("copies.takeover_body"),
            action=i18n.t("copies.takeover_action"),
            detail=i18n.t("copies.takeover_detail"), danger=True)
        box.show()
        qapp.processEvents()
        labels = [box.head, box.note]
        for label in labels:
            fm = label.fontMetrics()
            for line in label.text().split("\n"):
                assert fm.horizontalAdvance(line) <= label.width(), (lang, line)
        # 첫 문장이 제목이다. 한 줄에 들어가면 그대로, 넘치면 두 줄로 나뉜다. 다음 문장과
        # 덧붙인 글은 그 아래에 한 줄씩 놓인다.
        first, _, rest = i18n.t("copies.takeover_body").partition("\n")
        fits = labels[0].fontMetrics().horizontalAdvance(first) <= confirm.MAX_LINE_WIDTH
        assert labels[0].text().count("\n") == (0 if fits else 1), (lang, labels[0].text())
        assert labels[1].text().split("\n") == [
            *filter(None, [rest]), i18n.t("copies.takeover_detail")], (lang, labels[1].text())
        box.close()
        box.deleteLater()
    i18n.set_language("ko")


# ── 창의 모양과 동작 ──

def _shown(qapp, box):
    box.setAttribute(Qt.WA_DontShowOnScreen)
    box.show()
    qapp.processEvents()
    return box


def _middle(box, w) -> int:
    return w.mapTo(box, w.rect().center()).y()


def test_the_question_is_the_title_beside_the_close_button(qapp):
    for text, detail in (("메모를 삭제할까요?", ""), ("메모를 삭제할까요?", "되돌릴 수 없습니다."),
                         ("새 메모로 되살릴까요?\n\n2026-12-24 15:20, 지민", "")):
        box = _shown(qapp, confirm.build_ask(None, "제목", text, action="실행", detail=detail)[0])
        close = window_frame.bar_of(box).close_button
        assert box.head.text() == text.split("\n")[0] and box.head.font().weight() == QFont.DemiBold
        assert abs(_middle(box, box.head) - _middle(box, close)) <= 1
        head = box.head.mapTo(box, QPoint())
        assert head.x() == 20
        # 글과 닫기 단추는 겹치지 않고, 단추 줄은 오른쪽 여백 20px 에서 끝난다.
        assert head.x() + box.head.width() <= close.mapTo(box, QPoint()).x()
        right = max(b.geometry().right() for b in (box.action_button, box.cancel_button)) + 1
        assert box.width() - right == 20 and box.width() >= 320
        assert min(b.width() for b in (box.action_button, box.cancel_button)) >= 96
        assert box.note.isVisible() == (bool(detail) or "\n" in text)
        box.close()
        box.deleteLater()


def test_boxes_open_without_a_focus_ring(qapp):
    """취소가 기본 단추다. 열리자마자 파란 테두리를 두르지는 않는다."""
    for box in (confirm.build_ask(None, "제목", "할까요?", action="실행")[0],
                confirm.build_notify(None, "제목", "저장했습니다.")):
        _shown(qapp, box)
        assert (box.cancel_button or box.action_button).isDefault()
        assert not any(b.property("kbFocus") for b in box.findChildren(QPushButton))
        box.close()
        box.deleteLater()


def _answer(qapp, act) -> bool:
    """확인창을 열고 ``act(창)`` 을 한 뒤의 답."""
    def later():
        box = QApplication.activeModalWidget()
        assert isinstance(box, confirm.ConfirmBox)
        act(box)
    QTimer.singleShot(0, later)
    return confirm.ask(None, "메모 삭제", "메모를 삭제할까요?", action="삭제", danger=True)


def test_only_the_action_button_says_yes(qapp):
    assert _answer(qapp, lambda box: box.action_button.click()) is True
    assert _answer(qapp, lambda box: box.cancel_button.click()) is False
    assert _answer(qapp, lambda box: window_frame.bar_of(box).close_button.click()) is False
    assert _answer(qapp, lambda box: QTest.keyClick(box, Qt.Key_Escape)) is False
    assert _answer(qapp, lambda box: QTest.keyClick(box, Qt.Key_Return)) is False


def test_closed_boxes_do_not_pile_up_in_their_window(qapp):
    host = QWidget()
    QTimer.singleShot(0, lambda: QApplication.activeModalWidget().accept())
    confirm.notify(host, "알림", "저장했습니다.")
    qapp.sendPostedEvents(None, 52)          # QEvent.DeferredDelete
    assert not host.findChildren(QDialog)
    host.deleteLater()


def test_copy_takes_the_words_as_they_were_written(qapp, monkeypatch):
    path = "C:\\" + "아주 긴 폴더 이름\\" * 8 + "a.exe"
    box = _shown(qapp, confirm.build_notify(None, "제목", "찾을 수 없습니다.\n" + path))
    copied = []

    class _Clipboard:
        setText = staticmethod(copied.append)

    monkeypatch.setattr(confirm.QGuiApplication, "clipboard", staticmethod(lambda: _Clipboard))
    assert "\n" in box.note.text()
    QTest.keyClick(box, Qt.Key_C, Qt.ControlModifier)
    assert copied == ["찾을 수 없습니다.\n" + path]
    box.close()
    box.deleteLater()


def test_progress_changes_only_the_line_below(qapp):
    box = _shown(qapp, confirm.build_progress(None, "업데이트", "다운로드하는 중입니다.", "0%"))
    size, at = box.size(), box.cancel_button.pos()
    box.set_detail("100%")
    qapp.processEvents()
    assert box.note.text() == "100%" and box.action_button is None
    assert box.isModal()
    assert (box.size(), box.cancel_button.pos()) == (size, at)
    ended = []
    box.finished.connect(ended.append)
    box.cancel_button.click()
    assert ended == [QDialog.Rejected]
    box.deleteLater()
