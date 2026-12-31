"""파일 종류별로 첨부: 메모 편집기에 놓거나 붙여 넣은 파일, '첨부 방식' 단추, 설정의 기본."""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QUrl, Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui import theme  # noqa: E402
from app.ui.rich_text import MARKER_PROP, RichTextEdit  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def files_mime(*paths) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def test_a_text_file_goes_in_as_text_and_can_switch_to_a_link(qapp, tmp_path):
    txt = tmp_path / "회의.txt"
    txt.write_text("첫 줄\n둘째 줄", encoding="utf-8")
    edit = RichTextEdit()
    edit.insertFromMimeData(files_mime(txt))
    assert "첫 줄" in edit.toPlainText() and "둘째 줄" in edit.toPlainText()
    button = edit.attach_button()
    assert button is not None and button.text().startswith("첨부 방식")
    edit._switch_attachment("link")
    assert "첫 줄" not in edit.toPlainText() and "회의.txt" in edit.toPlainText()
    assert edit.attach_button() is None         # 링크로 바꾼 뒤에는 우클릭 메뉴에서 바꾼다
    edit.document().undo()          # 바꾸기 전으로(한 번에)
    assert "첫 줄" in edit.toPlainText() and "회의.txt" not in edit.toPlainText()
    edit.document().undo()          # 첨부 전으로(한 번에 빠진다)
    assert edit.toPlainText().strip() == ""


def test_typing_hides_the_attach_button(qapp, tmp_path):
    txt = tmp_path / "a.txt"
    txt.write_text("글", encoding="utf-8")
    edit = RichTextEdit()
    edit.insertFromMimeData(files_mime(txt))
    assert edit.attach_button() is not None
    edit.textCursor().insertText("더")
    assert edit.attach_button() is None


def test_a_csv_becomes_a_table_and_a_pdf_stays_a_link(qapp, tmp_path):
    csv = tmp_path / "단가.csv"
    csv.write_text("품목,단가\n복사용지,5000\n토너,32000\n", encoding="utf-8")
    pdf = tmp_path / "견적.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    edit = RichTextEdit()
    edit.insertFromMimeData(files_mime(csv, pdf))
    tables = [f for f in edit.document().rootFrame().childFrames()]
    assert tables and "복사용지" in edit.toPlainText()
    assert "견적.pdf" in edit.toPlainText()
    assert edit.attach_button() is None          # PDF 는 링크 하나뿐이다


def test_settings_can_make_text_files_links(qapp, tmp_path):
    txt = tmp_path / "b.txt"
    txt.write_text("본문", encoding="utf-8")
    edit = RichTextEdit()
    edit.set_attach_modes({"text": "link"})
    edit.insertFromMimeData(files_mime(txt))
    assert "본문" not in edit.toPlainText() and "b.txt" in edit.toPlainText()


def test_a_right_drag_asks_how_to_attach(qapp, tmp_path, monkeypatch):
    txt = tmp_path / "c.txt"
    txt.write_text("내용", encoding="utf-8")
    edit = RichTextEdit()
    monkeypatch.setattr(edit, "_drop_mode_menu", lambda paths: "both")
    edit._right_drag = True
    mode = edit._drop_mode_menu([str(txt)])
    edit.attach_files([str(txt)], mode)
    text = edit.toPlainText()
    assert "내용" in text and "c.txt" in text


def test_markdown_lists_become_note_lists_only_inside_the_attachment(qapp, tmp_path):
    md = tmp_path / "할 일.md"
    md.write_text("# 할 일\n\n- [ ] 토너 주문\n- [x] 견적 회신\n- 메모\n", encoding="utf-8")
    note = StickyNoteWidget({"id": "n", "content": "<p>1. 그대로 둘 글</p>",
                             "color": "#FFE066"}, "지우", settings=AppSettings())
    doc = note._text.document()
    cursor = note._text.textCursor()
    cursor.movePosition(QTextCursor.End)
    note._text.setTextCursor(cursor)
    note._text.insertFromMimeData(files_mime(md))
    first = doc.begin()
    assert first.text().startswith("1. 그대로")          # 원래 줄의 '1.' 은 번호로 바뀌지 않는다
    marked = []
    block = doc.begin()
    while block.isValid():
        if block.blockFormat().intProperty(MARKER_PROP):
            marked.append(block.text())
        block = block.next()
    assert any("토너 주문" in t for t in marked) and any("메모" in t for t in marked)
    note._teardown = True
    note.close()


