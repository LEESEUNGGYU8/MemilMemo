"""파일을 보여 주는 위젯: 동영상(video), 슬라이드(slides), 그 밖의 파일(file).

파일은 위젯 데이터에 들어가지 않는다. 데이터에는 파일의 해시와 크기만 있고, 파일은
attachments 폴더에 따로 있다(app/attachments.py). 본문에 넣은 순간에는 ``loading`` 이고,
넣은 사람의 PC 가 파일을 준비해 공유 PC 에 올린 뒤 ``ready`` 로 바꾼다.

데이터(함께)
    name: 파일 이름, state: loading|ready|failed, error: 실패한 까닭, at: 넣은 때(ms)
    file: [해시, 크기] 원래 파일, poster: [해시, 크기] 첫 장면이나 첫 쪽
    pw, ph: 화면의 폭과 높이(비율만 쓴다)
데이터(동영상) duration: 길이(ms)
데이터(슬라이드) pages: [[해시, 크기], ...] 쪽 그림들, source: ppt|pdf

동작(만든 사람만)
    ready {위의 칸들}   준비를 마쳤다
    fail {"error": 까닭}

재생과 쪽 넘기기는 보는 PC 에서만 바뀐다(데이터에 남지 않는다)."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF

from .. import file_links as fl
from ..attachments import MAX_BYTES as MAX_FILE
from ..attachments import valid_hash
from . import draw
from .base import (E_CLOSED, E_INVALID, E_NOT_ALLOWED, Hit, WidgetKind, as_int, clean_text,
                   register, take)
from .texts import tr

LOADING, READY, FAILED = "loading", "ready", "failed"
STATES = (LOADING, READY, FAILED)
# 실패한 까닭(texts 의 "media.err_").
FAILS = ("other", "too_big", "no_space", "unreadable", "password", "format", "empty", "pages",
         "app", "program", "blank")
# 파일을 담는 종류들.
KINDS = ("video", "slides", "file")
MAX_PAGES = 300
MAX_DURATION = 24 * 3600 * 1000
NAME_CHARS = 160
# 넣다 만 채로 이만큼 지난 것은 마치지 못한 것으로 보인다.
STALE_MS = 60 * 60 * 1000

TOP = 34                    # 그림 위 상단바의 높이: 첨부 방식과 파일 이름
BAR = 38                    # 그림 아래 조작 줄의 높이
SEEK = 4                    # 재생 위치 막대
CARD = TOP + 50             # 준비하는 동안과 실패했을 때의 높이
BODY_WIDTH = 400            # 본문에 남기는 그림의 폭
BODY_COLORS = 256           # 본문에 남기는 그림의 색 수
_EMPTY = QColor("#F4F4F4")


def clean_ref(value) -> list | None:
    """[해시, 크기]. 모양이 틀리면 None."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    size = as_int(value[1], 1, MAX_FILE)
    return [value[0], size] if valid_hash(value[0]) and size else None


def format_time(ms: int) -> str:
    """'3:07', '1:02:45'."""
    s = max(0, int(ms or 0)) // 1000
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def fit_rect(iw: float, ih: float, area: QRectF) -> QRectF:
    """``area`` 안에 비율을 지켜 가운데 놓은 자리."""
    if iw <= 0 or ih <= 0:
        return QRectF(area)
    k = min(area.width() / iw, area.height() / ih)
    w, h = iw * k, ih * k
    return QRectF(area.x() + (area.width() - w) / 2, area.y() + (area.height() - h) / 2, w, h)


