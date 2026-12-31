"""소개 그림에 넣을 예시 파일과 Excel 모양 창을 그린다.

``shots_readme.py`` 의 sheet, agent, media 장면이 쓴다. 남의 그림이나 실제 화면은 쓰지 않고
모두 여기서 그린다. 글은 ``demo_content.py`` 의 sheet, agent, video, slides 에 있다.

    sheet_window   견적서를 연 Excel 모양의 창(복사한 셀 범위에 점선 테두리)
    chat_window    AI 에이전트에 메모를 부탁한 대화 창(특정 제품의 모양이나 로고는 그리지 않는다)
    sheet_html     그 범위를 Excel 이 클립보드에 두는 꼴의 HTML
    write_deck     발표 자료 PDF(표지, 막대 그래프, 차례)
    write_video    포장 안내 영상(한 장면이 이어지는 AVI)
"""
from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QApplication

GREEN, GREEN_DARK = "#1E7145", "#185C37"
GRID, HEAD, CHROME = "#D9D9D9", "#F0F0F0", "#F3F3F3"
LEFT, CENTER, RIGHT = (Qt.AlignLeft | Qt.AlignVCenter, Qt.AlignHCenter | Qt.AlignVCenter,
                       Qt.AlignRight | Qt.AlignVCenter)


def _text(p: QPainter, rect: QRectF, text: str, px: int, color: str, *,
          bold: bool = False, align=LEFT) -> None:
    f = QFont(QApplication.font())
    f.setPixelSize(px)
    f.setWeight(QFont.Bold if bold else QFont.Normal)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(rect, int(align), text)


def _window_buttons(p: QPainter, width: float, cy: float, color: str) -> None:
    """창 오른쪽 위의 최소화, 최대화, 닫기."""
    p.setPen(QPen(QColor(color), 1.1))
    p.setBrush(Qt.NoBrush)
    p.drawLine(QPointF(width - 104, cy + .5), QPointF(width - 94, cy + .5))
    p.drawRect(QRectF(width - 66.5, cy - 4.5, 9, 9))
    p.drawLine(QPointF(width - 28, cy - 4.5), QPointF(width - 18, cy + 5.5))
    p.drawLine(QPointF(width - 18, cy - 4.5), QPointF(width - 28, cy + 5.5))


# ── Excel ───────────────────────────────────────────────────────────────

_COLS = (34, 178, 84, 124, 90)          # 행 번호, A, B, C, D
_ROW = 25