def test_a_mode_chosen_after_the_edit_ended_waits_for_the_edit(qapp, tmp_path):
    """편집이 끝난 메모에서는 문(switch_gate)이 닫혀 있다. 화면만 바꾸고 저장하지 않는 일이 없다."""
    txt = tmp_path / "회의.txt"
    txt.write_text("첫 줄", encoding="utf-8")
    edit = RichTextEdit()
    edit.insertFromMimeData(files_mime(txt))
    asked = []
    edit.switch_gate = lambda mode: bool(asked.append(mode))
    edit._switch_attachment("link")
    assert asked == ["link"] and "첫 줄" in edit.toPlainText()
    assert edit.attach_button() is not None             # 편집을 받으면 이어서 바꾼다
    edit.switch_gate = lambda mode: True
    edit._switch_attachment("link")
    assert "첫 줄" not in edit.toPlainText() and "회의.txt" in edit.toPlainText()


def test_a_link_offers_the_modes_of_its_file(qapp, tmp_path):
    """링크의 우클릭 메뉴: 방식이 둘 이상인 파일만. 없는 파일과 웹 링크에는 없고, 네트워크
    경로는 파일에 닿지 않고 이름만 본다."""
    from app import file_links as fl
    edit = RichTextEdit()
    txt, docx, etc = tmp_path / "회의.txt", tmp_path / "보고.docx", tmp_path / "자료.bin"
    for path in (txt, docx, etc):
        path.write_text("첫 줄", encoding="utf-8")
    href = {p: fl.path_to_href(str(p)) for p in (txt, docx, etc)}
    assert edit.link_modes(href[txt]) == ["text", "link", "both"]
    assert edit.link_modes(href[docx]) == ["link", "text"]
    assert edit.link_modes(fl.path_to_href(str(tmp_path), is_dir=True)) == ["link", "list"]
    gone = fl.path_to_href(str(tmp_path / "없음.txt"))
    for other in (href[etc], gone, "https://example.com/a.txt", r"file://server/share/a.txt",
                  "file://server/share/a.pdf"):
        assert edit.link_modes(other) == []
    edit.media_insert = lambda *_a: None
    # Mac 은 연결하지 않은 공유 폴더의 파일을 읽을 수 없으므로 링크로만 다룬다.
    assert edit.link_modes("file://server/share/a.pdf") == (
        [] if sys.platform == "darwin" else ["link", "slides", "file"])


def test_a_link_changes_in_place(qapp, tmp_path):
    from app import file_links as fl
    txt = tmp_path / "회의.txt"
    txt.write_text("첫 줄", encoding="utf-8")
    edit = RichTextEdit()
    edit.insert_file_links([str(txt)])
    edit.textCursor().insertBlock()
    edit.insert_file_links([str(txt)])
    href = fl.path_to_href(str(txt))
    second = edit.toPlainText().rindex("회의.txt") + 1
    edit.switch_link(second, href, "text")
    lines = [line.strip() for line in edit.toPlainText().split("\n")]
    assert lines[0].endswith("회의.txt") and lines[1] == "첫 줄"
    assert edit.attach_button() is not None             # 글에는 우클릭 메뉴가 없으므로 단추를 단다
    edit.document().undo()
    assert edit.toPlainText().count("회의.txt") == 2
    # 그사이 글이 밀렸으면 같은 주소의 링크를 찾는다. 사라졌으면 아무 일도 없다.
    edit.switch_link(0, href, "text")
    assert edit.toPlainText().count("회의.txt") == 1
    edit.setPlainText("글")
    edit.switch_link(0, href, "text")
    assert edit.toPlainText() == "글"


# ── 링크 옆의 '첨부 방식' 단추가 놓이는 자리 ──

def shown_edit(width: int = 600, height: int = 200) -> RichTextEdit:
    edit = RichTextEdit()
    edit.media_insert = lambda *_a: None        # 슬라이드로 바꿀 수 있어야 PDF 링크에 단추가 뜬다
    edit.setAttribute(Qt.WA_DontShowOnScreen)
    edit.resize(width, height)
    edit.show()
    return edit


def attach_pdf(edit, tmp_path, name: str = "발표.pdf"):
    """PDF 를 링크로 첨부하고 (단추의 자리, 링크 끝의 커서 자리, 링크 끝의 커서)를 돌려준다."""
    pdf = tmp_path / name
    pdf.write_bytes(b"%PDF-1.4\n")
    edit.insertFromMimeData(files_mime(pdf))
    QApplication.processEvents()
    return chip_and_row(edit, name)


