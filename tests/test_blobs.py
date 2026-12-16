"""메모에 넣은 파일을 PC 사이에 나르는 일(app/network/blobs.py). 실제 소켓으로 이 PC 안에서만."""
from __future__ import annotations

import hashlib
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtNetwork import QHostAddress  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import attachments as at  # noqa: E402
from app import widgets  # noqa: E402
from app.database import SqliteRepository  # noqa: E402
from app.models import Note, new_id, now_ms  # noqa: E402
from app.network import blobs  # noqa: E402
from app.network.guest_client import GuestClient  # noqa: E402
from app.network.host_client import HostLocalClient  # noqa: E402
from app.network.host_server import HostServer  # noqa: E402
from app.protocol import MSG_BLOB_GET, MSG_BLOB_PUT, make  # noqa: E402
from app.sync.history_tracker import HistoryTracker  # noqa: E402
from app.sync.lock_manager import LockManager  # noqa: E402

HOST, ME, OTHER = "민수", "지우", "서연"
BIG = bytes(range(256)) * 6000          # 1.5MB, 조각 셋


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Net:
    def __init__(self, qapp, tmp_path, files=True):
        self.qapp, self.tmp = qapp, tmp_path
        self.repo = SqliteRepository(tmp_path / "host" / "notes.sqlite3")
        self.store = at.BlobStore(tmp_path / "host" / at.FOLDER)
        self.server = HostServer(self.repo, LockManager(60_000), HistoryTracker(self.repo),
                                 host_nickname=HOST, files=self.store if files else None)
        self.server.attach_local_host()
        self.local = HostLocalClient(self.server, HOST)
        self.port = 0
        self.listen()
        self.clients = []

    def listen(self):
        assert self.server._server.listen(QHostAddress(QHostAddress.LocalHost), self.port)
        self.port = self.server._server.serverPort()

    def guest(self, nick=ME):
        store = at.BlobStore(self.tmp / nick / at.FOLDER)
        c = GuestClient("127.0.0.1", self.port, nick, store=store)
        c.log = []
        c.files.ready.connect(lambda h: c.log.append(("ready", h)))
        c.files.sent.connect(lambda h: c.log.append(("sent", h)))
        c.files.failed.connect(lambda op, h, e: c.log.append(("failed", op, e)))
        c.files.arrived.connect(lambda h: c.log.append(("arrived", h)))
        c.widgetChanged.connect(lambda n, w, d, by: c.log.append(("widget", w, d["state"])))
        c.widgetError.connect(lambda w, e: c.log.append(("widget_error", e)))
        c.joined = []
        c.welcomed.connect(lambda d: c.joined.append(d))
        self.clients.append(c)
        c.start()
        assert self.wait(lambda: c.joined)
        return c

    def wait(self, cond, seconds=8.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.qapp.processEvents()
            if cond():
                return True
            time.sleep(0.003)
        return bool(cond())

    def note(self, private=None, by=ME) -> str:
        now = now_ms()
        n = Note(id=new_id(), content="<p>글</p>", color="#FFF59D", width=200, height=200,
                 created_by=by, updated_by=by, created_at=now, updated_at=now,
                 private_owner=private)
        self.repo.insert_note(n)
        return n.id

    def close(self):
        for c in self.clients:
            c.stop()
        self.qapp.processEvents()
        self.server.stop()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.qapp.processEvents()
        self.repo.close()


@pytest.fixture
def net(qapp, tmp_path):
    (tmp_path / "host").mkdir()
    n = Net(qapp, tmp_path)
    yield n
    n.close()


def put_video(net, client, note_id, digest, size, name="회의.mp4"):
    """위젯을 만들고 준비를 마친 것으로 바꾼다."""
    kind = widgets.get("video")
    wid = widgets.new_id()
    client.put_widget(note_id, wid, kind.new_data(ME, name=name))
    client.widget_op(wid, {"op": "ready", "file": [digest, size], "pw": 16, "ph": 9})
    return wid


def test_a_video_goes_to_the_host_and_on_to_another_pc(net):
    me, other = net.guest(), net.guest(OTHER)
    nid = net.note()
    digest, size = me.files.store.put_bytes(BIG)
    me.files.send_file(digest)
    assert net.wait(lambda: ("sent", digest) in me.log)
    assert net.store.verify(digest)
    put_video(net, me, nid, digest, size)
    assert net.wait(lambda: any(e[0] == "widget" and e[2] == "ready" for e in other.log))
    assert not [e for e in me.log if e[0] == "widget_error"]
    assert net.repo.files_used() == {digest: {nid}}

    other.files.want(digest, size)
    assert net.wait(lambda: ("ready", digest) in other.log)
    assert other.files.store.read(digest, 0, len(BIG)) == BIG
    # 이미 가지고 있는 파일은 다시 나르지 않는다.
    seen = []
    other.files.progress.connect(lambda *a: seen.append(a))
    other.files.want(digest, size)
    other.files.send_file(digest)
    assert net.wait(lambda: ("sent", digest) in other.log)
    assert [p for p in seen if p[2] < p[3]] == []


def test_the_widget_waits_until_the_file_is_there(net):
    me = net.guest()
    nid = net.note()
    put_video(net, me, nid, sha(b"nothing"), 7)
    assert net.wait(lambda: ("widget_error", "no_file") in me.log)
    (_note, data), = net.repo.list_widgets().values()
    assert data["state"] == "loading"


def test_files_of_a_private_note_stay_with_the_owner(net):
    me, other = net.guest(), net.guest(OTHER)
    nid = net.note(private=ME)
    digest, size = me.files.store.put_bytes(BIG)
    me.files.send_file(digest)
    assert net.wait(lambda: ("sent", digest) in me.log)
    put_video(net, me, nid, digest, size)
    assert net.wait(lambda: net.repo.files_used())
    # 해시를 알아도 받을 수 없고, 자기 메모에 쓸 수도 없다.
    other.files.want(digest, size)
    assert net.wait(lambda: ("failed", "get", "not_allowed") in other.log)
    put_video(net, other, net.note(), digest, size)
    assert net.wait(lambda: ("widget_error", "no_file") in other.log)
    # 같은 파일을 가진 사람이 올리면 쓸 수 있다(처음부터 다시 보내 증명한다).
    other.files.store.put_bytes(BIG)
    other.files.send_file(digest)
    assert net.wait(lambda: ("sent", digest) in other.log)


def test_a_cut_upload_goes_on_after_reconnecting(net, monkeypatch):
    monkeypatch.setattr(blobs, "CHUNK", 64 * 1024)
    me = net.guest()
    digest, _size = me.files.store.put_bytes(BIG)
    offsets = []
    me.files.progress.connect(lambda op, h, done, total: offsets.append(done))
    me.files.send_file(digest)
    assert net.wait(lambda: offsets and offsets[-1] >= 5 * 64 * 1024)
    for sock in list(net.server._sessions):
        sock.abort()
    assert net.wait(lambda: not me.files.is_open())
    cut = offsets[-1]
    assert net.wait(lambda: ("sent", digest) in me.log, 15)
    assert net.store.verify(digest)
    # 처음부터 다시 보내지 않았다.
    assert min(offsets[offsets.index(cut) + 1:]) >= cut


def test_a_lost_file_is_asked_back_from_a_pc_that_has_it(net):
    me, other = net.guest(), net.guest(OTHER)
    nid = net.note()
    digest, size = me.files.store.put_bytes(BIG)
    me.files.send_file(digest)
    assert net.wait(lambda: ("sent", digest) in me.log)
    put_video(net, me, nid, digest, size)
    assert net.wait(lambda: net.repo.files_used())
    net.store.remove(digest, force=True)
    other.files.want(digest, size)
    assert net.wait(lambda: ("failed", "get", "missing") in other.log)
    # 가지고 있던 PC 가 다시 붙으면 올려 준다. 기다리던 사람에게도 알린다.
    net.server.resync_all()
    assert net.wait(lambda: ("arrived", digest) in other.log)
    assert net.store.verify(digest)


def test_damaged_or_wrong_uploads_are_thrown_away(net):
    me = net.guest()
    digest = sha(BIG)
    path = me.files.store.path(digest)
    path.parent.mkdir(parents=True)
    path.write_bytes(BIG[:-1] + b"?")               # 내용이 이름과 다르다
    me.files.send_file(digest)
    assert net.wait(lambda: ("failed", "put", "damaged") in me.log)
    assert not net.store.has(digest)
    assert list((net.store.root / "incoming").iterdir()) == []
    # 이상한 메시지는 거절하고 만다.
    for bad in (make(MSG_BLOB_PUT, hash="../../x", size=5), make(MSG_BLOB_PUT, hash=digest),
                make(MSG_BLOB_PUT, hash=digest, size=at.MAX_BYTES + 1),
                make(MSG_BLOB_GET, hash=digest, offset=-1)):
        me._send(bad)
    net.wait(lambda: False, 0.3)
    assert me.files.is_open() and not net.store.has(digest)


def test_an_old_host_is_not_asked(qapp, tmp_path):
    (tmp_path / "host").mkdir()
    net = Net(qapp, tmp_path, files=False)
    try:
        me = net.guest()
        assert "files" not in me.joined[0]
        assert not me.files_ok()
        digest, _ = me.files.store.put_bytes(b"abc")
        me.files.send_file(digest)
        net.wait(lambda: False, 0.2)
        assert me.log == []
        assert net.local.files is None and not net.local.files_ok()
    finally:
        net.close()


def test_the_host_pc_uses_the_same_folder(net):
    nid = net.note(by=HOST)
    got = []
    net.local.files.ready.connect(got.append)
    net.local.files.failed.connect(lambda *a: got.append(a))
    digest, size = net.store.put_bytes(BIG)
    net.local.files.want(digest, size)
    net.local.files.want(sha(b"none"), 4)
    assert net.wait(lambda: len(got) == 2)
    assert got == [digest, ("get", sha(b"none"), "missing")]
    wid = put_video(net, net.local, nid, digest, size)
    assert net.repo.get_widget(wid)[1]["state"] == "ready"


def test_an_idle_upload_is_dropped(net):
    me = net.guest()
    digest = sha(BIG)
    me._send(make(MSG_BLOB_PUT, hash=digest, size=len(BIG)))
    assert net.wait(lambda: net.server.files._uploads)
    net.server.files.reap(idle=-1)
    assert not net.server.files._uploads
    assert list((net.store.root / "incoming").iterdir()) == []
