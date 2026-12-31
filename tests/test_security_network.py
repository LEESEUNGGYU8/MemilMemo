"""내부망의 다른 PC 와 같은 PC 의 다른 사용자가 할 수 있는 일을 막는 규칙(2026-12-26 점검)."""
# ruff: noqa: F811
from __future__ import annotations

import hashlib
import os
import socket
import struct
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtNetwork import QHostAddress, QTcpServer  # noqa: E402

from app import attachments as at  # noqa: E402
from app import mentions, models, share_auth, widgets  # noqa: E402
from app.agent import pipe  # noqa: E402
from app.network import blobs, host_server  # noqa: E402
from app.network.client_base import ClientBase  # noqa: E402
from app.protocol import (  # noqa: E402
    MSG_AUTH_FAILED, MSG_AUTH_REQUIRED, MSG_BLOB_GET, MSG_BLOB_PUT, MSG_CREATE_FOLDER,
    MSG_CREATE_NOTE, MSG_DELETE_NOTE, MSG_NOTE_CREATED, MSG_NOTE_DELETED, MSG_SET_NOTICE,
    MSG_UPDATE_FOLDER, MSG_UPDATE_NOTE, MSG_WELCOME, FrameParser, make,
)
from app.share_auth import ShareAuth, guest_proof, guest_proof_at  # noqa: E402

from .test_share_password import (  # noqa: E402, F401
    ME, OTHER, PASSWORD, Host, Wire, auth, locked, open_wire, qapp, unlocked, wire,
)

THIRD = "서연"


# ── 공유 PC 인 척하는 상대 ──

class Pretender:
    """인사를 받으면 정해 둔 말을 돌려주는 가짜 공유 PC."""

    def __init__(self, *says):
        self.says, self.heard, self.socks = says, [], []
        self.server = QTcpServer()
        assert self.server.listen(QHostAddress(QHostAddress.LocalHost), 0)
        self.port = self.server.serverPort()
        self.server.newConnection.connect(self._come)

    def _come(self):
        sock = self.server.nextPendingConnection()
        parser = FrameParser()
        self.socks.append(sock)

        def read():
            for msg in parser.feed(bytes(sock.readAll())):
                self.heard.append(msg)
                if msg.type == "hello":
                    for say in self.says:
                        sock.write(say.encode())
        sock.readyRead.connect(read)

    def close(self):
        for sock in self.socks:
            sock.abort()
        self.server.close()


NOTE = {"id": "planted", "content": "x", "color": "#FFE066", "width": 200, "height": 200,
        "version": 1}


def test_notes_sent_before_the_first_state_are_not_believed(wire, auth):
    liar = Pretender(make(MSG_NOTE_DELETED, id="real"), make(MSG_NOTE_CREATED, note=NOTE))
    client, log = wire.guest(auth, port=liar.port)
    changed = []
    client.noteDeleted.connect(changed.append)
    client.noteCreated.connect(changed.append)
    assert wire.wait(lambda: liar.heard)
    wire.wait(lambda: False, 0.3)
    assert changed == [] and log.of("connected") == []
    liar.close()


def test_a_false_refusal_does_not_make_the_guest_forget_its_password(wire, auth):
    liar = Pretender(make(MSG_AUTH_FAILED), make(MSG_WELCOME, notes=[NOTE]))
    client, log = wire.guest(auth, port=liar.port)
    assert wire.wait(lambda: log.of("open"))
    assert log.of("welcome") == [] and log.of("ask") == []
    assert client._auth == auth
    liar.close()


def test_a_host_that_asked_must_prove_itself_too(wire, auth):
    """비밀번호를 물은 뒤에 증명 없이 메모를 보내는 상대. 처음 붙는 PC 도 믿지 않는다."""
    ask = make(MSG_AUTH_REQUIRED, salt=auth.salt.hex(), iterations=auth.iterations, nonce="a" * 32)
    liar = Pretender(ask, make(MSG_WELCOME, notes=[NOTE]))
    _client, log = wire.guest(None, port=liar.port)
    assert wire.wait(lambda: log.of("open"))
    assert log.of("welcome") == []
    liar.close()