class MediaKind(WidgetKind):
    """동영상과 슬라이드의 공통."""

    in_gallery = False          # 파일로만 넣는다. 위젯을 고르는 판에는 없다

    def _new(self, name: str = "", at: int = 0, **_ignored) -> dict:
        return {"name": name, "state": LOADING, "at": at or int(time.time() * 1000)}

    def _clean(self, data: dict) -> dict:
        state = data.get("state")
        out = {"name": clean_text(data.get("name"), NAME_CHARS),
               "state": state if state in STATES else LOADING,
               "at": as_int(data.get("at"), 0, 1 << 53, 0),
               "error": "", "file": clean_ref(data.get("file")),
               "poster": clean_ref(data.get("poster")),
               "pw": as_int(data.get("pw"), 1, 20000, 16),
               "ph": as_int(data.get("ph"), 1, 20000, 9)}
        if out["state"] == FAILED:
            error = data.get("error")
            out["error"] = error if error in FAILS else FAILS[0]
        out.update(self._clean_more(data))
        if out["state"] == READY and not self._complete(out):
            out["state"], out["error"] = FAILED, FAILS[0]
        return out

    def _clean_more(self, data: dict) -> dict:
        return {}

    def _complete(self, data: dict) -> bool:
        return data["file"] is not None

    def _apply(self, data: dict, name: str, op: dict, user: str, now_ms: int) -> str | None:
        if name not in ("ready", "fail"):
            return super()._apply(data, name, op, user, now_ms)
        if not self.is_owner(data, user):
            return E_NOT_ALLOWED
        if data["state"] == READY:
            return E_CLOSED
        if name == "fail":
            data["state"], data["error"] = FAILED, op.get("error")
            return None
        fresh = self._clean(dict(op, name=data["name"], at=data["at"], state=READY))
        if fresh["state"] != READY:
            return E_INVALID
        data.update(fresh)
        return None

    def _texts(self, data: dict) -> list[str]:
        return [data["name"]]

    def files(self, data: dict) -> list[tuple[str, int]]:
        refs = [data.get("file"), data.get("poster"), *data.get("pages", [])]
        return list(dict.fromkeys((r[0], r[1]) for r in refs if r))

    # ── 그리기 ──

    def picture_height(self, data: dict, width: int) -> int:
        """그림 자리의 높이. 세로로 긴 것은 폭의 1.5배까지."""
        inner = width - 2
        return int(round(max(90.0, min(inner * data["ph"] / data["pw"], inner * 1.5))))

    def measure(self, data, width, ctx) -> int:
        if data["state"] != READY:
            return CARD
        return TOP + self.picture_height(data, width) + BAR

    def picture_rect(self, data: dict, width: int) -> QRectF:
        return QRectF(1, TOP, width - 2, self.picture_height(data, width))

    def menu_spot(self, data: dict, width: int, height: int):
        """'⋯' 의 자리: 조작 줄의 오른쪽 끝(조작 줄이 없는 동안에는 상단바의 오른쪽 끝)."""
        if data["state"] != READY:
            return QRectF(width - 6 - draw.MENU, (TOP - draw.MENU) / 2, draw.MENU, draw.MENU)
        return QRectF(width - 6 - draw.MENU, height - BAR + (BAR - draw.MENU) / 2,
                      draw.MENU, draw.MENU)

    def create_editor(self, data, viewer: str, today=None, *, background: str = "#FFFFFF",
                      parent=None):
        from datetime import date

        from .media_editor import FileEditor, SlidesEditor, VideoEditor
        cls = {"video": VideoEditor, "slides": SlidesEditor}.get(self.kind, FileEditor)
        return cls(self, data, viewer, today or date.today(), background=background,
                   parent=parent)

    def body_image(self, data, width: int, *, today=None, background: str = "#FFFFFF",
                   view: dict | None = None):
        """본문에 남길 그림과 본문에서의 크기. 첫 장면이 본문을 키우지 않게 작게 줄이고 색을
        줄여 적는다(본문은 저장하고 나눌 때마다 통째로 오간다)."""
        image = self.render(data, width, viewer="", today=today, background=background,
                            view=view)
        size = (image.width(), image.height())
        if image.width() > BODY_WIDTH:
            image = image.scaledToWidth(BODY_WIDTH, Qt.SmoothTransformation)
        return fewer_colors(image), size

    def can_render(self, data, view: dict | None) -> bool:
        """지금 그림을 만들면 첫 장면까지 보이는가. 아니면 본문에 있던 그림을 유지한다."""
        if data.get("state") != READY or not data.get("poster"):
            return True
        hub = (view or {}).get("hub")
        return hub is not None and hub.image(data["poster"]) is not None

    def paint(self, p: QPainter, data, width, ctx, pal) -> list[Hit]:
        hits = self._paint_top(p, data, width, ctx, pal)
        if data["state"] != READY:
            self._paint_card(p, data, width, ctx, pal)
            return hits
        area = self.picture_rect(data, width)
        p.save()
        p.setClipRect(area, Qt.IntersectClip)
        hits += self._paint_picture(p, data, area, ctx, pal)
        p.restore()
        hits += self._paint_bar(p, data, QRectF(0, area.bottom(), width, BAR), ctx, pal)
        return hits

    def _paint_top(self, p, data, width, ctx, pal) -> list[Hit]:
        """상단바: 왼쪽에 '첨부 방식'(바꿀 수 있는 사람에게만), 이어서 파일 이름."""
        hits: list[Hit] = []
        draw.hline(p, 1, width - 1, TOP - 0.5, pal.line)
        x, right = float(draw.PAD), float(width - draw.PAD)
        if data["state"] != READY and ctx.interactive:
            right = self.menu_spot(data, width, 0).left() - 4
        if ctx.interactive and ctx.view.get("mode_ok"):
            f = draw.font(12)
            label = tr("media.mode")
            lw = draw.text_width(f, label)
            box = QRectF(6, (TOP - draw.MENU) / 2, lw + 8 + 18, draw.MENU)
            action = {"local": "mode"}
            how = "pressed" if ctx.view.get("mode_open") else draw.state(ctx, action)
            draw.hover_fill(p, box, pal, how)
            draw.text(p, x, box.y(), lw + 2, box.height(), label, pal.ink, f, elide=False)
            # 펼침 표시.
            c = QPointF(x + lw + 9, box.center().y() + 0.5)
            p.setPen(QPen(pal.muted, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(c.x() - 3.5, c.y() - 1.8), QPointF(c.x(), c.y() + 1.8),
                            QPointF(c.x() + 3.5, c.y() - 1.8)])
            hits.append(Hit(box.x(), box.y(), box.width(), box.height(), action))
            x = box.right() + 8
        if right - x >= 36:
            draw.text(p, x, 0, right - x, TOP, data["name"] or tr("kind." + self.kind),
                      pal.muted if hits else pal.ink, draw.font(12))
        return hits

    def _paint_card(self, p, data, width, ctx, pal) -> None:
        """준비하는 동안과 실패했을 때: 상단바 아래의 한 줄."""
        x, y = draw.PAD, TOP + 8
        w = width - 2 * draw.PAD
        if data["state"] == FAILED:
            draw.text(p, x, y + 8, w, 18, tr("media.err_" + data["error"]), pal.muted,
                      draw.font(12))
            return
        work = ctx.view.get("work")             # 이 PC 가 준비하는 중인가: (글, 0~1 또는 None)
        stale = work is None and self._stale(data, ctx)
        line = tr("media.unfinished") if stale else work[0] if work else tr("media.adding")
        if stale:
            draw.text(p, x, y + 8, w, 18, line, pal.muted, draw.font(12))
            return
        draw.text(p, x, y, w, 18, line, pal.muted, draw.font(12))
        draw.bar(p, x, y + 25, w, (work[1] if work else None) or 0.0, pal, strong=True)

    def _stale(self, data: dict, ctx) -> bool:
        """넣던 PC 가 마치지 못하고 꺼졌는가. 넣은 사람의 화면은 자기가 하고 있지 않은 것을
        바로 알고, 다른 사람은 한참 지나면 그렇게 본다."""
        if ctx.view.get("adrift"):
            return True
        return time.time() * 1000 - data["at"] > STALE_MS

    def _draw_image(self, p, image, area: QRectF, ctx) -> None:
        """그림을 비율대로. 화면 배율에 맞춰 줄여 둔 것을 쓴다(hub)."""
        rect = fit_rect(image.width(), image.height(), area)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        hub = ctx.view.get("hub")
        if hub is not None:
            fit = hub.rough if ctx.view.get("resizing") else hub.scaled
            image = fit(image, rect.size() * p.device().devicePixelRatioF())
        p.drawImage(rect, image)

    def _paint_note(self, p, area: QRectF, text: str, dark: bool) -> None:
        """그림 자리 가운데의 짧은 글(받는 중, 파일 없음)."""
        if not text:
            return
        f = draw.font(12)
        w = min(area.width() - 16, draw.text_width(f, text) + 20)
        box = QRectF(area.center().x() - w / 2, area.center().y() - 14, w, 28)
        if dark:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawRoundedRect(box, 6, 6)
            p.setBrush(Qt.NoBrush)
        draw.text(p, box.x() + 8, box.y(), box.width() - 16, box.height(), text,
                  QColor("#FFFFFF") if dark else QColor(draw.MUTED), f, Qt.AlignCenter)

    def _paint_picture(self, p, data, area, ctx, pal) -> list[Hit]:
        raise NotImplementedError

    def _paint_bar(self, p, data, bar, ctx, pal) -> list[Hit]:
        raise NotImplementedError


