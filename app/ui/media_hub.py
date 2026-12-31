"""동영상과 슬라이드 위젯이 파일을 얻는 곳.

위젯 데이터에는 파일의 해시만 있다. 여기서 이 PC 의 보관함(app/attachments.py)에 있는지
보고, 없으면 공유 PC 에 청한다(app/network/blobs.py). 쪽 그림은 풀어 둔 것을 잠깐 쥐고
있어 쪽을 넘길 때 기다리지 않는다.

그림은 다른 PC 가 보낸 파일일 수 있다. PNG 와 JPEG 만, 정해 둔 크기까지만 푼다."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QObject, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QImageReader

from ..network import blobs
from ..widgets.texts import tr

# 풀어 둔 그림과 화면 크기로 줄인 그림이 쓰는 메모리의 한도.
IMAGE_BYTES = 120 * 1024 * 1024
SCALED_BYTES = 60 * 1024 * 1024
MAX_SIDE = 8000
# 이보다 작은 파일은 메모를 열면 미리 받는다. 큰 동영상은 재생할 때 받는다.
EAGER_BYTES = 32 * 1024 * 1024


def read_picture(path) -> QImage | None:
    """보관한 쪽 그림. PNG 와 JPEG 가 아니거나 너무 크면 None."""
    reader = QImageReader(str(path))
    reader.setAutoDetectImageFormat(True)
    reader.setDecideFormatFromContent(True)
    if bytes(reader.format()).lower() not in (b"png", b"jpeg", b"jpg"):
        return None
    size = reader.size()
    if not size.isValid() or max(size.width(), size.height()) > MAX_SIDE:
        return None
    image = reader.read()
    return None if image.isNull() else image


class _Cache:
    """가장 오래 쓰지 않은 것부터 버리는 그림 모음."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._items: OrderedDict = OrderedDict()
        self._bytes = 0

    def get(self, key):
        image = self._items.get(key)
        if image is not None:
            self._items.move_to_end(key)
        return image

    def put(self, key, image: QImage) -> None:
        old = self._items.pop(key, None)
        if old is not None:
            self._bytes -= old.sizeInBytes()
        self._items[key] = image
        self._bytes += image.sizeInBytes()
        while self._bytes > self._limit and len(self._items) > 1:
            _key, dropped = self._items.popitem(last=False)
            self._bytes -= dropped.sizeInBytes()

    def clear(self) -> None:
        self._items.clear()
        self._bytes = 0


