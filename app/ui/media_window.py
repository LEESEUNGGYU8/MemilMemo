"""전체 화면: 슬라이드 쇼와 동영상.

메모가 있는 모니터를 가득 채우는 검은 창이다. 메모의 자식 창이 아니라 독립 창으로 띄운다
(메모는 다른 창 아래에 깔리는 창이라 소유 창으로 만들면 함께 앞으로 나온다). 조작 단추는
마우스를 움직이면 아래에 나타나고 잠시 뒤 사라진다.

글쇠는 PowerPoint 의 슬라이드 쇼와 같다: 다음은 누르기, Enter, Space, →, ↓, PageDown, N,
이전은 Backspace, ←, ↑, PageUp, P, 쪽 번호와 Enter 로 그 쪽, Home 과 End, B 는 검은 화면,
W 는 흰 화면, Esc 는 끝내기."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from ..widgets import draw
from ..widgets.base import Ctx, Hit
from ..widgets.media import BAR, fit_rect, media_glyph
from ..widgets.media_editor import DIGIT_WAIT_MS, SlidesEditor
from ..widgets.texts import tr

HIDE_MS = 2500              # 마우스를 멈춘 뒤 단추와 화살표를 감추기까지
_BAR_BG = QColor(38, 38, 38, 235)


class _FullWindow(QWidget):
    closed = Signal()

    def __init__(self, editor, parent=None) -> None:
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.editor = editor
        self.view: dict = {}
        self._hits: list[Hit] = []
        self._shown = False             # 조작 단추가 보이는가
        self._last_pos: QPointF | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(HIDE_MS)
        self._timer.timeout.connect(self._hide_controls)
        self.setWindowTitle(editor.current().get("name", ""))
        editor.destroyed.connect(self.close)        # 위젯이 사라지면 함께 닫는다

    def present(self) -> None:
        screen = self.editor.window().screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)
        self._timer.start()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self.closed.emit()
        super().closeEvent(event)

    # ── 조작 단추 보이기와 감추기 ──

    def _show_controls(self) -> None:
        self._timer.start()
        if not self._shown:
            self._shown = True
            self.unsetCursor()
            self.update()

    def _keep_controls(self) -> bool:
        return False

    def _hide_controls(self) -> None:
        if self._keep_controls():
            self._timer.start()
            return
        self._shown = False
        self._hits = []
        self.setCursor(Qt.BlankCursor)
        self.update()

    def hit_at(self, pos) -> Hit | None:
        for hit in reversed(self._hits):
            if hit.contains(pos.x(), pos.y()):
                return hit
        return None

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        # 창이 뜨면서 온 움직임(같은 자리)에는 나타나지 않는다.
        if self._last_pos is not None and (pos - self._last_pos).manhattanLength() > 2:
            self._show_controls()
        self._last_pos = pos
        hit = self.hit_at(pos)
        hover = dict(hit.action) if hit is not None else None
        if self.view.get("hover") != hover:
            self.view["hover"] = hover
            tip = hover.get("tip") if hover else None
            self.setToolTip(tr(tip) if tip else "")
            self.update()
        if self._shown:
            self.setCursor(Qt.PointingHandCursor if hit is not None else Qt.ArrowCursor)

    def _controls_palette(self):
        return draw.Palette("clear", "#262626")

    def _control_ctx(self) -> Ctx:
        return Ctx(self.editor.viewer, self.editor.today, "#262626", True, self.view)


class SlideShowWindow(_FullWindow):
    """슬라이드 쇼. 마지막 쪽 다음은 검은 화면이고, 한 번 더 누르면 끝난다."""

    PILL_H = 40

    def __init__(self, editor, parent=None) -> None:
        super().__init__(editor, parent)
        self._ended = False
        self._cover: QColor | None = None       # B 와 W 로 가린 화면
        self._digits = ""
        self._digit_timer = QTimer(self)
        self._digit_timer.setSingleShot(True)
        self._digit_timer.setInterval(DIGIT_WAIT_MS)
        self._digit_timer.timeout.connect(lambda: setattr(self, "_digits", ""))
        if editor._hub is not None:
            editor._hub.changed.connect(self._on_file)

    def _on_file(self, _digest: str) -> None:
        self.update()

    def ended(self) -> bool:
        return self._ended

    def page(self) -> int:
        return self.editor.page()

    def next(self) -> None:
        if self._cover is not None:
            self._cover = None
        elif self._ended:
            self.close()
            return
        elif not self.editor.go(self.page() + 1):
            self._ended = True
        self.update()

    def prev(self) -> None:
        if self._cover is not None:
            self._cover = None
        elif self._ended:
            self._ended = False
        else:
            self.editor.go(self.page() - 1)
        self.update()

    def jump(self, page: int) -> None:
        if 0 <= page < self.editor.count():
            self._ended, self._cover = False, None
            self.editor.go(page)
            self.update()

    def _toggle_cover(self, color: str) -> None:
        same = self._cover is not None and self._cover == QColor(color)
        self._cover = None if same else QColor(color)
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        event.accept()
        if key == Qt.Key_Escape or key == Qt.Key_Minus:
            self.close()
        elif Qt.Key_0 <= key <= Qt.Key_9:
            self._digits = (self._digits + chr(key))[-4:]
            self._digit_timer.start()
        elif key in SlidesEditor.ENTER and self._digits:
            number, self._digits = int(self._digits), ""
            self.jump(number - 1)
        elif key in SlidesEditor.NEXT or key in SlidesEditor.ENTER:
            self.next()
        elif key in SlidesEditor.PREV:
            self.prev()
        elif key == Qt.Key_Home:
            self.jump(0)
        elif key == Qt.Key_End:
            self.jump(self.editor.count() - 1)
        elif key in (Qt.Key_B, Qt.Key_Period):
            self._toggle_cover("#000000")
        elif key in (Qt.Key_W, Qt.Key_Comma):
            self._toggle_cover("#FFFFFF")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        hit = self.hit_at(event.position())
        name = hit.action.get("local") if hit is not None else "next"
        if name == "next":
            self.next()
        elif name == "prev":
            self.prev()
        elif name == "full":
            self.close()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.mousePressEvent(event)         # 빠르게 두 번 누르면 두 쪽을 넘긴다

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            self.prev() if delta > 0 else self.next()
        event.accept()

    def _keep_controls(self) -> bool:
        return self.view.get("hover") is not None

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        area = QRectF(self.rect())
        p.fillRect(area, self._cover or QColor("#000000"))
        self._hits = []
        if self._cover is None and not self._ended:
            self._paint_page(p, area)
        elif self._cover is None:
            draw.text(p, 0, 28, area.width(), 24, tr("media.show_end"), QColor("#A0A0A0"),
                      draw.font(14), Qt.AlignCenter)
        if self._shown and self._cover is None:
            self._paint_controls(p, area)
        p.end()

    def _paint_page(self, p, area: QRectF) -> None:
        data, hub = self.editor.current(), self.editor._hub
        if not self.editor.ready() or hub is None:
            return
        ref = data["pages"][self.page()]
        image = hub.image(ref)
        if image is None:
            draw.text(p, 0, 0, area.width(), area.height(), hub.note(ref), QColor("#A0A0A0"),
                      draw.font(14), Qt.AlignCenter)
            return
        rect = fit_rect(image.width(), image.height(), area)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(rect, hub.scaled(image, rect.size() * self.devicePixelRatioF()))

    def _paint_controls(self, p, area: QRectF) -> None:
        """아래 가운데의 어두운 판: 이전, 쪽 번호, 다음, 끝내기."""
        pal, ctx = self._controls_palette(), self._control_ctx()
        total = self.editor.count()
        small = draw.font(13)
        label = f"{self.page() + 1} / {total}"
        label_w = draw.text_width(small, f"{total} / {total}") + 12
        w = 8 + draw.MENU + label_w + draw.MENU + 14 + draw.MENU + 8
        box = QRectF((area.width() - w) / 2, area.height() - 24 - self.PILL_H, w, self.PILL_H)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(_BAR_BG)
        p.drawRoundedRect(box, 10, 10)
        p.setBrush(Qt.NoBrush)
        # 판 위를 눌러도 다음 쪽으로 넘어가지 않는다.
        self._hits.append(Hit(box.x(), box.y(), box.width(), box.height(), {"local": "none"}))
        y = box.center().y() - draw.MENU / 2
        x = box.x() + 8
        for name, tip, on in (("prev", "media.prev", self.page() > 0 or self._ended),
                              ("next", "media.next", True)):
            action = {"local": name, "tip": tip}
            r = QRectF(x, y, draw.MENU, draw.MENU)
            if on:
                draw.hover_fill(p, r, pal, draw.state(ctx, action))
                self._hits.append(Hit(r.x(), r.y(), r.width(), r.height(), action))
            draw.glyph(p, r, name, pal.ink if on else pal.faint)
            x += draw.MENU
            if name == "prev":
                draw.text(p, x, box.y(), label_w, box.height(), label, pal.ink, small,
                          Qt.AlignCenter, elide=False)
                x += label_w
        x += 14
        action = {"local": "full", "tip": "media.close"}
        r = QRectF(x, y, draw.MENU, draw.MENU)
        draw.hover_fill(p, r, pal, draw.state(ctx, action))
        media_glyph(p, r, "small", pal.ink)
        self._hits.append(Hit(r.x(), r.y(), r.width(), r.height(), action))


class VideoWindow(_FullWindow):
    """전체 화면 동영상. 메모 안과 같은 재생기를 이어서 쓴다."""

    def __init__(self, editor, parent=None) -> None:
        super().__init__(editor, parent)
        self._drag = ""
        editor.player.changed.connect(self._sync)
        editor.player.frameChanged.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        player = self.editor.player
        if player is None:
            self.close()
            return
        player.fill(self.view)
        self.update()

    def closeEvent(self, event) -> None:  # noqa: N802
        player = self.editor.player
        if player is not None:
            player.changed.disconnect(self._sync)
            player.frameChanged.disconnect(self._sync)
            if not self.editor.isVisible():
                player.pause()
        super().closeEvent(event)

    def _bar_rect(self) -> QRectF:
        return QRectF(0, self.height() - BAR, self.width(), BAR)

    def _keep_controls(self) -> bool:
        return bool(self._drag) or not self.view.get("playing")

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        area = QRectF(self.rect())
        p.fillRect(area, QColor("#000000"))
        frame = self.view.get("frame")
        hub = self.editor._hub
        if (frame is None or frame.isNull()) and hub is not None:
            poster = self.editor.current().get("poster")
            frame = hub.image(poster) if poster else None
        if frame is not None and not frame.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(fit_rect(frame.width(), frame.height(), area), frame)
        self._hits = []
        if self._shown or self._keep_controls():
            bar = self._bar_rect()
            p.fillRect(bar, _BAR_BG)
            self.view["full"] = True
            self._hits = self.editor.kind._paint_bar(
                p, self.editor.current(), bar, self._control_ctx(), self._controls_palette())
        p.end()

    def _slider_at(self, pos) -> str:
        bar = self._bar_rect()
        if QRectF(0, bar.y() - 6, bar.width(), 14).contains(pos):
            return "seek"
        volume = self.editor.kind.volume_rect(bar.width(), bar.bottom())
        return "volume" if volume is not None and volume.contains(pos) else ""

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        name = self._slider_at(pos) if self._hits else ""
        if name:
            self._drag = name
            self.view["seeking"] = name == "seek"
            self.editor.drag_to(name, pos.x(), self.width(), self.height())
            return
        hit = self.hit_at(pos)
        if hit is None:
            if not self._hits or not self._bar_rect().contains(pos):
                self.editor.act("toggle")
        elif hit.action.get("local") == "full":
            self.close()
        else:
            self.editor.act(hit.action["local"])
        self._show_controls()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.editor.drag_to(self._drag, event.position().x(), self.width(), self.height())
            return
        hover = bool(self._hits) and self._slider_at(event.position()) == "seek"
        if self.view.get("seek_hover") != hover:
            self.view["seek_hover"] = hover
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag = ""
        self.view["seeking"] = False
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._hits and (self._slider_at(event.position()) or self.hit_at(event.position())):
            self.mousePressEvent(event)
            return
        # 첫 번째 누르기로 바뀐 재생 상태를 되돌리고 닫는다.
        self.editor.act("toggle")
        self.close()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta, player = event.angleDelta().y(), self.editor.player
        if delta and player is not None:
            player.set_volume(player.volume() + (5 if delta > 0 else -5))
            self._show_controls()
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        event.accept()
        if event.key() in (Qt.Key_Escape, Qt.Key_F, Qt.Key_F11):
            self.close()
        elif self.editor.knows_key(event):
            self.editor.press_key(event)
            self._show_controls()