def sheet_window(sheet: dict) -> QPixmap:
    """견적서를 연 Excel 모양의 창. 품목부터 합계까지 선택해 복사한 모습이다."""
    rows = sheet["rows"]
    lines = len(rows) + 3               # 합계와 빈 행 둘
    width = sum(_COLS)
    top = 36 + 28 + 38 + 26             # 제목, 탭, 도구, 수식
    height = top + 21 + _ROW * lines + 27
    out = QPixmap(width, height)
    out.fill(QColor("#FFFFFF"))
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)

    # 제목 줄과 탭
    p.fillRect(0, 0, width, 64, QColor(GREEN))
    _text(p, QRectF(14, 0, width - 160, 36), sheet["file"], 13, "#FFFFFF", bold=True)
    _window_buttons(p, width, 18, "#FFFFFF")
    x = 8.0
    for i, name in enumerate(sheet["ribbon"]):
        f = QFont(QApplication.font())
        f.setPixelSize(13)
        f.setWeight(QFont.Bold)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(name) + 22
        if i == 1:
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(x, 38, w, 34), 5, 5)
            p.save()
            p.setClipRect(QRectF(0, 36, width, 28))
            p.fillPath(shape, QColor(CHROME))
            p.restore()
        _text(p, QRectF(x, 37, w, 27), name, 13, GREEN if i == 1 else "#FFFFFF",
              bold=i == 1, align=CENTER)
        x += w

    # 도구 줄
    p.fillRect(0, 64, width, 38, QColor(CHROME))
    _tools(p, 64 + 19)
    p.setPen(QColor("#D4D4D4"))
    p.drawLine(0, 101, width, 101)

    # 이름 상자와 수식
    _text(p, QRectF(10, 102, 60, 25), "A1", 12, "#1F1F1F")
    p.setPen(QColor("#D4D4D4"))
    p.drawLine(72, 102, 72, 127)
    f = QFont("Georgia")
    f.setPixelSize(13)
    f.setItalic(True)
    p.setFont(f)
    p.setPen(QColor("#6B6B6B"))
    p.drawText(QRectF(82, 102, 24, 25), int(LEFT), "fx")
    _text(p, QRectF(110, 102, 200, 25), rows[0][0], 12, "#1F1F1F")

    # 열과 행의 머리
    p.setRenderHint(QPainter.Antialiasing, False)
    p.fillRect(0, top, width, 21, QColor(HEAD))
    p.fillRect(0, top, _COLS[0], height - top - 27, QColor(HEAD))
    picked = len(rows) + 1
    x = _COLS[0]
    for i, w in enumerate(_COLS[1:]):
        if i < 3:
            p.fillRect(x, top, w, 21, QColor("#CFE5D8"))
        _text(p, QRectF(x, top, w, 21), "ABCD"[i], 12, GREEN if i < 3 else "#5A5A5A",
              bold=i < 3, align=CENTER)
        x += w
    for r in range(lines):
        y = top + 21 + r * _ROW
        if r < picked:
            p.fillRect(0, y, _COLS[0], _ROW, QColor("#CFE5D8"))
        _text(p, QRectF(0, y, _COLS[0], _ROW), str(r + 1), 12,
              GREEN if r < picked else "#5A5A5A", bold=r < picked, align=CENTER)
    # 칸의 선
    p.setPen(QColor(GRID))
    bottom = top + 21 + lines * _ROW
    x = 0
    for w in _COLS:
        x += w
        p.drawLine(x - 1, top, x - 1, bottom)
    for r in range(lines + 1):
        p.drawLine(0, top + 20 + r * _ROW, width, top + 20 + r * _ROW)
    # 합계의 이름은 A 와 B 를 병합한 칸이다.
    y = top + 21 + (picked - 1) * _ROW
    p.fillRect(_COLS[0] + 2, y, _COLS[1] + _COLS[2] - 4, _ROW - 1, QColor("#FFFFFF"))

    # 값
    for r, row in enumerate(rows):
        x = _COLS[0]
        for c, value in enumerate(row):
            w = _COLS[c + 1]
            align = CENTER if not r else RIGHT if c else LEFT
            _text(p, QRectF(x + 7, top + 21 + r * _ROW, w - 15, _ROW - 1), value, 13,
                  "#1F1F1F", bold=not r, align=align)
            x += w
    name, value = sheet["total"]
    _text(p, QRectF(_COLS[0], y, _COLS[1] + _COLS[2], _ROW - 1), name, 13, "#1F1F1F",
          bold=True, align=CENTER)
    _text(p, QRectF(_COLS[0] + _COLS[1] + _COLS[2] + 7, y, _COLS[3] - 15, _ROW - 1), value, 13,
          "#1F1F1F", bold=True, align=RIGHT)

    # 복사한 범위: 옅은 칠과 점선 테두리(첫 칸은 희게 남는다)
    p.setRenderHint(QPainter.Antialiasing)
    area = QRectF(_COLS[0] - 0.5, top + 20.5, sum(_COLS[1:4]), _ROW * picked)
    fill = QPainterPath()
    fill.addRect(area)
    first = QPainterPath()
    first.addRect(QRectF(area.x(), area.y(), _COLS[1], _ROW))
    p.fillPath(fill - first, QColor(30, 113, 69, 24))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#FFFFFF"), 2))
    p.drawRect(area)
    dash = QPen(QColor(GREEN), 2)
    dash.setDashPattern([3, 2])
    dash.setCapStyle(Qt.FlatCap)
    p.setPen(dash)
    p.drawRect(area)

    # 시트 탭
    p.fillRect(0, height - 27, width, 27, QColor(CHROME))
    p.setPen(QColor("#C8C8C8"))
    p.drawLine(0, height - 27, width, height - 27)
    f = QFont(QApplication.font())
    f.setPixelSize(12)
    f.setWeight(QFont.Bold)
    p.setFont(f)
    w = p.fontMetrics().horizontalAdvance(sheet["tab"]) + 30
    p.fillRect(QRectF(30, height - 27, w, 24), QColor("#FFFFFF"))
    p.fillRect(QRectF(30, height - 4, w, 2), QColor(GREEN))
    _text(p, QRectF(30, height - 27, w, 24), sheet["tab"], 12, GREEN, bold=True, align=CENTER)
    _text(p, QRectF(30 + w + 10, height - 27, 20, 24), "+", 15, "#6B6B6B")
    p.end()
    return out