class MediaHub(QObject):
    """``client`` 의 파일 나르기와 이 PC 의 보관함을 위젯에 이어 준다."""

    # 이 파일의 상태가 바뀌었다(받았다, 받는 중이다, 없다).
    changed = Signal(str)

    def __init__(self, client, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.client = client
        self.files = client.files
        self.store = client.files.store
        self._images = _Cache(IMAGE_BYTES)
        self._scaled = _Cache(SCALED_BYTES)
        self._errors: dict[str, str] = {}
        self._shares: dict[str, float] = {}
        self._asked: set[str] = set()
        self._bad: set[str] = set()
        self._ahead: list = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._read_ahead)
        self.files.ready.connect(self._on_ready)
        self.files.failed.connect(self._on_failed)
        self.files.progress.connect(self._on_progress)
        self.files.arrived.connect(self._on_arrived)
        client.connectionChanged.connect(self._on_connection)

    # ── 위젯이 부르는 것 ──

    def have(self, ref) -> bool:
        return ref is not None and self.store.has(ref[0], ref[1])

    def path(self, ref):
        self.store.use(ref[0])
        return self.store.path(ref[0])

    def fetch(self, ref, now: bool = True) -> None:
        """없으면 공유 PC 에 청한다. 이미 청했거나 없다고 한 것은 다시 청하지 않는다."""
        digest = ref[0]
        if self.have(ref) or digest in self._errors or not self.files.is_open():
            return
        if digest in self._asked and not now:
            return
        self._asked.add(digest)
        self.files.want(digest, ref[1], now)

    def image(self, ref) -> QImage | None:
        """쪽 그림이나 첫 장면. 아직 없으면 청하고 None."""
        digest = ref[0]
        image = self._images.get(digest)
        if image is not None:
            return image
        if digest in self._bad:
            return None
        if not self.have(ref):
            self.fetch(ref)
            return None
        self.store.use(digest)
        image = read_picture(self.store.path(digest))
        if image is None:
            self._bad.add(digest)
            return None
        self._images.put(digest, image)
        return image

    def ahead(self, refs) -> None:
        """곧 볼 쪽들. 없으면 청하고, 있으면 손이 빌 때 풀어 둔다."""
        self._ahead = [r for r in refs if r is not None]
        for ref in self._ahead:
            self.fetch(ref, now=False)
        self._timer.start(30)

    def _read_ahead(self) -> None:
        while self._ahead:
            ref = self._ahead.pop(0)
            if self.have(ref) and self._images.get(ref[0]) is None:
                self.image(ref)
                self._timer.start(10)       # 하나 풀고 다른 일에 자리를 내준다
                return

    def scaled(self, image: QImage, size: QSizeF) -> QImage:
        """화면 픽셀에 맞춰 곱게 줄인 그림. 키우는 것은 그대로 돌려준다."""
        target = QSize(max(1, round(size.width())), max(1, round(size.height())))
        if target.width() >= image.width() or target.height() >= image.height():
            return image
        key = (image.cacheKey(), target.width(), target.height())
        out = self._scaled.get(key)
        if out is None:
            out = image.scaled(target, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._scaled.put(key, out)
        return out

    def rough(self, image: QImage, size: QSizeF) -> QImage:
        """위젯 폭을 끄는 동안의 그림: 반씩 줄여 둔 것 가운데 ``size`` 보다 작지 않은 가장
        작은 것. 폭마다 새로 줄이지 않으므로 손을 따라온다."""
        width, height, half = image.width(), image.height(), 0
        while width >= 2 * size.width() and height >= 2 * size.height() and min(width, height) > 2:
            width, height, half = width // 2, height // 2, half + 1
        if not half:
            return image
        key = (image.cacheKey(), width, height)
        out = self._scaled.get(key)
        if out is None:
            out = image.scaled(QSize(width, height), Qt.IgnoreAspectRatio,
                               Qt.SmoothTransformation)
            self._scaled.put(key, out)
        return out

    def note(self, ref) -> str:
        """그림 대신 보일 한 줄. 이미 있으면 ""."""
        digest = ref[0]
        if digest in self._bad:
            return tr("media.err_unreadable")
        if self.have(ref):
            return ""
        if digest in self._errors:
            return tr("media.missing")
        return tr("media.receiving") if self.files.is_open() else tr("media.offline")

    def waiting(self, ref) -> bool:
        """청하면 올 수 있는가(공유 PC 가 붙어 있고, 없다고 답한 적이 없다)."""
        return self.files.is_open() and ref[0] not in self._errors

    def share(self, ref) -> float | None:
        """받은 비율(0~1). 아직 시작하지 않았으면 None."""
        return self._shares.get(ref[0])

    def prepare(self, kind, data: dict) -> None:
        """메모에 보이는 위젯: 작은 파일은 미리 받아 둔다."""
        for digest, size in kind.files(data):
            if size <= EAGER_BYTES:
                self.fetch([digest, size], now=False)

    # ── 알림 ──

    def _on_ready(self, digest: str) -> None:
        self._asked.discard(digest)
        self._errors.pop(digest, None)
        self._shares.pop(digest, None)
        self._bad.discard(digest)
        self.changed.emit(digest)

    def _on_failed(self, op: str, digest: str, error: str) -> None:
        if op != "get":
            return
        self._asked.discard(digest)
        self._shares.pop(digest, None)
        if error != blobs.E_TIMEOUT:
            self._errors[digest] = error
        self.changed.emit(digest)

    def _on_progress(self, op: str, digest: str, done: int, total: int) -> None:
        if op == "get" and total > 0:
            self._shares[digest] = done / total
            self.changed.emit(digest)

    def _on_arrived(self, digest: str) -> None:
        """공유 PC 에 없던 파일이 들어왔다. 다시 청할 수 있다."""
        if self._errors.pop(digest, None) is not None or digest in self._bad:
            self._bad.discard(digest)
            self.changed.emit(digest)

    def refresh(self, digest: str) -> None:
        """이 PC 의 보관함에 되살아났다."""
        self._errors.pop(digest, None)
        self._bad.discard(digest)
        self.changed.emit(digest)

    def _on_connection(self, _on: bool) -> None:
        # 다시 붙으면 없다고 했던 것도 다시 청해 본다.
        changed = set(self._errors) | self._asked
        self._errors.clear()
        self._asked.clear()
        self._shares.clear()
        for digest in changed:
            self.changed.emit(digest)