def chip_and_row(edit, name: str):
    run = edit.link_at(edit.toPlainText().index(name[:2]) + 1)
    end = edit._cursor_at(run[1])
    return edit.attach_button().geometry(), edit.cursorRect(end), end


def narrow_to(edit, viewport_width: int, viewport_height: int | None = None) -> None:
    """뷰포트가 이 크기가 되게 편집기를 줄인다."""
    view = edit.viewport()
    edit.resize(edit.width() - view.width() + viewport_width,
                edit.height() if viewport_height is None
                else edit.height() - view.height() + viewport_height)
    QApplication.processEvents()


def test_the_link_button_is_centred_on_the_link_text(qapp, tmp_path):
    """단추는 링크 끝에서 8px 뒤에 있다. 단추의 가운데는 줄 상자의 가운데가 아니라 링크
    글자의 가운데(기준선에서 대문자 높이의 절반 위)에 온다."""
    from app.ui.attach_chip import cap_middle
    edit = shown_edit()
    chip, row, end = attach_pdf(edit, tmp_path)
    assert chip.left() == row.right() + 8
    line = end.block().layout().lineForTextPosition(end.positionInBlock())
    font = end.charFormat().font().resolve(edit.document().defaultFont())
    middle = row.top() + line.ascent() - cap_middle(font)
    assert abs(chip.top() + chip.height() / 2 - middle) <= 1
    # 글자가 커도 같다(줄은 높아지고 단추는 그 글자의 가운데에 온다).
    edit.clear()
    big = edit.currentCharFormat()
    big.setFontPointSize(24)
    edit.setCurrentCharFormat(big)
    chip, row, end = attach_pdf(edit, tmp_path)
    line = end.block().layout().lineForTextPosition(end.positionInBlock())
    font = end.charFormat().font().resolve(edit.document().defaultFont())
    assert font.pointSizeF() == 24
    middle = row.top() + line.ascent() - cap_middle(font)
    assert abs(chip.top() + chip.height() / 2 - middle) <= 1
    assert row.top() <= chip.top() and chip.bottom() <= row.bottom()       # 줄 밖으로 나가지 않는다


def test_the_button_text_is_in_the_middle_of_its_box(qapp):
    """단추 안의 글자: 위 여백과 아래 여백이 같다(스타일을 입힌 QToolButton 은 글꼴의 위쪽
    여백만큼 글자가 아래로 내려갔다). 앱의 글꼴로 그려 픽셀을 센다."""
    from PySide6.QtGui import QFont, QFontDatabase
    from app import config
    from app.ui.attach_chip import AttachChip
    known = set(QFontDatabase.families())
    font_id = QFontDatabase.addApplicationFont(str(config.FONT_PATH))
    family = QFontDatabase.applicationFontFamilies(font_id)[0]
    try:
        for text, in_line in (("HEH", True), ("첨부 방식", True), ("HEH", False)):
            chip = AttachChip(text, in_line=in_line)
            font = QFont(chip.font())
            font.setFamily(family)
            chip.setFont(font)
            image = chip.grab().toImage()
            scale = image.devicePixelRatio()
            dark = [y for y in range(image.height())
                    if any(image.pixelColor(x, y).lightness() < 140
                           for x in range(int(9 * scale), int(30 * scale)))]
            above, below = dark[0], image.height() - 1 - dark[-1]
            assert abs(above - below) <= 1 * scale, (text, above, below)
    finally:
        if family not in known:         # 앞선 시험이 등록해 둔 글꼴이면 그대로 둔다
            QFontDatabase.removeApplicationFont(font_id)


def test_the_link_button_does_not_cover_a_name_that_fills_the_row(qapp, tmp_path):
    """링크가 줄 끝까지 차면 단추는 줄 바로 아래에, 링크 끝에 맞춰 놓인다. 아래가 화면 밖이면
    줄 위에 놓인다. 폭이 바뀌면 다시 놓인다."""
    edit = shown_edit()
    edit.setPlainText("첫 줄\n둘째 줄\n")
    edit.moveCursor(QTextCursor.End)
    chip, row, _end = attach_pdf(edit, tmp_path, "회의 자료 정리본.pdf")
    assert chip.left() == row.right() + 8 and chip.top() < row.bottom()      # 넓을 때는 같은 줄
    narrow_to(edit, row.right() + 20)
    chip, row, _end = chip_and_row(edit, "회의 자료 정리본.pdf")
    assert chip.top() == row.bottom() + 1 + 2 and chip.right() == row.right() - 1
    narrow_to(edit, row.right() + 20, row.bottom() + 8)
    chip, row, _end = chip_and_row(edit, "회의 자료 정리본.pdf")
    assert chip.bottom() + 1 + 2 == row.top() and chip.right() == row.right() - 1
    narrow_to(edit, 600, 200)
    chip, row, _end = chip_and_row(edit, "회의 자료 정리본.pdf")
    assert chip.left() == row.right() + 8 and chip.top() < row.bottom()


