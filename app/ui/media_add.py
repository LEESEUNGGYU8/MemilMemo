"""동영상, 슬라이드와 그 밖의 파일을 메모에 추가하는 일: 베끼기, 쪽 그림 만들기, 공유 PC 로 보내기.

본문에는 위젯이 바로 들어가고(``loading``), 나머지는 뒤에서 하나씩 한다. 다 되면 위젯에
``ready`` 를 보낸다. 끊기거나 앱이 꺼져도 잃지 않게 하던 일을 보관함의 ``pending.json`` 에
적어 두고, 다시 붙으면 잇는다."""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage

from .. import attachments as at
from .. import media_files as mf
from .. import file_links as fl
from .. import widgets
from ..background import Job
from ..widgets.media import FAILS, KINDS, LOADING, MAX_PAGES, READY
from ..widgets.texts import tr
from .media_hub import MediaHub

PENDING = "pending.json"
# 이 PC 에서 넣은 파일이 원래 있던 자리(위젯 id 와 파일의 해시마다). 첨부 방식을 링크로 바꿀
# 때 쓴다. 위젯 데이터에는 적지 않는다(다른 PC 로 보내지 않는다).
SOURCES = "sources.json"
MAX_SOURCES = 500
PROBE_MS = 20_000           # 첫 장면을 기다리는 한도
POSTER_PX = 1280
# 슬라이드 준비에서 파일을 베끼는 몫(나머지는 쪽 그림).
_COPY_SHARE = 0.1