def test_a_rejected_key_is_kept_but_not_offered_again(wire, auth):
    """같은 소금인데 열쇠가 틀렸다. 되풀이해 내밀면 공유 PC 가 그 주소를 막는다."""
    wrong = ShareAuth(salt=auth.salt, key=b"0" * 32, iterations=auth.iterations)
    client, log = wire.guest(wrong)
    assert wire.wait(lambda: log.of("ask"))
    assert client._auth == wrong and client._auth_stale
    client._reconnect_now()
    assert wire.wait(lambda: client._challenge is not None)
    wire.wait(lambda: False, 0.2)
    assert client._proving is None
    client.submit_password(PASSWORD)
    assert wire.wait(lambda: log.of("welcome"))
    assert client._auth == auth and not client._auth_stale


def test_a_hidden_middleman_cannot_pass_the_proof_on(wire, auth):
    """찾아낸 주소가 진짜 공유 PC 로 말을 옮기기만 하는 상대인 경우."""
    client, log = wire.guest(auth)
    assert wire.wait(lambda: log.of("welcome"))
    relay = Relay(wire.port)
    try:
        client.follow("127.0.0.1", relay.port)
        assert wire.wait(lambda: log.of("follow failed"))
        assert log.of("followed") == [] and relay.back and b'"notes"' not in relay.back
        assert client.address() == ("127.0.0.1", wire.port)
    finally:
        relay.close()


class Relay:
    def __init__(self, real_port):
        self.real, self.back, self.pairs = real_port, b"", []
        self.server = QTcpServer()
        assert self.server.listen(QHostAddress(QHostAddress.LocalHost), 0)
        self.port = self.server.serverPort()
        self.server.newConnection.connect(self._come)

    def _come(self):
        from PySide6.QtNetwork import QTcpSocket
        near, far = self.server.nextPendingConnection(), QTcpSocket()
        self.pairs.append((near, far))
        waiting = []
        near.readyRead.connect(lambda: far.write(near.readAll()) if far.state() ==
                               QTcpSocket.ConnectedState else waiting.append(near.readAll()))
        far.connected.connect(lambda: [far.write(w) for w in waiting])

        def answer():
            data = bytes(far.readAll())
            self.back += data
            near.write(data)
        far.readyRead.connect(answer)
        far.connectToHost("127.0.0.1", self.real)

    def close(self):
        for near, far in self.pairs:
            near.abort()
            far.abort()
        self.server.close()


def test_a_host_that_cannot_tell_its_address_is_only_followed_after_asking(qapp, monkeypatch):
    from app.ui import main_window as mw
    seen = []

    class Client:
        def address(self): return "192.168.0.2", 5555
        def follow(self, *where): seen.append(("follow", where))
        def set_address(self, *where): seen.append(("set", where))

    win = mw.MainWindow.__new__(mw.MainWindow)
    state = type("S", (), {"share_auth": {"key": "x"}})()
    win.__dict__.update(_connected=False, _gate="", _force_quit=False, _client=Client(),
                        _host_id="H", _passed_hosts=set(),
                        _local=type("L", (), {"state": state, "save": lambda self: None})())
    monkeypatch.setattr(mw.toast, "user_is_busy", lambda: False)
    monkeypatch.setattr(mw.confirm, "ask", lambda *a, **k: seen.append(("ask",)) or False)
    found = {"address": "192.168.0.9", "port": 5555, "host": OTHER, "host_id": "H",
             "took_over_from": "", "locked": True}
    mw.MainWindow._on_hosts_found(win, [dict(found, bound=False)])
    assert seen == [("ask",)]
    win._passed_hosts.clear()
    seen.clear()
    mw.MainWindow._on_hosts_found(win, [dict(found, bound=True)])
    assert seen == [("follow", ("192.168.0.9", 5555))]


def test_the_proof_names_the_place(auth):
    about = (auth.key, "a" * 32, "b" * 32, ME)
    here = guest_proof_at(*about, "192.168.0.2:5555")
    assert here != guest_proof_at(*about, "192.168.0.9:5555") and here != guest_proof(*about)