def test_text_after_the_link_decides_where_the_button_goes(qapp, tmp_path):
    """링크 뒤에 글이 이어지면 단추는 그 줄의 글이 끝난 뒤에 놓인다. 줄 끝에 자리가 모자라면
    같은 줄의 오른쪽 끝에 붙는다(넘친 만큼만 글을 가리고, 링크는 가리지 않는다)."""
    edit = shown_edit()
    edit.setPlainText("앞글 뒷글이 이어집니다")
    cursor = edit.textCursor()
    cursor.setPosition(3)
    edit.setTextCursor(cursor)
    chip, row, end = attach_pdf(edit, tmp_path)
    tail = QTextCursor(end)
    tail.movePosition(QTextCursor.MoveOperation.EndOfLine)
    row_end = edit.cursorRect(tail).right()
    assert row_end > row.right() + 40 and chip.left() == row_end + 8
    narrow_to(edit, row_end + 8 + chip.width() + 4 - 3)        # 3px 모자란다: 간격이 5px 로 준다
    chip, row, _end = chip_and_row(edit, "발표.pdf")
    assert chip.left() == row_end + 5 and chip.top() < row.bottom()
    narrow_to(edit, row_end + 30)
    chip, row, _end = chip_and_row(edit, "발표.pdf")
    assert chip.right() == edit.viewport().width() - 4 - 1 and chip.top() < row.bottom()
    assert chip.left() > row.right()                # 링크는 가리지 않는다


def test_the_button_opens_the_app_menu_under_it(qapp, tmp_path, monkeypatch):
    """단추를 누르면 그 왼쪽 아래에 방식 목록이 뜬다. 지금 방식에 체크가 있고, 다른 방식을
    고르면 바뀐다."""
    from PySide6.QtCore import QPoint
    from app.ui import edit_menu
    txt = tmp_path / "회의.txt"
    txt.write_text("첫 줄", encoding="utf-8")
    edit = shown_edit()
    edit.insertFromMimeData(files_mime(txt))
    button = edit.attach_button()
    seen = {}

    def run(menu, pos):
        seen["at"] = pos
        seen["rows"] = [(a.text(), a.isChecked()) for a in menu.actions()]
        next(a for a in menu.actions() if a.text() == "링크").trigger()

    monkeypatch.setattr(edit_menu, "run_menu", run)
    under = button.mapToGlobal(QPoint(0, button.height() + 2))
    button.click()
    assert seen["at"] == under
    assert seen["rows"] == [("글", True), ("링크", False), ("글과 링크", False),
                            ("파일", False)]
    assert "첫 줄" not in edit.toPlainText() and "회의.txt" in edit.toPlainText()


def test_clearing_the_note_while_the_button_is_up_is_safe(qapp, tmp_path):
    """단추가 떠 있는 동안 문서가 비워져도(다른 PC 가 본문을 지웠다) 죽지 않는다. 문서를 비우는
    도중에 들고 있던 커서를 놓으면 Qt 가 죽은 커서를 목록에 되살려 다음 편집에서 죽는다.
    커서는 이벤트 루프로 돌아간 뒤에 놓는다."""
    txt = tmp_path / "a.txt"
    txt.write_text("글", encoding="utf-8")
    for _round in range(20):
        edit = RichTextEdit()
        edit.insertFromMimeData(files_mime(txt))
        assert edit.attach_button() is not None
        held = []
        edit.document().contentsChange.connect(lambda *_a, e=edit: held.append(len(e._attach_dead)))
        edit.clear()
        assert edit.attach_button() is None and held and held[0] == 1    # 비우는 도중에는 쥐고 있다
        cursor = edit.textCursor()
        for _line in range(30):
            cursor.insertText("다시 쓴 글")
            cursor.insertBlock()
        QApplication.processEvents()
        assert edit._attach_dead == []
        edit.deleteLater()
    QApplication.processEvents()