def fewer_colors(image: QImage) -> QImage:
    """색을 줄인 그림. PNG 가 몇 배 작아진다. 가장 많이 나온 색부터 표에 넣고 나머지는
    가까운 색으로 바꾼다. 표의 색은 그 묶음의 평균이라 번지는 바탕에 띠가 덜 생긴다."""
    img = image.convertToFormat(QImage.Format_RGB32)
    groups: dict[int, list[int]] = {}
    data = bytes(img.constBits())
    stride = img.bytesPerLine()
    w, h = img.width(), img.height()
    # 성긴 격자로 세어 본다(색마다 5비트로 묶는다).
    for y in range(0, h, 2):
        row = data[y * stride:y * stride + w * 4]
        for i in range(0, w * 4, 8):
            blue, green, red = row[i], row[i + 1], row[i + 2]
            key = (red >> 3) << 10 | (green >> 3) << 5 | blue >> 3
            group = groups.get(key)
            if group is None:
                groups[key] = [1, red, green, blue]
            else:
                group[0] += 1
                group[1] += red
                group[2] += green
                group[3] += blue
    best = sorted(groups.values(), key=lambda g: -g[0])[:BODY_COLORS]
    table = [0xFF000000 | (r // n) << 16 | (g // n) << 8 | b // n
             for n, r, g, b in best] or [0xFFFFFFFF]
    return img.convertToFormat(QImage.Format_Indexed8, table, Qt.ThresholdDither)


def _triangle(c: QPointF, size: float) -> QPolygonF:
    """재생 표시. 무게중심이 가운데에 오게 조금 오른쪽으로."""
    return QPolygonF([QPointF(c.x() - size * 0.36, c.y() - size * 0.5),
                      QPointF(c.x() - size * 0.36, c.y() + size * 0.5),
                      QPointF(c.x() + size * 0.5, c.y())])


def media_glyph(p: QPainter, rect: QRectF, name: str, color) -> None:
    """조작 줄의 작은 그림: play, pause, sound, mute, full, small, show."""
    c = rect.center()
    p.setRenderHint(QPainter.Antialiasing)
    ink = QColor(color)
    if name == "play":
        p.setPen(QPen(ink, 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(ink)
        p.drawPolygon(_triangle(c, 10))
        p.setBrush(Qt.NoBrush)
        return
    if name == "pause":
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        for dx in (-4.2, 1.2):
            p.drawRoundedRect(QRectF(c.x() + dx, c.y() - 5.5, 3, 11), 0.8, 0.8)
        p.setBrush(Qt.NoBrush)
        return
    p.setPen(QPen(ink, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    if name in ("sound", "mute"):
        x, y = c.x() - 2, c.y()
        p.drawPolygon(QPolygonF([QPointF(x - 5, y - 2.5), QPointF(x - 2.5, y - 2.5),
                                 QPointF(x + 1, y - 5.5), QPointF(x + 1, y + 5.5),
                                 QPointF(x - 2.5, y + 2.5), QPointF(x - 5, y + 2.5)]))
        if name == "sound":
            p.drawArc(QRectF(x - 1.5, y - 4, 7, 8), -55 * 16, 110 * 16)
        else:
            p.drawLine(QPointF(x + 4, y - 2.5), QPointF(x + 9, y + 2.5))
            p.drawLine(QPointF(x + 9, y - 2.5), QPointF(x + 4, y + 2.5))
    elif name in ("full", "small"):
        near, far = (2, 5.5) if name == "full" else (5.5, 2)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p.drawPolyline([QPointF(c.x() + sx * far, c.y() + sy * near),
                            QPointF(c.x() + sx * far, c.y() + sy * far),
                            QPointF(c.x() + sx * near, c.y() + sy * far)])
    elif name == "show":
        # 화면과 받침(슬라이드 쇼).
        p.drawRoundedRect(QRectF(c.x() - 6.5, c.y() - 5.5, 13, 8.5), 1.2, 1.2)
        p.drawLine(QPointF(c.x(), c.y() + 3), QPointF(c.x(), c.y() + 5.5))
        p.drawLine(QPointF(c.x() - 3, c.y() + 6), QPointF(c.x() + 3, c.y() + 6))


def _tool(p, x: float, y: float, name: str, pal, ctx, action: dict, hits: list[Hit],
          enabled: bool = True) -> None:
    """조작 줄의 그림 단추 하나(26px)."""
    r = QRectF(x, y, draw.MENU, draw.MENU)
    draw.hover_fill(p, r, pal, draw.state(ctx, action) if enabled else "")
    ink = pal.ink if enabled else pal.faint
    if name in ("prev", "next"):
        draw.glyph(p, r, name, ink)
    else:
        media_glyph(p, r, name, ink)
    if enabled:
        hits.append(Hit(r.x(), r.y(), r.width(), r.height(), action))


def _digits() -> QFont:
    """12px, 같은 폭 숫자(재생 위치와 쪽 번호가 흔들리지 않게)."""
    f = draw.font(12)
    f.setFeature(QFont.Tag("tnum"), 1)
    return f


class Video(MediaKind):
    kind = "video"

    def _clean_more(self, data: dict) -> dict:
        return {"duration": as_int(data.get("duration"), 0, MAX_DURATION, 0)}

    def _paint_picture(self, p, data, area, ctx, pal) -> list[Hit]:
        view = ctx.view
        hub = view.get("hub")
        p.fillRect(area, QColor("#000000"))
        frame = view.get("frame")
        if frame is not None and not frame.isNull():
            rect = fit_rect(frame.width(), frame.height(), area)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect, frame)
        elif hub is not None and data["poster"]:
            image = hub.image(data["poster"])
            if image is not None:
                self._draw_image(p, image, area, ctx)
        note = view.get("note")
        if note:
            self._paint_note(p, area, note, True)
        elif not view.get("playing"):
            # 멈춰 있을 때: 가운데의 재생 표시.
            c = area.center()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawEllipse(c, 23, 23)
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(_triangle(QPointF(c.x() + 1, c.y()), 17))
            p.setBrush(Qt.NoBrush)
        if not ctx.interactive:
            return []
        return [Hit(area.x(), area.y(), area.width(), area.height(),
                    {"local": "toggle", "on": "picture"})]

    def seek_rect(self, data: dict, width: int) -> QRectF:
        """재생 위치 막대를 누르는 자리(막대보다 높다)."""
        return QRectF(1, self.picture_rect(data, width).bottom() - 5, width - 2, SEEK + 9)

    def volume_rect(self, width: float, bottom: float) -> QRectF | None:
        """소리 크기 막대의 자리. 좁으면 없다(단추로 켜고 끄기만 한다)."""
        if width < 340:
            return None
        right = width - 6 - draw.MENU * 2
        return QRectF(right - 66, bottom - BAR / 2 - 8, 58, 16)

    def _paint_bar(self, p, data, bar, ctx, pal) -> list[Hit]:
        view, width = ctx.view, bar.width()
        hits: list[Hit] = []
        small = _digits()
        y = bar.center().y() - draw.MENU / 2
        duration = view.get("duration") or data["duration"]
        if not ctx.interactive:
            draw.text(p, draw.PAD, bar.y(), width - 2 * draw.PAD, BAR,
                      format_time(duration) if duration else "", pal.muted, small)
            return hits
        # 재생 위치: 그림과 조작 줄 사이에 폭 가득.
        pos = min(view.get("pos", 0), duration or 0)
        share = pos / duration if duration else 0.0
        track = QRectF(1, bar.y(), width - 2, SEEK)
        p.fillRect(track, pal.track)
        p.fillRect(QRectF(track.x(), track.y(), track.width() * share, SEEK), pal.fill)
        if view.get("seek_hover") or view.get("seeking"):
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(pal.fill)
            kx = max(6.0, min(width - 6.0, track.x() + track.width() * share))
            p.drawEllipse(QPointF(kx, track.center().y()), 5.5, 5.5)
            p.setBrush(Qt.NoBrush)
        playing = bool(view.get("playing"))
        _tool(p, 6, y + 1, "pause" if playing else "play", pal, ctx,
              {"local": "toggle", "tip": "media.pause" if playing else "media.play"}, hits)
        right = width - 6 - draw.MENU * 2
        full = bool(view.get("full"))           # 전체 화면 창이 그리는 중이면 나가는 단추
        _tool(p, right, y + 1, "small" if full else "full", pal, ctx,
              {"local": "full", "tip": "media.close" if full else "media.full"}, hits)
        volume = self.volume_rect(width, bar.bottom())
        right = (volume.x() - 2 if volume is not None else right) - draw.MENU
        muted = bool(view.get("muted")) or not view.get("volume", 100)
        _tool(p, right, y + 1, "mute" if muted else "sound", pal, ctx,
              {"local": "mute", "tip": "media.unmute" if muted else "media.mute"}, hits)
        if volume is not None:
            level = 0.0 if muted else view.get("volume", 100) / 100.0
            cy = volume.center().y() + 1
            draw.bar(p, volume.x(), cy - 2, volume.width(), level, pal, strong=True)
            p.setPen(Qt.NoPen)
            p.setBrush(pal.fill)
            p.drawEllipse(QPointF(volume.x() + 5 + (volume.width() - 10) * level, cy), 5, 5)
            p.setBrush(Qt.NoBrush)
        left = 6 + draw.MENU + 4
        times = f"{format_time(pos)} / {format_time(duration)}" if duration else format_time(pos)
        if draw.text_width(small, times) > right - left - 4:
            times = format_time(pos)
        if draw.text_width(small, times) <= right - left - 4:
            draw.text(p, left, bar.y() + 1, right - left - 4, BAR, times, pal.muted, small,
                      elide=False)
        return hits


class Slides(MediaKind):
    kind = "slides"

    def _clean_more(self, data: dict) -> dict:
        pages = [clean_ref(r) for r in take(data.get("pages"), MAX_PAGES)]
        source = data.get("source")
        return {"pages": [r for r in pages if r], "source": source if source == "pdf" else "ppt"}

    def _complete(self, data: dict) -> bool:
        return bool(data["pages"])

    def page(self, data: dict, view: dict) -> int:
        """지금 보는 쪽(0부터)."""
        return max(0, min(len(data["pages"]) - 1, int(view.get("page", 0) or 0)))

    def _paint_picture(self, p, data, area, ctx, pal) -> list[Hit]:
        hub = ctx.view.get("hub")
        p.fillRect(area, _EMPTY)
        n = self.page(data, ctx.view)
        ref = data["pages"][n]
        image = hub.image(ref) if hub is not None else None
        if image is not None:
            self._draw_image(p, image, area, ctx)
        elif ctx.interactive and hub is not None:
            self._paint_note(p, area, hub.note(ref), False)
        if not ctx.interactive or n + 1 >= len(data["pages"]):
            return []
        return [Hit(area.x(), area.y(), area.width(), area.height(),
                    {"local": "next", "on": "picture"})]

    def _paint_bar(self, p, data, bar, ctx, pal) -> list[Hit]:
        hits: list[Hit] = []
        width = bar.width()
        small = _digits()
        draw.hline(p, 1, width - 1, bar.y() + 0.5, pal.line)
        total = len(data["pages"])
        if not ctx.interactive:
            draw.text(p, draw.PAD, bar.y(), width - 2 * draw.PAD, BAR, tr("media.pages", n=total),
                      pal.muted, small)
            return hits
        n = self.page(data, ctx.view)
        y = bar.center().y() - draw.MENU / 2
        _tool(p, 6, y, "prev", pal, ctx, {"local": "prev", "tip": "media.prev"}, hits, n > 0)
        label = f"{n + 1} / {total}"
        # 쪽이 바뀌어도 단추가 움직이지 않게 가장 긴 쪽 번호의 폭을 쓴다.
        lw = draw.text_width(small, f"{total} / {total}") + 8
        x = 6 + draw.MENU
        draw.text(p, x, bar.y(), lw, BAR, label, pal.ink, small, Qt.AlignCenter, elide=False)
        x += lw
        _tool(p, x, y, "next", pal, ctx, {"local": "next", "tip": "media.next"}, hits,
              n + 1 < total)
        x += draw.MENU + 8
        right = width - 6 - draw.MENU * 2
        if right >= x - 8:
            _tool(p, right, y, "show", pal, ctx, {"local": "full", "tip": "media.show"}, hits)
        return hits


FILE_H = 56                 # 파일 카드의 높이
FILE_ICON = 28
OPEN_FROM = 250             # 카드가 이보다 넓으면 '열기' 단추를 보인다


def format_size(size: int) -> str:
    """'812KB', '3.4MB'."""
    if size < 1024 * 1024:
        return f"{max(1, round(size / 1024))}KB"
    mb = size / 1024 / 1024
    return f"{mb:.1f}MB" if mb < 10 else f"{mb:.0f}MB"


class FileBox(MediaKind):
    """Excel, 한글처럼 메모 안에서 펼쳐 보이지 않는 파일. 누르면 그 PC 의 프로그램으로 연다."""

    kind = "file"

    def _clean(self, data: dict) -> dict:
        out = super()._clean(data)
        # 이름은 다른 PC 가 보낸 글이다. 여는 것이 곧 실행인 파일은 어디서도 받지 않는다.
        if fl.runs_when_opened(out["name"]):
            out["state"], out["error"], out["file"] = FAILED, "program", None
        return out

    def measure(self, data, width, ctx) -> int:
        return FILE_H

    def menu_spot(self, data: dict, width: int, height: int):
        return QRectF(width - 8 - draw.MENU, (FILE_H - draw.MENU) / 2, draw.MENU, draw.MENU)

    def can_render(self, data, view: dict | None) -> bool:
        return True

    def paint(self, p: QPainter, data, width, ctx, pal) -> list[Hit]:
        from ..ui.link_icons import link_icon_pixmap
        hits: list[Hit] = []
        ready = data["state"] == READY
        right = self.menu_spot(data, width, FILE_H).left() - 6
        if not ctx.interactive:
            right = width - draw.PAD
        if ready and ctx.interactive:
            action = {"local": "open"}
            hits.append(Hit(0, 0, width, FILE_H, action))
            if width >= OPEN_FROM:
                label = tr("media.open")
                x = right - draw.button_width(label)
                draw.button(p, x, (FILE_H - draw.BTN_H) / 2, label, pal, ctx=ctx, action=action)
                right = x - 10
        pix = link_icon_pixmap(fl.kind_of_name(data["name"]), FILE_ICON,
                               p.device().devicePixelRatioF())
        p.drawPixmap(QPointF(draw.PAD - 2, (FILE_H - FILE_ICON) / 2), pix)
        x = draw.PAD - 2 + FILE_ICON + 10
        w = right - x
        line, share = self._status(data, ctx)
        top = (FILE_H - 36) / 2 - (2 if share is not None else 0)
        draw.text(p, x, top, w, 18, data["name"] or tr("kind.file"), pal.ink, draw.font(13),
                  middle=True)
        draw.text(p, x, top + 18, w, 18, line, pal.muted, _digits())
        if share is not None:
            draw.bar(p, x, top + 38, w, share, pal, strong=True, h=3)
        return hits

    def _status(self, data: dict, ctx) -> tuple[str, float | None]:
        """이름 아래의 한 줄과 진행 막대(없으면 None)."""
        if data["state"] == FAILED:
            return tr("media.err_" + data["error"]), None
        if data["state"] == LOADING:
            work = ctx.view.get("work")
            if work is None and self._stale(data, ctx):
                return tr("media.unfinished"), None
            return (work[0], work[1] or 0.0) if work else (tr("media.adding"), 0.0)
        hub = ctx.view.get("hub")
        share = hub.share(data["file"]) if hub is not None and ctx.interactive else None
        if share is not None:
            return tr("media.receiving"), share
        return format_size(data["file"][1]), None


VIDEO = register(Video())
SLIDES = register(Slides())
FILE = register(FileBox())
