"""공유 PC 가 잠금을 받자마자 고치고 놓을 때, 참여 PC 에 '편집 중'이 남지 않는가(실제 소켓)."""
# ruff: noqa: F811
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_agent_bridge import allow, make, ok, qapp, world  # noqa: E402,F401
from tests.two_pcs import HOST  # noqa: E402


def _seen_by(world, guest):
    """참여 PC 가 그 메모의 잠금에 관해 차례로 받은 것."""
    seen = []
    guest._client.lockHeld.connect(lambda _n, who: seen.append(("held", who)))
    guest._client.lockReleased.connect(lambda _n: seen.append(("free", "")))
    return seen


def _free_after(world, guest, nid, act):
    seen = _seen_by(world, guest)
    version = int(guest._notes[nid]["version"])
    act()
    assert world.wait(lambda: int(guest._notes[nid]["version"]) > version, 5)
    assert world.wait(lambda: ("free", "") in seen, 5)
    world.wait(lambda: False, 0.3)
    assert seen == [("held", HOST), ("free", "")]
    assert guest._locked_by_other(nid) == ""
    assert not guest._stickies[nid].is_locked_by_other()


def test_restoring_from_history_frees_the_note(world):
    guest = world.guest()
    _free_after(world, guest, world.nid,
                lambda: world.win._on_restore_requested(world.nid, "<p>그때의 글</p>"))
    assert "그때의 글" in guest._notes[world.nid]["content"]


def test_an_agent_edit_frees_the_note(world):
    allow(world.win, shared="write")
    guest = world.guest()
    allow(guest)
    nid = make(world, world.win, "# 함께 쓰는 메모", shared=True)["id"]
    assert world.wait(lambda: nid in guest._stickies, 5)
    world.wait(lambda: guest._locked_by_other(nid) == "", 2)
    _free_after(world, guest, nid,
                lambda: ok(world, world.win, "append", id=nid, text="공유 PC 의 줄"))
    # 참여 PC 도 이어서 고칠 수 있다.
    ok(world, guest, "append", id=nid, text="참여 PC 의 줄")
    assert world.wait(lambda: "참여 PC 의 줄" in world.win._notes[nid]["content"], 5)
