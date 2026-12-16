"""Excel 등에서 복사한 셀 범위를 메모의 표로 붙여넣기(app/sheet_paste.py)."""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData  # noqa: E402
from PySide6.QtGui import QColor, QImage, QTextTable  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n, sheet_paste  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui import theme  # noqa: E402
from app.ui.rich_text import RichTextEdit  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402

HEAD = """<html xmlns:o="urn:schemas-microsoft-com:office:office"
xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns="http://www.w3.org/TR/REC-html40">
<head><meta name=ProgId content=Excel.Sheet>
<style><!--table {mso-displayed-decimal-separator:"\\.";}
.xl15 {padding-top:1px; font-weight:400; text-align:general; vertical-align:middle;}
.xl63 {font-weight:700; text-align:center;}
.xl65 {text-align:center;}
--></style></head><body>"""

# Excel 이 적은 것을 줄였다: 좁은 열에서 가려진 글, 숨긴 행, 병합, 줄 바꿈, 폭 맞춤용 빈 행.
EXCEL = HEAD + """<table border=0 cellpadding=0 cellspacing=0 width=404>
 <col width=72 span=2 style='width:54pt'><col width=73><col width=78>
 <tr height=22 style='height:16.5pt'>
  <td height=22 class=xl63 width=72 style='height:16.5pt;width:54pt'>품목</td>
  <td class=xl63>수량</td><td class=xl63>금액</td><td class=xl63>비고</td></tr>
 <tr height=44><td class=xl15>복사용지 <span
  style='display:none'>A4</span></td>
  <td class=xl15 align=right>10</td><td class=xl15 align=right>50,000원</td>
  <td class=xl15>여러<br>
    줄</td></tr>
 <tr height=0 style='display:none'><td>숨긴 행</td><td>1</td><td>1</td><td></td></tr>
 <tr height=22><td colspan=2 class=xl65>합계</td><td align=right>146,000원</td>
  <td class=xl15>&lt;b&gt;<span style='display:none'>&amp;x&lt;/b&gt;</span></td></tr>
 <![if supportMisalignedColumns]>
 <tr height=0 style='display:none'><td width=72></td><td></td><td></td><td></td></tr>
 <![endif]>
</table></body></html>"""


def excel(rows) -> str:
    return HEAD + "<table>" + "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>"


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def clip(html, text="탭\t글"):
    """Excel 처럼 글, HTML, 그림을 함께 둔 클립보드."""
    mime = QMimeData()
    mime.setHtml(html)
    mime.setText(text)
    image = QImage(40, 20, QImage.Format_RGB32)
    image.fill(QColor("white"))
    mime.setImageData(image)
    return mime


def tables(edit):
    return [f for f in edit.document().rootFrame().childFrames() if isinstance(f, QTextTable)]


def texts(table):
    out = []
    for r in range(table.rows()):
        row = []
        for c in range(table.columns()):
            cell = table.cellAt(r, c)
            cur = cell.firstCursorPosition()
            cur.setPosition(cell.lastPosition(), cur.MoveMode.KeepAnchor)
            row.append(cur.selectedText().replace(" ", "\n").replace(" ", "\n"))
        out.append(row)
    return out


# ── 읽기 ──

def test_a_range_from_excel_is_read_as_it_looked():
    sheet = sheet_paste.read(EXCEL)
    assert (sheet.rows, sheet.cols, sheet.cut) == (3, 4, False)
    assert sheet.plain().split("\n") == [
        "품목\t수량\t금액\t비고", "복사용지 A4\t10\t50,000원\t여러 줄", "합계\t\t146,000원\t<b>&x</b>"]
    head, body, foot = sheet.grid
    assert all(c.bold and c.align == "center" for c in head)
    assert not body[0].bold and [c.align for c in body] == ["", "right", "right", ""]
    assert (foot[0].cols, foot[1], foot[0].align) == (2, None, "center")
    assert body[3].text == "여러\n줄"


def test_text_spilling_over_the_next_cell_is_not_a_merge():
    html = HEAD + ("<table><tr><td colspan=2 style='mso-ignore:colspan'>넘쳐 보이는 긴 글</td>"
                   "<td>끝</td></tr><tr><td>1</td><td>2</td><td>3</td></tr></table>")
    first = sheet_paste.read(html).grid[0]
    assert [c.text for c in first] == ["넘쳐 보이는 긴 글", "", "끝"]
    assert all(c.cols == 1 for c in first)


def test_narrow_numbers_hidden_columns_and_tall_merges():
    html = HEAD + ("<table><col width=10><col width=0 style='display:none'><col width=10>"
                   "<tr><td rowspan=2>가</td><td>숨김</td><td x:num='46000'>####</td></tr>"
                   "<tr><td>숨김</td><td>나</td></tr></table>")
    sheet = sheet_paste.read(html)
    assert [[c.text if c else None for c in r] for r in sheet.grid] == [["가", "46000"],
                                                                       [None, "나"]]


def test_google_sheets_and_calc_ranges_are_tables_but_web_tables_are_not():
    body = "<table><colgroup><col width=100></colgroup><tr><td>가</td><td>나</td></tr></table>"
    assert sheet_paste.read("<google-sheets-html-origin>" + body).cols == 2
    assert sheet_paste.read('<meta name="generator" content="LibreOffice 24.8">' + body).cols == 2
    assert sheet_paste.read("<html><body>" + body) is None
    assert sheet_paste.read(HEAD + "<p>표 없음</p>") is None