def _tools(p: QPainter, cy: float) -> None:
    """홈 탭의 도구 몇 가지(붙여넣기, 글꼴, 굵게, 맞춤, 테두리, 백분율, 합계)."""
    ink = QColor("#444444")
    p.save()
    p.setPen(QPen(ink, 1.3))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(14, cy - 8, 13, 16), 2, 2)
    p.fillRect(QRectF(17.5, cy - 10, 6, 4), ink)
    p.setPen(QPen(QColor("#BDBDBD"), 1))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRect(QRectF(44.5, cy - 10.5, 96, 21))
    p.drawRect(QRectF(146.5, cy - 10.5, 36, 21))
    p.setPen(QPen(ink, 1.3))
    p.setBrush(Qt.NoBrush)
    for x in (126, 170):
        p.drawPolyline(QPolygonF([QPointF(x, cy - 2), QPointF(x + 3.5, cy + 1.5),
                                  QPointF(x + 7, cy - 2)]))
    _text(p, QRectF(51, cy - 10, 70, 20), "Calibri", 12, "#444444")
    _text(p, QRectF(152, cy - 10, 20, 20), "11", 12, "#444444")
    for i, letter in enumerate("BIU"):
        f = QFont("Segoe UI" if letter != "I" else "Georgia")
        f.setPixelSize(14)
        f.setBold(letter == "B")
        f.setItalic(letter == "I")
        f.setUnderline(letter == "U")
        p.setFont(f)
        p.setPen(ink)
        p.drawText(QRectF(194 + i * 24, cy - 10, 20, 20), int(CENTER), letter)
    p.setPen(QPen(ink, 1.4))
    for i in range(3):                  # 왼쪽, 가운데, 오른쪽 맞춤
        x = 278 + i * 26
        for k, w in enumerate((15, 10, 15, 10)):
            dx = (0, (15 - w) / 2, 15 - w)[i]
            p.drawLine(QPointF(x + dx, cy - 6 + k * 4), QPointF(x + dx + w, cy - 6 + k * 4))
    p.setPen(QPen(ink, 1.1))
    p.drawRect(QRectF(364.5, cy - 7.5, 15, 15))
    p.drawLine(QPointF(372, cy - 7), QPointF(372, cy + 7))
    p.drawLine(QPointF(365, cy), QPointF(379, cy))
    _text(p, QRectF(394, cy - 10, 22, 20), "%", 14, "#444444", align=CENTER)
    _text(p, QRectF(424, cy - 11, 22, 20), "Σ", 16, GREEN, bold=True, align=CENTER)
    p.restore()


# ── AI 에이전트의 대화 창 ───────────────────────────────────────────────

