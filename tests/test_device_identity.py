"""같은 이름으로 들어온 다른 PC 에 '나만 보기' 메모가 가지 않는다(app/device_id.py)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWidgets import QApplication

from app import device_id
from app.database import SqliteRepository
from app.device_id import DeviceIdentity
from app.network.guest_client import GuestClient
from app.network.host_client import HostLocalClient
from app.network.host_server import HostServer
from app.share_auth import ShareAuth
from app.sync.history_tracker import HistoryTracker
from app.sync.lock_manager import LockManager

from .two_pcs import GUEST, HOST

# RFC 8032 7.1 의 시험값(씨앗, 공개 열쇠, 글, 서명).
RFC = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701c"
     "f9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0"
     "f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f76098"
     "4dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


@pytest.mark.parametrize("seed,public,text,signature", RFC)
def test_the_signature_is_the_standard_one(seed, public, text, signature):
    seed, text = bytes.fromhex(seed), bytes.fromhex(text)
    assert device_id.public_key(seed).hex() == public
    assert device_id.sign(seed, text).hex() == signature
    assert device_id.verify(bytes.fromhex(public), text, bytes.fromhex(signature))


def test_a_changed_message_name_or_signature_is_refused():
    pc = DeviceIdentity.new("PC")
    sig = pc.answer("ab" * 16, GUEST)
    assert device_id.check(pc.public, "ab" * 16, GUEST, sig)
    assert not device_id.check(pc.public, "ab" * 16, "철수", sig)
    assert not device_id.check(pc.public, "cd" * 16, GUEST, sig)
    assert not device_id.check(pc.public, "ab" * 16, GUEST, sig[:-1] + ("0" if sig[-1] != "0" else "1"))
    assert not device_id.check(DeviceIdentity.new("X").public, "ab" * 16, GUEST, sig)
    for bad in (None, 3, "", "zz" * 64, sig + "00", ["a"]):
        assert not device_id.check(pc.public, "ab" * 16, GUEST, bad)


def test_a_small_order_key_proves_nothing():
    """항등원이나 차수가 작은 점을 공개 열쇠로 내면 아무 글에나 맞는 서명을 만들 수 있다."""
    for public in ("01" + "00" * 31, "00" * 32, "ec" + "ff" * 30 + "7f"):
        for forged in ("01" + "00" * 63, "00" * 64, public + "00" * 32):
            assert not device_id.check(public, "ab" * 16, GUEST, forged)


def test_the_key_file_is_kept_and_a_broken_one_is_replaced(tmp_path):
    path = tmp_path / "d" / "device.json"
    first = device_id.load(path)
    assert device_id.load(path).public == first.public
    assert first.public not in path.read_text("utf-8")
    path.write_text("{상함", "utf-8")
    again = device_id.load(path)
    assert again.public != first.public
    assert device_id.load(path).public == again.public
    assert set(json.loads(path.read_text("utf-8"))) == {"v", "seed"}


def test_a_pc_name_from_another_pc_is_made_safe():
    assert device_id.clean_pc_name("A\nB\x00\u202eC  D") == "ABC D"
    assert len(device_id.clean_pc_name("가" * 500)) == device_id.MAX_PC_NAME
    assert device_id.clean_pc_name(None) == ""


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


class Net:
    """화면 없이 공유 PC 와 참여 PC 들만."""

    def __init__(self, qapp, tmp_path, password=None):
        from .two_pcs import World
        self.qapp, self.guests = qapp, []
        self.repo = SqliteRepository(tmp_path / "host.sqlite3")
        self.server = HostServer(self.repo, LockManager(60_000), HistoryTracker(self.repo),
                                 host_nickname=HOST, auth=password)
        assert self.server._server.listen(QHostAddress(QHostAddress.LocalHost), 0)
        self.password = password
        self.host = self._watch(HostLocalClient(self.server, HOST))
        self.host.start()
        self.wait = lambda cond, s=8.0: World.wait(self, cond, s)
        assert self.wait(lambda: self.host.snaps)

    def _watch(self, client):
        client.snaps, client.notes, client.errors, client.waiting = [], {}, [], None

        def welcome(data):
            client.snaps.append(data)
            client.notes = {n["id"]: n for n in data["notes"]}

        client.welcomed.connect(welcome)
        client.noteCreated.connect(lambda n: client.notes.__setitem__(n["id"], n))
        client.noteDeleted.connect(lambda i: client.notes.pop(i, None))
        client.errorOccurred.connect(client.errors.append)
        client.devicesWaiting.connect(lambda w: setattr(client, "waiting", w))
        return client

    def join(self, nick=GUEST, pc=None):
        client = self._watch(GuestClient("127.0.0.1", self.server._server.serverPort(), nick))
        client.set_identity(pc)
        client.set_auth(self.password)
        self.guests.append(client)
        client.start()
        assert self.wait(lambda: client.snaps)
        return client

    def close(self):
        for g in self.guests:
            g.stop()
        self.server.stop()
        self.repo.close()
        self.qapp.processEvents()


@pytest.fixture
def net(qapp, tmp_path):
    n = Net(qapp, tmp_path)
    yield n
    n.close()


def _private(net, client, name="n1"):
    client.create_note("#FFE066", 280, 260, private_owner=client.nickname(), note_id=name)
    assert net.wait(lambda: name in client.notes)
    return name


def test_another_pc_with_the_same_name_does_not_get_private_notes(net):
    laptop, thief = DeviceIdentity.new("LAPTOP"), DeviceIdentity.new("OTHER")
    mine = net.join(pc=laptop)
    nid = _private(net, mine)
    other = net.join(pc=thief)
    assert other.snaps[0]["device"]["trusted"] is False
    assert nid not in other.notes
    # 나중에 만든 것도, 잠금도, 휴지통도, 이력도 가지 않는다.
    second = _private(net, mine, "n2")
    lists = []
    other.historyList.connect(lambda _n, entries: lists.append(entries))
    other.trashList.connect(lambda notes: lists.append(notes))
    mine.delete_note(second)
    assert net.wait(lambda: second not in mine.notes)
    other.get_history()
    other.get_trash()
    assert net.wait(lambda: len(lists) == 2)
    assert lists == [[], []]
    assert other.notes == {}
    # 그 메모를 고치거나 공개하지도 못한다.
    denied = []
    other.lockDenied.connect(lambda n, h: denied.append(n))
    other.acquire_lock(nid)
    other.set_note_privacy(nid, False)
    other.delete_note(nid)
    assert net.wait(lambda: denied and len(other.errors) >= 2)
    note = net.repo.get_note(nid)
    assert note.private_owner == GUEST and not note.deleted
    # 같은 PC 가 다시 접속하면 그대로 받는다.
    assert nid in net.join(pc=laptop).notes


def test_the_owner_or_the_sharing_pc_can_allow_it_once(net):
    laptop, desk = DeviceIdentity.new("LAPTOP"), DeviceIdentity.new("DESK")
    mine = net.join(pc=laptop)
    nid = _private(net, mine)
    other = net.join(pc=desk)
    assert net.wait(lambda: mine.waiting and net.host.waiting)
    assert other.waiting is None and other.snaps[0]["device"]["waiting"] == []
    asked = mine.waiting[0]
    assert (asked["name"], asked["pc"], asked["state"]) == (GUEST, "DESK", "waiting")
    # 기다리는 PC 가 스스로 허용하지는 못한다. 상관없는 사람도 못 한다.
    stranger = net.join("철수", DeviceIdentity.new("C"))
    for who in (other, stranger):
        who.answer_device(GUEST, desk.public, True)
        who.get_history()
    net.wait(lambda: False, 0.3)
    assert len(other.snaps) == 1
    mine.answer_device(GUEST, desk.public, True)
    assert net.wait(lambda: len(other.snaps) == 2)
    assert nid in other.notes and other.snaps[1]["device"]["trusted"] is True
    assert net.wait(lambda: mine.waiting == [] and net.host.waiting == [])
    assert nid in net.join(pc=desk).notes


def test_a_refused_pc_stays_refused_until_it_is_allowed(net):
    mine = net.join(pc=DeviceIdentity.new("A"))
    nid = _private(net, mine)
    desk = DeviceIdentity.new("B")
    other = net.join(pc=desk)
    assert net.wait(lambda: net.host.waiting)
    net.host.answer_device(GUEST, desk.public, False)
    assert net.wait(lambda: net.host.waiting and net.host.waiting[0]["state"] == "refused")
    again = net.join(pc=desk)
    assert nid not in again.notes
    assert net.host.waiting[0]["state"] == "refused"
    net.host.answer_device(GUEST, desk.public, True)
    assert net.wait(lambda: nid in again.notes and nid in other.notes)


def test_an_unconfirmed_pc_cannot_make_private_things(net):
    net.join(pc=DeviceIdentity.new("A"))
    other = net.join(pc=DeviceIdentity.new("B"))
    other.create_note("#FFE066", 280, 260, private_owner=GUEST, note_id="p")
    other.create_folder("폴더", "#FFE066", private=True, folder_id="f")
    other.create_note("#FFE066", 280, 260, note_id="open")
    assert net.wait(lambda: "open" in other.notes and len(other.errors) == 2)
    assert set(other.errors) == {"device not confirmed"}
    other.set_note_privacy("open", True)
    assert net.wait(lambda: len(other.errors) == 3)
    assert net.repo.get_note("p") is None and net.repo.get_folder("f") is None
    assert net.repo.get_note("open").private_owner is None


def test_the_name_of_the_sharing_pc_is_already_taken(net):
    net.host.create_note("#FFE066", 280, 260, private_owner=HOST, note_id="h")
    assert net.wait(lambda: "h" in net.host.notes)
    desk = DeviceIdentity.new("MY SECOND PC")
    other = net.join(HOST, desk)
    assert "h" not in other.notes
    assert net.wait(lambda: net.host.waiting)
    net.host.answer_device(HOST, desk.public, True)
    assert net.wait(lambda: "h" in other.notes)


def test_old_versions_keep_working_until_the_name_is_confirmed(net):
    """신분증이 없는 옛 버전끼리는 지금까지와 같다. 그 이름을 쓰는 새 버전이 한 번
    들어온 뒤에는 이름만으로 '나만 보기' 메모를 받지 못한다."""
    old = net.join()
    nid = _private(net, old)
    assert nid in net.join().notes
    new = net.join(pc=DeviceIdentity.new("NEW"))
    assert nid in new.notes and new.snaps[0]["device"]["trusted"] is True
    net.server.unknown_pc_message = "업데이트하세요."
    late = net.join()
    assert nid not in late.notes
    assert net.wait(lambda: late.errors == ["업데이트하세요."])


def test_a_borrowed_public_key_does_not_help(net):
    laptop = DeviceIdentity.new("LAPTOP")
    nid = _private(net, net.join(pc=laptop))
    fake = DeviceIdentity.new("FAKE")
    fake.public = laptop.public         # 남의 공개 열쇠를 대지만 서명은 하지 못한다
    other = net.join(pc=fake)
    assert nid not in other.notes and other.snaps[0]["device"]["trusted"] is False


def test_it_works_behind_a_share_password(qapp, tmp_path):
    auth = ShareAuth.from_password("비밀번호입니다")
    net = Net(qapp, tmp_path, password=auth)
    try:
        laptop = DeviceIdentity.new("LAPTOP")
        nid = _private(net, net.join(pc=laptop))
        assert nid in net.join(pc=laptop).notes
        assert nid not in net.join(pc=DeviceIdentity.new("OTHER")).notes
        assert nid not in net.join().notes
    finally:
        net.close()


def test_mentions_wait_for_the_real_person(net):
    laptop = DeviceIdentity.new("LAPTOP")
    first = net.join(pc=laptop)
    net.host.create_note("#FFE066", 280, 260, note_id="open")
    assert net.wait(lambda: "open" in first.notes)
    first.stop()
    assert net.wait(lambda: len(net.server.sessions()) == 1)
    heard = []
    other = net.join(pc=DeviceIdentity.new("OTHER"))
    other.mentioned.connect(lambda *a: heard.append(a))
    net.host.acquire_lock("open")
    net.host.update_note("open", f"<p>@{GUEST} 확인</p>", "#FFE066", 280, 260, 1)
    assert net.wait(lambda: net.repo.get_note("open").version == 2)
    back = net.join(pc=laptop)
    assert [m["note_id"] for m in back.snaps[0]["mentions"]] == ["open"]
    assert heard == []


def test_waiting_pcs_do_not_pile_up(net):
    for n in range(80):
        net.repo.put_device(GUEST, f"{n:064x}", "waiting")
    assert len(net.repo.unknown_devices()) == 50


# 앱을 통째로 켜서 공유 PC 에 붙인다. 신분증을 읽어 접속에 넘기는 일은 main.py 가 한다.
_WHOLE_APP = r'''
import faulthandler, json, os, sys, tempfile
from pathlib import Path

faulthandler.dump_traceback_later(40, exit=True)
root, port = sys.argv[1], int(sys.argv[2])
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="syncnotes-device-test-")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, root)
sys.argv = [str(Path(root) / "main.py")]

from PySide6.QtCore import QTimer

import main as app_main
from app import config, device_id
from app.ui import confirm

assert config.isolated_run()
config.default_local_state_path().parent.mkdir(parents=True, exist_ok=True)
config.default_local_state_path().write_text(json.dumps(
    {"nickname": "%s", "last_host_ip": "127.0.0.1", "last_host_port": port,
     "last_mode": "guest", "last_heartbeat_ms": 3000, "notes": {}, "users": {}}),
    encoding="utf-8")
config.default_settings_path().write_text(
    json.dumps({"language_code": "ko", "show_tray_icon": False}), encoding="utf-8")
confirm.ask = lambda parent, title, text, **k: True
confirm.notify = lambda parent, title, text, **k: None


def probe(app, window, settings):
    window._client.welcomed.connect(lambda d: QTimer.singleShot(300, window._quit_app))


app_main._schedule_update_check = probe
app_main.main()
print(json.dumps(device_id.load(config.default_device_path()).public))
''' % GUEST


def test_the_real_app_shows_its_identity_when_it_joins(net):
    env = dict(os.environ)
    if real := env.get("SYNCNOTES_TEST_REAL_APPDATA"):
        env["APPDATA"] = real       # 임시 APPDATA 로는 PySide6 를 못 찾는다
    root = str(Path(__file__).resolve().parent.parent)
    proc = subprocess.Popen([sys.executable, "-c", _WHOLE_APP, root,
                             str(net.server._server.serverPort())],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        assert net.wait(lambda: proc.poll() is not None, 60)
        out, err = proc.communicate()
    finally:
        proc.kill()
    assert proc.returncode == 0, err[-2000:]
    public = json.loads(out.strip().splitlines()[-1])
    assert net.repo.device_state(GUEST, public) == "ok"
