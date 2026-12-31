"""메모에 넣은 파일(동영상, 슬라이드)을 PC 사이에 나르는 일.

메모와 위젯은 지금처럼 작은 메시지로 오가고, 파일은 따로 조각으로 나른다. 조각 하나를
보내면 답을 기다렸다가 다음 조각을 보낸다. 나르는 동안에도 메모의 메시지가 사이사이에
끼어들 수 있어 큰 파일을 올리는 동안 편집이 밀리지 않는다.

올리기(참여 PC → 공유 PC)
    blob_put {hash, size}            → blob_state {hash, offset}   어디부터 보낼지
    blob_chunk {hash, offset, data}  → blob_state {hash, offset}   다음 자리(크기와 같으면 끝)
받기(공유 PC → 참여 PC)
    blob_get {hash, offset}          → blob_data {hash, offset, size, data}
거절은 blob_error {op, hash, error}, 없던 파일이 새로 들어오면 blob_arrived {hash}.

공유 PC 는 welcome 의 ``files`` 로 이 기능을 알린다({"max": 파일 하나의 한도, "missing":
공유 PC 에 없는 파일들}). 옛 버전은 이 메시지들을 모르고 지나친다."""
from __future__ import annotations

import base64
import binascii
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from .. import attachments as at
from ..protocol import (
    MSG_BLOB_ARRIVED, MSG_BLOB_CHUNK, MSG_BLOB_DATA, MSG_BLOB_ERROR, MSG_BLOB_GET,
    MSG_BLOB_PUT, MSG_BLOB_STATE, Message, make,
)
from ..widgets import media

CHUNK = 512 * 1024
# 한 사람이 한꺼번에 올리는 파일의 수, 조각이 오지 않는 올리기를 버리는 시간(초).
MAX_UPLOADS = 3
IDLE_UPLOAD = 10 * 60
# 올려 놓고 메모에 쓰지 않은 파일의 한도(한 사람, 모두 합쳐). 올리기만 되풀이해 공유 PC 의
# 디스크를 채우지 못하게 한다.
MAX_UNUSED = 1024 * 1024 * 1024
MAX_UNUSED_TOTAL = 3 * MAX_UNUSED
# 답이 없을 때 다시 묻기까지의 시간과 횟수.
ANSWER_MS = 30_000
ASK_TRIES = 3
BUSY_RETRY_MS = 1000
# 공유 PC 에 없는 파일을 welcome 에 적어 보내는 수.
MAX_MISSING = 500

E_INVALID = "invalid"
E_NOT_ALLOWED = "not_allowed"
E_MISSING = "missing"
E_BUSY = "busy"
E_DAMAGED = "damaged"
E_TIMEOUT = "timeout"


def _encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _decode(value) -> bytes | None:
    if not isinstance(value, str) or len(value) > CHUNK * 2:
        return None
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return None