def chat_window(chat: dict, width: int = 420, height: int = 420) -> QPixmap:
    """메모를 부탁한 말과 그 답이 있는 대화 창."""
    out = QPixmap(width, height)
    out.fill(QColor("#FFFFFF"))
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.fillRect(QRectF(0, 0, width, 40), QColor(CHROME))
    p.setPen(QPen(QColor("#DDDDDD"), 1))
    p.drawLine(QPointF(0, 40.5), QPointF(width, 40.5))
    _text(p, QRectF(16, 0, width - 140, 40), chat["app"], 14, "#1F1F1F", bold=True)
    _window_buttons(p, width, 20, "#444444")

    font = QFont(QApplication.font())
    font.setPixelSize(16)
    p.setFont(font)
    flags = int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap)
    pad, room, y = 14, width - 96 - 28, 64.0

    def height_of(text: str, limit: float) -> QRectF:
        return p.boundingRect(QRectF(0, 0, limit, 1000), flags, text)

    for ask, answer in (("ask", "answer"), ("ask2", "answer2")):
        # 내가 한 말: 오른쪽의 회색 상자.
        box = height_of(chat[ask], room)
        bubble = QRectF(width - 20 - box.width() - 2 * pad - 2, y, box.width() + 2 * pad + 2, box.height() + 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#EFEFEF"))
        p.drawRoundedRect(bubble, 12, 12)
        p.setPen(QColor("#1F1F1F"))
        p.drawText(bubble.adjusted(pad, 11, -pad + 2, 0), flags, chat[ask])
        y = bubble.bottom() + 20
        # 답: 상자 없이 왼쪽에.
        said = height_of(chat[answer], width - 64)
        p.drawText(QRectF(24, y, width - 64, said.height() + 2), flags, chat[answer])
        y += said.height() + 26
    assert y < height - 70, "대화가 입력란에 닿는다"

    field = QRectF(16.5, height - 64.5, width - 33, 48)
    p.setPen(QPen(QColor("#CFCFCF"), 1))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(field, 12, 12)
    _text(p, field.adjusted(16, 0, -56, 0), chat["input"], 15, "#767676")
    send = QRectF(field.right() - 40, field.center().y() - 16, 32, 32)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1F1F1F"))
    p.drawRoundedRect(send, 8, 8)
    p.setPen(QPen(QColor("#FFFFFF"), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    c = send.center()
    p.drawLine(QPointF(c.x(), c.y() + 6.5), QPointF(c.x(), c.y() - 6))
    p.drawPolyline([QPointF(c.x() - 5, c.y() - 1), QPointF(c.x(), c.y() - 6), QPointF(c.x() + 5, c.y() - 1)])
    p.end()
    return out


def sheet_html(sheet: dict) -> str:
    """위 창에서 선택한 범위를 복사했을 때 Excel 이 클립보드에 두는 꼴의 HTML."""
    def row(cells) -> str:
        return "<tr>" + "".join(cells) + "</tr>"

    body = [row(f'<td class="top">{escape(v)}</td>' for v in sheet["rows"][0])]
    for first, *rest in sheet["rows"][1:]:
        body.append(row([f"<td>{escape(first)}</td>"]
                        + [f'<td class="num">{escape(v)}</td>' for v in rest]))
    name, value = sheet["total"]
    body.append(row([f'<td colspan="2" class="top">{escape(name)}</td>',
                     f'<td class="sum">{escape(value)}</td>']))
    return ('<html xmlns:x="urn:schemas-microsoft-com:office:excel"><head>'
            '<meta name="ProgId" content="Excel.Sheet"><style>'
            ".top {text-align:center; font-weight:700;} .num {text-align:right;} "
            ".sum {text-align:right; font-weight:700;}"
            "</style></head><body><table>" + "".join(body) + "</table></body></html>")


# ── 발표 자료 ───────────────────────────────────────────────────────────

def write_deck(path: Path, pages) -> None:
    """16:9 발표 자료. 쪽은 (제목, 덧붙임, 내용)이고 내용은 없음(표지), 막대, 차례다."""
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QSizeF(960, 540), QPageSize.Point))
    w.setPageMargins(QMarginsF(0, 0, 0, 0))
    w.setResolution(72)
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing)
    for i, (title, sub, body) in enumerate(pages):
        if i:
            w.newPage()
        if body is None:
            p.fillRect(QRectF(0, 0, 960, 540), QColor("#1F3A5F"))
            p.fillRect(QRectF(72, 336, 96, 8), QColor("#FFD84A"))
            _text(p, QRectF(72, 190, 820, 110), title, 64, "#FFFFFF", bold=True)
            _text(p, QRectF(72, 366, 820, 50), sub, 30, "#C9D6E6")
            continue
        p.fillRect(QRectF(0, 0, 960, 540), QColor("#FFFFFF"))
        p.fillRect(QRectF(0, 0, 14, 540), QColor("#1F3A5F"))
        _text(p, QRectF(64, 40, 700, 70), title, 44, "#1F3A5F", bold=True)
        if sub:
            _text(p, QRectF(620, 52, 284, 50), sub, 22, "#6B7280", align=RIGHT)
        if isinstance(body[0], tuple):
            most = max(v for _name, v in body)
            for k, (name, value) in enumerate(body):
                x, h = 84 + k * 140, 290 * value / most
                p.fillRect(QRectF(x, 456 - h, 84, h),
                           QColor("#D8412D" if value == most else "#7FA6D1"))
                _text(p, QRectF(x - 20, 420 - h, 124, 32), str(value), 22, "#1F2937",
                      bold=True, align=CENTER)
                _text(p, QRectF(x - 20, 466, 124, 34), name, 22, "#4B5563", align=CENTER)
        else:
            for k, line in enumerate(body):
                y = 170 + k * 104
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#FFD84A"))
                p.drawRoundedRect(QRectF(64, y, 46, 46), 8, 8)
                _text(p, QRectF(64, y, 46, 46), str(k + 1), 26, "#1F3A5F", bold=True,
                      align=CENTER)
                _text(p, QRectF(134, y - 6, 780, 58), line, 32, "#1F2937")
    p.end()