def test_a_host_cannot_ask_for_a_weaker_key():
    assert ShareAuth.for_challenge("a", "00" * 16, share_auth.ITERATIONS // 20) is None
    assert ShareAuth.for_challenge("a", "00" * 16, share_auth.ITERATIONS) is not None


# ── 들어오기 전의 접속 ──

class Raw:
    """우리 앱이 아닌 상대(소켓 그대로)."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.sock.setblocking(False)

    def send(self, text: str):
        body = text.encode()
        self.sock.send(struct.pack(">I", len(body)) + body)

    def closed(self) -> bool:
        try:
            return self.sock.recv(65536) == b""
        except BlockingIOError:
            return False
        except OSError:
            return True


def test_whoever_does_not_greet_is_let_go_without_an_answer(open_wire):
    raw = Raw(open_wire.port)
    assert open_wire.wait(lambda: open_wire.server._sessions)
    raw.send('{"type":"x"}')
    assert open_wire.wait(raw.closed)
    assert not open_wire.server._sessions


def test_silent_connections_do_not_pile_up(open_wire, monkeypatch):
    server = open_wire.server
    raws = [Raw(open_wire.port) for _ in range(host_server.DOOR_PER_ADDRESS + 5)]
    assert open_wire.wait(lambda: len(server._sessions) == host_server.DOOR_PER_ADDRESS
                          and sum(r.closed() for r in raws[-5:]) == 5)
    server._clear_door()
    assert len(server._sessions) == host_server.DOOR_PER_ADDRESS     # 아직 기다려 준다
    now = time.monotonic()
    monkeypatch.setattr(host_server.time, "monotonic", lambda: now + 60)
    server._clear_door()
    assert not server._sessions
    monkeypatch.undo()
    _client, log = open_wire.guest()
    assert open_wire.wait(lambda: log.of("welcome"))


def test_someone_typing_the_password_is_waited_for(wire, monkeypatch):
    _client, log = wire.guest(None)
    assert wire.wait(lambda: log.of("ask"))
    now = time.monotonic()
    monkeypatch.setattr(host_server.time, "monotonic", lambda: now + 300)
    wire.server._clear_door()
    assert len(wire.server._sessions) == 1


def test_the_wait_after_wrong_guesses_cannot_be_reset(locked, auth):
    wrong = ShareAuth(salt=auth.salt, key=b"0" * 32, iterations=auth.iterations)
    early = [locked.connect("192.168.0.50") for _ in range(3)]
    for guest in early:
        locked.hello(guest)
    for _ in range(host_server.AUTH_TRIES_PER_CONNECTION):
        locked.prove(early[0], wrong.key)
    wait = locked.server._auth_wait(early[0])
    assert wait > 20
    # 미리 열어 둔 접속으로도 더 넣어 볼 수 없다. 맞는 비밀번호여도 기다린다.
    locked.prove(early[1], wrong.key)
    locked.prove(early[2], auth.key)
    assert locked.said(early[2]).of("welcome") == []
    assert early[1].socket.closed and early[2].socket.closed
    assert locked.server._auth_wait(early[0]) >= wait - 1


def test_a_name_that_only_looks_like_someone_else_is_refused(unlocked):
    for name in (ME + "\u200e", "\u202e" + ME, ME + " ", ME + "\n"):
        guest = unlocked.connect()
        unlocked.hello(guest, name)
        assert unlocked.said(guest).of("welcome") == [] and guest.socket.closed, repr(name)
    for name in (ME, "Kim Ji-woo", "👨\u200d👩\u200d👧", "ひろし"):
        guest = unlocked.connect()
        unlocked.hello(guest, name)
        assert unlocked.said(guest).of("welcome"), repr(name)


# ── 모양이 틀린 메모 ──

def _join(host, name=ME):
    guest = host.connect()
    host.hello(guest, name)
    return guest


def test_sizes_and_colors_are_kept_in_range(unlocked):
    guest = _join(unlocked)
    handle = unlocked.server._handle
    handle(guest, make(MSG_CREATE_NOTE, id="a", color=7, width=1 << 40, height=0))
    note = unlocked.repo.get_note("a")
    assert (note.width, note.height) == (models.MAX_SIDE, models.config.DEFAULT_NOTE_HEIGHT)
    assert note.color == models.config.DEFAULT_COLOR
    handle(guest, make(MSG_UPDATE_NOTE, id="a", content="글", color="red", width=-1,
                       height=-5, expected_version=1))
    note = unlocked.repo.get_note("a")
    assert note.content == "글" and note.color == models.config.DEFAULT_COLOR
    assert note.width == models.config.DEFAULT_NOTE_WIDTH
    handle(guest, make(MSG_UPDATE_NOTE, id="a", content="글", color="#12aBcd", width=333, height=222,
                       expected_version=2))
    note = unlocked.repo.get_note("a")
    assert (note.color, note.width, note.height) == ("#12aBcd", 333, 222)


def test_what_is_already_stored_is_repaired_on_the_way_in():
    client, got = ClientBase("x"), []
    client.welcomed.connect(got.append)
    client.noteUpdated.connect(got.append)
    client.folderCreated.connect(got.append)
    client._dispatch("welcome", {"notes": [
        {"id": "a", "width": 1 << 50, "height": 200, "color": 5, "content": None},
        {"width": 3}, "x", {"id": "b", "width": 300, "height": 200, "color": "#FFFFFF"}],
        "folders": [{"id": "f", "name": 3, "color": None}, None], "locks": {"a": 3, "b": "민수"},
        "users": ["지우", 5], "host": "민수"})
    data = got.pop()
    assert [n["id"] for n in data["notes"]] == ["a", "b"] and data["host"] == "민수"
    assert data["notes"][0]["width"] == models.MAX_SIDE and data["notes"][0]["content"] == ""
    assert data["notes"][1] == {"id": "b", "width": 300, "height": 200, "color": "#FFFFFF"}
    assert data["folders"] == [{"id": "f", "name": "", "color": models.config.DEFAULT_COLOR}]
    assert data["locks"] == {"b": "민수"} and data["users"] == ["지우"]
    client._dispatch("note_updated", {"note": 5})
    client._dispatch("folder_created", {})
    assert got == []


def test_an_id_that_is_taken_changes_nothing(unlocked):
    guest = _join(unlocked)
    handle = unlocked.server._handle
    handle(guest, make(MSG_CREATE_NOTE, id="a", color="#FFE066"))
    handle(guest, make(MSG_CREATE_NOTE, id="a", color="#000000"))
    handle(guest, make(MSG_CREATE_NOTE, id="../x", color="#000000"))
    assert [n.id for n in unlocked.repo.list_notes()] == ["a"]
    assert unlocked.repo.get_note("a").color == "#FFE066"
    handle(guest, make(MSG_CREATE_FOLDER, id="f", name="가" * 5000))
    handle(guest, make(MSG_CREATE_FOLDER, id="f", name="나"))
    folders = unlocked.repo.list_folders()
    assert len(folders) == 1 and folders[0].name == "가" * models.MAX_FOLDER_NAME


def test_a_broken_frame_does_not_stop_the_rest():
    good = make("ping").encode()
    body = b'{"type":"x","data":{"n":' + b"9" * 5000 + b"}}"
    assert [m.type for m in FrameParser().feed(struct.pack(">I", len(body)) + body + good)] == [
        "ping"]


def test_someone_elses_private_note_is_not_named(unlocked):
    owner, other = _join(unlocked, ME), _join(unlocked, THIRD)
    handle = unlocked.server._handle
    handle(owner, make(MSG_CREATE_NOTE, id="p", color="#FFE066", private_owner=ME))
    handle(owner, make("acquire_lock", note_id="p"))
    handle(other, make(MSG_DELETE_NOTE, id="p"))
    assert unlocked.said(other).of("error")[-1]["message"] == "not allowed"


def test_a_notice_cannot_be_hidden_with_its_folder(unlocked):
    owner, other = _join(unlocked, ME), _join(unlocked, THIRD)
    handle = unlocked.server._handle
    handle(owner, make(MSG_CREATE_FOLDER, id="f", name="공지"))
    handle(owner, make(MSG_CREATE_NOTE, id="n", color="#FFE066", folder_id="f"))
    handle(owner, make(MSG_SET_NOTICE, note_id="n", on=True))
    assert unlocked.repo.list_notices() == {"n": ME}
    handle(other, make(MSG_UPDATE_FOLDER, id="f", private=True))
    assert unlocked.repo.get_folder("f").private_owner is None
    assert unlocked.repo.list_notices() == {"n": ME}
    assert unlocked.said(other).of("error")[-1]["message"] == "notice"
    assert unlocked.said(other).of("folder_updated")[-1]["folder"]["private_owner"] is None
    handle(owner, make(MSG_UPDATE_FOLDER, id="f", private=True))      # 올린 사람은 할 수 있다
    assert unlocked.repo.get_folder("f").private_owner == ME


# ── @이름 ──

@pytest.mark.parametrize("piece", ["<style", "<style>", "< ", "<br ", "</", "<!--", "@지우 <"])
def test_reading_names_takes_time_in_proportion(piece):
    text = "@지우 " + piece * (400_000 // len(piece))
    start = time.perf_counter()
    mentions.new_mentions("", text, [ME])
    assert time.perf_counter() - start < 2


def test_the_plain_text_is_the_same_as_before():
    html = ("<!DOCTYPE HTML><html><head><style type=\"text/css\">\np, li { a: b; }\n</style></head>"
            "<body><p>가 &lt;나&gt;<br/>@지우</p><ul><li>하나</li></ul></body></html>")
    assert mentions.plain_of(html) == "가 <나>\n@지우\n하나\n"


# ── 파일 ──

@pytest.fixture
def filed(tmp_path):
    host = Host(tmp_path, None)
    host.store = at.BlobStore(tmp_path / at.FOLDER)
    host.server.files = blobs.HostFiles(host.server, host.store)
    yield host
    host.repo.close()


def _put_file(host, raw: bytes) -> str:
    digest = hashlib.sha256(raw).hexdigest()
    upload = host.store.begin(digest, len(raw))
    upload.write(0, raw)
    assert upload.finish()
    return digest


def test_writing_a_hash_in_a_note_does_not_open_the_file(filed):
    owner, other = _join(filed, ME), _join(filed, THIRD)
    handle = filed.server._handle
    digest = _put_file(filed, b"secret" * 10)
    handle(owner, make(MSG_CREATE_NOTE, id="p", color="#FFE066", private_owner=ME))
    handle(owner, make(MSG_CREATE_NOTE, id="q", color="#FFE066"))
    video = dict(widgets.get("video").new_data(ME, name="a.mp4"), state="ready",
                 file=[digest, 60])
    filed.repo.put_widget("w1", "p", video)
    vote = widgets.get("vote").new_data(THIRD, question=digest, options=["가", "나"])
    filed.repo.put_widget("w2", "q", vote)
    assert set(filed.repo.files_used()[digest]) == {"p", "q"}     # 지우지 않을 것은 넓게 센다
    handle(other, make(MSG_BLOB_GET, hash=digest, offset=0))
    assert filed.said(other).of("blob_error")[-1]["error"] == blobs.E_NOT_ALLOWED
    assert filed.said(other).of("blob_data") == []
    handle(owner, make(MSG_BLOB_GET, hash=digest, offset=0))
    assert filed.said(owner).of("blob_data")


def test_uploads_nobody_uses_are_limited(filed, monkeypatch):
    monkeypatch.setattr(blobs, "MAX_UNUSED", 100)
    monkeypatch.setattr(blobs, "MAX_UNUSED_TOTAL", 150)
    guest, other = _join(filed, ME), _join(filed, THIRD)
    handle = filed.server._handle

    def ask(who, name, size):
        handle(who, make(MSG_BLOB_PUT, hash=name * 64, size=size))
        return filed.said(who).messages[-1]
    assert ask(guest, "a", 60)[0] == "blob_state"
    assert ask(guest, "b", 60) == ("blob_error", {"op": "put", "hash": "b" * 64,
                                                  "error": "no_space"})
    assert ask(guest, "c", 40)[0] == "blob_state"
    assert ask(other, "d", 60)[1]["error"] == "no_space"          # 모두 합친 한도
    assert ask(other, "e", 40)[0] == "blob_state"


# ── 같은 PC 의 통로 ──

@pytest.mark.skipif(sys.platform != "win32", reason="Windows 의 파이프")
def test_a_pipe_someone_else_made_is_not_used(qapp, monkeypatch):
    from app import ipc
    from app.agent.channel import AgentChannel
    name = f"SyncNotes-Test-{os.getpid()}"
    monkeypatch.setattr(ipc, "ipc_name", lambda: name + "-ipc")
    channel, receiver = AgentChannel(None, name=name), ipc.IpcReceiver()
    assert channel.listen() and receiver.listen()
    assert pipe.server_is_mine(name)
    channel.close()
    receiver.stop()
    qapp.processEvents()
    monkeypatch.setattr(pipe, "handle_is_mine", lambda _h: False)     # 주인이 다른 계정이다
    channel, receiver = AgentChannel(None, name=name + "2"), ipc.IpcReceiver()
    assert not channel.listen() and not channel.is_listening()
    assert not receiver.listen() and not receiver.is_owner()
    assert not ipc.forward_command("new-note", timeout_ms=100)