def _offset(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


# 파일을 따로 나르기 시작한 1.3 의 공유 PC 가 아는 종류.
FIRST_KINDS = frozenset(("video", "slides"))


class HostFiles:
    """공유 PC 쪽. ``server`` 는 HostServer 다(누가 무엇을 볼 수 있는지 거기서 묻는다)."""

    def __init__(self, server, store: at.BlobStore) -> None:
        self.server = server
        self.store = store
        self._uploads: dict[tuple[str, str], at.Incoming] = {}
        # 이번 실행에서 올린 파일: 이름 → 해시들. 올린 사람만 위젯에 쓸 수 있다.
        self._brought: dict[str, set[str]] = {}

    # ── 누가 볼 수 있는가 ──

    def visible(self, digest: str, nickname: str) -> bool:
        """이 사람이 볼 수 있는 메모 가운데 이 파일을 쓰는 것이 있는가."""
        repo = self.server.repo
        for note_id in repo.files_used().get(digest, ()):
            note = repo.get_note(note_id)
            if (note is not None and self.server.owner_of(note) in (None, nickname)
                    and self._shows(note_id, digest)):
                return True
        return False

    def _shows(self, note_id: str, digest: str) -> bool:
        """이 메모의 위젯이 정말 이 파일을 쓰는가. files_used 는 지우지 말아야 할 것을
        찾느라 글에 적힌 해시까지 센다. 그것만 믿으면 투표의 제목에 해시를 적어 남의
        파일을 받아 갈 수 있다."""
        from .. import widgets
        for data in self.server.repo.widgets_of(note_id):
            kind = widgets.kind_of(data)
            if kind is not None and any(ref[0] == digest for ref in kind.files(data)):
                return True
        return False

    def _unused(self, nickname: str | None = None) -> int:
        """이번 실행에서 올렸지만 메모에 쓰지 않은 파일의 크기(올리는 중인 것까지)."""
        used = self.server.repo.files_used()
        total = 0
        for nick, brought in self._brought.items():
            if nickname is None or nick == nickname:
                total += sum(max(0, self.store.size(d)) for d in brought if d not in used)
        return total + sum(u.size for (nick, _h), u in self._uploads.items()
                           if nickname is None or nick == nickname)

    def may_use(self, session, digest: str) -> bool:
        """이 사람이 위젯에 이 파일을 쓰거나 받아도 되는가. 나만 보는 메모의 파일은 해시를
        알아도 다른 사람이 받을 수 없다."""
        return (session.socket is None or digest in self._brought.get(session.me, ())
                or self.visible(digest, session.me))

    def check_refs(self, session, files: list[tuple[str, int]],
                   before: list[tuple[str, int]] = ()) -> bool:
        """위젯에 새로 쓰려는 파일이 모두 여기 있고 이 사람이 써도 되는가."""
        known = set(before)
        return all(ref in known or (self.store.has(*ref) and self.may_use(session, ref[0]))
                   for ref in files)

    def welcome(self, nickname: str) -> dict:
        missing = [d for d in self.server.repo.files_used()
                   if not self.store.has(d) and self.visible(d, nickname)]
        return {"max": at.MAX_BYTES, "missing": missing[:MAX_MISSING],
                "kinds": list(media.KINDS)}

    def arrived(self, digest: str) -> None:
        """없던 파일이 들어왔다(누가 올렸다, 백업에서 되살렸다). 볼 수 있는 사람에게 알린다."""
        for session in self.server.sessions():
            if self.visible(digest, session.me):
                self.server._send_to(session, make(MSG_BLOB_ARRIVED, hash=digest))

    # ── 메시지 ──

    def _refuse(self, session, op: str, digest, error: str) -> None:
        self.server._send_to(session, make(
            MSG_BLOB_ERROR, op=op, hash=digest if at.valid_hash(digest) else "", error=error))

    def _state(self, session, digest: str, offset: int) -> None:
        self.server._send_to(session, make(MSG_BLOB_STATE, hash=digest, offset=offset))

    def handle_put(self, session, d: dict) -> None:
        digest, size = d.get("hash"), d.get("size")
        if not at.valid_hash(digest) or isinstance(size, bool) or not isinstance(size, int) \
                or size <= 0:
            self._refuse(session, "put", digest, E_INVALID)
            return
        if self.store.has(digest, size) and self.may_use(session, digest):
            self._brought.setdefault(session.me, set()).add(digest)
            self.store.use(digest)
            self._state(session, digest, size)
            return
        key = (session.me, digest)
        upload = self._uploads.get(key)
        if upload is None or upload.size != size:
            if upload is not None:
                self._uploads.pop(key).discard()
            if sum(1 for nick, _h in self._uploads if nick == session.me) >= MAX_UPLOADS:
                self._refuse(session, "put", digest, E_BUSY)
                return
            if (session.socket is not None
                    and (self._unused(session.me) + size > MAX_UNUSED
                         or self._unused() + size > MAX_UNUSED_TOTAL)):
                self._refuse(session, "put", digest, "no_space")
                return
            try:
                upload = self.store.begin(digest, size)
            except at.StoreError as error:
                self._refuse(session, "put", digest, error.key)
                return
            self._uploads[key] = upload
        self._state(session, digest, upload.received)

    def handle_chunk(self, session, d: dict) -> None:
        digest = d.get("hash")
        upload = self._uploads.get((session.me, digest)) if at.valid_hash(digest) else None
        if upload is None:
            self._refuse(session, "put", digest, E_INVALID)
            return
        data, offset = _decode(d.get("data")), _offset(d.get("offset"))
        if not data or offset is None:
            self._refuse(session, "put", digest, E_INVALID)
            return
        try:
            upload.write(offset, data)          # 차례가 아니면 받지 않고 지금 자리를 알린다
        except at.StoreError as error:
            self._uploads.pop((session.me, digest)).discard()
            self._refuse(session, "put", digest, error.key)
            return
        if not upload.done():
            self._state(session, digest, upload.received)
            return
        self._uploads.pop((session.me, digest))
        new = not self.store.has(digest)
        if not upload.finish():
            self._refuse(session, "put", digest, E_DAMAGED)
            return
        self._brought.setdefault(session.me, set()).add(digest)
        self._state(session, digest, upload.size)
        if new:
            self.arrived(digest)

    def handle_get(self, session, d: dict, queued: int = 0, limit: int = 0) -> None:
        digest, offset = d.get("hash"), _offset(d.get("offset"))
        if not at.valid_hash(digest) or offset is None:
            self._refuse(session, "get", digest, E_INVALID)
            return
        if not self.may_use(session, digest):
            self._refuse(session, "get", digest, E_NOT_ALLOWED)
            return
        size = self.store.size(digest)
        if size <= 0:
            self._refuse(session, "get", digest, E_MISSING)
            return
        if limit and queued > limit:
            self._refuse(session, "get", digest, E_BUSY)
            return
        try:
            data = self.store.read(digest, offset, CHUNK)
        except OSError:
            self._refuse(session, "get", digest, E_MISSING)
            return
        self.server._send_to(session, make(
            MSG_BLOB_DATA, hash=digest, offset=offset, size=size, data=_encode(data)))

    def reap(self, idle: float = IDLE_UPLOAD) -> None:
        """오래 멈춰 있는 올리기를 버린다(올리던 PC 가 돌아오지 않았다)."""
        now = time.monotonic()
        for key in [k for k, u in self._uploads.items() if now - u.touched > idle]:
            self._uploads.pop(key).discard()

    def close(self) -> None:
        for upload in self._uploads.values():
            upload.discard()
        self._uploads.clear()


class GuestFiles(QObject):
    """참여 PC 쪽. 올리기와 받기를 하나씩 차례로 한다. 끊기면 멈췄다가 다시 붙으면 잇는다."""

    ready = Signal(str)                     # 받았다(또는 이미 있다)
    sent = Signal(str)                      # 공유 PC 가 가지고 있다
    failed = Signal(str, str, str)          # "get" 또는 "put", 해시, 까닭
    progress = Signal(str, str, int, int)   # "get" 또는 "put", 해시, 나른 양, 크기
    arrived = Signal(str)                   # 공유 PC 에 없던 파일이 들어왔다

    def __init__(self, store: at.BlobStore, send: Callable[[Message], None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self._send = send
        self._open = False
        self.limit = 0
        self.kinds = FIRST_KINDS        # 공유 PC 가 아는, 파일을 담는 위젯의 종류
        self._puts: list[str] = []
        self._gets: list[tuple[str, int]] = []
        self._put: tuple[str, int] | None = None
        self._get: at.Incoming | None = None
        self._asked = {"put": 0, "get": 0}
        self._timers = {}
        for op, again in (("put", self._ask_put), ("get", self._ask_get)):
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda o=op, a=again: self._late(o, a))
            self._timers[op] = timer

    # ── 연결 ──

    def opened(self, info) -> None:
        """welcome 을 받았다. ``info`` 는 그 안의 ``files``(옛 공유 PC 면 없다)."""
        limit = info.get("max") if isinstance(info, dict) else None
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            self.closed()
            return
        self.limit = limit
        kinds = info.get("kinds")       # 1.3 은 이 값을 보내지 않는다
        self.kinds = (frozenset(k for k in kinds if isinstance(k, str))
                      if isinstance(kinds, list) else FIRST_KINDS)
        was_open, self._open = self._open, True
        if not was_open:
            if self._put is not None:
                self._ask_put()
            if self._get is not None:
                self._ask_get()
        # 공유 PC 가 잃은 파일을 이 PC 가 가지고 있으면 올린다(공유를 이어받은 직후 등).
        missing = info.get("missing")
        for digest in (missing if isinstance(missing, list) else [])[:MAX_MISSING]:
            if at.valid_hash(digest) and self.store.has(digest):
                self.send_file(digest)
        self._next()

    def closed(self) -> None:
        self._open = False
        for timer in self._timers.values():
            timer.stop()

    def is_open(self) -> bool:
        return self._open

    def stop(self) -> None:
        self.closed()
        if self._get is not None:
            self._get.discard()
            self._get = None
        self._puts, self._gets, self._put = [], [], None

    # ── 부르는 것 ──

    def send_file(self, digest: str) -> None:
        if digest not in self._puts and (self._put is None or self._put[0] != digest):
            self._puts.append(digest)
        self._next()

    def want(self, digest: str, size: int, now: bool = True) -> None:
        """이 파일을 받는다. ``now`` 면 먼저 받는다(보려고 눌렀다)."""
        if self.store.has(digest, size):
            self.store.use(digest)
            QTimer.singleShot(0, self, lambda: self.ready.emit(digest))
            return
        if self._get is not None and self._get.digest == digest:
            return
        if (digest, size) in self._gets:
            if not now:
                return
            self._gets.remove((digest, size))
        self._gets.insert(0 if now else len(self._gets), (digest, size))
        self._next()

    def cancel(self, digest: str) -> None:
        self._puts = [d for d in self._puts if d != digest]
        self._gets = [g for g in self._gets if g[0] != digest]
        if self._put is not None and self._put[0] == digest:
            self._timers["put"].stop()
            self._put = None
        if self._get is not None and self._get.digest == digest:
            self._drop_get()
        self._next()

    # ── 차례 ──

    def _next(self) -> None:
        if not self._open:
            return
        if self._put is None and self._puts:
            digest = self._puts.pop(0)
            size = self.store.size(digest)
            if size <= 0:
                self._fail("put", digest, E_MISSING)
                return
            self._put = (digest, size)
            self._asked["put"] = 0
            self._ask_put()
        if self._get is None and self._gets:
            digest, size = self._gets.pop(0)
            if self.store.has(digest, size):
                QTimer.singleShot(0, self, lambda d=digest: self.ready.emit(d))
                self._next()
                return
            try:
                self._get = self.store.begin(digest, size)
            except at.StoreError as error:
                self._fail("get", digest, error.key)
                return
            self._asked["get"] = 0
            self._ask_get()

    def _fail(self, op: str, digest: str, error: str) -> None:
        self.failed.emit(op, digest, error)
        QTimer.singleShot(0, self, self._next)

    def _ask_put(self) -> None:
        if self._put is None or not self._open:
            return
        self._send(make(MSG_BLOB_PUT, hash=self._put[0], size=self._put[1]))
        self._timers["put"].start(ANSWER_MS)

    def _ask_get(self) -> None:
        if self._get is None or not self._open:
            return
        self._send(make(MSG_BLOB_GET, hash=self._get.digest, offset=self._get.received))
        self._timers["get"].start(ANSWER_MS)

    def _late(self, op: str, again) -> None:
        self._asked[op] += 1
        if self._asked[op] < ASK_TRIES:
            again()
            return
        if op == "put" and self._put is not None:
            digest, self._put = self._put[0], None
            self._fail(op, digest, E_TIMEOUT)
        elif op == "get" and self._get is not None:
            digest = self._get.digest
            self._drop_get()
            self._fail(op, digest, E_TIMEOUT)

    def _drop_get(self) -> None:
        self._timers["get"].stop()
        if self._get is not None:
            self._get.discard()
            self._get = None

    # ── 답 ──

    def handle(self, msg_type: str, data: dict) -> bool:
        if msg_type == MSG_BLOB_STATE:
            self._on_state(data)
        elif msg_type == MSG_BLOB_DATA:
            self._on_data(data)
        elif msg_type == MSG_BLOB_ERROR:
            self._on_error(data)
        elif msg_type == MSG_BLOB_ARRIVED:
            if at.valid_hash(data.get("hash")):
                self.arrived.emit(data["hash"])
        else:
            return False
        return True

    def _on_state(self, data: dict) -> None:
        offset = _offset(data.get("offset"))
        if self._put is None or data.get("hash") != self._put[0] or offset is None:
            return
        digest, size = self._put
        self._asked["put"] = 0
        self.progress.emit("put", digest, min(offset, size), size)
        if offset >= size:
            self._timers["put"].stop()
            self._put = None
            self.sent.emit(digest)
            self._next()
            return
        try:
            chunk = self.store.read(digest, offset, CHUNK)
        except OSError:
            chunk = b""
        if not chunk:
            self._timers["put"].stop()
            self._put = None
            self._fail("put", digest, E_MISSING)
            return
        self._send(make(MSG_BLOB_CHUNK, hash=digest, offset=offset, data=_encode(chunk)))
        self._timers["put"].start(ANSWER_MS)

    def _on_data(self, data: dict) -> None:
        get = self._get
        if get is None or data.get("hash") != get.digest:
            return
        chunk, offset = _decode(data.get("data")), _offset(data.get("offset"))
        if offset != get.received:
            return                      # 다시 물은 뒤에 늦게 온 앞의 답
        digest = get.digest
        try:
            good = bool(chunk) and data.get("size") == get.size and get.write(offset, chunk)
        except at.StoreError as error:
            self._drop_get()
            self._fail("get", digest, error.key)
            return
        if not good:
            self._drop_get()
            self._fail("get", digest, E_DAMAGED)
            return
        self._asked["get"] = 0
        self.progress.emit("get", digest, get.received, get.size)
        if not get.done():
            self._ask_get()
            return
        self._timers["get"].stop()
        self._get = None
        if get.finish():
            self.ready.emit(digest)
            self._next()
        else:
            self._fail("get", digest, E_DAMAGED)

    def _on_error(self, data: dict) -> None:
        op, digest, error = data.get("op"), data.get("hash"), data.get("error")
        error = error if isinstance(error, str) else E_INVALID
        again = {"put": self._ask_put, "get": self._ask_get}.get(op)
        current = (self._put[0] if op == "put" and self._put is not None
                   else self._get.digest if op == "get" and self._get is not None else None)
        if again is None or current is None or digest != current:
            return
        if error == E_BUSY or (op == "put" and error == E_INVALID):
            # 잠시 뒤에 다시 묻는다(공유 PC 가 쉬지 않고 있다, 올리던 것을 버렸다).
            self._asked[op] += 1
            if self._asked[op] < ASK_TRIES * 10:
                self._timers[op].stop()
                QTimer.singleShot(BUSY_RETRY_MS, self, again)
                return
        if op == "put":
            self._timers["put"].stop()
            self._put = None
        else:
            self._drop_get()
        self._fail(op, digest, error)


class LocalFiles(QObject):
    """공유 PC 자신의 화면이 쓰는 같은 이름의 것. 파일은 이미 여기 있다."""

    ready = Signal(str)
    sent = Signal(str)
    failed = Signal(str, str, str)
    progress = Signal(str, str, int, int)
    arrived = Signal(str)

    def __init__(self, store: at.BlobStore, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.limit = at.MAX_BYTES
        self.kinds = frozenset(media.KINDS)

    def is_open(self) -> bool:
        return True

    def stop(self) -> None: ...

    def send_file(self, digest: str) -> None:
        ok = self.store.has(digest)
        QTimer.singleShot(0, self, lambda: self.sent.emit(digest) if ok
                          else self.failed.emit("put", digest, E_MISSING))

    def want(self, digest: str, size: int, now: bool = True) -> None:
        ok = self.store.has(digest, size)
        if ok:
            self.store.use(digest)
        QTimer.singleShot(0, self, lambda: self.ready.emit(digest) if ok
                          else self.failed.emit("get", digest, E_MISSING))

    def cancel(self, digest: str) -> None: ...

    def handle(self, msg_type: str, data: dict) -> bool:
        if msg_type == MSG_BLOB_ARRIVED and at.valid_hash(data.get("hash")):
            self.arrived.emit(data["hash"])
        return msg_type.startswith("blob_")
