from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Signal

from .. import device_id
from .. import reminders as rm
from ..models import clean_all, clean_folder, clean_note


def clean_devices(raw) -> list[dict]:
    """공유 PC 가 보낸, 확인되지 않은 PC 들. 모양이 다른 것은 버린다."""
    found = []
    for item in raw if isinstance(raw, list) else []:
        if (isinstance(item, dict) and isinstance(item.get("name"), str)
                and device_id.valid_public(item.get("device"))):
            found.append({"name": item["name"], "device": item["device"],
                          "pc": device_id.clean_pc_name(item.get("pc")),
                          "address": device_id.clean_pc_name(item.get("address")),
                          "state": "refused" if item.get("state") == "refused" else "waiting"})
    return found[:50]


class ClientBase(QObject):
    """게스트(TCP)와 호스트(in-process)가 같은 시그널을 제공해, UI가
    역할에 따라 분기하지 않아도 되게 하는 통합 인터페이스."""

    welcomed = Signal(dict)                  # {heartbeat_ms, notes, locks, users, folders, host}
    noteCreated = Signal(dict)
    noteUpdated = Signal(dict)
    noteDeleted = Signal(str)
    folderCreated = Signal(dict)
    folderUpdated = Signal(dict)
    folderDeleted = Signal(str)
    lockGranted = Signal(str)
    lockDenied = Signal(str, str)            # note_id, holder
    lockHeld = Signal(str, str)              # note_id, holder
    lockReleased = Signal(str)
    userJoined = Signal(str)
    userLeft = Signal(str)
    historyAppended = Signal(dict)
    # 공유 알림이 바뀌었다(메모 id, 알림 dict 또는 None, 바꾼 사람, 완료로 지웠는가).
    reminderChanged = Signal(str, object, str, bool)
    # 1.2: 공지가 바뀌었다(메모 id, 만든 사람 또는 None, 바꾼 사람), 내 공지를 본
    # 기록(메모 id, {이름: {"version", "at"}}), 누가 나를 불렀다(메모 id, 부른 사람, 때).
    noticeChanged = Signal(str, object, str)
    seenChanged = Signal(str, dict)
    # 시각(ms)은 32 비트 정수에 들어가지 않는다. int 로 두면 넘치면서 받는 쪽이 불리지 않는다.
    mentioned = Signal(str, str, object)
    # 위젯이 바뀌었다(메모 id, 위젯 id, 데이터, 바꾼 사람), 위젯 동작을 거절했다(위젯 id, 까닭).
    widgetChanged = Signal(str, str, dict, str)
    widgetError = Signal(str, str)
    # 누군가 메모를 새로 만들었다(이력 항목). 지운 메모를 되돌린 경우는 빠진다.
    noteAnnounced = Signal(dict)
    # 누군가 나만 보던 메모를 공개로 바꿨다({"user": 바꾼 사람, "note_id": 메모}).
    noteShared = Signal(dict)
    # 누군가 메모를 고치고 편집을 마쳤다(이력 항목). 편집 중에는 오지 않는다.
    # 편집 중에 저장된 글은 noteUpdated 로 온다.
    noteEdited = Signal(dict)
    historyList = Signal(str, list)          # note_id 또는 '', [entries]
    # 공유 PC 가 에이전트(memil)에게 공유 메모를 맡기는 범위가 바뀌었다.
    agentPolicyChanged = Signal(str)
    # 휴지통에 든 메모들(메모 dict 에 deleted_at, deleted_by 가 더 있다).
    trashList = Signal(list)
    # 휴지통이 달라졌다(누가 지웠다, 되살렸다, 비웠다). 열어 둔 창이 다시 묻는다.
    trashChanged = Signal()
    # 휴지통에서 되살아난 메모({"user": 되살린 사람, "note_id": 메모}).
    noteRestored = Signal(dict)
    connectionChanged = Signal(bool)
    errorOccurred = Signal(str)
    # 암호가 걸린 공유다. 사용자에게 암호를 물어야 한다({"wrong": 방금 넣은 암호가
    # 틀렸는가, "wait": 너무 틀려 기다려야 하는 초}).
    passwordRequired = Signal(dict)
    # 암호가 맞았다. 다음부터 묻지 않게 적어 둘 열쇠(ShareAuth.to_dict).
    passwordAccepted = Signal(dict)
    # 암호를 걸어 두었던 공유 PC 가 암호 없이 답했다. 붙지 않고 기다린다.
    hostOpen = Signal()
    # 암호를 아는 척했지만 모르는 상대다. 붙지 않는다.
    hostUnverified = Signal()
    # 이 이름으로 들어온, 확인되지 않은 PC 들이 달라졌다(app/device_id.py).
    devicesWaiting = Signal(list)
    # 찾아낸 새 주소가 붙던 공유 PC 로 확인돼 옮겼다 / 아니어서 돌아왔다.
    followed = Signal(str, int)
    followFailed = Signal(str, int)

    def __init__(self, nickname: str, parent: QObject | None = None):
        super().__init__(parent)
        self._nickname = nickname
        # 에이전트가 남긴 이력(이력 id → 에이전트 이름). 공유 PC 가 알려 준 것만 안다.
        self._history_origins: dict[int, str] = {}
        # 마지막으로 거절된 잠금의 까닭(lockDenied 를 받는 동안에만 뜻이 있다).
        self.denied_reason = ""
        # 방금 온 수정이 화면에 알리지 않을 것인가(noteUpdated 를 받는 동안에만 뜻이 있다).
        self.quiet_update = False
        # 내가 만들거나 고친 것을 다른 사람에게 알리는가(새 메모, 수정).
        self._tells = (True, True)
        # 메모에 넣은 파일(동영상, 슬라이드)을 나르는 것(app/network/blobs.py). 보관할
        # 폴더를 주지 않으면 없다. 쓸 수 있는지는 files_ok() 로 본다.
        self.files = None

    def files_ok(self) -> bool:
        """파일을 본문과 따로 넣을 수 있는가(공유 PC 가 알고 지금 붙어 있다)."""
        return self.files is not None and self.files.is_open()

    def nickname(self) -> str:
        return self._nickname

    def start(self) -> None: ...
    def stop(self) -> None: ...

    # 참여하는 PC 만 쓰는 것들(공유 PC 자신은 암호도 주소도 없다).
    def set_auth(self, auth) -> None: ...
    def submit_password(self, password: str) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def address(self) -> tuple[str, int]: return "", 0
    def set_address(self, host: str, port: int) -> None: ...
    def follow(self, host: str, port: int) -> None: ...

    def set_notify(self, new: bool, edit: bool) -> None:
        """내가 메모를 만들거나 고친 것을 다른 사람에게 알릴지 정한다. 공유 PC 는 접속마다
        이 값을 새로 받으므로, 끊겼다 붙으면 다시 보낸다."""
        if (new, edit) != self._tells:
            self._tells = (new, edit)
            self._send_notify()

    def _send_notify(self) -> None: ...

    # ``agent`` 는 에이전트(memil)가 시킨 일일 때 그 이름이다. 공유 PC 가 이력에
    # 사람이 한 일과 따로 표시한다. 사람이 한 일에는 주지 않는다.
    def acquire_lock(self, note_id: str, agent: str = "") -> None: ...
    def release_lock(self, note_id: str) -> None: ...
    def create_note(self, color: str, width: int, height: int,
                    folder_id: str | None = None,
                    private_owner: str | None = None,
                    quiet: bool = False, *, note_id: str | None = None,
                    agent: str = "") -> None: ...
    def update_note(
        self, note_id: str, content: str, color: str, width: int, height: int,
        expected_version: int,
    ) -> None: ...
    def delete_note(self, note_id: str, agent: str = "") -> None: ...
    def set_note_folder(self, note_id: str, folder_id: str | None,
                        agent: str = "") -> None: ...
    def set_note_privacy(self, note_id: str, private: bool, agent: str = "") -> None: ...
    def create_folder(self, name: str, color: str,
                      private: bool = False,
                      folder_id: str | None = None, agent: str = "") -> None: ...
    def update_folder(self, folder_id: str, *,
                       name: str | None = None,
                       color: str | None = None,
                       private: bool | None = None, agent: str = "") -> None: ...
    def delete_folder(self, folder_id: str, agent: str = "") -> None: ...
    def get_history(self, note_id: str | None = None) -> None: ...
    # 휴지통(공유 PC 가 1.0.4 이상일 때만 답한다).
    def get_trash(self) -> None: ...
    def restore_note(self, note_id: str, agent: str = "") -> None: ...
    def purge_note(self, note_id: str) -> None: ...
    def empty_trash(self) -> None: ...
    # 모두가 보는 메모를 에이전트가 어디까지 다루게 할지(공유 PC 만 정한다).
    def set_agent_shared(self, level: str) -> None: ...
    # 이 이름으로 들어온 다른 PC 에 '나만 보기' 메모를 보일지 답한다.
    def answer_device(self, name: str, device: str, allow: bool) -> None: ...
    # 공유 알림(공유 PC 가 welcome 에 reminders 를 보낼 때만 답한다).
    # ``reminder`` 는 {"rule", "targets"} 또는 None(지움).
    def set_reminder(self, note_id: str, reminder: dict | None,
                     done: bool = False) -> None: ...
    # 공지와 읽음(공유 PC 가 welcome 에 notices 를 보낼 때만 답한다).
    def set_notice(self, note_id: str, on: bool, agent: str = "") -> None: ...
    def send_seen(self, note_id: str, version: int) -> None: ...
    # 위젯(공유 PC 가 welcome 에 widgets 를 보낼 때만 답한다).
    def put_widget(self, note_id: str, widget_id: str, data: dict,
                   agent: str = "") -> None: ...
    def widget_op(self, widget_id: str, op: dict, agent: str = "") -> None: ...

    def history_origin(self, history_id) -> str:
        """그 이력을 에이전트가 남겼으면 에이전트의 이름, 사람이 남겼으면 빈 글."""
        try:
            return self._history_origins.get(int(history_id), "")
        except (TypeError, ValueError):
            return ""

    def _remember_origins(self, raw) -> None:
        if not isinstance(raw, dict):
            return
        for key, name in raw.items():
            try:
                history_id = int(key)
            except (TypeError, ValueError):
                continue
            if isinstance(name, str) and name:
                self._history_origins[history_id] = name[:80]

    def _dispatch(self, msg_type: str, data: dict[str, Any]) -> None:  # noqa: C901
        if msg_type == "welcome":
            self._history_origins.clear()
            locks, users = data.get("locks"), data.get("users")
            self.welcomed.emit(dict(
                data, notes=clean_all(data.get("notes"), clean_note),
                folders=clean_all(data.get("folders"), clean_folder),
                locks={k: v for k, v in locks.items() if isinstance(v, str)}
                if isinstance(locks, dict) else {},
                users=[u for u in users if isinstance(u, str)]
                if isinstance(users, list) else []))
        elif msg_type == "note_created":
            note = clean_note(data.get("note"))
            if note is None:
                return
            if data.get("restored_by"):
                # 메모가 오기 전에 알린다. 받는 쪽이 새 메모로 다루지 않게.
                self.noteRestored.emit({"user": str(data["restored_by"]),
                                        "note_id": note.get("id", "")})
            self.noteCreated.emit(note)
            if data.get("shared_by"):
                self.noteShared.emit({"user": str(data["shared_by"]),
                                      "note_id": note.get("id", "")})
        elif msg_type == "trash_list":
            self.trashList.emit(clean_all(data.get("notes"), clean_note))
        elif msg_type == "trash_changed":
            self.trashChanged.emit()
        elif msg_type == "note_updated":
            note = clean_note(data.get("note"))
            if note is not None:
                self.quiet_update = data.get("quiet") is True
                self.noteUpdated.emit(note)
                self.quiet_update = False
        elif msg_type == "note_deleted":
            self.noteDeleted.emit(data.get("id", ""))
        elif msg_type == "folder_created":
            folder = clean_folder(data.get("folder"))
            if folder is not None:
                self.folderCreated.emit(folder)
        elif msg_type == "folder_updated":
            folder = clean_folder(data.get("folder"))
            if folder is not None:
                self.folderUpdated.emit(folder)
        elif msg_type == "folder_deleted":
            self.folderDeleted.emit(data.get("id", ""))
        elif msg_type == "lock_granted":
            self.lockGranted.emit(data.get("note_id", ""))
        elif msg_type == "lock_denied":
            self.denied_reason = str(data.get("reason") or "")
            self.lockDenied.emit(data.get("note_id", ""), data.get("holder", ""))
        elif msg_type == "lock_held":
            self.lockHeld.emit(data.get("note_id", ""), data.get("holder", ""))
        elif msg_type == "lock_released":
            self.lockReleased.emit(data.get("note_id", ""))
        elif msg_type == "user_joined":
            self.userJoined.emit(data.get("nickname", ""))
        elif msg_type == "user_left":
            self.userLeft.emit(data.get("nickname", ""))
        elif msg_type == "agent_policy":
            shared = data.get("shared")
            if isinstance(shared, str):
                self.agentPolicyChanged.emit(shared)
        elif msg_type == "device_waiting":
            self.devicesWaiting.emit(clean_devices(data.get("waiting")))
        elif msg_type == "history_appended":
            entry = data.get("entry", {})
            # 에이전트가 남긴 이력이면 이름이 항목 옆에 따로 온다. 받는 쪽보다 먼저 적는다.
            if isinstance(entry, dict) and data.get("origin"):
                self._remember_origins({entry.get("id"): data.get("origin")})
            self.historyAppended.emit(entry)
            # 만든 기록은 실제로 새 메모가 생겼을 때만 온다(공개 범위가 바뀌어
            # 새로 보이게 된 메모에는 오지 않는다). 옛 버전 호스트도 같다.
            if entry.get("action") == "create" and not data.get("quiet"):
                self.noteAnnounced.emit(entry)
            # 고친 기록은 편집이 끝나 잠금을 풀 때, 내용이 달라졌으면 한 번 온다.
            # 글자를 칠 때마다 오지 않는다. 옛 버전 호스트도 같다.
            elif entry.get("action") == "update" and not data.get("quiet"):
                self.noteEdited.emit(entry)
        elif msg_type == "reminder_changed":
            note_id = data.get("note_id")
            raw = data.get("reminder")
            entry = rm.shared_from_dict(raw) if raw is not None else None
            if not isinstance(note_id, str) or not note_id or (raw is not None and entry is None):
                return
            by = data.get("by")
            self.reminderChanged.emit(note_id, entry, by if isinstance(by, str) else "",
                                      data.get("done") is True)
        elif msg_type == "notice_changed":
            note_id = data.get("note_id")
            owner = data.get("owner")
            by = data.get("by")
            if isinstance(note_id, str) and note_id and (owner is None or isinstance(owner, str)):
                self.noticeChanged.emit(note_id, owner or None,
                                        by if isinstance(by, str) else "")
        elif msg_type == "seen_changed":
            note_id = data.get("note_id")
            seen = data.get("seen")
            if isinstance(note_id, str) and note_id and isinstance(seen, dict):
                self.seenChanged.emit(note_id, clean_seen(seen))
        elif msg_type == "widget_changed":
            note_id, wid, wdata = data.get("note_id"), data.get("widget_id"), data.get("data")
            by = data.get("by")
            if (isinstance(note_id, str) and isinstance(wid, str) and wid
                    and isinstance(wdata, dict)):
                self.widgetChanged.emit(note_id, wid, wdata, by if isinstance(by, str) else "")
        elif msg_type == "widget_error":
            wid, error = data.get("widget_id"), data.get("error")
            if isinstance(wid, str) and isinstance(error, str):
                self.widgetError.emit(wid, error)
        elif msg_type == "mentioned":
            note_id, by, at = data.get("note_id"), data.get("by"), data.get("at")
            if isinstance(note_id, str) and note_id and isinstance(by, str):
                self.mentioned.emit(note_id, by, at if isinstance(at, int) else 0)
        elif msg_type == "history_list":
            self._remember_origins(data.get("origins"))
            self.historyList.emit(data.get("note_id", "") or "", data.get("entries", []))
        elif msg_type == "error":
            self.errorOccurred.emit(data.get("message", ""))
        elif self.files is not None:
            self.files.handle(msg_type, data)


def clean_seen(raw) -> dict[str, dict]:
    """공유 PC 가 보낸 본 기록을 고친다({이름: {"version": 정수, "at": 정수}})."""
    out: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return out
    for name, entry in raw.items():
        if not isinstance(name, str) or not name or not isinstance(entry, dict):
            continue
        v, at = entry.get("version"), entry.get("at")
        if isinstance(v, int) and isinstance(at, int):
            out[name] = {"version": v, "at": at}
    return out