# ── 동영상 ──────────────────────────────────────────────────────────────

def _poly(*points) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


def packing_picture(caption: str) -> QImage:
    """포장 안내 영상의 한 장면: 작업대 위의 열린 상자와 완충재, 테이프, 자막."""
    w, h = 1280, 720
    out = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    wall = QLinearGradient(0, 0, 0, 500)
    wall.setColorAt(0, QColor("#DCE6EA"))
    wall.setColorAt(1, QColor("#EEF3F3"))
    p.fillRect(0, 0, w, h, wall)
    # 뒤의 선반과 쌓아 둔 상자
    p.fillRect(0, 214, 400, 14, QColor("#B7C4C9"))
    p.fillRect(900, 214, 380, 14, QColor("#B7C4C9"))
    for x, y, bw, bh, c in ((54, 114, 130, 100, "#D2B48C"), (196, 144, 104, 70, "#C6A478"),
                            (960, 124, 112, 90, "#C6A478"), (1086, 94, 138, 120, "#D2B48C")):
        p.fillRect(x, y, bw, bh, QColor(c))
        p.fillRect(QRectF(x + bw / 2 - 8, y, 16, bh), QColor("#E6D3B3"))
    # 작업대
    p.fillRect(0, 500, w, 220, QColor("#8FA3A6"))
    p.fillRect(0, 500, w, 12, QColor("#A9BABC"))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 34))
    p.drawEllipse(QRectF(372, 556, 560, 46))
    p.drawEllipse(QRectF(1010, 560, 190, 30))

    # 상자: 뒤 날개, 안쪽, 완충재와 물건, 옆 날개, 앞면
    p.setBrush(QColor("#B98A55"))
    p.drawPolygon(_poly((470, 300), (810, 300), (846, 222), (434, 222)))
    p.setBrush(QColor("#8A6236"))
    p.drawPolygon(_poly((430, 352), (470, 300), (810, 300), (850, 352)))
    p.setBrush(QColor("#E7EEF2"))
    p.drawRoundedRect(QRectF(566, 226, 150, 130), 16, 16)          # 머그잔
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#E7EEF2"), 17))
    p.drawArc(QRectF(690, 254, 66, 68), -90 * 16, 180 * 16)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#D8412D"))
    p.drawRect(QRectF(566, 270, 150, 16))
    p.setBrush(QColor("#C9D5DB"))
    p.drawEllipse(QRectF(574, 218, 134, 24))
    for x, y, r, c in ((446, 322, 34, "#F4EBD9"), (490, 304, 36, "#FBF5E8"), (532, 322, 36, "#EFE3CC"),
                       (590, 334, 34, "#FBF5E8"), (650, 336, 34, "#F4EBD9"),
                       (706, 326, 34, "#EFE3CC"), (752, 306, 36, "#FBF5E8"), (800, 322, 32, "#F4EBD9")):
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(x, y), r, r * 0.86)
        p.setPen(QPen(QColor(150, 126, 88, 90), 2.5))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(x - r * 0.5, y - r * 0.4, r, r * 0.8), 30 * 16, 120 * 16)
        p.setPen(Qt.NoPen)
    p.setBrush(QColor("#C1925C"))
    p.drawPolygon(_poly((430, 352), (470, 300), (366, 272), (318, 326)))
    p.drawPolygon(_poly((850, 352), (810, 300), (914, 272), (962, 326)))
    p.setBrush(QColor("#CF9F68"))
    p.drawRect(QRectF(430, 352, 420, 230))
    p.setBrush(QColor("#DDB27E"))
    p.drawPolygon(_poly((430, 352), (850, 352), (878, 408), (402, 408)))
    p.setPen(QPen(QColor("#8A6236"), 5))                              # 위쪽 표시
    for x in (758, 800):
        p.drawPolyline(_poly((x - 11, 478), (x, 465), (x + 11, 478)))
        p.drawLine(QPointF(x, 467), QPointF(x, 510))
    p.drawLine(QPointF(744, 526), QPointF(814, 526))

    # 테이프와 완충재 두루마리
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#C89B4A"))
    p.drawEllipse(QRectF(1034, 432, 144, 144))
    p.setBrush(QColor("#E2BC72"))
    p.drawEllipse(QRectF(1046, 444, 120, 120))
    p.setBrush(QColor("#F3E7CE"))
    p.drawEllipse(QRectF(1068, 466, 76, 76))
    p.setBrush(QColor("#8FA3A6"))
    p.drawEllipse(QRectF(1076, 474, 60, 60))
    p.setBrush(QColor("#EFE3CC"))
    p.drawRoundedRect(QRectF(84, 452, 190, 116), 14, 14)
    p.setBrush(QColor("#FBF5E8"))
    p.drawEllipse(QRectF(238, 452, 66, 116))
    p.setBrush(QColor("#C9B68F"))
    p.drawEllipse(QRectF(259, 490, 24, 40))

    # 자막
    f = QFont(QApplication.font())
    f.setPixelSize(44)
    f.setWeight(QFont.Bold)
    p.setFont(f)
    wide = p.fontMetrics().horizontalAdvance(caption) + 64
    band = QRectF((w - wide) / 2, 616, wide, 74)
    p.setBrush(QColor(0, 0, 0, 170))
    p.drawRoundedRect(band, 10, 10)
    _text(p, band, caption, 44, "#FFFFFF", bold=True, align=CENTER)
    p.end()
    return out


def write_video(path: Path, caption: str, seconds: int = 96) -> None:
    """포장 안내 영상. 정지 화면으로 찍으므로 한 장면이 이어진다(1초에 한 장)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
    import media_samples

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    image = packing_picture(caption)
    image.save(buf, "JPEG", 95)
    media_samples.write_avi(path, [bytes(buf.data())] * seconds, image.width(), image.height(), 1)
