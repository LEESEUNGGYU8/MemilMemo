"""파일 종류별로 첨부: 메모 편집기에 놓거나 붙여 넣은 파일, '첨부 방식' 단추, 설정의 기본."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QUrl  # noqa: E402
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
    assert edit.link_modes("file://server/share/a.pdf") == ["link", "slides"]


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
