"""메모를 그림으로: ``memil snapshot``.

에이전트가 자기가 만든 메모를 눈으로 확인하는 데 쓴다(잘린 글, 표와 위젯의 모양). 화면에 떠
있는 창을 찍지 않는다. 같은 메모를 보이지 않는 창으로 한 번 더 만들어 그리므로, 접혔거나 숨긴
메모도 되고 사용자의 화면과 편집에 영향이 없다. 앱은 그림을 돌려주기만 하고, 파일은 명령줄
프로그램이 부른 쪽의 권한으로 쓴다.
"""
from __future__ import annotations

import base64

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRect, Qt
from PySide6.QtGui import QPixmap

from .. import config
from . import notation

MAX_HEIGHT = 6000           # 메모 전체를 그릴 때의 높이 한도(화면 픽셀)
SHARP_SIDE = 1568           # 긴 변이 이보다 짧으면 작은 글자가 읽히게 키워 그린다


class PictureCommands:
    def _cmd_snapshot(self, ctx) -> None:
        note = self._resolve(ctx.args.get("id"))
        whole = bool(ctx.args.get("full"))
        shown = self._win._stickies.get(note["id"])
        size = shown._current_open_size() if shown is not None else None
        twin = self._twin(note)
        try:
            text = twin._text
            twin.resize(size.width() if size else config.DEFAULT_NOTE_WIDTH,
                        size.height() if size else config.DEFAULT_NOTE_HEIGHT)
            window = twin.size()
            need = self._settle(twin)
            if whole:
                for _ in range(2):          # 굴리는 막대가 사라지면 글이 넓어진다
                    twin.resize(window.width(), min(MAX_HEIGHT, max(
                        config.MIN_NOTE_HEIGHT, need)))
                    need = self._settle(twin)
            hidden = self._hidden_lines(text)
            wide = text.horizontalScrollBar().maximum()
            pix, scale = self._draw(twin)
        finally:
            twin._teardown = True
            for view in twin.widget_views().values():
                view.shut_down()
            twin.close()
            twin.deleteLater()
        raw = QByteArray()
        buffer = QBuffer(raw)
        buffer.open(QIODevice.WriteOnly)
        pix.save(buffer, "PNG")
        data = {"id": note["id"], "version": int(note.get("version", 0)),
                "width": pix.width(), "height": pix.height(), "scale": round(scale, 2),
                "window": {"width": window.width(), "height": window.height()},
                "png": base64.b64encode(bytes(raw)).decode("ascii")}
        target = str(ctx.args.get("png") or "")
        rows = [f"done: {'wrote ' + target if target else 'drew the note'} "
                f"({pix.width()}x{pix.height()} pixels, "
                + ("the whole note)" if whole else "what its window shows from the top)"),
                f"note: {note['id'][:8]}, version: {data['version']}, "
                f"window: {window.width()}x{window.height()}"]
        if hidden:
            data["hidden_lines"] = list(hidden)
            data["needs_height"] = need
            lines = (f"line {hidden[0]} needs" if hidden[0] == hidden[1]
                     else f"lines {hidden[0]}-{hidden[1]} need")
            rows.append(f"cut off: {lines} scrolling; the whole note needs a window height "
                        f"of {need}")
        if wide > 0:
            data["needs_width"] = window.width() + wide
            rows.append(f"cut off on the right: the widest line needs a window width of "
                        f"{window.width() + wide}")
        if not hidden and wide <= 0:
            rows.append("nothing is cut off")
        trust = self._trust_note(note)
        if trust:
            data["trust"] = trust
            rows.append(f"trust: {trust}")
        ctx.ok(data, "\n".join(rows))

    def _twin(self, note: dict):
        """같은 메모를 보이는 창 하나 더. 신호를 잇지 않으므로 무엇도 바꾸지 않는다."""
        from ..ui.sticky_note import StickyNoteWidget
        win, note_id = self._win, note["id"]
        twin = StickyNoteWidget(dict(note), self._me(),
                                default_font_size=self._settings().default_font_size,
                                settings=self._settings())
        twin.setAttribute(Qt.WA_DontShowOnScreen)
        twin.set_media(win._media)
        win._apply_widget_env(twin)
        for wid, (nid, data) in win._widget_store.items():
            if nid == note_id:
                twin.set_widget_data(wid, data)
        twin.set_word_wrap(win._note_wraps(note_id))
        twin.set_tally(note_id in win._local.state.tally_notes)
        twin.set_notice(win._notices.get(note_id))
        return twin

    @staticmethod
    def _settle(twin) -> int:
        """지금 크기로 자리를 잡고, 본문이 다 보이는 창 높이를 돌려준다. 보인 적이 없는 창은
        크기를 바꿔도 안쪽이 그대로이고, 그릴 때에야 미뤄 둔 크기 바꿈이 전해진다."""
        for _ in range(2):              # 위젯이 놓이면 본문의 높이가 달라진다
            twin.grab(QRect(0, 0, 1, 1))
            twin._text.verticalScrollBar().setValue(0)      # 맨 위부터 그린다
            twin._sync_widget_views()
        return twin._content_height()

    @staticmethod
    def _hidden_lines(text) -> tuple[int, int] | None:
        """창 아래로 내려가 보이지 않는 줄의 (첫 번호, 끝 번호)."""
        if text.verticalScrollBar().maximum() <= 0:
            return None
        doc = text.document()
        layout, bottom = doc.documentLayout(), text.viewport().height()
        first = last = 0
        for n, spot in enumerate(notation.outline(doc), 1):
            block = (spot.table.cellAt(spot.row, 0).lastCursorPosition().block()
                     if spot.table is not None else doc.findBlockByNumber(spot.block))
            if spot.table is None and not block.text().strip():
                continue                    # 빈 줄은 가려져도 잘린 것이 아니다
            if layout.blockBoundingRect(block).bottom() > bottom + 2:
                first, last = first or n, n
        return (first, last) if first else None

    @staticmethod
    def _draw(twin) -> tuple[QPixmap, float]:
        scale = max(1.0, min(2.0, SHARP_SIDE / max(1, twin.width(), twin.height())))
        pix = QPixmap(round(twin.width() * scale), round(twin.height() * scale))
        pix.setDevicePixelRatio(scale)
        pix.fill(Qt.transparent)
        twin.render(pix, QPoint(0, 0))
        return pix, scale