class VideoProbe(QObject):
    """동영상을 잠깐 열어 첫 장면과 길이를 얻는다. 첫 장면이 어두우면 조금 뒤의 장면을 쓴다."""

    done = Signal(object, int)          # QImage, 길이(ms)
    failed = Signal()

    def __init__(self, path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
        self._over = False
        self._first: QImage | None = None
        self._player = QMediaPlayer(self)
        self._sink = QVideoSink(self)
        self._player.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.errorOccurred.connect(lambda *_a: self._finish(None))
        self._player.mediaStatusChanged.connect(self._on_status)
        self._invalid = QMediaPlayer.MediaStatus.InvalidMedia
        self._end = QMediaPlayer.MediaStatus.EndOfMedia
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._finish(self._first))
        self._timer.start(PROBE_MS)
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()

    def _on_status(self, status) -> None:
        if status == self._invalid:
            self._finish(None)
        elif status == self._end:
            self._finish(self._first)       # 화면이 없는 파일이거나 아주 짧다

    def _on_frame(self, frame) -> None:
        if self._over or not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        duration = self._player.duration()
        if self._first is None:
            self._first = image
            if _dark(image) and duration > 2000:
                self._player.setPosition(min(3000, duration // 3))
                self._timer.start(4000)     # 뒤의 장면이 안 오면 첫 장면을 쓴다
                return
        elif _dark(image):
            # 자리를 옮기기 전의 장면이 아직 오고 있다.
            if self._player.position() < min(3000, duration // 3) + 1500:
                return
        self._finish(image)

    def _finish(self, image: QImage | None) -> None:
        if self._over:
            return
        self._over = True
        self._timer.stop()
        duration = max(0, self._player.duration())
        self._player.stop()
        # 신호를 처리하는 중에 재생기를 없애지 않는다.
        QTimer.singleShot(0, self, lambda: self._tell(image, duration))

    def _tell(self, image: QImage | None, duration: int) -> None:
        self._player.setSource(QUrl())
        if image is None:
            self.failed.emit()
        else:
            self.done.emit(image, duration)


def _dark(image: QImage) -> bool:
    small = image.scaled(16, 9, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    total = sum(QImage.pixelColor(small, x, y).lightness()
                for x in range(16) for y in range(9))
    return total / (16 * 9) < 40


def poster_bytes(image: QImage) -> bytes:
    if image.width() > POSTER_PX:
        image = image.scaledToWidth(POSTER_PX, Qt.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    image.convertToFormat(QImage.Format_RGB32).save(buf, "JPEG", 85)
    return bytes(buf.data())


@dataclass
class _Item:
    note_id: str
    kind: str
    path: str
    op: dict | None = None
    name: str = ""                  # 보일 이름(보관한 파일로 만들 때는 경로에 이름이 없다)
    work: tuple | None = None
    left: dict[str, int] = field(default_factory=dict)      # 아직 보내지 못한 파일과 크기
    total: int = 0
    asked: bool = False             # ready 를 보냈다. 공유 PC 의 답을 기다린다


class MediaAdder(QObject):
    """``entry(wid)`` 는 그 위젯의 (메모 id, 데이터) 또는 None."""

    workChanged = Signal(str, str)      # 메모, 위젯
    added = Signal(str, str)            # 다 됐다

    def __init__(self, client, hub: MediaHub, entry: Callable[[str], tuple | None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self._client = client
        self._files = client.files
        self._store = client.files.store
        self._entry = entry
        self._items: dict[str, _Item] = self._read()
        self._sources: dict[str, str] = self._read_sources()
        self._dropped: dict[str, _Item] = {}    # 본문에서 뺀 것. 되돌리면 다시 한다
        self._queue: list[str] = []
        self._now = ""                  # 지금 베끼고 만드는 위젯
        self._job: Job | None = None
        self._probe: VideoProbe | None = None
        self._stopped = False
        self._files.sent.connect(self._on_sent)
        self._files.failed.connect(self._on_failed)
        self._files.progress.connect(self._on_progress)
        client.widgetError.connect(self._on_refused)

    # ── 부르는 것 ──

    def can_add(self, kind: str = "") -> bool:
        return (not self._stopped and self._client.files_ok()
                and (not kind or kind in self._files.kinds))

    def kinds(self) -> frozenset:
        """지금 공유 PC 에 넣을 수 있는 종류. 끊겨 있으면 마지막으로 알던 것."""
        return self._files.kinds

    def start(self, note_id: str, wid: str, kind: str, path: str, name: str = "") -> None:
        path = os.path.abspath(path)
        item = self._items[wid] = _Item(note_id, kind, path,
                                        name=name or os.path.basename(path))
        self._write()
        if not self._stored(path):
            self._remember(wid, item.path)
        self._make_later(wid)

    def _stored(self, path: str) -> bool:
        """보관함 안의 파일인가(사용자의 원래 파일이 아니다)."""
        return Path(path).is_relative_to(os.path.abspath(self._store.root))

    def source_of(self, wid: str, data: dict) -> str:
        """이 PC 에서 넣은 파일이면 그 경로. 모르면 ""."""
        ref = data.get("file") or ("",)
        return self._sources.get(wid) or self._sources.get(ref[0], "")

    def cancel(self, wid: str) -> None:
        """본문에서 뺐다. 하던 일을 멈춘다(되돌려 다시 나타나면 처음부터 한다)."""
        item = self._items.pop(wid, None)
        if item is None:
            return
        self._dropped[wid] = item
        busy = {d for other in self._items.values() for d in other.left}
        for digest in item.left:
            if digest not in busy:
                self._files.cancel(digest)
        if wid in self._queue:
            self._queue.remove(wid)
        self._write()
        if self._now == wid:
            self._end_work()
            self._next()

    def keep_only(self, note_id: str, present: set[str]) -> None:
        """그 메모의 본문에 남아 있는 위젯만 이어서 준비한다."""
        for wid in [w for w, i in self._items.items()
                    if i.note_id == note_id and w not in present]:
            self.cancel(wid)

    def work_of(self, wid: str, data: dict) -> tuple[tuple | None, bool]:
        """그 위젯의 (진행, 마치지 못한 채 남았는가)."""
        if data.get("state") != LOADING:
            return None, False
        item = self._items.get(wid)
        if item is None and wid in self._dropped and self.can_add():
            back = self._dropped.pop(wid)
            self.start(back.note_id, wid, back.kind, back.path, back.name)
            item = self._items[wid]
        if item is not None:
            return item.work or (tr("media.adding"), None), False
        return None, data.get("owner") == self._client.nickname()

    def hashes(self) -> set[str]:
        """아직 위젯에 적히지 않은 파일들(걷어 내지 않게)."""
        return set(at.hashes_in(json.dumps([i.op for i in self._items.values()])))

    def welcomed(self) -> None:
        """공유 PC 의 첫 상태를 받았다. 하던 일을 잇는다."""
        for wid, item in list(self._items.items()):
            entry = self._entry(wid)
            if entry is None:
                # 위젯을 만들자마자 끊겨 공유 PC 가 받지 못했다.
                kind = widgets.get(item.kind)
                self._client.put_widget(item.note_id, wid, kind.new_data(
                    self._client.nickname(), name=item.name))
            elif entry[1].get("state") != LOADING \
                    or entry[1].get("owner") != self._client.nickname():
                self._forget(wid)
                continue
            if item.op is not None and all(self._store.has(h) for h in self._refs(item.op)):
                self._send(wid)
            elif wid not in self._queue and wid != self._now:
                item.op = None
                self._make_later(wid)

    def stop(self) -> None:
        """앱이 끝난다. 하던 일은 적어 둔 채로 멈춘다."""
        self._stopped = True
        self._queue.clear()
        self._end_work(wait=3.0)

    def busy(self) -> bool:
        return bool(self._items)

    # ── 적어 두기 ──

    def _read(self) -> dict[str, _Item]:
        try:
            raw = json.loads((self._store.root / PENDING).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        out = {}
        for wid, row in (raw.items() if isinstance(raw, dict) else ()):
            if (isinstance(row, dict) and row.get("kind") in KINDS
                    and isinstance(row.get("note"), str) and isinstance(row.get("path"), str)):
                op, name = row.get("op"), row.get("name")
                out[wid] = _Item(row["note"], row["kind"], row["path"],
                                 op if isinstance(op, dict) else None,
                                 name if isinstance(name, str) and name
                                 else Path(row["path"]).name)
        return out

    def _write(self) -> None:
        self._write_file(PENDING, {
            wid: {"note": i.note_id, "kind": i.kind, "path": i.path, "op": i.op,
                  "name": i.name}
            for wid, i in self._items.items()})

    def _write_file(self, name: str, rows: dict) -> None:
        path = self._store.root / name
        try:
            if not rows:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(name + ".part")
            part.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            os.replace(part, path)
        except OSError:
            pass                        # 적지 못해도 이번 실행에서는 이어진다

    def _read_sources(self) -> dict[str, str]:
        try:
            raw = json.loads((self._store.root / SOURCES).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return ({k: v for k, v in raw.items() if isinstance(v, str) and v}
                if isinstance(raw, dict) else {})

    def _remember(self, key: str, path: str) -> None:
        self._sources.pop(key, None)
        self._sources[key] = path
        while len(self._sources) > MAX_SOURCES:
            del self._sources[next(iter(self._sources))]
        self._write_file(SOURCES, self._sources)

    def _forget(self, wid: str) -> None:
        item = self._items.pop(wid, None)
        self._write()
        if item is not None:
            self.workChanged.emit(item.note_id, wid)

    def _tell(self, wid: str, text: str, share: float | None) -> None:
        item = self._items.get(wid)
        if item is not None:
            item.work = (text, share)
            self.workChanged.emit(item.note_id, wid)

    # ── 1. 베끼고 쪽 그림 만들기 ──

    def _make_later(self, wid: str) -> None:
        self._queue.append(wid)
        self._next()

    def _next(self) -> None:
        if self._now or self._stopped or not self._queue:
            return
        wid = self._now = self._queue.pop(0)
        item = self._items[wid]
        store, path, kind = self._store, item.path, item.kind
        name, ext = item.name, mf.ext_of(item.name)
        limit = min(at.MAX_BYTES, self._files.limit or at.MAX_BYTES)

        def copied(done: int, total: int) -> None:
            share = done / total if total else 0.0
            job.report(("adding", share * (_COPY_SHARE if kind == "slides" else 1.0)))

        def work(job: Job) -> dict:
            if kind == "video" and not mf.is_video(path):
                raise mf.MediaError("format" if os.path.exists(path) else "unreadable")
            if kind == "file" and (fl.runs_when_opened(name) or fl.runs_when_opened(path)):
                raise mf.MediaError("program")
            try:
                if os.path.getsize(path) > limit:
                    raise at.StoreError(at.E_TOO_BIG)
            except OSError:
                raise at.StoreError(at.E_UNREADABLE) from None
            try:
                digest, size = store.put_file(path, cancelled=job.cancelled, progress=copied)
            except at.StoreError as error:
                if kind == "file" and error.key == at.E_EMPTY:
                    raise mf.MediaError("blank") from None
                raise
            out = {"op": "ready", "file": [digest, size]}
            if kind != "slides":
                return out
            pages, first = [], None

            def made(done: int, total: int) -> None:
                job.report(("preparing", _COPY_SHARE + (1 - _COPY_SHARE) * done / total))

            for data, w, h in mf.pages(store.path(digest), ext, MAX_PAGES, job.cancelled, made):
                if job.cancelled():
                    raise at.Cancelled
                pages.append(list(store.put_bytes(data)))
                first = first or (w, h)
            out.update(pages=pages, poster=pages[0], pw=first[0], ph=first[1],
                       source="pdf" if ext in mf.PDF_EXTS else "ppt")
            return out

        job = self._job = Job(work, self, "memil-media")
        job.progress.connect(lambda v: self._tell(wid, tr("media." + v[0]), v[1]))
        job.finished.connect(lambda op: self._made(wid, op))
        job.failed.connect(lambda error: self._fail_make(wid, error))
        self._tell(wid, tr("media.adding"), 0.0)
        job.start()

    def _made(self, wid: str, op: dict) -> None:
        if self._items[wid].kind == "video":
            probe = self._probe = VideoProbe(self._store.path(op["file"][0]), self)
            probe.done.connect(lambda image, ms: self._probed(wid, op, image, ms))
            probe.failed.connect(lambda: self._fail_make(wid, mf.MediaError("format")))
            return
        self._prepared(wid, op)

    def _probed(self, wid: str, op: dict, image: QImage, duration: int) -> None:
        try:
            poster = list(self._store.put_bytes(poster_bytes(image)))
        except at.StoreError as error:
            self._fail_make(wid, error)
            return
        op.update(poster=poster, pw=image.width(), ph=image.height(), duration=duration)
        self._prepared(wid, op)

    def _prepared(self, wid: str, op: dict) -> None:
        self._items[wid].op = op
        self._write()
        # 해시로도 적어 둔다: 메모를 복제하면 위젯 id 가 달라진다.
        if not self._stored(self._items[wid].path):
            self._remember(op["file"][0], self._items[wid].path)
        self._end_work()
        self._send(wid)
        self._next()

    def _fail_make(self, wid: str, error) -> None:
        self._end_work()
        self._fail(wid, getattr(error, "key", ""))
        self._next()

    def _end_work(self, wait: float = 0.0) -> None:
        self._now = ""
        job, self._job = self._job, None
        if job is not None:
            job.cancel()
            if wait:
                job.wait(wait)
            job.deleteLater()
        probe, self._probe = self._probe, None
        if probe is not None:
            probe.deleteLater()

    # ── 2. 공유 PC 로 보내기 ──

    @staticmethod
    def _refs(op: dict) -> dict[str, int]:
        refs = [op.get("file"), op.get("poster"), *op.get("pages", [])]
        return {r[0]: r[1] for r in refs if r}

    def _send(self, wid: str) -> None:
        item = self._items[wid]
        item.asked = False
        item.left = self._refs(item.op)
        item.total = sum(item.left.values())
        for digest in list(item.left):
            self._files.send_file(digest)

    def _on_sent(self, digest: str) -> None:
        for wid, item in list(self._items.items()):
            if digest not in item.left:
                continue
            del item.left[digest]
            if item.left:
                self._show_sending(wid, item, "", 0)
            else:
                item.asked = True
                self._client.widget_op(wid, item.op)

    def _on_progress(self, op: str, digest: str, done: int, _total: int) -> None:
        if op == "put":
            for wid, item in self._items.items():
                if digest in item.left:
                    self._show_sending(wid, item, digest, done)

    def _show_sending(self, wid: str, item: _Item, digest: str, done: int) -> None:
        left = sum(item.left.values()) - (done if digest else 0)
        self._tell(wid, tr("media.uploading"), 1.0 - left / item.total if item.total else None)

    def _on_failed(self, op: str, digest: str, error: str) -> None:
        if op == "put":
            for wid, item in list(self._items.items()):
                if digest in item.left:
                    self._fail(wid, error)

    # ── 3. 답 ──

    def widget_changed(self, wid: str, data: dict) -> None:
        """공유 PC 가 나눈 위젯 데이터. 내가 추가하던 것이 끝났는가."""
        item = self._items.get(wid)
        if item is None or data.get("state") == LOADING:
            return
        self._forget(wid)
        if data.get("state") == READY:
            self.added.emit(item.note_id, wid)

    def _on_refused(self, wid: str, error: str) -> None:
        item = self._items.get(wid)
        if item is not None and error != "exists":
            self._fail(wid, "other")

    def _fail(self, wid: str, key: str) -> None:
        item = self._items.get(wid)
        if item is None:
            return
        for digest in item.left:
            self._files.cancel(digest)
        self._client.widget_op(wid, {"op": "fail", "error": key if key in FAILS else FAILS[0]})
        self._forget(wid)