def test_a_whole_column_loses_its_empty_tail_and_a_big_range_is_cut():
    sheet = sheet_paste.read(excel([["가", ""], ["나", ""]] + [["", ""]] * 40))
    assert (sheet.rows, sheet.cols, sheet.cut) == (2, 1, False)
    big = sheet_paste.read(excel([[r * c for c in range(1, 41)] for r in range(1, 301)]))
    assert big.cut and big.cols == sheet_paste.MAX_COLS
    assert big.rows * big.cols <= sheet_paste.MAX_CELLS
    assert sheet_paste.read(excel([["", ""]] * 3)) is None


def test_broken_markup_never_raises():
    for html in (HEAD + "<table><tr><td rowspan=99999 colspan=99999>가", HEAD + "<table>",
                 HEAD + "<table><tr><td>가</table><table><tr><td>나</table>",
                 HEAD + "<table><tr><td><table><tr><td>안</td></tr></table></td></tr></table>",
                 HEAD + "<table><tr><td colspan=-3 rowspan=x>가</td></tr></table>"):
        started = time.monotonic()
        sheet = sheet_paste.read(html)
        assert sheet is None or (sheet.rows <= 200 and sheet.cols <= 30)
        assert time.monotonic() - started < 2


# ── 붙여넣기 ──

def test_pasting_a_range_makes_one_table_at_once_and_one_undo_takes_it_back():
    edit = RichTextEdit()
    edit.setPlainText("앞")
    edit.moveCursor(edit.textCursor().MoveOperation.End)
    edit.insertFromMimeData(clip(EXCEL))
    assert len(tables(edit)) == 1
    table = tables(edit)[0]
    got = texts(table)
    assert got[0] == ["품목", "수량", "금액", "비고"] and got[1][3] == "여러\n줄"
    assert table.cellAt(2, 0).columnSpan() == 2
    assert table.cellAt(0, 0).firstCursorPosition().blockFormat().alignment() & 0x4
    assert "<img" not in edit.toHtml()                  # 그림은 넣지 않는다
    again = RichTextEdit()
    again.setHtml(edit.toHtml())                        # 저장했다 열어도 같다
    assert texts(tables(again)[0]) == got
    assert tables(again)[0].cellAt(2, 0).columnSpan() == 2
    edit.undo()
    assert edit.toPlainText() == "앞" and not tables(edit)


def test_the_range_can_be_turned_into_text_afterwards():
    edit = RichTextEdit()
    edit.insertFromMimeData(clip(EXCEL))
    assert edit.attach_button().text() == i18n.t("attach.paste_button")
    edit._switch_attachment("text")
    assert not tables(edit) and "복사용지 A4\t10\t50,000원" in edit.toPlainText()
    edit._switch_attachment("table")
    assert len(tables(edit)) == 1


def test_one_cell_stays_text_without_a_picture():
    edit = RichTextEdit()
    edit.insertFromMimeData(clip(excel([["5,000원"]]), "5,000원\r\n"))
    assert edit.toPlainText() == "5,000원" and "<img" not in edit.toHtml()


def test_web_tables_still_paste_as_text():
    edit = RichTextEdit()
    mime = QMimeData()
    mime.setHtml("<table><tr><td>가</td><td>나</td></tr></table>")
    mime.setText("가\t나")
    edit.insertFromMimeData(mime)
    assert edit.toPlainText() == "가\t나" and not tables(edit)


def test_pasting_inside_a_table_fills_the_cells_from_there():
    edit = RichTextEdit()
    edit.insertFromMimeData(clip(excel([["1", "2"], ["3", "4"]])))
    table = tables(edit)[0]
    edit.setTextCursor(table.cellAt(1, 1).firstCursorPosition())
    edit.insertFromMimeData(clip(excel([["가", "나"], ["다", "라"]])))
    assert len(tables(edit)) == 1
    assert texts(table) == [["1", "2", ""], ["3", "가", "나"], ["", "다", "라"]]
    edit.undo()
    assert texts(table) == [["1", "2"], ["3", "4"]]


def test_filling_a_table_stops_at_the_same_limit():
    edit = RichTextEdit()
    cuts = []
    edit.sheetCut.connect(lambda *a: cuts.append(a))
    edit.insertFromMimeData(clip(excel([["1"] * 10] * 2)))
    table = tables(edit)[0]
    edit.setTextCursor(table.cellAt(1, 5).firstCursorPosition())
    edit.insertFromMimeData(clip(excel([["가"] * 15] * 130)))
    assert table.columns() == 20 and table.rows() == sheet_paste.MAX_CELLS // 20
    assert cuts == [(99, 15)]


def test_a_note_says_when_only_the_front_part_was_added(qapp):
    note = StickyNoteWidget({"id": "n", "version": 1, "color": "#FFE066", "width": 320,
                             "height": 300, "content": ""}, "지우", settings=AppSettings())
    note.show()
    note.enter_edit_mode()
    # 앞선 시험이 앱 글꼴을 등록했으면 글자가 좁다. 어느 글꼴이든 본문보다 넓은 표로 본다.
    note._text.insertFromMimeData(clip(excel([["12,000원"] * 15] * 300)))
    assert tables(note._text)[0].rows() == 133
    assert "133행 15열" in note._lock_label.text()
    qapp.processEvents()
    assert note.width() > 320                       # 표가 본문보다 넓으면 메모를 넓힌다
    note.close()
