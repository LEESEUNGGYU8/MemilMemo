from __future__ import annotations

import platform
import re
import sys
import time
import traceback
from datetime import datetime
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, QTimer, Signal, QMimeData
from PySide6.QtGui import (
    QActionGroup, QColor, QCursor, QGuiApplication, QIcon, QKeySequence, QPainter, QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import config, device_id, html_guard, i18n
from .. import search_text as st
from ..sort_key import sort_key
from .. import reminders as rm
from ..protocol import by_agent
from ..ipc import (
    CMD_CLIP_NOTE, CMD_CLIP_NOTE_HERE, CMD_FIND, CMD_LINK_NOTE, CMD_NEW_FOLDER_HERE,
    CMD_NEW_NOTE, CMD_NEW_NOTE_HERE, CMD_SHOW, split_command,
)
from ..datetime_fmt import fmt_relative
from ..local_state import FolderIconState, LocalStateStore, NoteLocalState
from ..network.client_base import ClientBase, clean_devices, clean_seen
from ..models import new_id
from ..offline_drafts import KIND_EDIT, KIND_NEW, Draft, DraftStore
from ..backup import list_backups
from ..db_update import list_snapshots
from ..replica import (
    ReplicaStore, backup_source, copy_to_show, list_copies, read_copy,
)
from ..settings import (
    NOTES_SORT_CREATED,
    NOTES_SORT_TITLE,
    NOTES_SORT_UPDATED,
    NOTES_SORTS,
    VIEW_COMPACT,
    VIEW_DETAILED,
    VIEW_GRID,
    VIEW_STANDARD,
    AppSettings,
    clamp_transparency,
)
from . import confirm, drafts_dialog, edit_menu, password_dialog, reminder_dialog, theme
from ..network.discovery import Searcher
from .copies_dialog import CopiesDialog
from .sticky_import_dialog import StickyImportDialog, note_html, note_position, note_size
from .folder_dialog import FolderEditDialog
from .folder_icon import FolderIconWidget
from .screen_layouts import ScreenLayouts, keep_recent
from .search_entry import ClearOnEscape, HangulPreedit
from .status_line import StatusLine
from .folder_window import FolderWindow
from .history_viewer import HistoryViewer
from .global_keys import GlobalKeys, probe_free
from .quick_find import QuickFind
from .window_follow import WindowFollower
from .. import window_attach as wa
from .icons import color_swatch_icon, folder_lock_icon, svg_icon
from .menu_item import add_centered_menu_action
from .note_card import GRID_CELL, CardFlowLayout, NoteCard
from . import note_fold as nf
from .icon_grid import DesktopGrid
from .icon_select import IconController, folder_key, note_key
from .note_fold import FOLD_ICON, free_dock_slot, snap_icon_pos
from .note_spot import free_spot, least_covered
from .rich_text import has_non_checkbox_image, html_to_plain, with_widgets_as_text
from .sessions_dialog import SessionsDialog, pc_label
from .settings_dialog import SettingsDialog
from .sticky_note import StickyNoteWidget
from .theme import RoundedScrollBar
from . import toast
from .toast import ToastManager
from .trash_dialog import _Preview as TrashPreview, days_left
from . import main_shell as shell
from .todo_list import TodoGroup, TodoItem, TodoList
from . import window_frame


# 실제 폴더 id 와 같은 dict 키 자리에 분기 없이 섞여 저장되도록 문자열 sentinel 로 둔다.
FOLDER_ALL = "__all__"
FOLDER_NONE = "__none__"

# 목록에 무엇을 보이는가. 메모 수 단추를 누를 때마다 이 차례로 넘어간다.
LIST_ALL, LIST_SHOWN, LIST_HIDDEN, LIST_REMIND = "all", "shown", "hidden", "remind"
LIST_TODO = "todo"          # 메모가 아니라 여러 메모의 할 일을 모아 보인다(todo_list.py)
# 찾기의 첫소리 맞추기에 쓰는 @이름(뒤의 조사까지 붙어 와도 첫소리는 앞에서 맞는다).
_MENTION = re.compile(r"@(\S+)")
LIST_MODES = (LIST_ALL, LIST_SHOWN, LIST_HIDDEN, LIST_REMIND, LIST_TODO)

# 파일을 여럿 골라 우클릭 메뉴를 누르면 경로가 하나씩 따로 도착한다. 이만큼
# 기다려 모으고, 메모를 만든 뒤에도 얼마 동안은 뒤늦게 온 경로를 같은 메모에 잇는다.
LINK_NOTE_BATCH_MS = 300
LINK_NOTE_JOIN_SECONDS = 4.0

# 새 메모가 놓이는 자리: 화면의 쓸 수 있는 영역 왼쪽 위에서 이만큼 들어온 곳.
NEW_NOTE_ORIGIN = QPoint(120, 120)
# 그 자리에 이미 메모가 있으면 이만큼씩 비켜 놓는다(손잡이 줄이 서로 보일 만큼).
NEW_NOTE_STEP = 28
# 우클릭한 자리에 띄울 때는 마우스가 메모의 손잡이 줄 위에 오도록 조금 당긴다.
NEW_NOTE_CURSOR_INSET = QPoint(24, 16)
# 밖에서 온 '새 메모' 요청의 자리를 기억해 두는 시간(초). 그 안에 메모가
# 만들어지지 않았으면 잊는다. 뒤늦게 만든 다른 메모가 그 자리로 가면 안 된다.
NEW_NOTE_SPOT_TTL = 10.0
# 공유 PC 에 올라가지 않은 메모에 붙이는 표시(메모 dict 의 키). 값은 KIND_NEW
# (끊긴 동안 만든 메모) 또는 KIND_EDIT(사본의 메모를 끊긴 동안 고친 것)다.
LOCAL_MARK = "offline"
# 다시 붙은 뒤 끊긴 동안 쓴 메모를 어떻게 할지 묻기까지의 틈(ms). 화면이 공유
# PC 의 내용으로 바뀐 뒤에 묻는다.
DRAFTS_ASK_MS = 600
MAX_WIDGET_OPS = 50             # 답을 기다리며 적어 두는 위젯 동작의 수
# 전체 화면 중이라 묻지 못했을 때 다시 살펴보기까지의 틈(ms).
DRAFTS_BUSY_RETRY_MS = 20000
# 공유 PC 에 잇달아 이만큼 붙지 못하면 내부망에서 다시 찾아본다. 그 뒤로는 이 간격으로.
FIND_AFTER_FAILS = 3
FIND_EVERY_SECONDS = 30
# 고친 메모를 새 메모로 올릴 때 원래 메모에서 비켜 놓는 거리(px).
DRAFT_OFFSET = 28
# 사라진 메모의 자리와 접힘을 들고 있는 시간(초). 같은 메모가 이 안에 다시 오면 되살린다.
GONE_STATE_TTL = 5.0


def _local_lan_ip() -> str:
    """이 PC 의 LAN 주소를 best-effort 로 찾아낸다.

    UDP connect 는 패킷을 보내지 않지만 OS 가 송신 인터페이스를 고르게
    하므로, 그 소스 IP 가 LAN 에서 보이는 주소가 된다. 인터페이스가
    없으면 loopback 으로 폴백한다."""
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0)
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


class _ConnectionBadge(QWidget):
    """상태줄 오른쪽에 늘 보이는 연결 상태.

    임시 문구(누가 접속했다, 메모를 옮겼다)가 지나가도 사라지지 않는다. 색만으로
    구별하지 않도록 색 점 옆에 상태를 글자로 적는다."""

    _COLORS = {
        "connected": theme.COLOR_STATE_OK,
        "connecting": theme.COLOR_STATE_WAIT,
        "disconnected": theme.COLOR_STATE_OFF,
    }

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 2, 0)
        row.setSpacing(6)
        self._dot = QFrame()
        self._dot.setFixedSize(8, 8)
        self._state = QLabel()
        self._detail = QLabel()
        self._state.setTextFormat(Qt.PlainText)
        self._detail.setTextFormat(Qt.PlainText)
        self._detail.setStyleSheet(
            f"color: {theme.COLOR_TEXT_SUBTLE}; font-size: 11px;")
        row.addWidget(self._dot, 0, Qt.AlignVCenter)
        row.addWidget(self._state)
        row.addWidget(self._detail)
        self._name = ""

    def set_state(self, state: str, text: str, detail: str) -> None:
        color = self._COLORS.get(state, theme.COLOR_STATE_WAIT)
        self._name = state
        self._dot.setStyleSheet(
            f"background: {color}; border-radius: 4px; border: none;")
        self._state.setStyleSheet(
            f"color: {color}; font-size: 11px; font-weight: 700;")
        self._state.setText(text)
        self._detail.setText(detail)
        self.setAccessibleName(f"{text}, {detail}")

    def state(self) -> str:
        return self._name

    def set_compact(self, compact: bool) -> None:
        """임시 문구가 떠 있는 동안에는 자리를 내주고 상태만 남긴다."""
        self._detail.setVisible(not compact)


def _user_idle_ms() -> int:
    """마지막 키보드나 마우스 입력 뒤 지난 시간(ms). 알 수 없으면 아주 큰 값."""
    if platform.system() != "Windows":
        return 1 << 30
    import ctypes

    class _LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = _LastInput()
    info.cbSize = ctypes.sizeof(info)
    try:
        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        kernel32.GetTickCount.restype = ctypes.c_uint
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            return 1 << 30
        return (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    except (OSError, AttributeError):
        return 1 << 30


def copy_mime(source) -> QMimeData | None:
    """클립보드 내용의 사본(클립보드의 것은 곧 바뀔 수 있다). 넣을 것이 없으면 None."""
    if source is None:
        return None
    out = QMimeData()
    if source.hasImage():
        out.setImageData(source.imageData())
    if source.hasHtml():
        out.setHtml(source.html())
    if source.hasText():
        out.setText(source.text())
    if source.hasUrls():
        out.setUrls(source.urls())
    if not (out.hasImage() or out.hasHtml() or (out.hasText() and out.text().strip())
            or out.hasUrls()):
        return None
    return out


def play_reminder_sound() -> None:
    """Windows 의 알림 소리를 기다리지 않고 낸다(다른 운영체제에서는 조용히)."""
    import sys
    # 화면 없이 도는 시험(offscreen)에서는 소리를 내지 않는다.
    if sys.platform != "win32" or QGuiApplication.platformName() == "offscreen":
        return
    try:
        import winsound
        winsound.PlaySound("SystemNotification",
                           winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass


class MainWindow(QMainWindow):
    backupRequested = Signal()
    restoreRequested = Signal(str)      # 복원할 백업 파일의 경로(공유 PC)
    shareRequested = Signal(str)        # 혼자 쓰던 메모의 공유 시작(걸 비밀번호)
    takeoverRequested = Signal(str)     # 공유를 이어받을 사본이나 백업 파일의 경로
    updateCheckRequested = Signal()     # 설정 > 정보의 '업데이트 확인'

    # 지운 뒤 '되돌리기'가 보이는 시간.
    _UNDO_MS = 10_000
    # 새 메모 알림을 모으는 시간. 잇달아 만든 메모는 한 번에 알린다.
    _ANNOUNCE_MS = 900
    # 같은 사람이 같은 메모를 잇달아 고칠 때, 마지막으로 고친 뒤 이만큼 조용해야
    # 다시 알린다(초). 할 일 상자를 하나씩 누르는 것도 저마다 편집 한 번이라,
    # 없으면 누를 때마다 뜬다.
    _EDIT_NOTICE_COOLDOWN = 30.0
    _NOTICE_TITLE_MAX = 22
    # AI 에이전트가 잇달아 한 일을 알림 하나로 모으는 시간. 마지막 일부터 센다.
    _AGENT_NOTICE_MS = 2000

    def __init__(self, client: ClientBase, local_state: LocalStateStore,
                 role: str, settings: AppSettings | None = None,
                 app_icon: QIcon | None = None, parent=None,
                 replica: ReplicaStore | None = None,
                 drafts: DraftStore | None = None, *, solo: bool = False):
        """``solo`` 는 공유하지 않고 혼자 쓰는 중인가. 그때 ``role`` 은 "host" 다
        (메모가 이 PC 에 있다). 포트를 열지 않았으므로 참가자가 없다."""
        super().__init__(parent)
        self._solo = bool(solo)
        self.setWindowTitle(i18n.t("app.name"))
        self.resize(780, 600)
        # 좁게 줄이면(560px 아래) 옆줄이 위의 펼침 칸으로 접힌다. 그만큼 줄일 수 있게
        # 레이아웃이 정하는 최소 폭 대신 이 값을 쓴다.
        self.setMinimumSize(360, 420)
        if app_icon is not None and not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self._client = client
        self._local = local_state
        self._role = role
        self._settings = settings or AppSettings()
        nf.set_animation_speed(self._settings.animation_speed)
        self._app_icon = app_icon
        self._notes: dict[str, dict[str, Any]] = {}
        self._folders: dict[str, dict[str, Any]] = {}
        self._current_folder: str = FOLDER_ALL
        self._locks: dict[str, str] = {}
        self._stickies: dict[str, StickyNoteWidget] = {}
        # 바탕 화면에 아이콘으로 둔 폴더(폴더 id → 아이콘 창).
        self._folder_icons: dict[str, FolderIconWidget] = {}
        self._cards: dict[str, NoteCard] = {}
        self._users: list[str] = []
        self._history_viewer: HistoryViewer | None = None
        self._settings_dialog: SettingsDialog | None = None
        self._sessions_dialog: SessionsDialog | None = None
        # 호스트는 첫 welcome 이전부터 자기 닉네임이 호스트 닉네임임을 알므로 미리 채운다.
        self._host_nickname: str = (
            client.nickname() if role == "host" else "")
        self._connected: bool = False
        # 한 번이라도 붙었던 적이 있는가. 처음의 '접속 중'과 그 뒤의 '끊김'을 가른다.
        self._was_connected: bool = False
        self._heartbeat_ms: int = 0
        self._force_quit = False
        self._tray: QSystemTrayIcon | None = None
        self._search_query: str = ""
        # 찾는 말(접고 나눈 것). 영문 자판으로 친 한글로 바꿔 찾았으면 그 한글.
        self._search = st.Query()
        self._search_alt = ""
        self._search_alt_msg = ""
        # 목록에 무엇을 보이는가: 전체, 바탕화면에 표시한 메모, 숨긴 메모, 알림.
        self._list_mode = LIST_ALL
        # 옆줄에서 고른 곳(전체 메모, 표시, 숨김, 알림, 폴더, 미분류, 휴지통).
        self._place = shell.PLACE_ALL
        # 휴지통 자리: 공유 PC 가 보낸 지운 메모와 그 카드.
        self._trash_notes: list[dict] = []
        self._trash_cards: dict[str, NoteCard] = {}
        self._trash_preview: TrashPreview | None = None
        self._narrow: bool | None = None
        self._rail_folder_sig = None
        # 복원이 일반 lock → update → release 흐름을 타야 이력 항목이 남으므로,
        # 클릭 시 여기에 내용을 담아 두고 _on_lock_granted 에서 소비한다.
        self._pending_restore: dict[str, str] = {}
        # 연결이 끊긴 동안 쓴 글을 다시 붙은 뒤 보내려고 잡아 둔 것(메모 id → 내용).
        self._pending_resend: dict[str, str] = {}
        # 그 가운데 에이전트가 쓴 글이면 그 이름. 다시 보내도 이력에 에이전트로 남는다.
        self._resend_agents: dict[str, str] = {}
        # 이 PC 에는 있었는데 다시 붙어 보니 공유 PC 에 없는 위젯. 위젯을 넣자마자 끊긴 것이면
        # 그 글을 다시 보낼 때 함께 보낸다(_send_lost_widgets).
        self._lost_widgets: dict[str, dict] = {}
        self._widget_ops_saved = bool(self._local.state.widget_ops)
        # 원래 메모에 넣지 못해 새 메모로 남길 글. 새 메모가 만들어지면 채운다.
        self._orphan_texts: list[str] = []
        self._recovery_notes: set[str] = set()
        # 방금 지운 메모를 되돌릴 수 있게 잠깐 들고 있는 내용.
        self._undo_snapshots: list[dict] = []
        # 되돌리기로 다시 만드는 중인 메모(만들어지는 차례대로).
        self._recreate_queue: list[dict] = []
        # 파일 우클릭 메뉴로 만드는 중인 메모에 넣을 경로 묶음(만들어지는 차례대로).
        self._link_note_queue: list[list[str]] = []
        # 한꺼번에 고른 파일들의 경로를 모으는 중인 묶음과 그때의 마우스 자리.
        self._link_batch: list[str] = []
        self._link_batch_at: QPoint | None = None
        self._link_batch_timer = QTimer(self)
        self._link_batch_timer.setSingleShot(True)
        self._link_batch_timer.setInterval(LINK_NOTE_BATCH_MS)
        self._link_batch_timer.timeout.connect(self._flush_link_batch)
        # 방금 만든 링크 메모와 만든 때. 뒤늦게 온 경로를 같은 메모에 잇는다.
        self._link_note_recent: tuple[str, float] | None = None
        # 게스트가 한 번도 붙지 못한 채 실패한 횟수.
        self._connect_failures: int = 0
        self._selection_mode: bool = False
        self._selected_notes: set[str] = set()
        self._selection_anchor: str | None = None
        # 밖에서 온 '새 메모' 요청이 바란 자리(요청 시각, 자리 또는 None, 띄울 화면의
        # 한 점 또는 None). 메모 id 는 만들어진 뒤에야 알 수 있어 순서대로 짝짓는다.
        self._new_note_spots: list[tuple[float, QPoint | None, QPoint | None]] = []
        # 클립보드로 만드는 새 메모에 넣을 내용(만든 차례대로).
        self._clip_note_queue: list[QMimeData] = []
        # 1.2: 공지(메모 id → 만든 사람), 공유 PC 가 공지를 아는가, 내 공지를 본 기록,
        # 내가 본 공지의 판(같은 판을 두 번 알리지 않는다).
        self._notices: dict[str, str] = {}
        self._notices_ok = False
        self._seen: dict[str, dict] = {}
        self._seen_sent: dict[str, int] = {}
        # 메모 안 위젯(위젯 id → (메모 id, 데이터)), 공유 PC 가 위젯을 아는가.
        self._widget_store: dict[str, tuple[str, dict]] = {}
        self._widgets_ok = False
        # 동영상과 슬라이드를 추가하고 나르는 것. 파일을 보관할 폴더가 없으면 None.
        self._media = None
        self._widgets_known = False
        # 메모마다 #태그(판이 바뀌면 다시 읽는다).
        self._tag_cache: dict[str, tuple] = {}
        self._plain_cache: dict[str, tuple] = {}
        # 이 PC 에 남겨 둔 메모 사본(게스트). 호스트가 꺼져 있을 때 보여 준다.
        self._replica = replica
        self._replica_shown = False
        self._replica_synced_at = 0
        # 끊긴 동안 이 PC 에서 쓴 메모. 다시 붙으면 올릴지 묻는다. 참여하던 PC 가
        # 사본으로 공유를 이어받으면 공유 PC 가 된 뒤에 묻는다.
        self._drafts = drafts
        # 끊긴 동안 편집을 시작한 사본의 메모(공유 PC 의 잠금 없이 이 PC 에서만 고친다).
        self._offline_edit_ids: set[str] = set()
        # 내가 지우는 중인 끊긴 동안의 메모(쓰던 글을 새 메모로 남기지 않는다).
        self._discarding: set[str] = set()
        # 방금 사라진 메모의 자리와 접힘(메모 id → (상태, 사라진 때)).
        self._gone_states: dict[str, tuple[Any, float]] = {}
        self._drawn_day = self._now().date()    # 화면을 이 날짜에 맞춰 그렸다
        # 올리는 중인 것: 공유 PC 의 메모 id → 끊긴 동안 쓴 글의 키.
        self._draft_uploads: dict[str, str] = {}
        self._drafts_in_flight: set[str] = set()
        # 마지막으로 붙은 뒤에 '보내지 못한 글'을 적어 둔 메모. 그 전부터 적혀 있던
        # 글(다시 붙었을 때 보류한 것)과 가린다.
        self._kept_since_welcome: set[str] = set()
        # 이번 실행에서 '나중에'를 골랐는가. 그러면 다시 붙어도 묻지 않고 알림 줄만 둔다.
        self._drafts_postponed = False
        self._drafts_asking = False
        # 목록 위 알림 줄이 지금 무엇을 알리는가("copy", "drafts", "gate", 없으면 빈 글).
        self._notice_mode = ""
        # 공유 PC 에 닿았는데 들어가지 못하고 사용자를 기다리는 까닭.
        # "password": 비밀번호를 넣어야 한다, "open": 비밀번호를 걸어 두었던 공유
        # PC 가 비밀번호 없이 답했다, "unverified": 비밀번호를 모르는 상대다.
        self._gate = ""
        self._gate_info: dict = {}
        self._gate_asking = False
        # 창에 매단 타이머로 묻는다. 창이 닫힌 뒤에 묻는 창이 뜨지 않는다.
        self._gate_timer = QTimer(self)
        self._gate_timer.setSingleShot(True)
        self._gate_timer.timeout.connect(self._open_gate_when_free)
        # 붙던 공유 PC 의 메모 묶음 식별값. 주소가 바뀐 그 PC 를 알아보는 데 쓴다.
        self._host_id = ""
        # 지금 붙은 공유에 비밀번호가 걸려 있는가(참가자 창에 보인다).
        self._locked = False
        self._fail_streak = 0
        self._finder: Searcher | None = None
        self._last_search = 0.0
        # 이번 실행에서 붙지 않기로 한(또는 붙어 봤는데 아니던) 주소.
        self._passed_hosts: set[tuple[str, int]] = set()
        # 알릴 새 메모(만든 사람 → 개수). 잠깐 모았다가 한 번에 알린다.
        self._announce: dict[str, int] = {}
        # 알릴 공개 전환(바꾼 사람 → 개수).
        self._announce_shared: dict[str, int] = {}
        # 고친 사람 → 고친 메모들(메모 id → 제목). 알린 때는 따로 적어 둔다.
        self._announce_edited: dict[str, dict[str, str]] = {}
        self._edit_notified: dict[tuple[str, str], float] = {}
        # 지금 편집 중인 사람의 이번 편집을 이미 다뤘는가(메모 id → 그 사람).
        self._edit_handled: dict[str, str] = {}
        # 화면 오른쪽 아래에 잠깐 뜨는 알림. 누르면 메인 창을 연다.
        self._toasts = ToastManager(self, app_icon)
        self._toasts.clicked.connect(self._show_main_window)
        # 지워 달라고 보냈고 아직 답을 못 받은 메모(메모 id → 되돌릴 때 쓸 내용).
        self._pending_deletes: dict[str, dict] = {}
        self._delete_message = ""
        self._delete_round = 0
        # 공유 PC 가 지운 메모를 휴지통에 두는 날 수. 0 이면 휴지통이 없는 옛
        # 버전의 공유 PC 다(지우면 되살릴 수 없으므로 지우기 전에 묻는다).
        self._trash_days = 0
        # 휴지통에서 되살아나 곧 도착할 메모(메모 id → 되살린 사람).
        self._restoring: dict[str, str] = {}
        self._announce_timer = QTimer(self)
        self._announce_timer.setSingleShot(True)
        self._announce_timer.setInterval(self._ANNOUNCE_MS)
        self._announce_timer.timeout.connect(self._flush_announcements)

        # 접힌 메모와 메모 폴더의 아이콘은 진짜 바탕화면 아이콘과 같은 칸에 같은
        # 크기로 놓인다. 사용자가 바탕화면 아이콘의 크기를 바꾸면 따라 바뀐다.
        self._desktop_grid = DesktopGrid(self)
        nf.set_icon_grid_source(self._desktop_grid.grid_for)
        # 아이콘들을 마지막으로 맞춰 놓은 격자(작업 영역 → 격자).
        self._grids_used: dict[tuple, nf.IconGrid] = {}
        # 우클릭 메뉴의 '새 메모 폴더 추가'로 만든 폴더(id → 놓을 자리).
        # 공유 PC 가 만들었다고 답하면 그 자리에 아이콘을 두고 이름을 받는다.
        self._new_folder_spots: dict[str, tuple[float, QPoint | None]] = {}
        # 메모와 폴더를 한 번이라도 불러왔는가. 그 전에는 맞출 아이콘이 없다.
        self._icons_loaded = False
        self._desktop_grid.changed.connect(self._align_icons)
        # 아이콘을 바탕화면 아이콘처럼 고르고 함께 다루는 일(ui/icon_select.py).
        # 바탕화면 빈 곳을 끌어 고르는 것도 여기서 따라간다.
        self._icon_ctl = IconController(self, self._desktop_grid, self)
        # 모니터 구성마다 메모 자리를 따로 기억한다.
        self._screen_layouts = ScreenLayouts(self)
        self._screen_layouts.switched.connect(self._on_screen_layout_switched)
        # 알림과 체크 해제 예약의 때를 매 분 0초에 확인한다.
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setSingleShot(True)
        self._schedule_timer.timeout.connect(self._on_schedule_tick)
        # 띄우지 못한 알림(전체 화면으로 쓰는 중). 다음 확인 때 다시 띄운다.
        self._held_rings: list = []
        # 띄우지 못한 '@이름' 알림과, 떠 있는 것(메모 id → 알림. 같은 메모는 한 장만).
        self._held_mentions: list[dict] = []
        # 같은 이름으로 들어온, 확인되지 않은 PC(app/device_id.py). 이 PC 가 그런
        # PC 이면 _pc_trusted 가 거짓이고 '나만 보기' 메모를 받지 못한 상태다.
        self._pc_trusted = True
        self._waiting_pcs: list[dict] = []
        self._pc_toasts: dict[tuple[str, str], object] = {}
        self._asked_pcs: set[tuple[str, str]] = set()
        self._mention_toasts: dict[str, object] = {}
        # 공유 PC 가 공유 알림(모두, 고른 사람)을 아는가(welcome 에 reminders 가 왔다).
        self._shared_ok = False
        self._arm_schedule_timer()
        self._desktop_grid.refreshed.connect(self._icon_ctl.marquee.sync)
        # 폴더 아이콘을 열면 뜨는 창(폴더 id → 창).
        self._folder_windows: dict[str, FolderWindow] = {}
        # 폴더 창에서 꺼내 본 메모. 폴더가 접혀 있어도 이 메모만 바탕화면에
        # 나와 있다. 닫으면 다시 폴더 안으로 들어간다(이번 실행 동안만).
        self._peeked: set[str] = set()
        # 목록에서 눌러 꺼낸 메모와 꺼내기 전 상태(다시 누르면 그 상태로 넣어 둔다).
        self._taken_out: dict[str, dict] = {}
        # '모든 메모 잠시 숨기기'. 메모마다의 숨김은 건드리지 않고 바탕 화면에서만 감춘다.
        # 다시 누르면 전에 보이던 것이 그대로 돌아온다. 앱을 끄면 풀린다.
        self._all_hidden = False
        # 숨기는 동안 직접 연 메모(새로 만든 메모, 목록이나 찾기에서 꺼낸 메모). 이것만 보인다.
        self._shown_anyway: set[str] = set()
        self._desktop_grid.start()

        self._build_ui()
        QTimer.singleShot(8000, self._prebuild_settings_when_idle)
        # 어디서나 쓰는 단축키(새 메모, 메모 찾기, 클립보드로 새 메모).
        self._quick_find: QuickFind | None = None
        self._global_keys = GlobalKeys(self)
        self._global_keys.triggered.connect(self._on_global_key)
        self._apply_hotkeys()
        # 프로그램 창에 붙인 메모를 그 창에 따라 옮긴다(설정에서 켰을 때만).
        self._follower = WindowFollower(lambda: self._stickies, self,
                                        restore=lambda nid: self._sync_note_shown(nid))
        QTimer.singleShot(0, self._apply_window_attach)
        # AI 에이전트(memil)의 요청을 받아 처리한다. 통로는 설정에서 켰을 때만 연다.
        from ..agent.bridge import AgentBridge
        from ..agent.journal import Journal
        self._agent = AgentBridge(
            self, Journal(config.app_data_dir() / "agent_journal.jsonl"))
        self._agent.acted.connect(
            lambda text: self._status.showMessage(text, 6000))
        self._agent.paused.connect(self._on_agent_paused)
        self._agent.logged.connect(self._on_agent_logged)
        self._agent_done: list[dict] = []
        self._agent_notice_timer = QTimer(self)
        self._agent_notice_timer.setSingleShot(True)
        self._agent_notice_timer.setInterval(self._AGENT_NOTICE_MS)
        self._agent_notice_timer.timeout.connect(self._flush_agent_notice)
        self._agent_channel = None
        self._wire_client()
        self._apply_notify_settings()
        self._build_tray()
        self._apply_agent_settings()
        self._show_replica()
        self._show_drafts()

    def _build_ui(self) -> None:
        # ── 상단바: 앱 아이콘과 메밀메모(다른 창보다 조금 크게), 검색칸, 본인 아이콘, 창 단추 ──
        self._title_bar = window_frame.install(self, window_frame.WINDOW)
        self._title_bar.set_lead_size(self._MARK_SIZE, self._TITLE_PX)

        self._search_input = QLineEdit()
        self._search_input.setObjectName("MainSearch")
        self._search_input.setPlaceholderText(i18n.t("main.search_placeholder"))
        self._search_input.setClearButtonEnabled(True)
        from PySide6.QtGui import QAction
        search_action = QAction(svg_icon("search", color="#888888"),
                                 "", self._search_input)
        self._search_input.addAction(
            search_action, QLineEdit.LeadingPosition)
        # 높이는 스타일에 적는다. 상단바와 목록 위를 오갈 때 다시 입히는 기본 스타일
        # (입력칸 최소 높이 20)이 setFixedHeight 를 덮어써 좁은 창에서 낮아졌다.
        # 테두리는 늘 2px(평소에는 투명)이라 초점이 와도 높이가 그대로다.
        self._search_input.setStyleSheet(
            "QLineEdit#MainSearch { background: #F3F3F3; border: 2px solid transparent; "
            "border-radius: 9px; padding: 0 8px; font-size: 13px; "
            "min-height: 32px; max-height: 32px; }"
            "QLineEdit#MainSearch:focus { background: #FFFFFF; "
            f"border-color: {theme.COLOR_FOCUS}; }}")
        self._search_input.setFixedHeight(36)
        # 메모가 많으면 치기를 멈춘 뒤에 거른다(글자마다 모든 메모를 다시 보지 않게).
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(160)
        self._search_timer.timeout.connect(lambda: self._apply_search_filter())
        self._search_input.textChanged.connect(self._on_search_typed)
        # 조합 중인 한글도 바로 찾는다(한 글자 늦지 않게).
        self._search_ime = HangulPreedit(self._search_input)
        self._search_ime.changed.connect(self._on_search_typed)
        self._search_esc = ClearOnEscape(self._search_input)
        self._search_input.setFixedWidth(self._SEARCH_MIN)
        self._title_bar.insert_widget(0, self._search_input)

        # 창이 좁으면 옆줄이 접혀 '설정'을 열 단추가 없어진다. 그때만 상단바에 보인다.
        self._narrow_settings_btn = shell.BarButton(
            "settings", i18n.t("main.tooltip_settings"))
        self._narrow_settings_btn.hide()
        self._narrow_settings_btn.clicked.connect(self._open_settings)
        self._title_bar.add_widget(self._narrow_settings_btn)
        self._me_btn = shell.MeButton()
        self._me_btn.clicked.connect(self._open_me_popup)
        self._title_bar.add_widget(self._me_btn)
        self._me_popup: shell.MePopup | None = None

        # ── 왼쪽 옆줄 ──
        root = QWidget(self)
        root.setObjectName("ContentRoot")
        self.setCentralWidget(root)
        body = QHBoxLayout(root)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._rail = shell.Rail()
        self._rail.newNoteRequested.connect(
            lambda: self._create_note(self._settings.default_note_color))
        self._rail.tagChosen.connect(self._choose_tag)
        self._rail.newFolderRequested.connect(self._create_folder_dialog)
        self._rail.placeChosen.connect(self._choose_place)
        self._rail.folderMenuRequested.connect(self._show_folder_menu)
        self._rail.notesDropped.connect(self._on_notes_dropped)
        self._rail.historyRequested.connect(self._open_history)
        self._rail.settingsRequested.connect(self._open_settings)
        body.addWidget(self._rail)
        # 옛 이름으로도 찾는다(단축키, 시험).
        self._new_btn = self._rail.new_button
        self._hist_btn = self._rail.history_button
        self._settings_btn = self._rail.settings_button

        main = QWidget()
        main.setObjectName("MainArea")
        v = QVBoxLayout(main)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        body.addWidget(main, 1)

        # 좁은 창: 옆줄 대신 위에 고른 곳 펼침 칸과 '새 메모', 그 아래 검색칸.
        self._narrow_bar = QWidget()
        narrow = QHBoxLayout(self._narrow_bar)
        narrow.setContentsMargins(12, 10, 12, 6)
        narrow.setSpacing(8)
        self._folder_chip = QPushButton(i18n.t("main.place_all"))
        self._folder_chip.setIcon(svg_icon("folder", color="#3A3A3A"))
        self._folder_chip.setIconSize(QSize(16, 16))
        self._folder_chip.setCursor(Qt.PointingHandCursor)
        self._folder_chip.setMinimumHeight(34)
        self._folder_chip.setStyleSheet(
            "QPushButton { background: #F5F5F5; border: 1px solid #EAEAEA; "
            "border-radius: 10px; padding: 4px 32px 4px 12px; "
            "color: #1F1F1F; text-align: left; font-weight: 600; }"
            "QPushButton:hover { background: #F0F0F0; border-color: #D5D5D5; }"
        )
        chip_row = QHBoxLayout(self._folder_chip)
        chip_row.setContentsMargins(0, 0, 11, 0)
        chip_row.addStretch(1)
        chip_chevron = QLabel(self._folder_chip)
        chip_chevron.setPixmap(
            svg_icon("chevron_down", color="#5B5B5B").pixmap(14, 14))
        chip_chevron.setAttribute(Qt.WA_TransparentForMouseEvents)
        chip_chevron.setStyleSheet("background: transparent; border: none;")
        chip_row.addWidget(chip_chevron, 0, Qt.AlignVCenter)
        self._folder_chip.clicked.connect(self._show_folder_selector)
        self._folder_chip.setContextMenuPolicy(Qt.CustomContextMenu)
        self._folder_chip.customContextMenuRequested.connect(
            lambda pos: self._show_folder_menu(
                self._current_folder, self._folder_chip.mapToGlobal(pos)))
        narrow.addWidget(self._folder_chip, 1)
        self._narrow_new_btn = QPushButton(i18n.t("main.btn_new_note"))
        self._narrow_new_btn.setIcon(svg_icon("plus", color="#FFFFFF"))
        self._narrow_new_btn.setIconSize(QSize(14, 14))
        self._narrow_new_btn.setCursor(Qt.PointingHandCursor)
        self._narrow_new_btn.setStyleSheet(
            "QPushButton { min-height: 18px; padding: 7px 12px; }")
        self._narrow_new_btn.clicked.connect(
            lambda: self._create_note(self._settings.default_note_color))
        narrow.addWidget(self._narrow_new_btn)
        v.addWidget(self._narrow_bar)
        self._narrow_search = QWidget()
        self._narrow_search_row = QHBoxLayout(self._narrow_search)
        self._narrow_search_row.setContentsMargins(12, 0, 12, 4)
        self._narrow_search_row.setSpacing(8)
        v.addWidget(self._narrow_search)

        # 머리 줄: 고른 곳, 메모 수, 격자 칸 크기, 보기, 선택
        hdr_row = QWidget()
        hdr = QHBoxLayout(hdr_row)
        hdr.setContentsMargins(20, 14, 16, 8)
        hdr.setSpacing(8)
        self._place_title = shell.ElidedLabel(i18n.t("main.place_all"))
        self._place_title.setTextFormat(Qt.PlainText)
        self._place_title.setStyleSheet(
            "color: #1F1F1F; font-size: 17px; font-weight: 800;")
        hdr.addWidget(self._place_title, 0, Qt.AlignVCenter)
        self._place_count = QLabel("")
        self._place_count.setStyleSheet("color: #707070; font-size: 13px;")
        hdr.addWidget(self._place_count, 0, Qt.AlignVCenter)
        hdr.addStretch(1)
        self._size_btn = self._choice_button(i18n.t("main.tooltip_cell_size"),
                                             self._show_size_menu)
        self._sort_btn = self._choice_button(i18n.t("main.tooltip_sort"), self._show_sort_menu)
        self._refresh_sort_button()
        # 창이 좁으면 검색 입력란 옆으로 옮긴다(_apply_narrow). 머리 줄에 두면 제목이 잘린다.
        self._hdr = hdr
        hdr.addWidget(self._sort_btn, 0, Qt.AlignVCenter)
        hdr.addWidget(self._size_btn, 0, Qt.AlignVCenter)
        self._view_toggle = shell.ViewToggle()
        self._view_toggle.changed.connect(lambda k: self._set_view_mode(layout=k))
        hdr.addWidget(self._view_toggle, 0, Qt.AlignVCenter)

        self._select_btn = QToolButton()
        self._select_btn.setText(i18n.t("main.btn_select"))
        self._select_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self._select_btn.setCheckable(True)
        self._select_btn.setCursor(Qt.PointingHandCursor)
        self._select_btn.setFocusPolicy(Qt.NoFocus)
        self._select_btn.setStyleSheet(
            "QToolButton { background: transparent; border: 1px solid "
            "  #D5D5D5; border-radius: 7px; padding: 4px 12px; "
            "  color: #3A3A3A; font-size: 12px; font-weight: 600; }"
            "QToolButton:hover { background: #F3F3F3; }"
            "QToolButton:checked { background: #1F1F1F; "
            "  border-color: #1F1F1F; color: #FFFFFF; }"
        )
        self._select_btn.toggled.connect(self._on_select_mode_toggled)
        hdr.addWidget(self._select_btn, 0, Qt.AlignVCenter)

        v.addWidget(hdr_row)

        scroll_wrap = QWidget()
        scroll_wrap_v = QVBoxLayout(scroll_wrap)
        scroll_wrap_v.setContentsMargins(12, 0, 12, 8)
        scroll_wrap_v.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setVerticalScrollBar(RoundedScrollBar())
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.viewport().setAutoFillBackground(False)

        self._cards_container = QWidget()
        self._cards_container.setObjectName("CardsContainer")
        self._cards_container.setStyleSheet("background: transparent;")
        self._cards_layout = CardFlowLayout(self._cards_container)
        self._cards_layout.setContentsMargins(4, 2, 4, 10)
        self._cards_layout.setSpacing(2)

        self._trash_container = QWidget()
        self._trash_container.setObjectName("TrashContainer")
        self._trash_container.setStyleSheet("background: transparent;")
        self._trash_layout = CardFlowLayout(self._trash_container)
        self._trash_layout.setContentsMargins(4, 2, 4, 10)
        self._trash_layout.setSpacing(2)
        self._trash_container.hide()

        self._todo_list = TodoList()
        self._todo_list.setContentsMargins(4, 0, 4, 10)
        self._todo_list.checkRequested.connect(self._check_todo)
        self._todo_list.openRequested.connect(self._open_todo)
        self._todo_list.hide()
        # 이 목록에서 방금 체크한 것(다른 곳을 선택할 때까지 체크한 채로 남는다)과 아직
        # 메모에 적히지 않은 것.
        self._todo_recent: dict[str, list[str]] = {}
        # 메모의 차례는 들어올 때 정한 대로다. 체크하면 그 메모가 방금 수정한 것이 되는데,
        # 그때마다 줄이 옮겨 가면 다음 것을 잘못 누른다.
        self._todo_order: list[str] = []
        self._todo_titles: dict[str, tuple] = {}
        self._todo_jobs: dict[str, list] = {}
        self._todo_tries: dict[str, int] = {}
        self._todo_timer = QTimer(self)
        self._todo_timer.setSingleShot(True)
        self._todo_timer.setInterval(0)
        self._todo_timer.timeout.connect(self._refresh_count)

        self._scroll.setWidget(self._cards_container)
        # 목록 위의 한 줄 알림. 이 PC 의 사본을 보여 주는 중이거나, 끊긴 동안 쓴
        # 메모를 아직 올리지 않았을 때 나온다. 상자나 바탕색 없이 글로만 두고,
        # 상태줄의 연결 표시와 같은 색 점을 앞에 둔다. 오른쪽 글자를 누르면 사본
        # 창(또는 올릴지 묻는 창)이 열린다.
        self._replica_banner = QWidget()
        self._replica_banner.setObjectName("ListNotice")
        banner_row = QHBoxLayout(self._replica_banner)
        banner_row.setContentsMargins(4, 2, 2, 8)
        banner_row.setSpacing(7)
        self._notice_dot = QFrame()
        self._notice_dot.setFixedSize(6, 6)
        banner_row.addWidget(self._notice_dot, 0, Qt.AlignVCenter)
        self._replica_text = QLabel("")
        self._replica_text.setTextFormat(Qt.PlainText)
        self._replica_text.setStyleSheet(
            "color: #374151; font-size: 12px; font-weight: 600; "
            "background: transparent;")
        banner_row.addWidget(self._replica_text, 1, Qt.AlignVCenter)
        self._copies_btn = QPushButton(i18n.t("main.replica_banner_btn"))
        self._copies_btn.setCursor(Qt.PointingHandCursor)
        self._copies_btn.setFlat(True)
        self._copies_btn.setStyleSheet(
            # 파랑은 초점 테두리에만 쓴다(DESIGN.md). 먹색 글에 밑줄로 누를 곳임을 보인다.
            "QPushButton { background: transparent; border: none; "
            f"padding: 0 2px; color: {theme.COLOR_TEXT}; font-size: 12px; "
            "font-weight: 700; min-width: 0; min-height: 0; text-decoration: underline; }"
            "QPushButton:hover { color: #000000; }")
        self._copies_btn.clicked.connect(self._on_notice_action)
        banner_row.addWidget(self._copies_btn, 0, Qt.AlignVCenter)
        self._replica_banner.hide()
        scroll_wrap_v.addWidget(self._replica_banner)
        scroll_wrap_v.addSpacing(0)
        scroll_wrap_v.addWidget(self._scroll)

        # 보여 줄 메모가 없을 때: 지금 상황 한 줄과 다음에 할 일 하나.
        self._empty_panel = QFrame()
        self._empty_panel.setObjectName("EmptyPanel")
        self._empty_panel.setStyleSheet(
            "QFrame#EmptyPanel { background: transparent; border: none; }")
        empty_v = QVBoxLayout(self._empty_panel)
        empty_v.setContentsMargins(28, 24, 28, 24)
        empty_v.setSpacing(8)
        empty_v.addStretch(2)
        self._empty_title = QLabel("")
        self._empty_title.setAlignment(Qt.AlignHCenter)
        self._empty_title.setWordWrap(True)
        self._empty_title.setStyleSheet(
            "color: #1F2937; font-size: 14px; font-weight: 700;")
        empty_v.addWidget(self._empty_title)
        self._empty_body = QLabel("")
        self._empty_body.setAlignment(Qt.AlignHCenter)
        self._empty_body.setWordWrap(True)
        self._empty_body.setStyleSheet("color: #4B5563; font-size: 12px;")
        empty_v.addWidget(self._empty_body)
        empty_v.addSpacing(8)
        self._empty_action = QPushButton("")
        self._empty_action.setProperty("secondary", True)
        self._empty_action.setCursor(Qt.PointingHandCursor)
        self._empty_action.clicked.connect(self._on_empty_action)
        empty_v.addWidget(self._empty_action, 0, Qt.AlignHCenter)
        empty_v.addStretch(3)
        self._empty_kind = ""
        self._empty_panel.hide()
        scroll_wrap_v.addWidget(self._empty_panel)
        v.addWidget(scroll_wrap, 1)
        v.addWidget(self._build_trash_bar())

        self._bulk_bar = QWidget()
        self._bulk_bar.setObjectName("BulkActionBar")
        # 단추는 모두 앱의 흰 단추(DESIGN.md '단추'). 지우기의 빨강은 묻는 창에만 둔다.
        self._bulk_bar.setStyleSheet(
            "QWidget#BulkActionBar { background: #FFFFFF; "
            "border-top: 1px solid #EAEAEA; }"
            "QWidget#BulkActionBar QLabel { color: #1F1F1F; "
            "font-size: 12px; font-weight: 600; }"
        )
        bulk_row = QHBoxLayout(self._bulk_bar)
        bulk_row.setContentsMargins(14, 8, 14, 8)
        bulk_row.setSpacing(8)
        self._bulk_count_lbl = QLabel(i18n.t("main.bulk_selected_count", count=0))
        bulk_row.addWidget(self._bulk_count_lbl)
        bulk_row.addStretch(1)
        self._bulk_select_all_btn = QPushButton(i18n.t("main.bulk_select_all"))
        self._bulk_select_all_btn.setCursor(Qt.PointingHandCursor)
        self._bulk_select_all_btn.clicked.connect(self._bulk_select_all)
        bulk_row.addWidget(self._bulk_select_all_btn)
        self._bulk_folder_btn = QPushButton(i18n.t("main.bulk_move_folder"))
        self._bulk_folder_btn.setCursor(Qt.PointingHandCursor)
        self._bulk_folder_btn.clicked.connect(self._bulk_show_folder_menu)
        bulk_row.addWidget(self._bulk_folder_btn)
        self._bulk_private_btn = QPushButton(i18n.t("main.bulk_private"))
        self._bulk_private_btn.setCursor(Qt.PointingHandCursor)
        self._bulk_private_btn.clicked.connect(self._bulk_show_privacy_menu)
        bulk_row.addWidget(self._bulk_private_btn)
        self._bulk_delete_btn = QPushButton(i18n.t("main.bulk_delete"))
        self._bulk_delete_btn.setObjectName("BulkDelete")
        self._bulk_delete_btn.setCursor(Qt.PointingHandCursor)
        self._bulk_delete_btn.clicked.connect(self._bulk_delete)
        bulk_row.addWidget(self._bulk_delete_btn)
        for b in (self._bulk_select_all_btn, self._bulk_folder_btn,
                  self._bulk_private_btn, self._bulk_delete_btn):
            b.setProperty("secondary", True)
            theme.refresh_style(b)
        self._bulk_bar.hide()
        v.addWidget(self._bulk_bar)

        # 잠깐 뜨는 글과 '되돌리기'는 목록 아래 끝에서 올라오는 한 줄에 보인다. 목록
        # 위에 겹쳐 뜨므로 목록이 밀려 올라가지 않는다(status_line.py).
        status = StatusLine(scroll_wrap, lambda: bool(self._settings.fold_animation))
        self._status = status
        # 지운 직후 잠깐 보이는 '되돌리기'.
        self._undo_btn = QPushButton(i18n.t("main.btn_undo"))
        self._undo_btn.setProperty("secondary", True)
        self._undo_btn.setCursor(Qt.PointingHandCursor)
        self._undo_btn.setStyleSheet(
            "QPushButton { padding: 2px 10px; min-height: 18px; "
            "font-size: 11px; border-radius: 6px; }")
        self._undo_btn.clicked.connect(self._undo_delete)
        self._undo_btn.hide()
        status.addPermanentWidget(self._undo_btn)
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.setInterval(self._UNDO_MS)
        self._undo_timer.timeout.connect(self._forget_undo)
        # 연결 상태는 상단바의 본인 아이콘이 보인다. 이 표시는 그 상태를 들고 있다.
        self._conn_badge = _ConnectionBadge(self)
        self._conn_badge.hide()
        self._refresh_status_text()
        self._refresh_status_bar()

        self._select_all_shortcut = QShortcut(
            QKeySequence.SelectAll, self, self._select_all_via_shortcut)
        # 메인 창에서 가장 자주 하는 두 가지는 글쇠로도 된다.
        self._new_note_shortcut = QShortcut(
            QKeySequence.New, self,
            lambda: self._create_note(self._settings.default_note_color))
        self._find_shortcut = QShortcut(
            QKeySequence.Find, self, self._focus_search)
        self._refresh_view_mode()
        self._apply_narrow(self.width() < self._narrow_below())

    def _focus_search(self) -> None:
        self._search_input.setFocus(Qt.ShortcutFocusReason)
        self._search_input.selectAll()

    def _on_empty_action(self) -> None:
        if self._empty_kind == "search":
            self._search_input.clear()
            self._search_input.setFocus(Qt.OtherFocusReason)
        elif self._empty_kind == "unreachable":
            self._reset_connection()
        elif self._empty_kind in (LIST_SHOWN, LIST_HIDDEN, LIST_REMIND, LIST_TODO):
            self._choose_place(shell.PLACE_ALL, "")
        else:
            self._create_note(self._settings.default_note_color)

    def show_backup_failure(self, message: str) -> None:
        """때맞춰 도는 자동 백업이 실패했다. 하던 일을 끊지 않게 상태줄에만 남긴다."""
        self._status.showMessage(
            i18n.t("main.status_backup_failed", message=message), 10000)

    def show_files_backup_failure(self) -> None:
        """메모는 백업했지만 추가한 파일의 일부를 백업 폴더에 두지 못했다."""
        self._status.showMessage(i18n.t("backup.files_failed"), 10000)

    # ── 보기 방식 ──

    def _fit_minimum_width(self, cell: int) -> None:
        """창을 가장 좁게 줄여도 격자가 두 줄로 보이게 한다(옆줄은 접힌다). 목록으로
        볼 때도 같은 폭이라, 보기를 바꿔도 창 폭이 튀지 않는다."""
        bar = self._scroll.verticalScrollBar().sizeHint().width()
        cards = self._cards_layout.contentsMargins()
        wrap = self._scroll.parentWidget().layout().contentsMargins()
        width = (2 * cell + 10 + cards.left() + cards.right()
                 + wrap.left() + wrap.right() + bar + 4)
        self._two_columns = width
        self.setMinimumWidth(max(self._TITLE_MIN_WIDTH, width))

    def _narrow_below(self) -> int:
        """이 폭보다 좁으면 옆줄을 접는다: 옆줄을 둔 채로는 격자가 두 줄로 들어가지
        않는 폭(그래야 옆줄이 있는 채로 한 줄이 되어 오른쪽이 비는 일이 없다). 머리 줄의
        제목과 단추가 나란히 들어가지 않아도 접는다."""
        return max(shell.NARROW_BELOW, shell.RAIL_WIDTH + getattr(self, "_two_columns", 0),
                   min(self._HEADER_MOST, shell.RAIL_WIDTH + self._header_width()))

    # 글이 긴 언어에서도 처음 크기(780)의 창은 옆줄이 보인다.
    _HEADER_MOST = 760

    def _header_width(self) -> int:
        """머리 줄에 '전체 메모', 메모 수, 단추들이 모두 들어가는 폭. 무엇을 선택했는지에
        따라 달라지지 않게 가장 넓은 글로 잰다."""
        if self._header_need is None:
            def widest(button, texts) -> int:
                own, most = button.text(), 0
                button.ensurePolished()
                for text in texts:
                    button.setText(text)
                    most = max(most, button.sizeHint().width())
                button.setText(own)
                return most

            m = self._hdr.contentsMargins()
            self._place_title.ensurePolished()
            self._place_count.ensurePolished()
            parts = [
                self._place_title.fontMetrics().horizontalAdvance(i18n.t("main.place_all")) + 2,
                self._place_count.fontMetrics().horizontalAdvance(
                    i18n.t("main.count_n", count=999)),
                widest(self._sort_btn, [i18n.t(f"main.sort_{k}") for k in NOTES_SORTS]),
                widest(self._size_btn, [i18n.t(f"main.size_{k}") for k in (
                    VIEW_COMPACT, VIEW_STANDARD, VIEW_DETAILED)]),
                self._view_toggle.sizeHint().width(),
                widest(self._select_btn, [i18n.t("main.btn_select")]),
            ]
            self._header_need = (m.left() + m.right() + sum(parts)
                                 + self._hdr.spacing() * len(parts))
        return self._header_need

    _header_need: int | None = None

    # 상단바(표식, 이름, 설정, 본인 아이콘, 창 단추)가 들어가는 가장 작은 폭.
    _TITLE_MIN_WIDTH = 372

    @staticmethod
    def _choice_button(tip: str, show) -> QToolButton:
        """목록 머리의 펼침 단추(정렬, 크기): 지금 선택한 것의 이름과 오른쪽의 펼침 표시."""
        button = QToolButton()
        # 펼침 표시는 글자가 아니라 그림이다. 글 오른쪽에 오게 방향을 뒤집는다.
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        button.setLayoutDirection(Qt.RightToLeft)
        button.setIcon(svg_icon("chevron_down", color="#5B5B5B"))
        button.setIconSize(QSize(12, 12))
        button.setCursor(Qt.PointingHandCursor)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setStyleSheet(
            "QToolButton { background: transparent; border: 1px solid #D5D5D5; "
            "border-radius: 7px; padding: 4px 10px; color: #3A3A3A; "
            "font-size: 12px; font-weight: 600; }"
            "QToolButton:hover { background: #F3F3F3; }")
        button.clicked.connect(show)
        return button

    def _show_choices(self, button: QToolButton, choices, current: str, pick) -> None:
        """펼침 단추의 메뉴. ``choices`` 는 (값, 글). 단추 폭만큼 좁고, 선택한 것 앞에 체크가
        있다."""
        menu = self._check_menu(button)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for key, text in choices:
            act = menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(key == current)
            group.addAction(act)
            act.triggered.connect(lambda *_a, k=key: pick(k))
        menu.setMinimumWidth(button.width())
        edit_menu.run_menu(menu, button.mapToGlobal(QPoint(0, button.height() + 2)))
        menu.deleteLater()

    def _check_menu(self, button) -> QMenu:
        """하나를 선택하는 좁은 메뉴. 선택한 것 앞에 체크가 있다."""
        menu = QMenu(button)
        menu.setAttribute(Qt.WA_NoMouseReplay)
        check = (config.RESOURCE_DIR / "Image" / "check.svg").as_posix()
        menu.setStyleSheet(
            "QMenu { background-color: #FFFFFF; border: 1px solid #EAEAEA; "
            "border-radius: 8px; padding: 4px; color: #1F1F1F; }"
            "QMenu::item { background-color: transparent; padding: 6px 14px 6px 28px; "
            "border-radius: 6px; color: #1F1F1F; min-width: 0px; }"
            "QMenu::item:selected { background-color: #F0F0F0; }"
            "QMenu::indicator { width: 12px; height: 12px; left: 9px; }"
            f'QMenu::indicator:checked {{ image: url("{check}"); }}')
        return menu

    # ── 목록 정렬 ──

    def _refresh_sort_button(self) -> None:
        self._sort_btn.setText(i18n.t(f"main.sort_{self._settings.notes_sort}"))

    def _show_sort_menu(self) -> None:
        self._show_choices(self._sort_btn,
                           [(k, i18n.t(f"main.sort_{k}")) for k in NOTES_SORTS],
                           self._settings.notes_sort, self.set_notes_sort)

    def set_notes_sort(self, mode: str) -> None:
        """목록의 정렬 방식을 바꾼다(이 PC 의 설정에 저장된다)."""
        if mode not in NOTES_SORTS or mode == self._settings.notes_sort:
            return
        self._settings.notes_sort = mode
        self._settings.save()
        self._refresh_sort_button()
        self._apply_sort()

    def _sorted_note_ids(self) -> list[str]:
        """목록에 놓을 차례. 공지가 먼저(최근에 수정한 것이 위)이고 나머지는 정렬 방식대로다.
        값이 같은 메모끼리는 지금 놓인 차례가 유지된다."""
        def when(key: str):
            return lambda n: -int(self._notes.get(n, {}).get(key) or 0)

        ids = [n for n in self._visible_card_order() if n in self._cards]
        mode = self._settings.notes_sort
        if mode == NOTES_SORT_TITLE:
            ids.sort(key=lambda n: sort_key(self._note_title(self._notes.get(n, {}), 80)))
        else:
            ids.sort(key=when("created_at" if mode == NOTES_SORT_CREATED else "updated_at"))
        pinned = sorted((n for n in ids if n in self._notices), key=when("updated_at"))
        return pinned + [n for n in ids if n not in self._notices]

    def _apply_sort(self) -> None:
        """목록의 카드를 정렬 방식대로 다시 놓는다."""
        self._cards_layout.set_order([self._cards[n] for n in self._sorted_note_ids()])
        if self._place == shell.PLACE_TODO:
            self._todo_order.clear()
            self._refresh_count()

    def _show_size_menu(self) -> None:
        self._show_choices(self._size_btn,
                           [(k, i18n.t(f"main.size_{k}"))
                            for k in (VIEW_COMPACT, VIEW_STANDARD, VIEW_DETAILED)],
                           self._settings.notes_view_density,
                           lambda k: self._set_view_mode(density=k))

    def _set_view_mode(self, *, density: str | None = None,
                       layout: str | None = None) -> None:
        s = self._settings
        if density is not None:
            s.notes_view_density = density
        if layout is not None:
            s.notes_view_layout = layout
        s.save()
        self._refresh_view_mode()

    def _refresh_view_mode(self) -> None:
        """설정에 적힌 보기 방식을 카드와 배치에 입힌다. 휴지통도 같은 보기다."""
        s = self._settings
        grid = s.notes_view_layout == VIEW_GRID
        cell = GRID_CELL.get(s.notes_view_density, GRID_CELL[VIEW_STANDARD])
        for layout, cards in ((self._cards_layout, self._cards.values()),
                              (self._trash_layout, self._trash_cards.values())):
            layout.set_min_column_width(0)
            layout.set_square(cell if grid else 0)
            layout.setSpacing(10 if grid else 2)
            for card in cards:
                if hasattr(card, "set_view_all"):
                    card.set_view_all(grid, s.notes_view_density, s.notes_view_layout)
                else:
                    card.set_square(grid)
                    card.set_view(s.notes_view_density, s.notes_view_layout)
            layout.invalidate()
        self._view_toggle.set_layout(s.notes_view_layout)
        self._fit_minimum_width(cell)
        if self._narrow is not None:
            self._apply_narrow(self.width() < self._narrow_below())
        self._size_btn.setText(i18n.t(f"main.size_{s.notes_view_density}"))
        self._cards_container.updateGeometry()
        self._trash_container.updateGeometry()

    def _wire_client(self) -> None:
        c = self._client
        c.welcomed.connect(self._on_welcomed)
        c.noteCreated.connect(self._on_note_created)
        c.noteUpdated.connect(self._on_note_updated)
        c.noteDeleted.connect(self._on_note_deleted)
        c.folderCreated.connect(self._on_folder_created)
        c.folderUpdated.connect(self._on_folder_updated)
        c.folderDeleted.connect(self._on_folder_deleted)
        c.lockGranted.connect(self._on_lock_granted)
        c.lockDenied.connect(self._on_lock_denied)
        c.lockHeld.connect(self._on_lock_held)
        c.lockReleased.connect(self._on_lock_released)
        c.userJoined.connect(self._on_user_joined)
        c.userLeft.connect(self._on_user_left)
        c.historyAppended.connect(self._on_history_appended)
        c.noteAnnounced.connect(self._on_note_announced)
        c.noteShared.connect(self._on_note_shared)
        c.noteEdited.connect(self._on_note_edited)
        c.historyList.connect(self._on_history_list)
        c.noteRestored.connect(self._on_note_restored)
        c.trashList.connect(self._on_trash_list)
        c.trashChanged.connect(self._on_trash_changed)
        c.reminderChanged.connect(self._on_reminder_changed)
        c.noticeChanged.connect(self._on_notice_changed)
        c.seenChanged.connect(self._on_seen_changed)
        c.mentioned.connect(self._on_mentioned)
        c.widgetChanged.connect(self._on_widget_changed)
        c.widgetError.connect(self._on_widget_error)
        # 메인 창이 먼저 받은 뒤에 에이전트 쪽이 받는다(메모 목록이 먼저 바뀌어야 한다).
        self._agent.attach(c)
        if getattr(c, "files", None) is not None:
            from .media_add import MediaAdder
            from .media_hub import MediaHub
            self._media = MediaAdder(c, MediaHub(c, self), self._widget_store.get, self)
            self._media.workChanged.connect(self._on_media_work)
            self._media.added.connect(self._on_media_added)
        c.connectionChanged.connect(self._on_connection_changed)
        c.errorOccurred.connect(self._on_error)
        c.passwordRequired.connect(self._on_password_required)
        c.passwordAccepted.connect(self._on_password_accepted)
        c.hostOpen.connect(lambda: self._hold_at_gate("open"))
        c.devicesWaiting.connect(self._on_devices_waiting)
        c.hostUnverified.connect(lambda: self._hold_at_gate("unverified"))
        c.followed.connect(self._on_followed)

    def _create_note(self, color: str, *, private: bool | None = None) -> None:
        """새 메모를 만든다. ``private`` 를 주지 않으면 설정의 기본 공개 범위를 따른다."""
        # 전체 / 미분류 뷰에서는 폴더 없음으로, 그 외엔 현재 폴더에 넣는다.
        folder_id = (self._current_folder
                     if self._current_folder not in
                     (FOLDER_ALL, FOLDER_NONE)
                     else None)
        if not self._connected:
            if self._can_work_offline():
                # 끊긴 동안에는 이 PC 에만 만든다. 다시 붙으면 올릴지 묻는다.
                self._create_offline_note(color, folder_id)
                return
            # 끊긴 동안 보낸 요청은 그대로 사라진다. 아무 일도 안 일어난 것처럼
            # 두지 않고 까닭을 알린다.
            self._status.showMessage(
                i18n.t("main.status_offline_no_create"), 5000)
            return
        if private is None:
            private = bool(self._settings.new_note_private)
        self._client.create_note(
            color, config.DEFAULT_NOTE_WIDTH, config.DEFAULT_NOTE_HEIGHT,
            folder_id=folder_id,
            private_owner=self._client.nickname() if private else None)

    def _require_online(self) -> bool:
        """호스트에 붙어 있을 때만 되는 일 앞에서 부른다.

        끊긴 동안 보낸 요청은 닿지 않는다. 화면만 바뀌고 실제로는 그대로인
        일이 없도록 막고 까닭을 알린다."""
        if self._connected:
            return True
        self._status.showMessage(i18n.t("main.status_offline_no_change"), 5000)
        return False

    def _note_is_private(self, note: dict | None) -> bool:
        """나만 보는 메모인가(메모 자체가 비공개거나 비공개 폴더 안에 있다)."""
        if not note:
            return False
        if note.get("private_owner"):
            return True
        folder = self._folders.get(note.get("folder_id") or "")
        return bool(folder and folder.get("private_owner"))

    def handle_ipc_command(self, command: str) -> None:
        """형제 프로세스가 전달한 명령 줄을 분배한다(예: 작업 표시줄
        점프리스트에서 '새 메모' 클릭)."""
        cmd, arg = split_command(command)
        if cmd == CMD_NEW_NOTE:
            self.handle_new_note_request()
        elif cmd == CMD_NEW_NOTE_HERE:
            # 바탕 화면 우클릭 메뉴에서 왔다. 마우스가 있는 자리에 띄운다.
            self.handle_new_note_request(QCursor.pos())
        elif cmd == CMD_NEW_FOLDER_HERE:
            self.handle_new_folder_request(QCursor.pos())
        elif cmd == CMD_CLIP_NOTE_HERE:
            # 바탕 화면이나 파일 우클릭 메뉴의 '클립보드로 새 메모'. 마우스가 있는 자리에.
            self.handle_clip_note_request(QCursor.pos())
        elif cmd == CMD_CLIP_NOTE:
            # 작업 표시줄 목록의 '클립보드로 새 메모'. 새 메모의 기본 자리에.
            self.handle_clip_note_request()
        elif cmd == CMD_FIND:
            self.handle_find_request()
        elif cmd == CMD_LINK_NOTE:
            if arg:
                self._queue_link_path(arg)
        elif cmd == CMD_SHOW:
            self._show_main_window()

    def _queue_link_path(self, path: str) -> None:
        """파일·폴더 우클릭 메뉴에서 온 경로. 여럿을 골랐으면 경로마다 따로
        도착하므로 잠깐 모아 메모 하나에 담는다."""
        now = time.monotonic()
        recent = self._link_note_recent
        if recent is not None and now - recent[1] <= LINK_NOTE_JOIN_SECONDS:
            # 방금 만든 링크 메모에 뒤늦게 도착한 경로다. 같은 메모에 잇는다.
            w = self._stickies.get(recent[0])
            if (w is not None and self._connected
                    and not w.is_locked_by_other()):
                self._link_note_recent = (recent[0], now)
                w.add_file_links([path])
                return
        if not self._link_batch:
            self._link_batch_at = QCursor.pos()
        if path not in self._link_batch:
            self._link_batch.append(path)
        self._link_batch_timer.start()

    def _flush_link_batch(self) -> None:
        paths, self._link_batch = self._link_batch, []
        if paths:
            self.handle_link_note_request(paths, self._link_batch_at)

    def handle_link_note_request(self, paths: list[str],
                                 at: QPoint | None = None) -> None:
        """파일·폴더를 가리키는 링크가 든 새 메모를 만든다."""
        paths = [p for p in paths if p]
        if not paths:
            return
        if not self._connected and not self._can_work_offline():
            self._show_main_window()
            return
        self._link_note_queue.append(paths)
        self._new_note_spots.append((time.monotonic(), at, None))
        self._create_note(self._settings.default_note_color)

    def handle_new_note_request(self, at: QPoint | None = None,
                                screen_hint: QPoint | None = None) -> None:
        """앱 밖(작업 표시줄 목록, 바탕 화면 우클릭 메뉴)에서 온 '새 메모'.

        메인 창은 건드리지 않는다. 만들어진 메모만 다른 창들 위로 올라온다
        (_on_note_created). ``at`` 을 주면 그 자리에 띄운다."""
        if not self._connected and not self._can_work_offline():
            # 만들 수 없다. 아무 일도 안 일어난 것처럼 보이지 않도록, 까닭(연결
            # 상태)이 보이는 메인 창을 띄운다.
            self._show_main_window()
            return
        self._new_note_spots.append((time.monotonic(), at, screen_hint))
        self._create_note(self._settings.default_note_color)

    def handle_clip_note_request(self, spot: QPoint | None = None) -> None:
        """클립보드의 글이나 그림으로 새 메모를 만든다(단축키, 우클릭 메뉴). 자리를 주지
        않으면 마우스가 있는 자리에."""
        mime = copy_mime(QGuiApplication.clipboard().mimeData())
        if mime is None:
            self._toasts.show_text(i18n.t("hotkey.clip_empty"))
            return
        if not self._connected and not self._can_work_offline():
            self._show_main_window()
            return
        self._clip_note_queue.append(mime)
        # 우클릭 메뉴로 왔으면 누른 자리에, 단축키면 마우스가 있는 화면에 띄운다
        # ('새 메모 추가' 와 같다).
        if spot is not None:
            self._new_note_spots.append((time.monotonic(), spot, spot))
        else:
            self._new_note_spots.append((time.monotonic(), None, QCursor.pos()))
        self._create_note(self._settings.default_note_color)

    # ── 어디서나 쓰는 단축키 ──

    def _apply_hotkeys(self) -> None:
        if self._force_quit:
            return
        self._global_keys.apply(self._settings.hotkeys)

    def _on_global_key(self, action: str) -> None:
        if self._force_quit:
            return
        if action == "new_note":
            self.handle_new_note_request(screen_hint=QCursor.pos())
        elif action == "find":
            self._open_quick_find()
        elif action == "clip_note":
            self.handle_clip_note_request()
        elif action == "hide_notes":
            self.toggle_hide_all_notes()

    # ── 모든 메모 잠시 숨기기 ──

    def notes_hidden(self) -> bool:
        """'모든 메모 잠시 숨기기'가 켜져 있는가."""
        return self._all_hidden

    def toggle_hide_all_notes(self) -> None:
        self.set_all_notes_hidden(not self._all_hidden)

    def set_all_notes_hidden(self, hidden: bool) -> None:
        """바탕 화면의 메모와 폴더 아이콘을 모두 감추거나 되돌린다. 메모마다의 숨김과
        폴더의 열림은 바꾸지 않으므로, 되돌리면 감추기 전에 보이던 것이 그대로 돌아온다."""
        if hidden == self._all_hidden or self._force_quit:
            return
        if hidden:
            # 쓰던 글은 저장하고 잠금을 푼다(감춘 채 잡고 있으면 남이 수정하지 못한다).
            for w in self._stickies.values():
                if w._edit_mode:
                    w._commit_and_release()
        self._all_hidden = hidden
        self._shown_anyway.clear()
        for note_id in list(self._stickies):
            self._sync_note_shown(note_id)
        self._refresh_folder_icons()
        self._invalidate_tray_menu()

    def handle_find_request(self) -> None:
        """작업 표시줄 목록의 '메모 검색'. 어디서나 쓰는 검색 창을 연다."""
        if not self._force_quit:
            self._open_quick_find()

    def _open_quick_find(self) -> None:
        if self._quick_find is None:
            self._quick_find = QuickFind()
            self._quick_find.picked.connect(self._take_note_out)
            self._quick_find.pickedWith.connect(self._show_found_in_note)
        notes = []
        for nid, note in self._notes.items():
            folder = self._folders.get(note.get("folder_id") or "") or {}
            notes.append({"id": nid, "title": self._note_title(note, 80),
                          "body": html_to_plain(with_widgets_as_text(note.get("content") or "")),
                          "folder": folder.get("name") or "",
                          "color": note.get("color") or config.DEFAULT_COLOR,
                          "updated_at": note.get("updated_at") or 0})
        self._quick_find.open_at(notes, QCursor.pos())

    def handle_new_folder_request(self, at: QPoint | None = None) -> None:
        """바탕 화면 우클릭 메뉴의 '새 메모 폴더 추가'. 폴더를 만들어 그 자리에
        아이콘으로 두고, 바탕화면에서 새 폴더를 만들 때처럼 곧바로 이름을 받는다."""
        if not self._connected:
            # 폴더는 공유 PC 에 만든다. 끊겨 있으면 까닭이 보이는 메인 창을 띄운다.
            self._show_main_window()
            self._require_online()
            return
        folder_id = new_id()
        self._new_folder_spots[folder_id] = (time.monotonic(), at)
        self._client.create_folder(
            self._free_folder_name(i18n.t("main.folder_new_default_name")),
            config.DEFAULT_COLOR, False, folder_id=folder_id)

    def _free_folder_name(self, base: str) -> str:
        """이미 있는 폴더와 겹치지 않는 이름: 새 폴더, 새 폴더 (2), ..."""
        names = {str(f.get("name") or "") for f in self._folders.values()}
        if base not in names:
            return base
        number = 2
        while f"{base} ({number})" in names:
            number += 1
        return f"{base} ({number})"

    def _take_new_note_spot(self) -> tuple[QPoint | None, QPoint | None]:
        """방금 만들어진 메모에 해당하는 요청 (자리, 띄울 화면의 한 점)을 꺼낸다."""
        now = time.monotonic()
        while self._new_note_spots:
            asked_at, spot, hint = self._new_note_spots.pop(0)
            if now - asked_at <= NEW_NOTE_SPOT_TTL:
                return spot, hint
        return None, None

    def _new_note_position(self, width: int, height: int,
                           at: QPoint | None,
                           screen_hint: QPoint | None = None) -> QPoint:
        """방금 만든 메모를 띄울 자리.

        우클릭 메뉴에서 왔으면 마우스 자리에, 아니면 주 화면 왼쪽 위에서 시작해
        이미 메모가 놓인 자리를 비켜 간다. 어느 쪽이든 화면 안에 들어오게 한다."""
        point = at if at is not None else screen_hint
        screen = QGuiApplication.screenAt(point) if point is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        avail = (screen.availableGeometry() if screen is not None
                 else QRect(0, 0, 1280, 720))

        def inside(p: QPoint) -> QPoint:
            x = max(avail.left(), min(p.x(), avail.right() - width + 1))
            y = max(avail.top(), min(p.y(), avail.bottom() - height + 1))
            return QPoint(x, y)

        if at is not None:
            return inside(at - NEW_NOTE_CURSOR_INSET)

        taken = [w.pos() for w in self._stickies.values()
                 if w.isVisible() and not w.is_folded()]
        near = NEW_NOTE_STEP // 2
        pos = inside(avail.topLeft() + NEW_NOTE_ORIGIN)
        while any(abs(t.x() - pos.x()) < near and abs(t.y() - pos.y()) < near
                  for t in taken):
            nxt = pos + QPoint(NEW_NOTE_STEP, NEW_NOTE_STEP)
            if inside(nxt) != nxt:
                # 화면 끝까지 갔다. 더 비킬 데가 없으니 겹쳐 놓는다.
                break
            pos = nxt
        return pos

    def free_note_position(self, size: QSize, start: QPoint | None = None,
                           skip: str = "") -> QPoint:
        """에이전트가 만든 메모를 놓을 자리: 다른 메모와 이 앱의 창을 덮지 않는 곳 가운데
        ``start``(없으면 새 메모의 기본 자리)에서 가장 가까운 곳."""
        screen = QGuiApplication.screenAt(start) if start is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 720)
        if start is None:
            start = area.topLeft() + NEW_NOTE_ORIGIN
        notes = [w.frameGeometry() for nid, w in self._stickies.items()
                 if nid != skip and w.isVisible()]
        notes += [w.frameGeometry() for w in self._folder_icons.values() if w.isVisible()]
        windows = [w.frameGeometry() for w in (self, *self._folder_windows.values())
                   if w.isVisible() and not w.isMinimized()]
        for taken in (notes + windows, notes):
            spot = free_spot(area, size, taken, start)
            if spot is not None:
                return spot
        return least_covered(area, size, notes, start)

    def _open_history(self) -> None:
        self._ensure_history_viewer()
        self._history_viewer.set_notes(list(self._notes.values()))
        self._history_viewer.show()
        self._history_viewer.raise_()
        self._client.get_history(None)

    def _ensure_history_viewer(self) -> HistoryViewer:
        if self._history_viewer is None:
            # 주인 창을 두지 않는다. 메인 창과 앞뒤를 자유롭게 바꾸고 작업 표시줄에
            # 따로 보인다.
            self._history_viewer = HistoryViewer(None)
            # 클라이언트가 바뀌어도 지금 것에 묻는다.
            self._history_viewer.set_origin_lookup(
                lambda entry_id: self._client.history_origin(entry_id))
            if self._app_icon is not None and not self._app_icon.isNull():
                self._history_viewer.setWindowIcon(self._app_icon)
            self._history_viewer.restoreRequested.connect(
                self._on_restore_requested)
            self._history_viewer.reviveRequested.connect(
                self._on_revive_requested)
        return self._history_viewer

    def _sync_history_notes(self) -> None:
        """이력 창이 떠 있으면 메모 목록을 지금 것으로 맞춘다(방금 지워진 메모가
        삭제된 메모 쪽으로 넘어간다)."""
        if self._history_viewer is not None and self._history_viewer.isVisible():
            self._history_viewer.set_notes(list(self._notes.values()))

    def _open_settings(self) -> None:
        """설정 창을 연다. 모달이 아니라 열어 둔 채 메인 창을 옮기고 쓸 수 있다. 창은
        한가할 때 미리 만들어 두어 바로 뜬다(처음 만드는 데 1초 가까이 걸린다)."""
        dlg = self._settings_dialog
        if dlg is not None and dlg.isVisible():
            dlg.raise_()
            dlg.activateWindow()
            return
        if dlg is None:
            dlg = self._build_settings_dialog()
        self._settings_dialog = dlg
        dlg.finished.connect(self._on_settings_closed)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    # ── AI 에이전트 ──

    def _apply_agent_settings(self) -> None:
        """설정의 '에이전트 연결'에 맞춰 통로를 열거나 닫고, 공유 PC 라면 모두가 보는
        메모에 허용하는 범위를 참여한 PC 들에 알린다."""
        from ..agent import install, register
        from ..agent.channel import AgentChannel
        s = self._settings
        if s.agent_enabled:
            if self._agent_channel is None:
                self._agent_channel = AgentChannel(self._agent, self)
            if not self._agent_channel.listen():
                self._status.showMessage(i18n.t("agent.status_no_channel"), 8000)
        elif self._agent_channel is not None:
            self._agent_channel.close()
            self._agent_channel = None
        install.sync_path(bool(s.agent_enabled))
        register.sync(bool(s.agent_enabled and s.agent_register))
        if self._role == "host":
            # 혼자 쓰는 동안에는 모든 메모가 자기 것이다.
            self._client.set_agent_shared(
                "write" if self._solo else s.agent_shared)
        self._invalidate_tray_menu()

    def _apply_notify_settings(self) -> None:
        """내가 만들거나 고친 것을 다른 사람에게 알릴지 공유 PC 에 알린다."""
        self._client.set_notify(bool(self._settings.send_new_note),
                                bool(self._settings.send_note_edit))

    def _on_agent_logged(self, entry: dict) -> None:
        if self._settings.notify_agent:
            self._agent_done.append(entry)
            self._agent_notice_timer.start()

    def _flush_agent_notice(self) -> None:
        """에이전트가 잇달아 바꾼 것을 알림 하나로 알린다. 하나만 바꿨으면 이름을 보인다."""
        done, self._agent_done = self._agent_done, []
        notes = list(dict.fromkeys(e["note"] for e in done if e.get("note")))
        folders = list(dict.fromkeys(
            e["folder"] for e in done if e.get("folder") and not e.get("note")))
        gone = [nid for nid in notes if nid not in self._notes]
        if notes and len(gone) == len(notes) and not folders:
            text = i18n.t("agent.status_trashed", count=len(notes))
        elif len(notes) + len(folders) == 1:
            text = self._agent_notice_text(done[0], notes, folders)
        elif notes and folders:
            text = i18n.t("agent.toast_mixed", count=len(notes) + len(folders))
        elif notes or folders:
            text = i18n.t("agent.toast_notes" if notes else "agent.toast_folders",
                          count=len(notes) + len(folders))
        else:
            return
        self._toasts.show_text(text)

    def _agent_notice_text(self, first: dict, notes: list, folders: list) -> str:
        kind = str(first.get("kind") or "")
        if folders:
            folder = self._folders.get(folders[0])
            if folder is None:
                return i18n.t("agent.status_folder_deleted", name=first.get("title") or "")
            return i18n.t("agent.status_folder_created" if kind == "folder-new"
                          else "agent.status_folder_edited", name=folder.get("name", ""))
        name = self._note_title(self._notes[notes[0]], self._NOTICE_TITLE_MAX)
        return i18n.t({"new": "agent.status_created", "restore": "agent.status_restored",
                       "remind": "agent.status_reminder"}.get(kind, "agent.status_edited"),
                      name=name)

    def _on_agent_paused(self) -> None:
        """에이전트가 짧은 동안 너무 많이 바꿔 멈췄다. 계속하게 할지 묻는다."""
        text = i18n.t("agent.paused")
        toast = self._toasts.show_actions(
            text, "", [(i18n.t("agent.btn_resume"), "resume", True)])
        if toast is None:
            self._status.showMessage(text, 10000)
            return
        toast.action.connect(lambda _key: self._agent.resume())

    def _disconnect_agent(self) -> None:
        """트레이 메뉴의 '에이전트 연결 끊기': 설정을 끄고 통로를 닫는다."""
        self._settings.agent_enabled = False
        self._settings.save()
        self._apply_agent_settings()
        if self._settings_dialog is not None and not self._settings_dialog.isVisible():
            # 미리 만들어 둔 설정 창은 옛 값을 쥐고 있다. 다음에 새로 만든다.
            self._settings_dialog.deleteLater()
            self._settings_dialog = None
        self._status.showMessage(i18n.t("agent.status_off"), 5000)

    def _build_settings_dialog(self) -> SettingsDialog:
        dlg = SettingsDialog(self._settings, role=self._role, parent=self,
                             solo=self._solo)
        dlg.set_agent_state(self._agent)
        dlg.backupNowRequested.connect(self.backupRequested.emit)
        # 아직 저장하지 않은 백업 폴더라도 거기서 찾는다(다른 PC 에서 가져온
        # 백업 폴더를 가리켜 되살리는 경우).
        dlg.restoreRequested.connect(lambda d=dlg: self.open_restore(d.backup_folder()))
        dlg.stickyImportRequested.connect(self.open_sticky_import)
        dlg.updateCheckRequested.connect(self.updateCheckRequested.emit)
        dlg.set_hotkey_probe(lambda text: probe_free(self._global_keys, text))
        return dlg

    def show_update_check(self, state: str) -> None:
        """'업데이트 확인'의 결과를 설정 창의 단추에 보인다(``SettingsDialog.set_update_state``)."""
        if self._settings_dialog is not None:
            self._settings_dialog.set_update_state(state)

    def offer_update(self, version: str, on_open) -> bool:
        """켜 둔 동안 새 버전을 찾았다. 하던 일을 끊지 않게 창 대신 알림으로 알리고, 단추를
        누르면 ``on_open`` 을 부른다. 발표나 전체 화면 중이라 띄우지 않았으면 False."""
        toast = self._toasts.show_actions(
            i18n.t("update.found", version=version), "",
            [(i18n.t("update.toast_btn"), "open", True)])
        if toast is None:
            return False
        toast.action.connect(lambda _key: on_open())
        return True

    def _prebuild_settings_when_idle(self) -> None:
        """사용자가 키보드와 마우스를 2초 넘게 쉬고 있으면 설정 창을 미리 만든다. 아니면
        조금 뒤에 다시 본다(느린 PC 에서 일하는 중에 멈추지 않게)."""
        if self._settings_dialog is not None or self._force_quit:
            return
        if _user_idle_ms() >= 2000:
            self._prebuild_settings()
        else:
            QTimer.singleShot(4000, self._prebuild_settings_when_idle)

    def _prebuild_settings(self) -> None:
        """한가할 때 설정 창을 미리 만들어 둔다(보이지 않는다)."""
        if self._settings_dialog is None and not self._force_quit:
            self._settings_dialog = self._build_settings_dialog()

    def _on_settings_closed(self, _result: int = 0) -> None:
        dlg, self._settings_dialog = self._settings_dialog, None
        if dlg is not None:
            dlg.deleteLater()
        self._apply_tray_visibility()
        self._apply_hotkeys()
        self._apply_window_attach()
        self._apply_agent_settings()
        self._apply_notify_settings()
        for nid in list(self._stickies):
            self._apply_widgets(nid)
        nf.set_animation_speed(self._settings.animation_speed)
        # '붙인 메모를 다른 창 위에'와 접힌 모양은 떠 있는 메모에 바로 반영한다.
        for w in self._stickies.values():
            w.refresh_dock_layer()
            w.refresh_fold_face()
            w.set_attach_modes(self._settings.attach_modes)
            w.set_opacity(self._note_opacity(w.note_id))
            w.set_word_wrap(self._note_wraps(w.note_id))
        # 다음에 열 창을 미리 만든다(방금 바꾼 설정으로).
        QTimer.singleShot(3000, self._prebuild_settings_when_idle)

    def open_copies(self) -> None:
        """끊겨 있다는 안내를 눌렀다. 받아 둔 사본을 열어 본다."""
        self.open_restore()

    def open_restore(self, backup_folder=None) -> None:
        """백업과 이 PC 에 받아 둔 사본을 열어 본다. 빠진 메모를 가져오거나, 메모
        전체를 그 내용으로 되돌린다(공유 PC 는 복원, 참여한 PC 는 그것으로 공유를
        시작한다). 아무것도 없어도 창은 뜬다(파일을 골라 넣을 수 있다)."""
        parent = QApplication.activeModalWidget() or self
        host = self._role != "guest"
        dlg = CopiesDialog(
            self._restore_sources(backup_folder),
            host_notes=dict(self._notes) if self._connected else None,
            can_takeover=not host, can_restore=host,
            nickname=self._client.nickname(), parent=parent)
        dlg.importRequested.connect(self._import_from_copy)
        dlg.takeoverRequested.connect(self.takeoverRequested.emit)
        dlg.restoreRequested.connect(self.restoreRequested.emit)
        dlg.exec()

    def _restore_sources(self, backup_folder=None) -> list:
        """복원 창에 보여 줄 것들. 공유 PC 에서는 백업이 먼저, 참여한 PC 에서는
        받아 둔 사본이 먼저다."""
        folder = backup_folder or self._settings.resolved_backup_dir()
        backups = [backup_source(path) for path in list_backups(folder)]
        backups += [backup_source(path, before_update=True)
                    for path in list_snapshots(config.default_db_path())]
        copies = self._copy_sources()
        return copies + backups if self._role == "guest" else backups + copies

    def _copy_sources(self) -> list:
        """사본 창에 보여 줄 것들. 참여 중인 PC 에서는 이 PC 가 공유 PC 였을 때의
        메모 파일도 넣는다(공유 PC 로 쓰는 동안에는 그 파일이 곧 지금 메모다)."""
        return list_copies(
            config.default_replica_path(),
            host_db=config.default_db_path() if self._role == "guest" else None,
            nickname=self._client.nickname())

    def _import_from_copy(self, notes: list, folders: list) -> None:
        """사본에만 있는 메모를 새 메모로 만든다. 있는 메모는 건드리지 않는다.

        나만 보던 메모(메모 자체가 비공개였거나 비공개 폴더 안에 있던 것)는 새
        메모도 나만 보게 만든다. 공유 PC 에 없는 폴더는 같은 이름으로 만든다."""
        if not notes or not self._require_online():
            return
        me = self._client.nickname()
        by_id = {f.get("id"): f for f in folders}
        folder_map: dict[str, str] = {}
        for note in notes:
            old = note.get("folder_id")
            source = by_id.get(old)
            if not old or old in self._folders or old in folder_map or not source:
                continue
            made = new_id()
            self._client.create_folder(
                source.get("name") or i18n.t("main.folder_new_default_name"),
                source.get("color") or config.DEFAULT_COLOR,
                bool(source.get("private_owner")), folder_id=made)
            folder_map[old] = made
        for note in notes:
            old = note.get("folder_id")
            folder_id = folder_map.get(old) or (old if old in self._folders else None)
            private = bool(note.get("private_owner")) or bool(
                (by_id.get(old) or {}).get("private_owner"))
            seen = self._local.state.notes.get(note.get("id"))
            color = note.get("color") or config.DEFAULT_COLOR
            width = int(note.get("width") or config.DEFAULT_NOTE_WIDTH)
            height = int(note.get("height") or config.DEFAULT_NOTE_HEIGHT)
            self._recreate_queue.append({
                "content": note.get("content") or "", "color": color,
                "width": width, "height": height, "folder_id": folder_id,
                "private": private,
                # 바탕화면에 한꺼번에 쏟아지지 않게, 전에 꺼내 두었던 메모만 그 자리에 띄운다.
                "pos": (seen.x, seen.y) if seen is not None else (120, 120),
                "hidden": seen.hidden if seen is not None else True,
            })
            self._client.create_note(
                color, width, height, folder_id=folder_id,
                private_owner=me if private else None, quiet=True)
        self._status.showMessage(
            i18n.t("copies.imported", count=len(notes)), 6000)

    def open_sticky_import(self, options: dict | None = None) -> None:
        """Windows 스티커 메모의 메모를 골라 새 메모로 가져온다. ``options`` 는 설정의
        '인계'에서 지금 고른 것(없으면 저장해 둔 것)."""
        parent = QApplication.activeModalWidget() or self
        s = self._settings
        chosen = {"recover": s.sticky_recover, "private": s.sticky_private,
                  "folder": s.sticky_folder, "place": s.sticky_place}
        chosen.update(options or {})
        if self._solo:
            chosen["private"] = True
        dlg = StickyImportDialog(imported=set(self._local.state.sticky_imported),
                                 options=chosen, parent=parent)
        dlg.importRequested.connect(self._import_sticky_notes)
        dlg.exec()

    def _import_sticky_notes(self, notes: list, options: dict) -> None:
        """고른 스티커 메모를 새 메모로 만든다. 끊긴 동안 쓴 메모를 올리는 길과 같다:
        만들고 나서 잠금을 받아 내용을 넣는다(``_on_note_created``).

        - 나만 보기(기본): 공유 PC 에 올라가도 동료에게 보이지 않는다.
        - 새 폴더(기본): '스티커 메모' 폴더를 만들어 거기에 넣는다.
        - 자리(기본): 스티커 메모에서 띄워 두던 메모만 그 자리에 띄운다. 닫아 둔 메모와
          되살린 메모는 숨겨 둔다(목록에서 연다). 끄면 모두 숨겨 둔다."""
        if not notes or not self._require_online():
            return
        me = self._client.nickname()
        private = bool(options.get("private", True))
        place = bool(options.get("place", True))
        folder_id = None
        if options.get("folder", True):
            folder_id = new_id()
            self._client.create_folder(i18n.t("sticky.folder_name"), config.DEFAULT_COLOR,
                                       private, folder_id=folder_id)
        default_pt = int(self._settings.default_font_size or 11)
        now = int(time.time() * 1000)
        step = 0
        for note in notes:
            width, height = note_size(note)
            spot = note_position(note, (width, height)) if place else None
            if spot is None:
                # 자리를 모르면 계단식으로 둔다(숨겨 두는 메모는 열 때 이 자리에 뜬다).
                offset = 120 + 28 * (step % 10)
                spot_xy = (offset, offset)
                step += 1
            else:
                spot_xy = (spot.x(), spot.y())
            self._recreate_queue.append({
                "content": note_html(note, default_pt), "color": note.color,
                "width": width, "height": height, "folder_id": folder_id,
                "private": private, "pos": spot_xy,
                "hidden": not place or note.hidden or note.deleted,
            })
            self._client.create_note(
                note.color, width, height, folder_id=folder_id,
                private_owner=me if private else None, quiet=True)
            self._local.state.sticky_imported[note.key] = now
        self._local.save()
        self._status.showMessage(i18n.t("copies.imported", count=len(notes)), 6000)

    def _open_sessions(self) -> None:
        if self._sessions_dialog is None:
            self._sessions_dialog = SessionsDialog(self)
            self._sessions_dialog.deviceAnswered.connect(self._client.answer_device)
        self._refresh_sessions_dialog()
        self._sessions_dialog.show()
        self._sessions_dialog.raise_()
        self._sessions_dialog.activateWindow()

    def _refresh_sessions_dialog(self) -> None:
        if self._sessions_dialog is None:
            return
        ls = self._local.state
        if self._role == "host":
            # 호스트도 게스트와 같은 '주소:포트' 포맷을 보도록 본 PC 의 LAN 주소를 쓴다.
            peer_address = f"{_local_lan_ip()}:{ls.last_host_port}"
        else:
            peer_address = f"{ls.last_host_ip}:{ls.last_host_port}"
        self._sessions_dialog.refresh(
            host=self._host_nickname,
            online=set(self._users),
            my_nickname=self._client.nickname(),
            my_role=self._role,
            records=ls.users,
            connected=self._connected,
            heartbeat_ms=self._heartbeat_ms,
            peer_address=peer_address,
            locked=self._locked and self._connected,
            waiting=self._waiting_pcs if self._connected else [],
        )

    # ── 같은 이름으로 들어온 다른 PC ──

    def _take_device_state(self, state) -> None:
        """welcome 의 device. 이 값이 없는 공유 PC(옛 버전)는 이름만 본다."""
        state = state if isinstance(state, dict) else {}
        before, self._pc_trusted = self._pc_trusted, state.get("trusted") is not False
        self._on_devices_waiting(clean_devices(state.get("waiting")))
        if self._pc_trusted and not before:
            self._show_notification(i18n.t("device.trusted"))

    def _on_devices_waiting(self, waiting: list) -> None:
        self._waiting_pcs = list(waiting)
        asking = {(w["name"], w["device"]) for w in waiting if w["state"] == "waiting"}
        for key, shown in list(self._pc_toasts.items()):
            if key not in asking:
                shown.dismiss()             # 다른 곳에서 답했다
        self._asked_pcs &= asking
        self._ask_about_pcs()
        self._refresh_sessions_dialog()

    def _ask_about_pcs(self) -> None:
        """새로 기다리는 PC 를 알림으로 묻는다. 전체 화면 중이면 다음 때에 다시 묻는다
        (참가자 창에는 늘 있다)."""
        for w in self._waiting_pcs:
            key = (w["name"], w["device"])
            if w["state"] != "waiting" or key in self._asked_pcs:
                continue
            shown = self._toasts.show_actions(
                i18n.t("device.new_title", name=w["name"]),
                i18n.t("device.new_sub", pc=pc_label(w)),
                [(i18n.t("device.allow"), "allow", True),
                 (i18n.t("device.refuse"), "refuse", False)])
            if shown is None:
                return
            self._asked_pcs.add(key)
            self._pc_toasts[key] = shown
            shown.closed.connect(lambda k=key: self._pc_toasts.pop(k, None))
            shown.action.connect(
                lambda act, k=key: self._client.answer_device(*k, act == "allow"))

    def _on_connection_changed(self, connected: bool) -> None:
        self._connected = connected
        if connected:
            self._gate, self._gate_info = "", {}
            self._fail_streak = 0
        else:
            self._fail_streak += 1
        if connected:
            self._was_connected = True
            self._connect_failures = 0
            # '연결 끊김' 안내가 아직 떠 있으면 걷는다.
            self._status.clearMessage()
        elif self._was_connected:
            self._status.showMessage(i18n.t("main.status_disconnected"), 6000)
        else:
            self._connect_failures += 1
        if not connected:
            self._agent.on_lost()
        # 끊긴 동안에는 메모에 '오프라인'을 적고, 위젯은 넣거나 고치지 못하게 한다.
        for w in self._stickies.values():
            w.set_offline(not connected)
            self._apply_widget_env(w)
        if not connected:
            self._hold_widget_ops()
            self._enter_offline()
            self._find_host_again()
        self._refresh_status_text()
        self._refresh_count()
        self._refresh_sessions_dialog()
        self._refresh_replica_banner()

    # ── 비밀번호가 걸린 공유 ──

    def _on_password_required(self, info: dict) -> None:
        self._gate_info = dict(info or {})
        self._hold_at_gate("password")

    def _on_password_accepted(self, auth: dict) -> None:
        # 다음부터 묻지 않게 열쇠를 적어 둔다(비밀번호 글자는 적지 않는다).
        self._local.state.share_auth = dict(auth)
        self._local.save()

    def _hold_at_gate(self, gate: str) -> None:
        self._gate = gate
        self._refresh_status_text()
        self._refresh_replica_banner()
        self._gate_timer.start(0)

    def _open_gate_when_free(self) -> None:
        """스스로 묻는 경우. 전체 화면으로 발표하는 중이면 창을 띄우지 않고
        기다린다(목록 위의 알림은 그대로 있다)."""
        if (not self._gate or self._gate_asking or self._connected
                or self._force_quit):
            return
        if toast.user_is_busy():
            self._gate_timer.start(DRAFTS_BUSY_RETRY_MS)
            return
        self._open_gate()

    def _open_gate(self) -> None:
        """들어가지 못하고 기다리는 까닭을 사용자와 푼다."""
        if self._gate_asking or not self._gate:
            return
        self._gate_asking = True
        try:
            if self._gate == "password":
                info, self._gate_info = self._gate_info, {}
                text = self._ask_password(bool(info.get("wrong")),
                                          int(info.get("wait") or 0))
                if text:
                    self._client.submit_password(text)
                else:
                    self._client.pause()        # 알림 줄에서 다시 넣을 수 있다
            elif self._gate == "open":
                if confirm.ask(self, i18n.t("auth.window_title"),
                               i18n.t("auth.open_body"),
                               action=i18n.t("auth.btn_connect")):
                    self._local.state.share_auth = None
                    self._local.save()
                    self._client.set_auth(None)
                    self._gate = ""
                    self._client.resume()
            else:
                confirm.notify(self, i18n.t("auth.window_title"),
                               i18n.t("auth.unverified_body"))
        finally:
            self._gate_asking = False
        self._refresh_status_text()
        self._refresh_replica_banner()

    def _ask_password(self, wrong: bool, wait: int) -> str | None:
        return password_dialog.ask(self, wrong=wrong, wait=wait)

    # ── 공유 PC 다시 찾기 ──

    def _find_host_again(self) -> None:
        """붙던 공유 PC 에 거듭 붙지 못하면 내부망에서 찾아본다. 주소가 바뀌었거나
        다른 PC 가 공유를 이어받았을 수 있다."""
        if (self._role != "guest" or self._connected or self._gate
                or not self._host_id or self._fail_streak < FIND_AFTER_FAILS):
            return
        now = time.monotonic()
        if self._last_search and now - self._last_search < FIND_EVERY_SECONDS:
            return
        self._last_search = now
        if self._finder is None:
            self._finder = Searcher(parent=self)
            self._finder.finished.connect(self._on_hosts_found)
        self._finder.search()

    def _on_hosts_found(self, found: list) -> None:
        if self._connected or self._gate or self._force_quit:
            return
        current = self._client.address()
        known = bool(self._local.state.share_auth)
        for item in found:
            where = (item["address"], item["port"])
            if where == current or where in self._passed_hosts:
                continue
            if item["host_id"] == self._host_id:
                if item["locked"] and known and item.get("bound"):
                    # 비밀번호로 서로를 확인할 수 있다. 붙어 봐서 맞으면 옮기고,
                    # 아니면 묻지 않고 돌아온다. 같은 곳을 거듭 찔러 보지는 않는다.
                    self._passed_hosts.add(where)
                    self._client.follow(*where)
                    return
                body = i18n.t("discover.moved_body")
            elif item["took_over_from"] == self._host_id:
                body = i18n.t("discover.took_over_body", host=item["host"])
            else:
                continue                    # 내가 붙던 공유와 상관없는 PC 다
            # 확인할 방법이 없다(답은 누구나 꾸밀 수 있다). 사용자가 정한다.
            if toast.user_is_busy():
                return                      # 다음에 찾았을 때 묻는다
            self._passed_hosts.add(where)
            if confirm.ask(self, i18n.t("discover.title"), body,
                           detail=item["address"],
                           action=i18n.t("auth.btn_connect")):
                self._on_followed(*where, quiet=True)
                self._client.set_address(*where)
            return

    def _on_followed(self, host: str, port: int, quiet: bool = False) -> None:
        """붙을 공유 PC 의 주소가 바뀌었다. 다음에 켤 때도 그 주소로 붙는다."""
        self._local.state.last_host_ip = host
        self._local.state.last_host_port = int(port)
        self._local.save()
        if not quiet:
            self._show_notification(i18n.t("discover.followed"))

    def _host_unreachable(self) -> bool:
        """게스트가 호스트에 한 번도 붙지 못하고 거듭 실패하는 중인가."""
        return (self._role == "guest" and not self._connected
                and not self._was_connected and self._connect_failures >= 2)

    @staticmethod
    def _translate_error(message: str) -> str:
        """호스트가 보내는 영어 오류를 화면 언어로 바꾼다. 모르는 것은 그대로."""
        text = (message or "").strip()
        if text.startswith("note locked by "):
            return i18n.t("error.locked", holder=text[len("note locked by "):])
        if text.startswith("update rejected"):
            return i18n.t("error.conflict")
        if text == "nickname not allowed":
            return i18n.t("error.nickname")
        if text == "notice":
            return i18n.t("error.notice")
        if text == "device not confirmed":
            return i18n.t("error.device_unknown")
        if text == "not allowed":
            return i18n.t("error.not_allowed")
        if text.startswith("agent not allowed"):
            return i18n.t("error.agent_not_allowed")
        if text.startswith("cannot move into another user's private folder"):
            return i18n.t("error.private_folder")
        return i18n.t("main.status_error", message=text)

    def _on_error(self, message: str) -> None:
        text = (message or "").strip()
        if text.startswith("note locked by ") and self._pending_deletes:
            # 지우려던 메모를 그 사이 다른 사람이 편집하기 시작했다.
            self._pending_deletes.clear()
            self._tell_locked(text[len("note locked by "):])
            return
        if text.startswith("update rejected") and self._resend_rejected():
            return
        # 상태줄 구석의 작은 글자만으로는 놓친다. 알림으로도 띄운다.
        self._show_notification(self._translate_error(message), True)

    def _resend_rejected(self) -> bool:
        """공유 PC 가 저장을 받지 않았다. 폴더나 공개 범위만 바뀐 것이면 그대로 다시 보내고
        True. 다른 사람이 글을 고쳤으면 덮어쓰지 않고 새 메모로 남긴다.

        거절에는 어느 메모인지 적혀 있지 않으므로, 보낸 글의 답을 기다리는 사이에 판
        번호가 앞서간 메모를 찾는다."""
        handled = False
        for note_id, w in list(self._stickies.items()):
            if w.unsent_agent():
                continue                    # 에이전트 쪽이 답을 기다리다 정리한다
            rejected = w.save_rejected()
            if rejected is None:
                continue
            text, same = rejected
            if same:
                handled = True
                if text is not None:
                    self._pending_resend[note_id] = text
                    self._client.acquire_lock(note_id)
            else:
                w.drop_unsent()
                self._keep_as_new_note(
                    text, private=self._note_is_private(self._notes.get(note_id)))
        return handled

    def _locked_by_other(self, note_id: str) -> str:
        """다른 사람이 편집 중이면 그 사람의 닉네임, 아니면 빈 문자열."""
        holder = self._locks.get(note_id) or ""
        return holder if holder != self._client.nickname() else ""

    def _move_blocked_by(self, note_id: str, folder_id) -> str:
        """이 폴더로 옮기면 보는 사람이 달라지는데 다른 사람이 편집 중이면 그
        사람의 닉네임. 옮겨도 되면 빈 문자열."""
        holder = self._locked_by_other(note_id)
        note = self._notes.get(note_id)
        if not holder or note is None or note.get("private_owner"):
            return ""

        def owner(fid):
            return (self._folders.get(fid or "") or {}).get("private_owner") or None

        return holder if owner(note.get("folder_id")) != owner(folder_id) else ""

    def _tell_locked(self, holder: str) -> None:
        confirm.notify(
            self, i18n.t("main.msg_delete_locked_title"),
            i18n.t("main.msg_delete_locked_body",
                   holder=holder or i18n.t("main.other_user")))

    def _on_welcomed(self, data: dict) -> None:
        self._users = list(data.get("users", []))
        self._host_nickname = data.get("host", "") or self._host_nickname
        self._host_id = str(data.get("host_id") or "") or self._host_id
        self._locked = data.get("locked") is True
        days = data.get("trash_days")
        self._trash_days = days if isinstance(days, int) and days > 0 else 0
        self._agent.on_welcome(data)
        self._take_device_state(data.get("device"))
        self._heartbeat_ms = int(data.get("heartbeat_ms", 0)) or self._heartbeat_ms
        # 호스트가 보낸 것으로 바꾼다. 사본을 보여 주던 중이었으면 여기서 끝난다.
        self._replica_shown = False
        self._refresh_replica_banner()
        # 끊긴 동안 이 PC 에서만 고치던 글은 지금 것까지 적어 둔다(아래에서 묻는다).
        self._flush_offline_edits()
        self._kept_since_welcome.clear()
        # 끊긴 동안 쓰던 글은 아래에서 메모 창을 새로 만들면 사라진다. 먼저 챙긴다.
        unsent = {nid: text for nid, w in self._stickies.items()
                  if (text := w.unsent_edit())}
        seen_versions = {nid: self._stickies[nid].unsent_base_version()
                         for nid in unsent}
        # 나만 보던 메모의 글은 되살릴 때도 나만 보게 한다. 폴더가 바뀌기 전에 적어 둔다.
        was_private = {nid: self._note_is_private(self._notes.get(nid))
                       for nid in unsent}
        by_agents = {nid: name for nid in unsent
                     if (name := self._stickies[nid].unsent_agent())}
        # 접속 시점에 이미 명단에 있던 참가자의 세션 시작 시각은 알 수 없으므로
        # 본인만 지금으로 찍고 나머지는 0 으로 둔다(이후 join 은 user_joined 가 채운다).
        me = self._client.nickname()
        for nick in self._users:
            self._local.state.touch_user_in_session(nick, is_self=(nick == me))
        self._take_shared_reminders(data)
        self._take_notices(data)
        self._take_widgets(data)
        self._local.save()
        self._refresh_sessions_dialog()
        self._refresh_status_text()
        self._load_snapshot(data.get("notes") or [], data.get("folders") or [],
                            dict(data.get("locks", {})), offline=False)
        self._resend_widget_ops()
        self._recover_unsent(unsent, seen_versions, was_private, by_agents)
        self._settle_drafts(set(unsent))
        self._refresh_notices()
        self._agent.on_reloaded(set(self._resend_agents))
        self._show_waiting_mentions(data.get("mentions"))

    def _load_snapshot(self, notes: list, folders: list, locks: dict, *,
                       offline: bool) -> None:
        """메모와 폴더를 받은 것으로 통째로 바꿔 화면을 새로 짠다.

        호스트가 보낸 첫 상태(welcome)에도, 이 PC 에 남겨 둔 사본을 보여 줄
        때에도 쓴다. welcome 마다 처음부터 다시 짜므로 재연결도 깔끔하다."""
        self._folders = {f["id"]: f for f in folders}
        if (self._current_folder not in (FOLDER_ALL, FOLDER_NONE)
                and self._current_folder not in self._folders):
            self._current_folder = FOLDER_ALL
        self._refresh_folder_chip()
        self._refresh_card_folder_context()
        # 아래에서 기존 메모를 닫기 전에 teardown 으로 표시한다. 그러지 않으면
        # closeEvent 의 hideRequested 가 local_state 를 hidden=True 로 바꿔, 재구성된
        # 메모가 전부 숨겨진 채 시작된다(짧은 단절 후 재접속이나 재시작 시 관측).
        for w in self._stickies.values():
            w._teardown = True
        for w in list(self._stickies.values()):
            w.close()
            w.deleteLater()
        self._stickies.clear()
        for c in list(self._cards.values()):
            c.setParent(None)
            c.deleteLater()
        self._cards.clear()
        self._notes.clear()
        self._locks = locks
        self._edit_handled.clear()
        sorted_notes = sorted(
            notes,
            key=lambda n: n.get("updated_at", 0),
            reverse=True,
        )
        self._hide_notes_new_to_this_pc(sorted_notes, received=not offline)
        for note in sorted_notes:
            self._notes[note["id"]] = note
            self._append_card(note)
        if self._settings.notes_sort != NOTES_SORT_UPDATED:
            self._apply_sort()
        self._apply_search_filter()
        for note in sorted_notes:
            try:
                self._ensure_sticky(note)
            except Exception:  # noqa: BLE001
                # 그리지 못하는 메모 하나 때문에 나머지 메모가 열리지 않으면 안 된다.
                traceback.print_exc()
                continue
            if offline:
                # 사본이다. 호스트에 닿을 때까지는 읽기만 한다.
                self._stickies[note["id"]].set_offline(True)
        self._refresh_folder_icons()
        # 아이콘으로 접힌 메모와 폴더 아이콘을 바탕화면 아이콘의 칸에 맞춘다
        # (앱이 꺼져 있는 동안 바탕화면 아이콘의 크기가 바뀌었을 수 있다).
        self._icons_loaded = True
        self._align_icons()
        # 꺼져 있던 동안 지난 알림과 체크 해제 예약을 곧 처리한다.
        self._schedule_timer.start(1500)

    def _hide_notes_new_to_this_pc(self, notes: list, *,
                                   received: bool) -> None:
        """이 PC 가 처음 받는 남의 메모는 숨김으로 둔다.

        붙어 있을 때 남이 만든 메모는 숨김으로 들어온다(_on_note_created). 꺼져
        있거나 끊긴 동안 만들어진 메모도 같게 다룬다. 그러지 않으면 다시 붙었을
        때 그 메모들이 바탕화면의 같은 자리에 한꺼번에 뜬다.

        ``received`` 는 공유 PC 가 방금 보낸 것인가(사본을 보여 줄 때는 거짓)."""
        state = self._local.state
        if not state.hides_new:
            # 이 규칙이 없던 버전에서 올라온 PC 다. 그 버전은 받은 메모를 모두
            # 띄웠고 자리 기록을 뒤늦게 적었으므로, 기록이 없는 메모도 바탕화면에
            # 떠 있었을 수 있다. 지금 받은 것은 모두 본 것으로 적고 다음부터 가린다.
            if received:
                for note in notes:
                    state.get_note_state(note["id"])
                state.hides_new = True
                self._local.save()
            return
        me = self._client.nickname()
        known = state.notes
        fresh = [n["id"] for n in notes
                 if n["id"] not in known and n.get("created_by") != me]
        for note_id in fresh:
            state.get_note_state(note_id).hidden = True
        if fresh:
            self._local.save()

    def _show_replica(self) -> None:
        """호스트에 붙기 전에 이 PC 의 사본을 먼저 보여 준다(읽기 전용).

        호스트가 꺼져 있어도 메모를 볼 수 있다. 붙으면 호스트가 보낸 것으로
        바뀐다. 다른 닉네임으로 받은 사본은 보여 주지 않는다(그 사람의 '나만
        보기' 메모가 들어 있다). 공유 PC 를 바꾼 직후에는 지금 사본이 다른 공유
        PC 의 것이므로, 붙으려는 주소에서 받아 둔 사본을 찾아 보여 준다."""
        if self._replica is None or self._role != "guest":
            return
        ls = self._local.state
        try:
            path = copy_to_show(self._replica.path,
                                f"{ls.last_host_ip}:{ls.last_host_port}",
                                self._client.nickname())
            if path is None:
                return
            if path == self._replica.path:
                meta = self._replica.meta()
                notes, folders = self._replica.load()
            else:
                notes, folders, meta = read_copy(path)
        except Exception:
            return
        self._host_id = str(meta.get("host_id") or "")
        if not notes:
            return
        try:
            self._replica_synced_at = int(meta.get("synced_at") or 0)
        except ValueError:
            self._replica_synced_at = 0
        self._replica_shown = True
        self._load_snapshot(notes, folders, {}, offline=True)
        self._refresh_replica_banner()

    def _refresh_replica_banner(self) -> None:
        """목록 위 알림 줄을 지금 상황에 맞춘다."""
        showing_copy = self._replica_shown and not self._connected
        waiting = len(self._pending_drafts()) if self._connected else 0
        if self._gate and not self._connected:
            # 공유 PC 에 닿았는데 들어가지 못했다. 할 일이 있는 쪽을 먼저 알린다.
            self._notice_mode = "gate"
            if self._gate == "password":
                text = i18n.t("auth.notice_password")
                button = i18n.t("auth.notice_password_btn")
            elif self._gate == "open":
                text = i18n.t("auth.notice_open")
                button = i18n.t("auth.btn_connect")
            else:
                text = i18n.t("auth.notice_unverified")
                button = i18n.t("auth.notice_retry")
            self._replica_text.setText(text)
            self._copies_btn.setText(button)
            color = theme.COLOR_STATE_WAIT
        elif showing_copy:
            self._notice_mode = "copy"
            self._replica_text.setText(i18n.t(
                "main.replica_banner",
                when=fmt_relative(self._replica_synced_at)))
            self._copies_btn.setText(i18n.t("main.replica_banner_btn"))
            # 상태줄의 연결 표시와 같은 색을 쓴다(접속 중이면 주황, 끊겼으면 빨강).
            color = _ConnectionBadge._COLORS.get(
                self._conn_badge.state(), theme.COLOR_STATE_WAIT)
        elif waiting:
            self._notice_mode = "drafts"
            self._replica_text.setText(i18n.t("drafts.notice", count=waiting))
            self._copies_btn.setText(i18n.t("drafts.notice_btn"))
            color = theme.COLOR_STATE_WAIT
        elif not self._pc_trusted and self._connected:
            self._notice_mode = "device"
            self._replica_text.setText(i18n.t("device.notice"))
            self._copies_btn.setText(i18n.t("device.notice_btn"))
            color = theme.COLOR_STATE_WAIT
        else:
            self._notice_mode = ""
            color = theme.COLOR_STATE_OFF
        self._notice_dot.setStyleSheet(
            f"background: {color}; border-radius: 3px; border: none;")
        self._replica_banner.setVisible(bool(self._notice_mode))
        self._scroll.parentWidget().layout().setSpacing(0)

    def _on_notice_action(self) -> None:
        mode = getattr(self, "_notice_mode", "")
        if mode == "drafts":
            self._drafts_postponed = False
            self._ask_about_drafts()
        elif mode == "device":
            confirm.notify(self, i18n.t("device.how_title"), i18n.t(
                "device.how_body", name=self._client.nickname(),
                pc=device_id.clean_pc_name(platform.node())))
        elif mode == "gate":
            if self._gate in ("password", "open"):
                self._open_gate()
            else:
                self._gate = ""
                self._client.resume()
                self._refresh_status_text()
                self._refresh_replica_banner()
        else:
            self.open_copies()

    # ── 끊긴 동안 쓴 메모 ──

    def _address(self) -> str:
        """붙으려는 공유 PC 의 주소. 끊긴 동안 쓴 글에 함께 적어 둔다."""
        ls = self._local.state
        return f"{ls.last_host_ip}:{ls.last_host_port}"

    def _can_work_offline(self) -> bool:
        """공유 PC 없이 이 PC 에서만 메모를 만들고 고칠 수 있는 때인가."""
        return self._drafts is not None and not self._connected

    def _is_local_note(self, note_id: str) -> bool:
        return (self._notes.get(note_id) or {}).get(LOCAL_MARK) == KIND_NEW

    @staticmethod
    def _blank(content: str) -> bool:
        return (not html_to_plain(content or "").replace("\ufffc", "").strip()
                and "<img" not in (content or "").lower())

    def _pending_drafts(self) -> list[Draft]:
        """내가 끊긴 동안 쓴 것들(올리는 중인 것은 뺀다)."""
        if self._drafts is None:
            return []
        try:
            found = self._drafts.pending(self._client.nickname())
        except Exception:
            return []
        found = [d for d in found if d.key not in self._drafts_in_flight]
        if self._connected and not self._pc_trusted:
            # '나만 보기' 메모를 아직 받지 못하는 PC 다. 지금 올리면 거절되고, 원래 메모가
            # 없어진 것으로 잘못 본다. 허용된 뒤에 묻는다.
            found = [d for d in found if d.kind == KIND_EDIT and d.base_id in self._notes]
        return found

    def _create_offline_note(self, color: str, folder_id: str | None) -> None:
        me = self._client.nickname()
        now = int(time.time() * 1000)
        # 원래 메모에 넣지 못해 새 메모로 남기려던 글이 있으면 그 글을 담는다.
        content = self._orphan_texts.pop(0) if self._orphan_texts else ""
        note = {
            "id": new_id(), "content": content, "color": color,
            "width": config.DEFAULT_NOTE_WIDTH,
            "height": config.DEFAULT_NOTE_HEIGHT,
            "created_by": me, "created_at": now,
            "updated_by": me, "updated_at": now, "version": 1, "deleted": 0,
            "folder_id": folder_id if folder_id in self._folders else None,
            # 올릴 때 나만 보기로 들어간다. 그때까지도 그렇게 보여 준다.
            "private_owner": me, LOCAL_MARK: KIND_NEW,
        }
        self._drafts.save_new(self._storable(note), address=self._address(),
                              nickname=me, widgets=self._widgets_in(content))
        self._on_note_created(note)
        w = self._stickies.get(note["id"])
        if w is not None:
            w.set_offline(True)

    @staticmethod
    def _storable(note: dict) -> dict:
        return {k: v for k, v in note.items() if k != LOCAL_MARK}

    def _save_offline(self, note_id: str, content: str, color: str,
                      w: int, h: int) -> None:
        """끊긴 동안 고친 글을 이 PC 에 적어 둔다."""
        note = self._notes.get(note_id)
        if note is None or self._drafts is None:
            return
        me = self._client.nickname()
        changed = dict(note, content=content, color=color, width=w, height=h,
                       updated_by=me, updated_at=int(time.time() * 1000))
        if note.get(LOCAL_MARK) == KIND_NEW:
            changed["version"] = int(note.get("version") or 1) + 1
            self._drafts.save_new(self._storable(changed),
                                  address=self._address(), nickname=me,
                                  widgets=self._widgets_in(content))
            self._on_note_updated(changed)
            return
        # 사본의 메모다. 연결돼 있을 때 쓰기 시작한 글은 메모 창이 '보내지 못한
        # 글'로 쥐고 있다가 다시 붙으면 제자리에 넣는다. 여기에는 앱을 껐다
        # 켜도 남도록 적어만 둔다.
        started_online = note_id not in self._offline_edit_ids
        if started_online:
            self._set_aside_older_draft(note_id, content)
        self._drafts.save_edit(
            note_id, self._storable(changed),
            base_version=int(note.get("version") or 0),
            started_online=started_online,
            address=self._address(), nickname=me, widgets=self._widgets_in(content))
        if started_online:
            return
        changed[LOCAL_MARK] = KIND_EDIT
        self._on_note_updated(changed)

    def _set_aside_older_draft(self, note_id: str, content: str) -> None:
        """이 메모를 고쳐 적어 둔 글이 전부터 있으면 새 메모로 돌려 둔다.

        다시 붙었을 때 보류한 글이다. 그 뒤 붙어 있는 동안 쓰기 시작한 글은
        공유 PC 의 글에서 시작한 다른 글이라, 같은 자리에 적으면 먼저 쓴 글이
        묻지도 않고 사라진다. 올리면 어차피 새 메모가 될 글이므로 지금 그렇게
        적어 둔다."""
        if self._drafts is None or note_id in self._kept_since_welcome:
            return
        self._kept_since_welcome.add(note_id)
        if note_id in self._draft_uploads:
            return                          # 제자리에 넣는 중인 같은 줄기의 글이다
        me = self._client.nickname()
        earlier = self._drafts.get_edit(note_id, me)
        if (earlier is None or earlier.content == content
                or self._blank(earlier.content)):
            return
        self._drafts.remove(earlier.key)
        self._drafts.save_new(dict(earlier.note, id=new_id(), private_owner=me),
                              address=self._address(), nickname=me,
                              widgets=earlier.widgets)
        # 끊긴 동안이면 바탕화면과 목록에도 따로 보인다(붙어 있으면 아무 일 없다).
        QTimer.singleShot(0, self._show_drafts)

    def _keep_text_in_flight(self, *, quitting: bool = True) -> None:
        """메모 창만 쥐고 있는 글을 이 PC 에도 적어 둔다. 끊겼을 때와 프로그램을 끝낼 때 부른다.

        답을 받지 못했으므로 그 글이 공유 PC 에 닿았는지 알 수 없다(막 끊긴 연결은 보낸
        것처럼 보인다). 닿았으면 다음에 붙을 때 같은 글이라 조용히 지워지고, 닿지 못했으면
        그때 제자리에 넣는다. 끊겼을 때는 보낸 글만 적는다: 쓰는 중인 글은 사용자가 도로
        지울 수 있고, 멈추거나 마치면 _save_offline 이 적는다."""
        if self._drafts is None or self._role != "guest":
            return
        me = self._client.nickname()
        try:
            for note_id, w in list(self._stickies.items()):
                note = self._notes.get(note_id)
                if (note is None or note_id in self._offline_edit_ids
                        or note.get(LOCAL_MARK)):
                    continue
                text = w.unsent_edit() if quitting else w.sent_text()
                if text is None:
                    continue
                self._set_aside_older_draft(note_id, text)
                self._drafts.save_edit(
                    note_id, self._storable(dict(note, content=text)),
                    base_version=w.unsent_base_version(), started_online=True,
                    address=self._address(), nickname=me,
                    widgets=self._widgets_in(text), agent=w.unsent_agent())
            if quitting:
                self._keep_unanswered_text()
        except Exception:
            pass                            # 적지 못해도 끝내거나 다시 붙는 일은 이어진다

    def _delete_local_note(self, note_id: str) -> None:
        """끊긴 동안 만든 메모를 지운다. 공유 PC 에 없는 메모라 이 PC 에서만 지운다."""
        note = self._notes.get(note_id)
        if note is None:
            return
        if not confirm.ask(
                self, i18n.t("main.msg_delete_confirm_title"),
                i18n.t("main.msg_delete_confirm_body",
                       title=self._note_title(note, 30)),
                detail=i18n.t("drafts.delete_detail"),
                action=i18n.t("common.btn_delete"), danger=True):
            return
        if self._drafts is not None:
            self._drafts.remove(note_id)
        self._offline_edit_ids.discard(note_id)
        # 내가 지우는 것이다. 쓰던 글을 새 메모로 남기지 않는다.
        self._discarding.add(note_id)
        try:
            self._on_note_deleted(note_id)
        finally:
            self._discarding.discard(note_id)

    def _enter_offline(self) -> None:
        """공유 PC 와 끊겼다(또는 아직 붙지 못했다)."""
        me = self._client.nickname()
        # 누가 편집 중이었는지는 이제 알 수 없다. 남의 잠금 표시를 걷어, 끊긴
        # 동안에도 메모를 고칠 수 있게 한다.
        self._locks = {nid: who for nid, who in self._locks.items() if who == me}
        for w in self._stickies.values():
            if w.is_locked_by_other():
                w.set_lock_holder(None)
        self._keep_text_in_flight(quitting=False)
        # 보내 놓고 답을 받지 못한 일은 잊는다. 다시 붙었을 때 엉뚱한 메모와
        # 짝지어지지 않게 한다. 올리던 글은 적어 둔 채이므로 다시 묻게 된다.
        self._keep_unanswered_text()
        self._recreate_queue.clear()
        self._link_note_queue.clear()
        self._clip_note_queue.clear()
        self._pending_restore.clear()
        self._draft_uploads.clear()
        self._drafts_in_flight.clear()
        if (self._role == "guest" and self._was_connected and self._notes
                and not self._replica_shown):
            # 지금 보이는 것은 끊기기 직전에 받은 내용이다. 앱을 켤 때 사본을
            # 보여 주는 것과 같게 목록 위에 알린다.
            self._replica_shown = True
            self._replica_synced_at = int(time.time() * 1000)
        self._show_drafts()

    def _keep_unanswered_text(self) -> None:
        """잠금을 청해 놓고 넣지 못한 글과, 새 메모에 담으려던 글을 챙긴다.

        그대로 두면 다시 붙은 뒤 그 메모를 편집하려고 누르는 순간 옛 글이
        들어가거나, 다음에 만드는 아무 메모에 담긴다. 이 PC 에 적어 두었다가
        다시 붙었을 때 다룬다(적어 둘 곳이 없으면 새 메모에 담을 글로 남긴다)."""
        me = self._client.nickname()
        pending, self._pending_resend = self._pending_resend, {}
        agents, self._resend_agents = self._resend_agents, {}
        for note_id, text in pending.items():
            if note_id in self._draft_uploads:
                continue                    # 올리던 글이다. 적어 둔 것이 그대로 있다
            note = self._notes.get(note_id)
            if self._drafts is None or note is None:
                self._orphan_texts.append(text)
                continue
            self._set_aside_older_draft(note_id, text)
            self._drafts.save_edit(
                note_id, self._storable(dict(note, content=text)),
                base_version=int(note.get("version") or 0), started_online=True,
                address=self._address(), nickname=me,
                widgets=self._widgets_in(text), agent=agents.get(note_id, ""))
        if self._drafts is None:
            return
        orphans, self._orphan_texts = self._orphan_texts, []
        for text in orphans:
            self._draft_text(text)

    def _draft_text(self, text: str) -> None:
        """갈 곳이 없는 글을 이 PC 에 새 메모로 적어 둔다(올릴지는 나중에 묻는다)."""
        me = self._client.nickname()
        now = int(time.time() * 1000)
        self._drafts.save_new({
            "id": new_id(), "content": text,
            "color": self._settings.default_note_color or config.DEFAULT_COLOR,
            "width": config.DEFAULT_NOTE_WIDTH,
            "height": config.DEFAULT_NOTE_HEIGHT,
            "created_by": me, "created_at": now, "updated_by": me,
            "updated_at": now, "version": 1, "deleted": 0,
            "folder_id": None, "private_owner": me,
        }, address=self._address(), nickname=me, widgets=self._widgets_in(text))

    def _show_drafts(self) -> None:
        """끊긴 동안 쓴 메모를 목록과 바탕화면에 올려 둔다(붙어 있지 않을 때만)."""
        if not self._can_work_offline():
            return
        me = self._client.nickname()
        shown = False
        for d in self._pending_drafts():
            if d.kind == KIND_NEW:
                if d.key in self._notes:
                    continue
                note = dict(d.note, id=d.key)
                note[LOCAL_MARK] = KIND_NEW
            else:
                base = self._notes.get(d.base_id)
                if (base is None and d.started_online
                        and not (self._replica_shown or self._was_connected)):
                    # 받아 둔 메모를 아직 하나도 보이지 못했다. 원래 메모가 없는
                    # 것이 아니라 모르는 것이다. 붙어 있을 때 쓰던 글이므로 붙은
                    # 뒤에 제자리에 넣을 수 있는지 본다.
                    continue
                if base is None:
                    # 원래 메모가 사본에 없다. 끊긴 동안 만든 메모로 다룬다.
                    note = dict(d.note, id=new_id(), private_owner=me)
                    self._drafts.remove(d.key)
                    self._drafts.save_new(note, address=self._address(), nickname=me,
                                          widgets=d.widgets)
                    note[LOCAL_MARK] = KIND_NEW
                else:
                    held = self._stickies.get(d.base_id)
                    if held is not None and held.unsent_edit() is not None:
                        continue        # 메모 창이 그 글을 쥐고 있다
                    if (base.get(LOCAL_MARK) == KIND_EDIT
                            and (base.get("content") or "") == d.content):
                        continue
                    # 내가 고친 글이다. 고친 사람을 원래 메모의 것으로 두면 그 사람이
                    # 방금 고친 것처럼 알림이 뜬다.
                    note = dict(base, content=d.content,
                                color=d.note.get("color") or base.get("color"),
                                updated_by=me,
                                updated_at=d.note.get("updated_at")
                                or base.get("updated_at"))
                    note[LOCAL_MARK] = KIND_EDIT
            for wid, data in d.widgets.items():
                self._widget_store.setdefault(wid, (note["id"], data))
            if note["id"] in self._notes:
                self._on_note_updated(note)
            else:
                self._notes[note["id"]] = note
                self._append_card(note)
                self._ensure_sticky(note)
            if d.widgets:
                self._apply_widgets(note["id"])
            w = self._stickies.get(note["id"])
            if w is not None:
                w.set_offline(True)
            shown = True
        if shown:
            self._apply_search_filter()
            self._refresh_folder_icons()
            self._invalidate_tray_menu()

    def _flush_offline_edits(self) -> None:
        """끊긴 동안 시작한 편집을 지금 글까지 적어 둔다. 다시 붙어 화면이 공유
        PC 의 내용으로 바뀌기 직전에 부른다."""
        for nid, w in list(self._stickies.items()):
            if nid in self._offline_edit_ids or self._is_local_note(nid):
                w.flush_pending_edit()
        self._offline_edit_ids.clear()

    def _forget_draft(self, draft: Draft) -> None:
        if self._drafts is None:
            return
        self._drafts.remove(draft.key)
        if draft.kind == KIND_NEW:
            self._local.state.remove_note(draft.key)
            self._local.save()

    def _finish_draft(self, key: str) -> None:
        """끊긴 동안 쓴 글 하나가 공유 PC 에 들어갔다."""
        self._drafts_in_flight.discard(key)
        if self._drafts is not None:
            draft = self._drafts.get(key)
            if draft is not None:
                self._forget_draft(draft)
        self._refresh_replica_banner()

    def _settle_drafts(self, handled: set[str]) -> None:
        """다시 붙은 뒤, 끊긴 동안 쓴 글을 정리하고 남은 것은 어떻게 할지 묻는다.

        ``handled`` 는 메모 창이 쥐고 있다가 이미 다시 보낸 글의 메모 id 다."""
        if self._drafts is None:
            return
        for d in self._pending_drafts():
            if d.kind == KIND_EDIT and d.base_id in handled:
                self._forget_draft(d)           # 방금 그 글을 다뤘다
                continue
            for wid, data in d.widgets.items():
                if wid not in self._widget_store:
                    self._lost_widgets[wid] = data      # 앱을 껐다 켜기 전에 추가한 것
            if self._blank(d.content):
                self._forget_draft(d)           # 쓴 것이 없다
                continue
            if d.kind != KIND_EDIT:
                continue
            note = self._notes.get(d.base_id)
            if note is not None and (note.get("content") or "") == d.content:
                self._forget_draft(d)           # 같은 글이 이미 들어가 있다
                continue
            if (d.started_online and note is not None
                    and int(note.get("version") or 0) == d.base_version
                    and not self._locks.get(d.base_id)):
                # 연결돼 있을 때 쓰기 시작한 글이고 그 사이 아무도 고치지 않았다.
                # 잠깐 끊겼다 붙은 것이므로 묻지 않고 제자리에 넣는다.
                self._drafts_in_flight.add(d.key)
                self._draft_uploads[d.base_id] = d.key
                self._pending_resend[d.base_id] = d.content
                if d.agent:
                    self._resend_agents[d.base_id] = d.agent
                self._client.acquire_lock(d.base_id, **by_agent(d.agent))
            elif d.agent:
                # 에이전트는 답을 받지 못했으므로 확인하고 다시 한다. 사용자에게 묻지 않는다.
                self._forget_draft(d)
        self._refresh_replica_banner()
        if self._pending_drafts() and not self._drafts_postponed:
            QTimer.singleShot(DRAFTS_ASK_MS, self._ask_about_drafts_when_free)

    def _ask_about_drafts_when_free(self) -> None:
        """다시 붙은 뒤 스스로 묻는 경우. 전체 화면으로 발표하는 중이면 창을
        띄우지 않고 기다린다(목록 위의 알림은 그대로 있다)."""
        if toast.user_is_busy():
            QTimer.singleShot(DRAFTS_BUSY_RETRY_MS, self._ask_about_drafts_when_free)
            return
        if not self._drafts_postponed:
            self._ask_about_drafts()

    def _ask_about_drafts(self) -> None:
        """끊긴 동안 쓴 메모를 공유 PC 에 올릴지, 지울지, 나중에 정할지 묻는다."""
        if self._drafts_asking or not self._connected:
            return
        self._drafts_asking = True
        try:
            while True:
                drafts = self._pending_drafts()
                if not drafts:
                    break
                choice = self._choose_for_drafts(drafts)
                if choice == "keep":
                    self._upload_drafts(drafts)
                    break
                if choice != "discard":
                    self._drafts_postponed = True
                    break
                if confirm.ask(
                        self, i18n.t("drafts.title"),
                        i18n.t("drafts.discard_body", count=len(drafts)),
                        detail=i18n.t("drafts.discard_detail"),
                        action=i18n.t("common.btn_delete"), danger=True):
                    for d in drafts:
                        self._forget_draft(d)
                    break
        finally:
            self._drafts_asking = False
        self._refresh_replica_banner()

    def _choose_for_drafts(self, drafts: list[Draft]) -> str:
        """'keep'(저장: 공유 PC 에 올린다), 'discard'(삭제), 'later'(보류)."""
        rows = [(d.kind, drafts_dialog.first_sentence(d.content)) for d in drafts]
        return drafts_dialog.ask(self, rows)

    def _upload_drafts(self, drafts: list[Draft]) -> None:
        """끊긴 동안 쓴 메모를 공유 PC 에 새 메모로 만든다(나만 보기).

        고친 메모도 새 메모가 된다. 원래 메모는 건드리지 않는다."""
        if not self._require_online():
            return
        me = self._client.nickname()
        for d in drafts:
            note = d.note
            color = note.get("color") or config.DEFAULT_COLOR
            width = int(note.get("width") or config.DEFAULT_NOTE_WIDTH)
            height = int(note.get("height") or config.DEFAULT_NOTE_HEIGHT)
            folder_id = (note.get("folder_id")
                         if note.get("folder_id") in self._folders else None)
            if d.kind == KIND_NEW:
                seen = self._local.state.notes.get(d.key)
                pos = (seen.x, seen.y) if seen is not None else None
                hidden = seen.hidden if seen is not None else False
            else:
                seen = self._local.state.notes.get(d.base_id)
                pos = ((seen.x + DRAFT_OFFSET, seen.y + DRAFT_OFFSET)
                       if seen is not None else None)
                hidden = False
            if pos is None:
                at = self._new_note_position(width, height, None)
                pos = (at.x(), at.y())
            self._drafts_in_flight.add(d.key)
            content, copies = self._move_widgets(
                d.content, {**d.widgets, **self._widgets_in(d.content)})
            self._recreate_queue.append({
                "content": content, "color": color, "width": width,
                "height": height, "folder_id": folder_id, "private": True,
                "pos": pos, "hidden": hidden, "draft": d.key, "widgets": copies,
            })
            self._client.create_note(
                color, width, height, folder_id=folder_id,
                private_owner=me, quiet=True)
        self._status.showMessage(
            i18n.t("drafts.uploaded", count=len(drafts)), 6000)

    def _recover_unsent(self, unsent: dict[str, str],
                        seen_versions: dict[str, int],
                        was_private: dict[str, bool] | None = None,
                        by_agents: dict[str, str] | None = None) -> None:
        """연결이 끊긴 동안 쓴 글을 버리지 않는다.

        그 사이 아무도 고치지 않은 메모에는 그대로 다시 보낸다. 메모가 지워졌거나
        다른 사람이 고쳤으면 그쪽을 덮어쓰지 않고 새 메모로 남긴다. 에이전트가 쓴 글은
        새 메모로 남기지 않는다: 하지 못했다고 답하면 에이전트가 다시 읽고 한다."""
        was_private = was_private or {}
        by_agents = by_agents or {}
        for note_id, text in unsent.items():
            note = self._notes.get(note_id)
            agent = by_agents.get(note_id, "")
            if note is not None and (note.get("content") or "") == text:
                continue        # 끊기기 직전에 보낸 것이 이미 들어가 있다
            if (note is not None
                    and int(note.get("version", 0)) == seen_versions.get(note_id)
                    and self._locks.get(note_id) in (None, self._client.nickname())):
                # 잠깐 끊겼다 붙으면 공유 PC 가 끊긴 연결의 내 잠금을 아직 들고
                # 있을 수 있다. 그것은 남이 편집 중인 것이 아니다.
                self._pending_resend[note_id] = text
                if agent:
                    self._resend_agents[note_id] = agent
                self._client.acquire_lock(note_id, **by_agent(agent))
            elif not agent:
                self._keep_as_new_note(text, private=was_private.get(note_id, False))

    def _keep_as_new_note(self, text: str, private: bool = False) -> None:
        """원래 메모에 넣지 못한 글을 새 메모로 남긴다.

        나만 보던 메모의 글이면 새 메모도 나만 보게 만든다. 아니면 설정의 기본을 따른다."""
        if private and not self._pc_trusted and self._drafts is not None:
            self._draft_text(text)          # 아직 나만 보는 메모를 만들 수 없는 PC 다
            return
        self._orphan_texts.append(text)
        self._create_note(self._settings.default_note_color,
                          private=True if private else None)

    def _take_gone_state(self, note_id: str):
        """방금 사라졌던 메모의 자리와 접힘. 없거나 오래됐으면 None."""
        now = time.monotonic()
        self._gone_states = {nid: kept for nid, kept in self._gone_states.items()
                             if now - kept[1] < GONE_STATE_TTL}
        kept = self._gone_states.pop(note_id, None)
        return kept[0] if kept is not None else None

    def _on_note_restored(self, info: dict) -> None:
        """휴지통에서 되살아난 메모가 곧 온다(_on_note_created 가 이어서 받는다)."""
        note_id = str(info.get("note_id") or "")
        if note_id:
            self._restoring[note_id] = str(info.get("user") or "")

    def _state_for_restored(self, note: dict, by: str) -> NoteLocalState:
        """휴지통에서 돌아온 메모를 이 PC 에서 둘 자리. 버리기 전의 자리와 접힘이
        남아 있으면 그대로 쓴다. 없으면 되살린 사람의 화면에만 띄운다."""
        kept = self._local.state.take_trashed(note["id"])
        if kept is not None:
            return kept
        state = NoteLocalState()
        pos = self._new_note_position(
            int(note.get("width") or config.DEFAULT_NOTE_WIDTH),
            int(note.get("height") or config.DEFAULT_NOTE_HEIGHT), None)
        state.x, state.y = pos.x(), pos.y()
        state.hidden = by != self._client.nickname()
        return state

    def _on_note_created(self, note: dict) -> None:
        back = self._take_gone_state(note["id"])
        restored_by = self._restoring.pop(note["id"], None)
        if back is None and restored_by is not None:
            back = self._state_for_restored(note, restored_by)
        # 다시 온 메모다. 휴지통으로 갔을 때를 대비해 적어 둔 자리는 이제 쓸 일이 없다.
        self._local.state.trashed.pop(note["id"], None)
        if back is not None:
            # 새 메모가 아니다. 공개 범위가 바뀌어 지워졌다가 다시 온 같은
            # 메모다. 두던 자리, 크기, 접힘, 숨김을 그대로 되살린다.
            self._notes[note["id"]] = note
            self._local.state.notes[note["id"]] = back
            self._local.save()
            self._append_card(note)
            self._apply_search_filter()
            self._ensure_sticky(note)
            self._sync_history_notes()
            self._refresh_folder_icons()
            self._invalidate_tray_menu()
            return
        self._notes[note["id"]] = note
        self._append_card(note)
        self._move_card_to_top(note["id"])
        self._apply_search_filter()
        # 한 번의 "새 메모" 클릭이 협업자 모두의 바탕 화면에 창을 띄우지 않도록,
        # 만든 사용자에게만 띄우고 나머지 클라이언트에서는 숨김으로 둔다.
        is_creator = (note.get("created_by") == self._client.nickname())
        st = self._local.state.get_note_state(note["id"])
        st.hidden = not is_creator
        restoring = self._recreate_queue.pop(0) if (
            is_creator and self._recreate_queue) else None
        if restoring is not None:
            st.x, st.y = restoring["pos"]
            st.hidden = restoring["hidden"]
            if restoring.get("draft"):
                # 끊긴 동안 쓴 글을 올리는 중이다. 글이 들어가면 적어 둔 것을 지운다.
                self._draft_uploads[note["id"]] = restoring["draft"]
                # 끊긴 동안 만든 메모에 정해 둔 알림, 투명도 같은 것도 새 id 로 옮긴다.
                self._local.state.move_note_extras(restoring["draft"], note["id"])
            self._pending_resend[note["id"]] = restoring["content"]
        elif is_creator and self._agent.take_new(note["id"]):
            pos = self.free_note_position(QSize(
                int(note.get("width") or config.DEFAULT_NOTE_WIDTH),
                int(note.get("height") or config.DEFAULT_NOTE_HEIGHT)))
            st.x, st.y = pos.x(), pos.y()
        elif is_creator:
            spot, hint = self._take_new_note_spot()
            pos = self._new_note_position(
                int(note.get("width") or config.DEFAULT_NOTE_WIDTH),
                int(note.get("height") or config.DEFAULT_NOTE_HEIGHT),
                spot, screen_hint=hint)
            st.x, st.y = pos.x(), pos.y()
        self._local.save()
        # 남이 만든 메모는 숨김으로 들어온다. '숨김 N' 의 수를 맞춘다.
        self._apply_search_filter()
        if is_creator and restoring is None and self._agent.take_new(note["id"]):
            # 에이전트가 만든 메모다. 창은 띄우되 앞으로 올리거나 편집을 시작하지
            # 않는다(사용자가 하던 일을 끊지 않는다). 본문은 에이전트 쪽이 채운다.
            self._open_folder_of(note["id"], animate=False)
            self._ensure_sticky(note)
            self._sync_history_notes()
            self._refresh_folder_icons()
            self._invalidate_tray_menu()
            self._agent.note_ready(note["id"])
            return
        if is_creator:
            # 아이콘으로 접어 둔 폴더에 새 메모를 만들면 보이지 않는다. 폴더를 연다.
            self._open_folder_of(note["id"], animate=False)
            if self._all_hidden and (restoring is None or restoring.get("front")):
                self._shown_anyway.add(note["id"])  # 숨기는 동안 만든 메모는 보인다
        self._ensure_sticky(note)
        if restoring is not None:
            # 복제한 메모의 위젯: 내용이 같은 새 위젯으로 만든다.
            self._text_for_new_note(note["id"], "", restoring.get("widgets") or ())
        self._sync_history_notes()
        if restoring is not None:
            self._recovery_notes.add(note["id"])   # '보냈습니다' 안내는 띄우지 않는다
            # 글을 넣으려고 잠금을 청한다. 메모 창을 만든 뒤에 청해야 한다: 공유
            # PC 에서는 답이 그 자리에서 오므로, 먼저 청하면 글이 들어간 뒤에
            # 창이 빈 옛 내용으로 만들어져 그 뒤의 편집이 모두 거절된다.
            self._client.acquire_lock(note["id"])
            self._refresh_folder_icons()
            self._invalidate_tray_menu()
            if restoring.get("front"):
                # 이력 창에서 되살린 메모는 어디에 생겼는지 보여야 한다.
                w = self._stickies.get(note["id"])
                if w is not None:
                    w.bring_to_front()
            return
        if is_creator:
            recovered = bool(self._orphan_texts)
            links = None
            clip = None
            if recovered:
                # 끊긴 동안 쓴 글을 담으려고 만든 메모다. 그 글을 넣는다.
                self._pending_resend[note["id"]] = self._text_for_new_note(
                    note["id"], self._orphan_texts.pop(0))
                self._recovery_notes.add(note["id"])
                self._client.acquire_lock(note["id"])
                self._status.showMessage(
                    i18n.t("main.status_unsent_new_note"), 10000)
            elif self._link_note_queue:
                links = self._link_note_queue.pop(0)
            elif self._clip_note_queue:
                clip = self._clip_note_queue.pop(0)
            # 메모는 평소 바탕 화면 쪽에 깔린다. 방금 만든 메모는 다른 창을 쓰던
            # 중이어도 보여야 하고 바로 쓸 수 있어야 하므로 앞으로 올린다.
            w = self._stickies.get(note["id"])
            if w is not None:
                w.bring_to_front(start_editing=not recovered and not links
                                 and clip is None)
                if clip is not None:
                    # 클립보드로 만든 메모: 그 내용을 넣는다.
                    w.add_clipboard(clip)
                if links:
                    # 파일 우클릭 메뉴로 만든 메모: 그 파일의 링크를 넣는다.
                    self._link_note_recent = (note["id"], time.monotonic())
                    w.add_file_links(links)
        self._refresh_folder_icons()
        self._invalidate_tray_menu()

    def _on_note_updated(self, note: dict) -> None:
        self._notice_live_edit(self._notes.get(note["id"]), note)
        self._notes[note["id"]] = note
        c = self._cards.get(note["id"])
        if c is not None:
            c.update_from(note, visible=not self._local.state.get_note_state(note["id"]).hidden)
        w = self._stickies.get(note["id"])
        if w is not None:
            w.apply_server_state(note)
        # 다른 사람이 폴더를 옮겼을 수 있다. 접어 둔 폴더로 들어가면 감춘다.
        self._sync_note_shown(note["id"])
        self._refresh_folder_icons()
        # 서버는 실제 변경에만 note_updated 를 보내므로, 도착할 때마다 맨 위로 올린다.
        self._move_card_to_top(note["id"])
        if self._place == shell.PLACE_TRASH:
            self._apply_search_filter()
        else:
            # 그 카드 하나만 다시 거른다(모든 카드를 다시 보지 않는다).
            card = self._cards.get(note["id"])
            if card is not None:
                card.setVisible(self._card_matches(note["id"], note))
            self._refresh_count()
        self._invalidate_tray_menu()

    def _move_card_to_top(self, note_id: str) -> None:
        """방금 생성하거나 수정한 메모의 카드를 제자리에 놓는다. 수정순이면 맨 위(공지 아래)고,
        다른 정렬이면 그 차례의 자리다."""
        card = self._cards.get(note_id)
        if card is None:
            return
        if self._settings.notes_sort != NOTES_SORT_UPDATED:
            self._apply_sort()
            return
        # 이미 맨 위(위에 공지만 있음)면 옮기지 않는다. 옮기면 목록 전체를 다시 놓는다.
        index = self._cards_layout.indexOf(card)
        if index >= 0 and all(
                getattr(self._cards_layout.itemAt(i).widget(), "_note_id", None) in self._notices
                for i in range(index)):
            return
        self._cards_layout.removeWidget(card)
        self._cards_layout.insertWidget(0, card)
        if note_id not in self._notices:
            self._pin_notices()

    # ── 인쇄와 PDF ──

    def _note_for_print(self, note_id: str) -> dict | None:
        note = self._notes.get(note_id)
        if note is None:
            return None
        out = dict(note)
        w = self._stickies.get(note_id)
        if w is not None and w.is_editing():
            out["content"] = w._current_content()           # 고치는 중인 글
        return out

    def print_notes(self, note_ids: list[str], how: str, *,
                    one_per_page: bool = True, title: str = "") -> None:
        """메모들을 인쇄하거나 PDF 로 저장한다. 흰 바탕이 기본이고 설정의 '메모 색
        그대로' 를 따른다."""
        from . import note_print
        notes = [n for n in (self._note_for_print(nid) for nid in note_ids) if n]
        if not notes:
            return
        title = title or self._note_title(notes[0])
        keep = bool(self._settings.print_keep_color)
        if how == "pdf":
            path, _ = QFileDialog.getSaveFileName(
                self, i18n.t("print.menu_pdf"), note_print.pdf_file_name(title), "PDF (*.pdf)")
            if not path:
                return
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                note_print.save_pdf(path, notes, keep_color=keep,
                                    one_per_page=one_per_page, doc_title=title)
            except OSError:
                QApplication.restoreOverrideCursor()
                confirm.notify(self, i18n.t("print.menu_pdf"), i18n.t("print.error_pdf"))
                return
            QApplication.restoreOverrideCursor()
            self._status.showMessage(i18n.t("print.saved"), 5000)
        else:
            note_print.print_notes(self, notes, keep_color=keep,
                                   one_per_page=one_per_page, doc_name=title)

    def _add_print_menu(self, menu: QMenu, note_ids_of) -> None:
        """폴더 메뉴의 '인쇄': 인쇄와 PDF, 각각 메모마다 한 쪽 또는 이어서. 메모 색 그대로."""
        # 하위 메뉴는 부모를 주어 만든다(파이썬 쪽이 가지면 이 함수를 벗어날 때 지워진다).
        sub = QMenu(i18n.t("print.menu"), menu)
        sub.setIcon(svg_icon("printer"))
        menu.addMenu(sub)
        one = bool(self._settings.print_one_per_page)
        sub.addAction(i18n.t("print.menu_print"),
                      lambda: self.print_notes(note_ids_of(), "print",
                                               one_per_page=self._settings.print_one_per_page))
        sub.addAction(i18n.t("print.menu_pdf"),
                      lambda: self.print_notes(note_ids_of(), "pdf",
                                               one_per_page=self._settings.print_one_per_page))
        sub.addSeparator()
        group = QActionGroup(sub)
        for value, label in ((True, "print.one_per_page"), (False, "print.continuous")):
            act = sub.addAction(i18n.t(label))
            act.setCheckable(True)
            act.setChecked(one == value)
            group.addAction(act)
            act.triggered.connect(lambda _c=False, v=value: self._set_print_one_per_page(v))
        sub.addSeparator()
        keep = sub.addAction(i18n.t("print.keep_color"))
        keep.setCheckable(True)
        keep.setChecked(bool(self._settings.print_keep_color))
        keep.toggled.connect(self._set_print_keep_color)

    def _set_print_one_per_page(self, on: bool) -> None:
        self._settings.print_one_per_page = bool(on)
        self._settings.save()

    def _set_print_keep_color(self, on: bool) -> None:
        self._settings.print_keep_color = bool(on)
        self._settings.save()

    # ── 공지, 읽음, @이름 (1.2) ──

    def _take_notices(self, data: dict) -> None:
        self._notices_ok = isinstance(data.get("notices"), dict)
        raw = data.get("notices") if self._notices_ok else {}
        self._notices = {k: v for k, v in raw.items()
                         if isinstance(k, str) and isinstance(v, str) and v}
        seen = data.get("seen") if isinstance(data.get("seen"), dict) else {}
        self._seen = {k: clean_seen(v) for k, v in seen.items() if isinstance(k, str)}
        self._seen_sent.clear()

    def _refresh_notices(self) -> None:
        for nid in list(self._notes):
            self._apply_notice(nid)
        self._pin_notices()

    def _visible_card_order(self) -> list[str]:
        """목록에 놓인 차례대로의 메모 id."""
        out = []
        for i in range(self._cards_layout.count()):
            card = self._cards_layout.itemAt(i).widget()
            if isinstance(card, NoteCard):
                out.append(card._note_id)
        return out

    def _pin_notices(self) -> None:
        """공지는 목록 맨 위(최근에 고친 것이 먼저)."""
        if self._settings.notes_sort != NOTES_SORT_UPDATED:
            self._apply_sort()      # 공지에서 내린 메모도 제 차례로 돌아간다
            return
        pinned = sorted((nid for nid in self._notices if nid in self._cards),
                        key=lambda n: int(self._notes.get(n, {}).get("updated_at") or 0))
        for nid in pinned:
            card = self._cards[nid]
            self._cards_layout.removeWidget(card)
            self._cards_layout.insertWidget(0, card)

    def _read_counts(self, note_id: str) -> tuple[list, list]:
        """내 공지를 마지막으로 고친 뒤에 본 사람(이름, 때)과 아직 안 본 사람."""
        note = self._notes.get(note_id) or {}
        version = int(note.get("version") or 1)
        seen = self._seen.get(note_id, {})
        me = self._client.nickname()
        people = [p for p in self._reminder_people(list(seen)) if p != me]
        read = sorted(((p, seen[p]["at"]) for p in people
                       if p in seen and seen[p]["version"] >= version),
                      key=lambda x: x[1])
        done = {p for p, _ in read}
        return read, [p for p in people if p not in done]

    def _apply_notice(self, note_id: str) -> None:
        owner = self._notices.get(note_id)
        note = self._notes.get(note_id) or {}
        me = self._client.nickname()
        card = self._cards.get(note_id)
        if card is not None:
            card.set_notice(bool(owner))
        w = self._stickies.get(note_id)
        if w is None:
            return
        can_make = (self._notices_ok and self._connected and not owner
                    and note.get("created_by") == me and not self._note_is_private(note))
        can_lift = bool(owner) and (owner == me or self._role == "host")
        read_text = ""
        if owner and owner == me:
            read, unread = self._read_counts(note_id)
            read_text = i18n.t("notice.read", read=len(read), total=len(read) + len(unread))
            read_short = f"{len(read)}/{len(read) + len(unread)}"
        else:
            read_short = ""
        w.set_notice(owner, can_make=can_make, can_lift=can_lift, read_text=read_text,
                     read_short=read_short)
        # @이름 자동 완성: 모두가 보는 메모에서, 나를 뺀 참가자.
        w.set_people([] if self._note_is_private(note) else
                     [p for p in self._reminder_people([]) if p != me])

    # ── 메모 안 위젯 ──

    def _take_widgets(self, data: dict) -> None:
        raw = data.get("widgets")
        self._widgets_ok = isinstance(raw, dict)
        self._widgets_known = True
        for wid, (_note, kept) in self._widget_store.items():
            self._lost_widgets[wid] = kept
        self._widget_store.clear()          # MediaAdder 도 이 표를 본다
        for wid, entry in (raw or {}).items():
            if (isinstance(wid, str) and isinstance(entry, dict)
                    and isinstance(entry.get("note_id"), str)
                    and isinstance(entry.get("data"), dict)):
                self._widget_store[wid] = (entry["note_id"], entry["data"])
                self._lost_widgets.pop(wid, None)
        for nid in list(self._stickies):
            self._apply_widgets(nid)
        if self._media is not None:
            self._media.welcomed()

    def _on_media_work(self, note_id: str, widget_id: str) -> None:
        w = self._stickies.get(note_id)
        if w is not None:
            w.refresh_media(widget_id)

    def _on_media_added(self, note_id: str, widget_id: str) -> None:
        w = self._stickies.get(note_id)
        if w is not None:
            self._agent.media_added(note_id, widget_id, w.save_widget_pictures)

    def files_used(self) -> set[str] | None:
        """지금 메모들이 쓰는 파일(해시). 공유 PC 의 첫 상태를 받기 전에는 모른다(None)."""
        if not self._widgets_known:
            return None
        import json
        from ..attachments import hashes_in
        used = hashes_in(json.dumps([d for _n, d in self._widget_store.values()]))
        return used | (self._media.hashes() if self._media is not None else set())

    def files_healed(self, digests: list) -> None:
        """없어졌던 파일을 되살렸다. 보고 있는 화면을 다시 그린다."""
        if self._media is not None:
            for digest in digests:
                self._media.hub.refresh(digest)

    def stop_media(self) -> None:
        if self._media is not None:
            self._media.stop()

    def _apply_widgets(self, note_id: str) -> None:
        w = self._stickies.get(note_id)
        if w is None:
            return
        self._apply_widget_env(w)
        for wid, (nid, data) in self._widget_store.items():
            if nid == note_id:
                w.set_widget_data(wid, data)

    def _apply_widget_env(self, w) -> None:
        """위젯을 넣고 쓸 수 있는가: 공유 PC 가 위젯을 알고 지금 붙어 있을 때만. 끊긴 동안
        넣은 위젯은 공유 PC 에 가지 못해 다시 붙을 때 사라진다."""
        w.set_widget_env(self._widgets_ok and self._connected,
                         bool(self._settings.widget_games), offline=not self._connected)

    def _on_widget_created(self, note_id: str, widget_id: str, data: dict,
                           agent: str = "") -> None:
        self._widget_store[widget_id] = (note_id, data)
        if self._widgets_ok and self._connected:
            w = self._stickies.get(note_id)
            agent = agent or (w.agent_name() if w is not None else "")
            self._client.put_widget(note_id, widget_id, data, **by_agent(agent))

    def _send_lost_widgets(self, note_id: str, text: str, agent: str) -> None:
        """다시 보내는 글에 든 위젯 가운데 공유 PC 가 받지 못한 것을 먼저 보낸다. 글만 보내면
        그 자리에 그림만 남고 위젯은 열리지 않는다. 동영상과 슬라이드는 MediaAdder 가 잇는다."""
        from .. import widgets
        from ..widgets.media import KINDS
        for wid in widgets.ids_in_html(text):
            data = self._lost_widgets.pop(wid, None)
            if data is not None and wid not in self._widget_store and data.get("kind") not in KINDS:
                self._on_widget_created(note_id, wid, data, agent)
        self._resend_widget_ops()

    def _widgets_in(self, text: str) -> dict[str, dict]:
        """글에 든 위젯들의 데이터. 공유 PC 가 받지 못한 것까지 이 PC 가 아는 대로."""
        from .. import widgets
        found = {}
        for wid in widgets.ids_in_html(text):
            entry = self._widget_store.get(wid)
            data = entry[1] if entry is not None else self._lost_widgets.get(wid)
            if isinstance(data, dict):
                found[wid] = data
        return found

    def _copy_widgets(self, text: str, found: dict[str, dict]) -> tuple[str, list]:
        """글을 다른 메모에 담을 때 쓸 본문과 위젯들. 위젯 하나는 메모 하나에만 있으므로
        내용이 같은 새 id 의 것을 만든다."""
        from .. import widgets
        copies, mapping = [], {}
        for wid, kept in found.items():
            mapping[wid] = widgets.new_id()
            data = dict(kept)
            if data.get("state") == "loading":
                data["at"] = 0              # 추가하던 것은 원본에만 이어진다
            copies.append((mapping[wid], data))
        return widgets.retag_html(text, mapping), copies

    def _text_for_new_note(self, note_id: str, text: str, copies=None) -> str:
        """원래 메모에 넣지 못한 글을 새 메모에 담는다. 글에 든 위젯도 함께 만든다."""
        if copies is None:
            text, copies = self._move_widgets(text, self._widgets_in(text))
        for wid, data in copies:
            self._on_widget_created(note_id, wid, data)
        self._resend_widget_ops()
        return text

    def _move_widgets(self, text: str, found: dict[str, dict]) -> tuple[str, list]:
        """_copy_widgets 와 같되, 공유 PC 에 닿지 않은 위젯을 누른 것은 새 위젯으로 옮긴다."""
        text, copies = self._copy_widgets(text, found)
        fresh = {old: new for old, (new, _data) in zip(found, copies)
                 if old not in self._widget_store}
        for sent in self._local.state.widget_ops:
            sent["widget"] = fresh.get(sent["widget"], sent["widget"])
        return text, copies

    def _on_widget_op(self, _note_id: str, widget_id: str, op: dict) -> None:
        if not self._widgets_ok or not self._require_online():
            return
        entry = self._widget_store.get(widget_id)
        if self._role == "guest" and entry is not None:
            # 끊기면 닿았는지 알 수 없다. 답이 올 때까지 적어 둔다.
            ops = self._local.state.widget_ops
            ops.append({"widget": widget_id, "op": dict(op), "before": entry[1],
                        "user": self._client.nickname(), "cut": False})
            del ops[:-MAX_WIDGET_OPS]
        self._client.widget_op(widget_id, op)

    def _widget_answered(self, widget_id: str, data: dict | None, mine: bool) -> None:
        """이 위젯에 대한 공유 PC 의 답이 왔다. 답은 보낸 차례대로 온다. 다른 사람의 동작이
        먼저 왔으면 내 것은 그 뒤에 적용되므로 견줄 데이터만 바꾼다."""
        ops = self._local.state.widget_ops
        waiting = [sent for sent in ops if sent["widget"] == widget_id and not sent["cut"]]
        if mine and waiting:
            ops.remove(waiting.pop(0))
            if not ops and self._widget_ops_saved:
                self._save_widget_ops()
        for sent in waiting if data is not None else ():
            sent["before"] = data

    def _save_widget_ops(self) -> None:
        self._widget_ops_saved = bool(self._local.state.widget_ops)
        self._local.save()

    def _hold_widget_ops(self) -> None:
        """끊겼거나 앱을 끝낸다. 답을 받지 못한 위젯 동작을 파일에도 남긴다."""
        for sent in self._local.state.widget_ops:
            sent["cut"] = True
        if self._local.state.widget_ops:
            self._save_widget_ops()

    def _resend_widget_ops(self) -> None:
        """다시 붙었다. 답을 받지 못한 위젯 동작 가운데 적용되지 않은 것을 다시 보낸다. 그 사이
        다른 사람이 같은 것을 바꿨으면 덮어쓰지 않고 알린다."""
        from .. import widgets
        me, now = self._client.nickname(), int(time.time() * 1000)
        held = [sent for sent in self._local.state.widget_ops if sent["cut"]]
        if not held:
            return
        rest = [sent for sent in self._local.state.widget_ops if not sent["cut"]]
        seen: dict[str, tuple[dict, dict]] = {}     # 위젯 → (누를 때, 지금) 데이터
        conflict = False
        for sent in held:
            wid, op = sent["widget"], sent["op"]
            entry = self._widget_store.get(wid)
            if entry is None:
                if wid in self._lost_widgets:
                    rest.append(sent)       # 위젯도 닿지 않았다. 위젯을 보낸 뒤에 보낸다
                continue
            kind = widgets.usable_kind(entry[1])
            if kind is None or sent["user"] != me or not self._widgets_ok:
                continue
            before, data = seen.get(wid, (sent["before"], entry[1]))
            what = kind.after_cut(before, data, op, me, now)
            if what == "stale":
                conflict = True
                continue
            before = kind.apply_op(before, op, me, now)[0]
            if what == "send":
                rest.append(dict(sent, before=data, cut=False))
                self._client.widget_op(wid, op)
                data = kind.apply_op(data, op, me, now)[0]
            seen[wid] = (before, data)
        self._local.state.widget_ops = rest
        self._save_widget_ops()
        if conflict:
            self._status.showMessage(i18n.t("error.conflict"), 6000)

    def _on_widget_changed(self, note_id: str, widget_id: str, data: dict, by: str) -> None:
        self._widget_answered(widget_id, data, by == self._client.nickname())
        self._widget_store[widget_id] = (note_id, data)
        w = self._stickies.get(note_id)
        if w is not None:
            w.set_widget_data(widget_id, data)
        if self._media is not None:
            self._media.widget_changed(widget_id, data)

    def _on_widget_error(self, widget_id: str, error: str) -> None:
        from ..widgets import texts as wtexts
        self._widget_answered(widget_id, None, True)
        entry = self._widget_store.get(widget_id)
        if entry is None:
            return
        self._status.showMessage(wtexts.tr("err." + error), 4000)

    # ── 프로그램 창에 붙이기(실험) ──

    def _attachments(self) -> dict:
        out = {}
        for nid, raw in self._local.state.attachments.items():
            att = wa.Attachment.from_dict(raw)
            if att is not None and nid in self._notes:
                out[nid] = att
        return out

    def _apply_window_attach(self) -> None:
        """설정을 따라 붙인 메모를 따라가게 하거나 모두 풀어 둔다(붙인 곳은 지우지 않는다)."""
        if self._force_quit:
            return
        on = bool(self._settings.window_attach) and wa.supported()
        self._follower.set_attachments(self._attachments() if on else {})
        for nid in list(self._stickies):
            self._apply_attach_chip(nid)
            self._sync_note_shown(nid)

    def _apply_attach_chip(self, note_id: str) -> None:
        w = self._stickies.get(note_id)
        if w is None:
            return
        on = bool(self._settings.window_attach)
        att = self._follower.attachments.get(note_id) if on else None
        w.set_attached(att.label if att else None, can_attach=on)

    def _attach_note_to_window(self, note_id: str) -> None:
        from . import window_pick
        w = self._stickies.get(note_id)
        if w is None or not self._settings.window_attach:
            return
        import os
        # 숨어 있는 창(잠든 스토어 앱의 창 등)은 고를 것으로 보이지 않는다.
        windows = [win for win in wa.list_windows(skip_pid=os.getpid()) if not win.cloaked]
        choice = window_pick.pick_window(w, windows)
        if choice is None:
            return
        win, title = choice
        x, y = self._note_physical_pos(w)
        corner, dx, dy = wa.offset_for(win.rect, (x, y))
        att = wa.Attachment(win.exe, title, corner, dx, dy,
                            label=(title or win.program)[:40])
        self._local.state.attachments[note_id] = att.to_dict()
        self._local.save()
        self._follower.attach(note_id, att)
        self._apply_attach_chip(note_id)

    def _attach_note_by_drop(self, note_id: str, hwnd: int) -> None:
        """메모를 다른 창의 가장자리에 끌어다 놓았다. 창 고르는 창 없이 그 창(제목이 같은
        창)에 바로 붙인다."""
        w = self._stickies.get(note_id)
        if w is None or not self._settings.window_attach:
            return
        win = wa.window_info(hwnd)
        if win is None or not win.exe:
            return
        x, y = self._note_physical_pos(w)
        corner, dx, dy = wa.offset_for(win.rect, (x, y))
        att = wa.Attachment(win.exe, win.title, corner, dx, dy,
                            label=(win.title or win.program)[:40])
        self._local.state.attachments[note_id] = att.to_dict()
        self._local.save()
        self._follower.attach(note_id, att)
        self._apply_attach_chip(note_id)

    def _detach_note_from_window(self, note_id: str) -> None:
        self._local.state.attachments.pop(note_id, None)
        self._local.save()
        self._follower.detach(note_id)
        self._apply_attach_chip(note_id)
        self._sync_note_shown(note_id)

    @staticmethod
    def _note_physical_pos(w) -> tuple[int, int]:
        """메모 창의 왼쪽 위(물리 픽셀)."""
        if wa.is_windows():
            import ctypes
            from ctypes import wintypes
            rect = wintypes.RECT()
            if ctypes.windll.user32.GetWindowRect(wintypes.HWND(int(w.winId())),
                                                  ctypes.byref(rect)):
                return rect.left, rect.top
        return w.x(), w.y()

    def _note_wraps(self, note_id: str) -> bool:
        """메모마다 고른 자동 줄바꿈. 고른 적이 없으면 설정의 기본값."""
        chosen = self._local.state.wrap_notes.get(note_id)
        return bool(self._settings.word_wrap) if chosen is None else bool(chosen)

    def _on_wrap_toggled(self, note_id: str, on: bool) -> None:
        wraps = self._local.state.wrap_notes
        if bool(on) == bool(self._settings.word_wrap):
            wraps.pop(note_id, None)        # 기본값과 같으면 따로 적지 않는다
        else:
            wraps[note_id] = bool(on)
        self._local.save()
        w = self._stickies.get(note_id)
        if w is not None:
            w.set_word_wrap(on)

    def _on_tally_toggled(self, note_id: str, on: bool) -> None:
        notes = self._local.state.tally_notes
        if on and note_id not in notes:
            notes.append(note_id)
        elif not on and note_id in notes:
            notes.remove(note_id)
        self._local.save()
        w = self._stickies.get(note_id)
        if w is not None:
            w.set_tally(on)

    def _on_top_toggled(self, note_id: str, on: bool) -> None:
        notes = self._local.state.top_notes
        if on and note_id not in notes:
            notes.append(note_id)
        elif not on and note_id in notes:
            notes.remove(note_id)
        self._local.save()
        w = self._stickies.get(note_id)
        if w is not None:
            w.set_keep_top(on)

    def _on_delete_checked(self, note_id: str) -> None:
        w = self._stickies.get(note_id)
        count = len(w.checked_blocks()) if w is not None else 0
        if not count:
            return
        with w.holding_edit():
            if not confirm.ask(w, i18n.t("sticky.more_delete_checked"),
                               i18n.t("sticky.delete_checked_body", count=count),
                               action=i18n.t("common.btn_delete"), danger=True):
                return
            if not w.delete_checked():
                self._show_notification(i18n.t("sticky.delete_checked_busy"), True)

    def _on_notice_requested(self, note_id: str, on: bool) -> None:
        if not self._notices_ok or not self._require_online():
            return
        self._client.set_notice(note_id, on)

    def _on_notice_changed(self, note_id: str, owner, _by: str) -> None:
        if owner:
            self._notices[note_id] = owner
        else:
            self._notices.pop(note_id, None)
            self._seen.pop(note_id, None)
        self._apply_notice(note_id)
        self._pin_notices()

    def _on_seen_changed(self, note_id: str, seen: dict) -> None:
        self._seen[note_id] = seen
        self._apply_notice(note_id)

    def _note_viewed(self, note_id: str) -> None:
        """공지를 봤다(펼쳤다, 목록에서 꺼냈다, 2초 머물렀다). 만든 사람에게 알린다
        (설정에서 끌 수 있다). 같은 판은 한 번만."""
        owner = self._notices.get(note_id)
        note = self._notes.get(note_id)
        if (not owner or note is None or owner == self._client.nickname()
                or not self._connected or self._settings.hide_read_receipts):
            return
        version = int(note.get("version") or 1)
        if self._seen_sent.get(note_id) == version:
            return
        self._seen_sent[note_id] = version
        self._client.send_seen(note_id, version)

    def _show_read_list(self, note_id: str) -> None:
        """내 공지를 본 사람(때)과 아직 안 본 사람."""
        w = self._stickies.get(note_id)
        if w is None:
            return
        read, unread = self._read_counts(note_id)
        now = self._now()
        menu = QMenu(w)
        menu.setAttribute(Qt.WA_NoMouseReplay)
        head = menu.addAction(f"{i18n.t('notice.read_head')} {len(read)}")
        head.setEnabled(False)
        for name, at in sorted(read, key=lambda x: -x[1]):
            menu.addAction(f"{name}\t{reminder_dialog.short_when(rm.from_ms(at), now)}")
        if unread:
            menu.addSeparator()
            head = menu.addAction(f"{i18n.t('notice.unread_head')} {len(unread)}")
            head.setEnabled(False)
            for name in unread:
                menu.addAction(name)
        edit_menu.run_menu(menu, QCursor.pos())
        menu.deleteLater()

    def _on_mentioned(self, note_id: str, by: str, _at: int) -> None:
        note = self._notes.get(note_id)
        if note is None:
            return
        old = self._mention_toasts.pop(note_id, None)
        if old is not None:
            old.dismiss()
        # 자리를 비운 사이에 사라지지 않게 닫을 때까지 남긴다.
        toast = self._toasts.show_actions(
            self._note_title(note), i18n.t("mention.sub", name=by),
            [(i18n.t("reminder.toast_open"), "open", True)])
        if toast is None:
            # 전체 화면으로 쓰는 중이다. 끝나면 알린다.
            self._held_mentions = [m for m in self._held_mentions if m["note_id"] != note_id]
            self._held_mentions.append({"note_id": note_id, "by": by})
            return
        self._mention_toasts[note_id] = toast
        toast.closed.connect(lambda n=note_id, t=toast: self._forget_mention(n, t))
        toast.action.connect(lambda _key, n=note_id: self._take_note_out(n))

    def _forget_mention(self, note_id: str, toast) -> None:
        if self._mention_toasts.get(note_id) is toast:
            del self._mention_toasts[note_id]

    def _show_waiting_mentions(self, raw) -> None:
        """꺼져 있거나 전체 화면이던 동안 나를 부른 메모. 셋까지는 한 장씩, 그보다 많으면
        한 장에."""
        items = [m for m in (raw if isinstance(raw, list) else [])
                 if isinstance(m, dict) and m.get("note_id") in self._notes
                 and isinstance(m.get("by"), str)]
        if len(items) <= 3:
            for m in items:
                self._on_mentioned(m["note_id"], m["by"], 0)
            return
        lines = [f"{m['by']}  {self._note_title(self._notes[m['note_id']], 24)}"
                 for m in items[:5]]
        if len(items) > 5:
            lines.append(i18n.t("mention.more", count=len(items) - 5))
        if self._toasts.show_actions(i18n.t("mention.many", count=len(items)),
                                     "\n".join(lines), []) is None:
            self._held_mentions = items

    def _on_note_deleted(self, note_id: str) -> None:
        # 내가 지워 달라고 한 메모가 실제로 지워졌다. 이제 되돌릴 수 있다.
        undoable = self._pending_deletes.pop(note_id, None)
        if undoable is not None:
            self._undo_snapshots.append(undoable)
            self._undo_btn.show()
            self._refresh_status_bar()
            self._undo_timer.start()
            self._status.showMessage(self._delete_message, self._UNDO_MS)
        gone = self._notes.pop(note_id, None)
        self._edit_handled.pop(note_id, None)
        if note_id in self._selected_notes:
            self._selected_notes.discard(note_id)
            self._refresh_bulk_bar()
        c = self._cards.pop(note_id, None)
        if c is not None:
            c.setParent(None)
            c.deleteLater()
        w = self._stickies.pop(note_id, None)
        if w is not None:
            # 내가 쓰던 메모가 사라졌다(다른 사람이 나만 보기로 바꾸거나 자기
            # 폴더로 옮겼다). 보내지 못한 글은 새 메모로 남기고, 쥐고 있던 잠금은
            # 돌려준다(그러지 않으면 그 사람에게 내가 편집 중이라고 한동안 보인다).
            unsent = (None if undoable is not None or note_id in self._discarding
                      else w.unsent_edit())
            if unsent is not None and not self._blank(unsent):
                self._keep_as_new_note(unsent, private=True)
            if (self._locks.get(note_id) == self._client.nickname()
                    and not (gone or {}).get(LOCAL_MARK)):
                self._client.release_lock(note_id)
            # closeEvent 의 hideRequested 가 local_state 를 오염시키지 않도록
            # teardown 으로 표시한 뒤 닫는다(_on_welcomed 와 같은 예방책).
            w._teardown = True
            w.close()
            w.deleteLater()
        self._locks.pop(note_id, None)
        self._pending_resend.pop(note_id, None)
        self._pending_restore.pop(note_id, None)
        # 같은 메모가 곧바로 다시 올 수 있다(공개 범위가 바뀌면 옛 공유 PC 는
        # 지웠다가 다시 만들어 보낸다). 그때 자리와 접힘을 되살리려고 잠깐 들고 있는다.
        state = self._local.state.notes.get(note_id)
        if state is not None and undoable is None:
            self._gone_states[note_id] = (state, time.monotonic())
        if self._trash_days and not (gone or {}).get(LOCAL_MARK):
            # 휴지통에서 되살아나면 두던 자리로 돌아오게 적어 둔다.
            self._local.state.keep_trashed(note_id)
        self._local.state.remove_note(note_id)
        self._local.save()
        self._apply_search_filter()
        self._refresh_folder_icons()
        self._invalidate_tray_menu()
        self._sync_history_notes()

    def _on_folder_created(self, folder: dict) -> None:
        if not folder.get("id"):
            return
        self._folders[folder["id"]] = folder
        self._refresh_folder_chip()
        self._refresh_card_folder_context()
        asked = self._new_folder_spots.pop(folder["id"], None)
        if asked is not None and time.monotonic() - asked[0] <= NEW_NOTE_SPOT_TTL:
            # 우클릭 메뉴로 만든 폴더다. 그 자리에 아이콘을 두고 이름을 받는다.
            self._place_folder_icon(folder["id"], at=asked[1], quiet=True)
            icon = self._folder_icons.get(folder["id"])
            if icon is not None:
                icon.begin_rename()
            return
        self._refresh_folder_icons()

    def _on_folder_updated(self, folder: dict) -> None:
        if not folder.get("id"):
            return
        self._folders[folder["id"]] = folder
        if self._current_folder == folder["id"]:
            self._refresh_folder_chip()
        self._refresh_card_folder_context()
        self._apply_search_filter()
        self._refresh_folder_icons()

    def _on_folder_deleted(self, folder_id: str) -> None:
        self._folders.pop(folder_id, None)
        if self._current_folder == folder_id:
            self._current_folder = FOLDER_ALL
        self._refresh_folder_chip()
        self._refresh_card_folder_context()
        self._apply_search_filter()
        # 폴더가 없어지면 아이콘과 그 상태도 치운다. 폴더에 있던 메모는 미분류가
        # 되어 다시 보인다.
        if self._local.state.folder_icons.pop(folder_id, None) is not None:
            self._local.save()
        self._refresh_folder_icons()
        for nid in list(self._notes):
            self._sync_note_shown(nid)

    def _refresh_card_folder_context(self) -> None:
        ctx = self._folder_context_for_cards()
        for card in self._cards.values():
            card.set_folder_context(ctx)

    def _refresh_folder_chip(self) -> None:
        """좁은 창의 펼침 칸, 옆줄의 폴더 줄, 머리 줄의 이름을 고른 곳에 맞춘다."""
        label = self._place_label()
        self._folder_chip.setText(label)
        cf = self._current_folder
        is_private_folder = (
            self._place == shell.PLACE_FOLDER
            and bool((self._folders.get(cf) or {}).get("private_owner"))
        )
        icon_name = ("trash" if self._place == shell.PLACE_TRASH
                     else "lock" if is_private_folder else "folder")
        self._folder_chip.setIcon(svg_icon(icon_name, color="#3A3A3A"))
        self._place_title.setText(label)
        self._refresh_rail()

    def _place_label(self) -> str:
        place = self._place
        if place == shell.PLACE_TRASH:
            return i18n.t("main.folder_trash")
        if place == shell.PLACE_FOLDER:
            return self._current_folder_label_and_color()[0]
        if place == shell.PLACE_NONE:
            return i18n.t("main.folder_uncategorized")
        return i18n.t(f"main.place_{place}")

    def _refresh_rail(self) -> None:
        """옆줄의 폴더 줄(바뀌었을 때만 다시 놓는다), 수, 고른 곳, 태그."""
        self._refresh_tags()
        folders = sorted(self._folders.values(),
                         key=lambda f: sort_key(f.get("name") or ""))
        counts: dict[str, int] = {}
        loose = 0
        for note in self._notes.values():
            fid = note.get("folder_id") or ""
            if fid and fid in self._folders:
                counts[fid] = counts.get(fid, 0) + 1
            else:
                loose += 1
        sig = tuple((f["id"], f.get("name"), bool(f.get("private_owner"))) for f in folders)
        rows = [shell.FolderRow(f["id"], f.get("name") or i18n.t("main.folder_default_name"),
                                f.get("color") or config.DEFAULT_COLOR,
                                bool(f.get("private_owner")), counts.get(f["id"], 0))
                for f in folders]
        if sig != self._rail_folder_sig:
            self._rail_folder_sig = sig
            self._rail.set_folders(rows, none_count=loose if folders else None)
        else:
            for row in rows:
                b = self._rail.folders.get(row.folder_id)
                if b is not None:
                    b.set_count(row.count)
            if "" in self._rail.folders:
                self._rail.folders[""].set_count(loose)
        self._rail.set_trash(len(self._trash_notes) if self._trash_notes else "",
                             bool(self._trash_days))
        self._rail.set_current(self._place, self._current_folder
                               if self._place == shell.PLACE_FOLDER else "")

    def _current_folder_label_and_color(self) -> tuple[str, str]:
        cf = self._current_folder
        if cf == FOLDER_ALL:
            return i18n.t("main.folder_all"), "#7B7B7B"
        if cf == FOLDER_NONE:
            return i18n.t("main.folder_uncategorized"), "#7B7B7B"
        f = self._folders.get(cf)
        if not f:
            return i18n.t("main.folder_all"), "#7B7B7B"
        # 나만 보는 폴더도 이름만 적는다(단추의 자물쇠가 알려 준다). 이름 뒤에
        # 붙인 글은 폴더가 아닌 다른 분류처럼 읽혔다.
        name = f.get("name") or i18n.t("main.folder_default_name")
        return name, f.get("color") or config.DEFAULT_COLOR

    def _show_folder_selector(self) -> None:
        menu = self._folder_selector_menu()
        menu.setAttribute(Qt.WA_NoMouseReplay)
        menu.exec(self._folder_chip.mapToGlobal(
            QPoint(0, self._folder_chip.height())))

    def _folder_selector_menu(self) -> QMenu:
        """좁은 창의 펼침 칸: 옆줄과 같은 곳들(거르기, 폴더, 휴지통, 수정 이력).
        '설정'은 상단바의 단추로 연다(_narrow_settings_btn)."""
        menu = QMenu(self._folder_chip)
        for place, icon in ((shell.PLACE_ALL, "list"), (shell.PLACE_SHOWN, "eye_on"),
                            (shell.PLACE_HIDDEN, "eye_off"), (shell.PLACE_REMIND, "bell"),
                            (shell.PLACE_TODO, "todo")):
            add_centered_menu_action(
                menu, svg_icon(icon), i18n.t(f"main.place_{place}"),
                lambda *_a, p=place: self._choose_place(p, ""),
                checked=self._place == place)
        folders = sorted(
            self._folders.values(),
            key=lambda f: sort_key(f.get("name") or ""),
        )
        if folders:
            menu.addSeparator()
            for f in folders:
                name = f.get("name") or i18n.t("main.folder_default_name")
                color = f.get("color") or config.DEFAULT_COLOR
                # 나만 보는 폴더는 폴더 색의 자물쇠로 표시한다. 다른 폴더와 같은
                # 줄에 같은 꼴(색 표시와 이름)로 놓여 폴더로 읽힌다.
                icon = (folder_lock_icon(color) if f.get("private_owner")
                        else color_swatch_icon(color))
                fid = f["id"]
                add_centered_menu_action(
                    menu, icon, name,
                    lambda _fid=fid: self._select_folder(_fid))
            add_centered_menu_action(
                menu, None, i18n.t("main.folder_uncategorized"),
                lambda: self._select_folder(FOLDER_NONE))
        menu.addSeparator()
        add_centered_menu_action(
            menu, svg_icon("plus"), i18n.t("main.menu_new_folder"),
            self._create_folder_dialog)
        menu.addSeparator()
        if self._trash_days and self._connected:
            add_centered_menu_action(
                menu, svg_icon("trash"), i18n.t("main.folder_trash"),
                self.open_trash)
        add_centered_menu_action(
            menu, svg_icon("clock"), i18n.t("main.rail_history"), self._open_history)
        return menu

    def _show_folder_menu(self, folder_id: str | None = None,
                          global_pos: QPoint | None = None) -> None:
        """폴더 하나의 메뉴(옆줄의 폴더 줄을 오른쪽 단추로 누름)."""
        cf = folder_id or self._current_folder
        is_real = cf not in (FOLDER_ALL, FOLDER_NONE, "") and cf in self._folders
        if is_real and (self._place != shell.PLACE_FOLDER or self._current_folder != cf):
            self._select_folder(cf)
        menu = QMenu(self)
        menu.setStyleSheet(theme.ALIGNED_MENU_QSS)      # 인쇄 줄도 같은 그림 칸에
        add_centered_menu_action(
            menu, svg_icon("eye_on"), i18n.t("main.menu_folder_show_all"),
            lambda: self._bulk_set_folder_visibility(True))
        add_centered_menu_action(
            menu, svg_icon("eye_off"), i18n.t("main.menu_folder_hide_all"),
            lambda: self._bulk_set_folder_visibility(False))
        add_centered_menu_action(
            menu, svg_icon("clock"), i18n.t("main.menu_folder_history"),
            self._open_folder_history)
        if is_real:
            menu.addSeparator()
            if cf in self._local.state.folder_icons:
                add_centered_menu_action(
                    menu, svg_icon("unfold"),
                    i18n.t("main.menu_folder_icon_remove"),
                    lambda: self._remove_folder_icon(cf))
            else:
                add_centered_menu_action(
                    menu, svg_icon("folder"),
                    i18n.t("main.menu_folder_icon_place"),
                    lambda: self._place_folder_icon(cf))
            self._add_print_menu(menu, lambda f=cf: [
                nid for nid in self._visible_card_order() if
                (self._notes.get(nid, {}).get("folder_id") or None) == f])
            menu.addSeparator()
            add_centered_menu_action(
                menu, None, i18n.t("main.menu_folder_edit"),
                self._edit_current_folder)
            add_centered_menu_action(
                menu, None, i18n.t("main.menu_folder_delete"),
                self._delete_current_folder)
        edit_menu.run_menu(menu, global_pos if global_pos is not None
                           else self._folder_chip.mapToGlobal(
                               QPoint(0, self._folder_chip.height())))
        menu.deleteLater()

    def _select_folder(self, folder_id: str) -> None:
        if folder_id == FOLDER_ALL:
            self._choose_place(shell.PLACE_ALL, "")
        elif folder_id == FOLDER_NONE:
            self._choose_place(shell.PLACE_NONE, "")
        else:
            self._choose_place(shell.PLACE_FOLDER, folder_id)

    def _choose_place(self, place: str, folder_id: str = "") -> None:
        """옆줄에서 고른 곳을 보인다. 거르기와 폴더는 하나만 고른다."""
        if place == shell.PLACE_TRASH:
            self.open_trash()
            return
        if place == shell.PLACE_FOLDER and folder_id not in self._folders:
            place = shell.PLACE_ALL
        self._place = place
        self._current_folder = (folder_id if place == shell.PLACE_FOLDER
                                else FOLDER_NONE if place == shell.PLACE_NONE
                                else FOLDER_ALL)
        self._list_mode = (place if place in (LIST_SHOWN, LIST_HIDDEN, LIST_REMIND, LIST_TODO)
                           else LIST_ALL)
        self._todo_recent.clear()
        self._todo_order.clear()
        self._todo_titles.clear()
        if place == shell.PLACE_TODO:
            self._exit_selection_mode()
        self._show_view()
        self._refresh_folder_chip()
        self._apply_search_filter()

    def _create_folder_dialog(self) -> None:
        if not self._require_online():
            return
        dlg = FolderEditDialog(title=i18n.t("main.dialog_new_folder_title"), parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        name = dlg.name() or i18n.t("main.folder_new_default_name")
        self._client.create_folder(name, dlg.color(), dlg.private())

    def _edit_current_folder(self) -> None:
        f = self._folders.get(self._current_folder)
        if f is None or not self._require_online():
            return
        dlg = FolderEditDialog(
            title=i18n.t("main.dialog_edit_folder_title"),
            name=f.get("name") or "",
            color=f.get("color") or config.DEFAULT_COLOR,
            private=bool(f.get("private_owner")),
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        kwargs: dict = {}
        new_name = dlg.name() or (f.get("name") or "")
        if new_name != f.get("name"):
            kwargs["name"] = new_name
        if dlg.color() != f.get("color"):
            kwargs["color"] = dlg.color()
        if dlg.private() != bool(f.get("private_owner")):
            kwargs["private"] = dlg.private()
        if kwargs:
            self._client.update_folder(f["id"], **kwargs)

    def _delete_current_folder(self) -> None:
        self._delete_folder(self._current_folder)

    def _delete_folder(self, folder_id: str) -> None:
        """폴더를 지운다(묻고 나서). 메인 창의 메뉴와 폴더 아이콘의 메뉴가 함께 쓴다."""
        f = self._folders.get(folder_id)
        if f is None or not self._require_online():
            return
        if not confirm.ask(
                self, i18n.t("main.msg_folder_delete_title"),
                i18n.t("main.msg_folder_delete_body", name=f.get('name', '')),
                detail=i18n.t("main.msg_folder_delete_detail"),
                action=i18n.t("common.btn_delete"), danger=True):
            return
        self._client.delete_folder(f["id"])

    def _bulk_set_folder_visibility(self, visible: bool) -> None:
        for note_id, note in self._notes.items():
            if not self._note_in_current_folder(note):
                continue
            self._set_note_visibility(note_id, visible)

    def _open_folder_history(self) -> None:
        self._open_history()

    def _note_in_current_folder(self, note: dict) -> bool:
        cf = self._current_folder
        nfid = note.get("folder_id") or None
        if cf == FOLDER_ALL:
            return True
        if cf == FOLDER_NONE:
            return nfid is None
        return nfid == cf

    def _on_lock_granted(self, note_id: str) -> None:
        self._locks[note_id] = self._client.nickname()
        # 복원용으로 잡은 잠금이면 스냅샷만 푸시하고 곧바로 해제한다(편집 모드로 열지 않음).
        pending_content = self._pending_restore.pop(note_id, None)
        if pending_content is not None:
            note = self._notes.get(note_id)
            if note is None:
                self._client.release_lock(note_id)
                return
            self._client.update_note(
                note_id,
                pending_content,
                note.get("color", config.DEFAULT_COLOR),
                int(note.get("width", config.DEFAULT_NOTE_WIDTH)),
                int(note.get("height", config.DEFAULT_NOTE_HEIGHT)),
                int(note.get("version", 1)),
            )
            self._client.release_lock(note_id)
            self._status.showMessage(i18n.t("main.status_note_restored"), 4000)
            return
        resend = self._pending_resend.pop(note_id, None)
        by_agent_now = self._resend_agents.pop(note_id, "")
        if resend is not None:
            note = self._notes.get(note_id)
            if note is None:
                self._client.release_lock(note_id)
                if not by_agent_now:
                    self._keep_as_new_note(resend)
                return
            self._send_lost_widgets(note_id, resend, by_agent_now)
            self._client.update_note(
                note_id, resend,
                note.get("color", config.DEFAULT_COLOR),
                int(note.get("width", config.DEFAULT_NOTE_WIDTH)),
                int(note.get("height", config.DEFAULT_NOTE_HEIGHT)),
                int(note.get("version", 1)),
            )
            self._client.release_lock(note_id)
            uploaded = self._draft_uploads.pop(note_id, None)
            if uploaded is not None:
                self._finish_draft(uploaded)
            if note_id in self._recovery_notes:
                # 새 메모로 남겼다는 안내가 이미 떠 있다.
                self._recovery_notes.discard(note_id)
            elif uploaded is None and not by_agent_now:
                self._status.showMessage(
                    i18n.t("main.status_unsent_resent"), 6000)
            return
        w = self._stickies.get(note_id)
        if w is not None:
            w.enter_edit_mode()
        self._agent.lock_answered(note_id)

    def _on_lock_denied(self, note_id: str, holder: str) -> None:
        if self._todo_jobs.get(note_id):
            self._drop_todo_jobs(note_id, i18n.t(
                "error.locked", holder=holder or i18n.t("main.other_user")))
        # 다시 보내려던 글: 그 사이 다른 사람이 잡았다. 새 메모로 남긴다.
        resend = self._pending_resend.pop(note_id, None)
        if self._resend_agents.pop(note_id, ""):
            uploaded = self._draft_uploads.pop(note_id, None)
            if uploaded is not None:
                self._finish_draft(uploaded)
            self._agent.resend_refused(note_id, holder)
            return
        if resend is not None:
            uploaded = self._draft_uploads.pop(note_id, None)
            if uploaded is not None:
                self._finish_draft(uploaded)
            self._keep_as_new_note(
                resend, private=self._note_is_private(self._notes.get(note_id)))
            return
        # 복원 대기 중 거부면 조용히 넘기지 말고 복원 불가를 알린다.
        if self._pending_restore.pop(note_id, None) is not None:
            confirm.notify(
                self,
                i18n.t("main.msg_restore_unavailable_title"),
                i18n.t("main.msg_restore_locked_body",
                       holder=holder or i18n.t("main.other_user")),
            )
            return
        w = self._stickies.get(note_id)
        if w is not None:
            if not holder and w.deny_agent(*self._agent.why_denied(note_id)):
                return
            w.show_lock_denied(holder or i18n.t("main.other_user"))

    def _on_restore_requested(self, note_id: str, content: str) -> None:
        """표준 lock → update → release 흐름으로 처리해야 서버가 롤백에 대한
        새 이력 항목을 만들고 모든 클라이언트가 변경을 받아 본다."""
        if note_id not in self._notes:
            confirm.notify(
                self, i18n.t("main.msg_restore_unavailable_title"),
                i18n.t("main.msg_restore_note_gone_body"))
            return
        if not self._require_online():
            return
        self._pending_restore[note_id] = content
        self._client.acquire_lock(note_id)

    def _on_revive_requested(self, content: str, color: str) -> None:
        """삭제된 메모를 그 시점의 본문으로 새 메모에 되살린다.

        삭제된 메모가 나만 보던 것이었는지는 이력에 남지 않는다. 남에게 보이면
        안 되는 글일 수 있으므로 나만 보는 메모로 만든다(공개는 사용자가 바꾼다)."""
        if not self._require_online():
            return
        # 메모 색은 견본 밖의 색일 수도 있다('다른 색'). 색이 아닌 값만 바꾼다.
        if not QColor(color or "").isValid():
            color = self._settings.default_note_color or config.DEFAULT_COLOR
        width, height = config.DEFAULT_NOTE_WIDTH, config.DEFAULT_NOTE_HEIGHT
        pos = self._new_note_position(width, height, None)
        self._recreate_queue.append({
            "content": html_guard.clean(content or ""), "color": color,
            "width": width, "height": height, "folder_id": None,
            "private": True, "pos": (pos.x(), pos.y()), "hidden": False,
            "front": True,
        })
        self._client.create_note(
            color, width, height, folder_id=None,
            private_owner=self._client.nickname(), quiet=True)
        self._status.showMessage(i18n.t("main.status_revived"), 6000)

    def duplicate_note(self, note_id: str) -> None:
        """메모를 복제한다. 글, 색, 크기, 폴더, 공개 범위가 같은 새 메모를 원본 옆에 만든다.

        알림, 공지, 붙여 둔 창 같은 메모 밖의 것은 옮기지 않는다. 메모 안의 위젯은 내용이
        같은 새 위젯으로 만든다(위젯은 메모 하나에만 속하므로 원본과 따로 움직인다)."""
        note = self._notes.get(note_id)
        if note is None or not self._require_online():
            return
        w = self._stickies.get(note_id)
        content, copies = self.copy_of_note(note_id)
        color = note.get("color") or config.DEFAULT_COLOR
        st = self._local.state.get_note_state(note_id)
        width = int(st.w or note.get("width") or config.DEFAULT_NOTE_WIDTH)
        height = int(st.h or note.get("height") or config.DEFAULT_NOTE_HEIGHT)
        if w is not None and w.isVisible() and not w.is_folded():
            # 원본을 가리지 않게 조금 비켜 놓는다.
            pos = self._new_note_position(
                width, height, w.pos() + QPoint(NEW_NOTE_STEP, NEW_NOTE_STEP)
                + NEW_NOTE_CURSOR_INSET)
        else:
            pos = self._new_note_position(width, height, None)
        folder_id = note.get("folder_id") if note.get("folder_id") in self._folders else None
        private = bool(note.get("private_owner"))
        self._recreate_queue.append({
            "content": content, "color": color, "width": width, "height": height,
            "folder_id": folder_id, "private": private, "pos": (pos.x(), pos.y()),
            "hidden": False, "front": True, "widgets": copies,
        })
        self._client.create_note(
            color, width, height, folder_id=folder_id,
            private_owner=self._client.nickname() if private else None, quiet=True)
        self._status.showMessage(i18n.t("main.status_duplicated"), 6000)

    def copy_of_note(self, note_id: str) -> tuple[str, list[tuple[str, dict]]]:
        """복제할 메모의 본문과 위젯들. 위젯은 내용이 같은 새 id 의 것이다."""
        w = self._stickies.get(note_id)
        content = (w.content_now() if w is not None
                   else (self._notes[note_id].get("content") or ""))
        return self._copy_widgets(content, {
            wid: data for wid, data in self._widgets_in(content).items()
            if self._widget_store.get(wid, ("",))[0] == note_id})

    def _on_lock_held(self, note_id: str, holder: str) -> None:
        self._locks[note_id] = holder
        if self._edit_handled.get(note_id) != holder:
            self._edit_handled.pop(note_id, None)
        w = self._stickies.get(note_id)
        if w is not None:
            w.set_lock_holder(holder)
        self._refresh_card_marks(note_id)

    def _on_lock_released(self, note_id: str) -> None:
        self._locks.pop(note_id, None)
        self._edit_handled.pop(note_id, None)
        self._refresh_card_marks(note_id)
        w = self._stickies.get(note_id)
        if w is not None:
            if (w.is_editing() and note_id not in self._offline_edit_ids
                    and not self._is_local_note(note_id)):
                # 내가 편집 중인데 잠금이 풀렸다: 오래 손대지 않아 공유 PC 가
                # 거둔 것이다(내가 끝낸 편집이면 이미 편집 중이 아니다). 편집을
                # 끝내고, 보내지 못한 글이 있으면 잠금을 다시 받아 보낸다.
                unsent = w.lock_lost()
                if unsent is not None:
                    self._pending_resend[note_id] = unsent
                    self._client.acquire_lock(note_id)
            w.set_lock_holder(None)

    def _on_user_joined(self, nickname: str) -> None:
        if nickname not in self._users:
            self._users.append(nickname)
        self._local.state.touch_user(nickname, joined=True)
        self._local.save()
        self._refresh_people()
        self._refresh_status_text()
        self._refresh_sessions_dialog()
        self._status.showMessage(i18n.t("main.status_user_joined", nick=nickname), 3000)

    def _refresh_people(self) -> None:
        """처음 접속한 사람도 '@' 뒤의 이름 목록에 나오게 한다."""
        me = self._client.nickname()
        people = [p for p in self._reminder_people([]) if p != me]
        for nid, w in self._stickies.items():
            w.set_people([] if self._note_is_private(self._notes.get(nid)) else people)

    def _on_user_left(self, nickname: str) -> None:
        if nickname in self._users:
            self._users.remove(nickname)
        # 참가자 대화상자가 last_seen_at 이 아니라 last_disconnected_at 으로
        # 세션 종료 시각을 보여주므로, 여기서 disconnect 시점을 명시적으로 찍는다.
        self._local.state.touch_user(
            nickname, joined=False, disconnected=True)
        self._local.save()
        self._refresh_status_text()
        self._refresh_sessions_dialog()
        self._status.showMessage(i18n.t("main.status_user_left", nick=nickname), 3000)

    def _on_history_appended(self, entry: dict) -> None:
        if self._history_viewer is not None and self._history_viewer.isVisible():
            self._history_viewer.append_entry(entry)

    def _on_history_list(self, _note_id: str, entries: list) -> None:
        if self._history_viewer is not None:
            self._history_viewer.set_entries(entries)

    def _on_note_announced(self, entry: dict) -> None:
        """다른 사람이 공개 메모를 새로 만들었다.

        남의 '나만 보기' 메모는 이 PC 로 오지 않으므로 여기 닿는 것은 모두
        내가 볼 수 있는 메모다. 내가 만든 것은 알리지 않는다. 만든 사람이 알리지
        않기로 한 것은 여기까지 오지 않는다(client_base)."""
        who = str(entry.get("user") or "")
        if (not who or who == self._client.nickname()
                or not self._settings.notify_new_note):
            return
        self._announce[who] = self._announce.get(who, 0) + 1
        self._announce_timer.start()

    def _on_note_shared(self, entry: dict) -> None:
        """다른 사람이 나만 보던 메모를 공개로 바꿨다(폴더째 공개한 경우 포함)."""
        who = str(entry.get("user") or "")
        if (not who or who == self._client.nickname()
                or not self._settings.notify_new_note):
            return
        self._announce_shared[who] = self._announce_shared.get(who, 0) + 1
        self._announce_timer.start()

    def _on_note_edited(self, entry: dict) -> None:
        """다른 사람이 메모를 고치고 편집을 마쳤다.

        호스트는 편집이 끝나 잠금을 풀 때, 내용이나 색이 달라졌으면 이력 항목을
        한 번 보낸다. 편집 중에 저장된 글로 이미 알렸으면 다시 알리지 않는다."""
        self._announce_edit(
            str(entry.get("user") or ""), str(entry.get("note_id") or ""),
            str(entry.get("content_before") or ""),
            str(entry.get("content_after") or ""))

    def _notice_live_edit(self, old: dict | None, new: dict) -> None:
        """다른 사람이 편집 중에 저장한 글을 받았다.

        편집이 끝날 때 오는 이력 항목만 기다리면, 쓰던 사람이 메모에 커서를 둔
        동안에는 글이 바뀌어도 알림이 없다. 폴더, 공개 범위, 크기만 바뀐 것은
        내용이 같으므로 여기서 알리지 않는다."""
        if old is None or self._client.quiet_update:
            return
        before = str(old.get("content") or "")
        after = str(new.get("content") or "")
        if before != after:
            self._announce_edit(str(new.get("updated_by") or ""),
                                str(new.get("id") or ""), before, after)

    def _announce_edit(self, who: str, note_id: str, before: str,
                       after: str) -> None:
        """다른 사람의 수정을 알린다. 편집 한 번에 한 번이고, 글자마다 알리지 않는다.

        빈 메모에 처음 글을 채운 것은 알리지 않는다. 새 메모는 만들 때 이미
        알렸고, 지웠다 되돌린 메모와 사본에서 가져온 메모도 이 길로 채워진다."""
        if (not who or not note_id or who == self._client.nickname()
                or not self._settings.notify_note_edit):
            return
        now = time.monotonic()
        key = (who, note_id)
        last = self._edit_notified.get(key)
        if len(self._edit_notified) > 200:
            self._edit_notified = {
                k: t for k, t in self._edit_notified.items()
                if now - t < self._EDIT_NOTICE_COOLDOWN}
        # 잇달아 고치는 동안에는 조용한 시간이 이어진다.
        self._edit_notified[key] = now
        if self._locks.get(note_id) == who:
            # 그 사람이 지금 편집 중이다. 이번 편집은 한 번만 다룬다.
            if self._edit_handled.get(note_id) == who:
                return
            self._edit_handled[note_id] = who
        if not before.strip():
            return
        if last is not None and now - last < self._EDIT_NOTICE_COOLDOWN:
            return
        title = (html_to_plain(after).strip().splitlines() or [""])[0].strip()
        if len(title) > self._NOTICE_TITLE_MAX:
            title = title[:self._NOTICE_TITLE_MAX].rstrip() + "…"
        self._announce_edited.setdefault(who, {})[note_id] = title
        self._announce_timer.start()

    def _flush_announcements(self) -> None:
        created, self._announce = self._announce, {}
        shared, self._announce_shared = self._announce_shared, {}
        edited, self._announce_edited = self._announce_edited, {}
        for who, notes in edited.items():
            titles = list(notes.values())
            if len(titles) > 1:
                text = i18n.t("main.notify_edited_notes", name=who,
                              count=len(titles))
            elif titles[0]:
                text = i18n.t("main.notify_edited_titled", name=who,
                              title=titles[0])
            else:
                text = i18n.t("main.notify_edited_note", name=who)
            self._show_notification(text)
        for who, count in created.items():
            self._show_notification(
                i18n.t("main.notify_new_note", name=who) if count == 1
                else i18n.t("main.notify_new_notes", name=who, count=count))
        for who, count in shared.items():
            self._show_notification(
                i18n.t("main.notify_shared_note", name=who) if count == 1
                else i18n.t("main.notify_shared_notes", name=who, count=count))

    def _show_notification(self, text: str, warn: bool = False) -> None:
        """화면 오른쪽 아래에 잠깐 알린다. 메인 창이 열려 있으면 상태줄에도 남는다.

        Windows 알림을 쓰지 않는다. Windows 설정에서 알림을 꺼 둔 PC 에서는
        아무것도 뜨지 않았다(app/ui/toast.py)."""
        self._toasts.show_text(text, warn=warn)
        self._status.showMessage(text, 6000)

    def _append_card(self, note: dict) -> None:
        if note["id"] in self._cards:
            self._cards[note["id"]].update_from(
                note,
                visible=not self._local.state.get_note_state(note["id"]).hidden,
            )
            self._cards[note["id"]].set_folder_context(
                self._folder_context_for_cards())
            return
        card = NoteCard(
            note,
            visible=not self._local.state.get_note_state(note["id"]).hidden,
        )
        card.set_folder_context(self._folder_context_for_cards())
        card.set_square(self._settings.notes_view_layout == VIEW_GRID)
        card.set_view(self._settings.notes_view_density,
                      self._settings.notes_view_layout)
        self._refresh_card_marks(note["id"], card)
        if self._selection_mode:
            card.set_selection_mode(True)
        card.clicked.connect(self._on_card_clicked)
        card.rangeClickRequested.connect(self._on_card_range_click)
        card.toggleVisibility.connect(self._toggle_visibility_from_card)
        card.deleteRequested.connect(self._delete_note_confirm)
        card.duplicateRequested.connect(self.duplicate_note)
        card.historyRequested.connect(self._open_history_for)
        card.privateToggleRequested.connect(self._on_card_private_toggled)
        card.moveToFolderRequested.connect(self._on_card_move_to_folder)
        card.dragRequested.connect(self._start_card_drag)
        card.set_draggable(True)
        self._cards[note["id"]] = card
        self._cards_layout.addWidget(card)

    def _refresh_card_marks(self, note_id: str | None = None,
                            card: NoteCard | None = None) -> None:
        """목록 카드의 상태 그림: 알림, 체크 해제 예약, 편집 중인 사람."""
        st = self._local.state
        me = self._client.nickname()
        ids = [note_id] if note_id else list(self._cards)
        for nid in ids:
            c = card if card is not None else self._cards.get(nid)
            if c is None:
                continue
            shared = st.shared_reminders.get(nid)
            remind = nid in st.reminders or bool(
                shared and (rm.is_target(shared, me) or shared.get("set_by") == me))
            holder = self._locks.get(nid) or ""
            c.set_marks(remind=remind, reset=nid in st.check_resets,
                        editing=holder if holder and holder != me else "",
                        folded=bool(getattr(st.notes.get(nid), "folded", False)))

    def _remind_note_ids(self) -> set[str]:
        """알림이나 체크 해제 예약을 건 메모(공유 알림은 내가 받거나 내가 건 것)."""
        st = self._local.state
        me = self._client.nickname()
        ids = set(st.reminders) | set(st.check_resets)
        ids |= {nid for nid, e in st.shared_reminders.items()
                if rm.is_target(e, me) or e.get("set_by") == me}
        return ids & set(self._notes)

    def _folder_context_for_cards(self) -> list[tuple[str, str]]:
        return self._plain_folder_context()

    def _plain_folder_context(self) -> list[tuple[str, str]]:
        return [
            (fid, (i18n.t("main.folder_private_label",
                          name=f.get("name") or i18n.t("main.folder_default_name"))
                   if f.get("private_owner")
                   else (f.get("name") or i18n.t("main.folder_default_name"))))
            for fid, f in sorted(
                self._folders.items(),
                key=lambda kv: sort_key(kv[1].get("name") or ""))
        ]

    def _on_select_mode_toggled(self, on: bool) -> None:
        self._selection_mode = on
        if not on:
            self._selected_notes.clear()
            self._selection_anchor = None
        for card in self._cards.values():
            card.set_selection_mode(on)
            card.set_selected(False)
        self._bulk_bar.setVisible(on)
        self._refresh_bulk_bar()
        if on:
            self._status.showMessage(
                i18n.t("main.status_selection_hint"),
                4000)

    def _refresh_bulk_bar(self) -> None:
        count = len(self._selected_notes)
        self._bulk_count_lbl.setText(i18n.t("main.bulk_selected_count", count=count))
        for btn in (self._bulk_folder_btn,
                    self._bulk_private_btn,
                    self._bulk_delete_btn):
            btn.setEnabled(count > 0)
        visible_ids = self._visible_card_ids()
        all_selected = (
            bool(visible_ids)
            and visible_ids.issubset(self._selected_notes))
        self._bulk_select_all_btn.setText(
            i18n.t("main.bulk_deselect_all") if all_selected
            else i18n.t("main.bulk_select_all"))

    def _visible_card_ids(self) -> set[str]:
        return {nid for nid, c in self._cards.items()
                if c.isVisible()}

    def _visible_card_ids_ordered(self) -> list[str]:
        """Shift+Click 범위가 사용자가 보는 순서와 일치하도록 화면 순서대로 반환한다."""
        visible = [(nid, c) for nid, c in self._cards.items()
                   if c.isVisible()]
        visible.sort(key=lambda x: self._cards_layout.indexOf(x[1]))
        return [nid for nid, _ in visible]

    def _on_card_range_click(self, note_id: str) -> None:
        """anchor 와 이번 클릭 사이의 가시 카드를 양 끝 포함으로 선택한다.
        anchor 가 없으면 단일 토글로 폴백한다."""
        if not self._selection_mode:
            return
        anchor = self._selection_anchor
        if anchor is None or anchor == note_id:
            self._on_card_clicked(note_id)
            return
        ordered = self._visible_card_ids_ordered()
        if anchor not in ordered or note_id not in ordered:
            self._on_card_clicked(note_id)
            return
        a_idx = ordered.index(anchor)
        n_idx = ordered.index(note_id)
        if a_idx > n_idx:
            a_idx, n_idx = n_idx, a_idx
        for rid in ordered[a_idx:n_idx + 1]:
            self._selected_notes.add(rid)
            card = self._cards.get(rid)
            if card is not None:
                card.set_selected(True)
        # 연속 Shift+Click 이 최근 끝점에서 계속 확장되도록 대상을 새 anchor 로 둔다.
        self._selection_anchor = note_id
        self._refresh_bulk_bar()

    def _select_all_via_shortcut(self) -> None:
        if self._place == shell.PLACE_TODO:
            return
        if not self._selection_mode:
            self._select_btn.setChecked(True)
        visible_ids = self._visible_card_ids()
        if not visible_ids:
            return
        self._selected_notes |= visible_ids
        for nid, card in self._cards.items():
            card.set_selected(nid in self._selected_notes)
        self._refresh_bulk_bar()

    def _bulk_select_all(self) -> None:
        visible_ids = self._visible_card_ids()
        all_selected = (
            bool(visible_ids)
            and visible_ids.issubset(self._selected_notes))
        if all_selected:
            self._selected_notes -= visible_ids
        else:
            self._selected_notes |= visible_ids
        for nid, card in self._cards.items():
            card.set_selected(nid in self._selected_notes)
        self._refresh_bulk_bar()

    def _bulk_show_folder_menu(self) -> None:
        if not self._selected_notes:
            return
        menu = QMenu(self._bulk_folder_btn)
        add_centered_menu_action(
            menu, None, i18n.t("main.folder_uncategorized"),
            lambda: self._bulk_apply_folder(None))
        if self._folders:
            menu.addSeparator()
            for fid, fname in self._folder_context_for_cards():
                add_centered_menu_action(
                    menu, None, fname,
                    lambda _fid=fid: self._bulk_apply_folder(_fid))
        menu.exec(self._bulk_folder_btn.mapToGlobal(
            QPoint(0, -menu.sizeHint().height())))

    def _bulk_apply_folder(self, folder_id) -> None:
        ids = [nid for nid in self._selected_notes if nid in self._notes]
        if self._move_notes_to_folder(ids, folder_id):
            self._exit_selection_mode()

    def _move_notes_to_folder(self, ids: list, folder_id, agent: str = "") -> bool:
        """메모 여러 개를 폴더로(``None`` 이면 미분류로) 옮긴다. 옮겼으면 True."""
        if not self._require_online():
            return False
        locked = [nid for nid in ids
                  if self._move_blocked_by(nid, folder_id)]
        if locked:
            self._show_notification(
                i18n.t("error.locked",
                       holder=self._locked_by_other(locked[0])), True)
            ids = [nid for nid in ids if nid not in locked]
            if not ids:
                return False
        for nid in ids:
            note = self._notes[nid]
            note["folder_id"] = folder_id
            card = self._cards.get(nid)
            if card is not None:
                card.update_from(
                    note,
                    visible=not self._local.state.get_note_state(nid).hidden,
                )
            self._client.set_note_folder(nid, folder_id, **by_agent(agent))
            self._sync_note_shown(nid)
        self._apply_search_filter()
        self._refresh_folder_icons()
        target = ((self._folders.get(folder_id, {}) or {}).get("name")
                  if folder_id else i18n.t("main.folder_uncategorized"))
        self._status.showMessage(
            i18n.t("main.bulk_moved", count=len(ids), folder=target),
            4000)
        return True

    # ── 목록의 메모를 옆줄의 폴더로 끌어다 놓기 ──

    def _card_drag_ids(self, note_id: str) -> list[str]:
        """이 카드를 끌면 함께 옮길 메모. 선택한 카드를 끌면 선택한 것 모두(목록에 놓인
        차례), 아니면 그 카드 하나다."""
        if self._selection_mode and note_id in self._selected_notes:
            picked = [n for n in self._visible_card_order()
                      if n in self._selected_notes and n in self._notes]
            return picked or [note_id]
        return [note_id] if note_id in self._notes else []

    def _start_card_drag(self, note_id: str) -> None:
        card = self._cards.get(note_id)
        ids = self._card_drag_ids(note_id)
        if card is None or not ids or self._rail.isHidden():
            return              # 옆줄이 없으면(좁은 창) 놓을 곳이 없다
        shell.run_drag(shell.notes_drag(card, ids, self._note_title(self._notes[ids[0]], 24)))

    def _on_notes_dropped(self, folder_key: str, ids: list) -> None:
        """끌어 온 메모를 옆줄의 폴더(빈 글이면 미분류)에 놓았다."""
        folder_id = folder_key or None
        if folder_id is not None and folder_id not in self._folders:
            return
        ids = [n for n in ids if n in self._notes
               and (self._notes[n].get("folder_id") or None) != folder_id]
        if not ids:
            return              # 이미 그 폴더에 있다
        picked = self._selection_mode and any(n in self._selected_notes for n in ids)
        if len(ids) == 1:
            self._on_card_move_to_folder(ids[0], folder_id)
            moved = (self._notes[ids[0]].get("folder_id") or None) == folder_id
        else:
            moved = self._move_notes_to_folder(ids, folder_id)
        if moved and picked:
            self._exit_selection_mode()     # 선택한 것을 옮겼다('폴더로 이동' 단추와 같다)

    def _bulk_show_privacy_menu(self) -> None:
        menu = QMenu(self._bulk_private_btn)
        add_centered_menu_action(
            menu, svg_icon("lock", color="#3A3A3A"),
            i18n.t("main.menu_bulk_set_private"),
            lambda: self._bulk_apply_privacy(True))
        add_centered_menu_action(
            menu, None, i18n.t("main.menu_bulk_set_public"),
            lambda: self._bulk_apply_privacy(False))
        menu.exec(self._bulk_private_btn.mapToGlobal(
            QPoint(0, -menu.sizeHint().height())))

    def _bulk_apply_privacy(self, private: bool) -> None:
        if not self._require_online():
            return
        ids = [nid for nid in self._selected_notes if nid in self._notes]
        # 다른 사람이 편집 중인 메모는 바꾸지 않는다(그 사람의 창이 닫힌다).
        locked = [nid for nid in ids if self._locked_by_other(nid)]
        if locked:
            self._show_notification(
                i18n.t("error.locked",
                       holder=self._locked_by_other(locked[0])), True)
            ids = [nid for nid in ids if nid not in locked]
            if not ids:
                return
        for nid in ids:
            note = self._notes[nid]
            note["private_owner"] = (
                self._client.nickname() if private else None)
            card = self._cards.get(nid)
            if card is not None:
                card.update_from(
                    note,
                    visible=not self._local.state.get_note_state(nid).hidden,
                )
            w = self._stickies.get(nid)
            if w is not None:
                w.apply_server_state(note)
            self._client.set_note_privacy(nid, private)
        self._status.showMessage(
            i18n.t("main.bulk_privacy_on", count=len(ids)) if private
            else i18n.t("main.bulk_privacy_off", count=len(ids)),
            4000)
        self._exit_selection_mode()

    def _bulk_delete(self) -> None:
        ids = [nid for nid in self._selected_notes if nid in self._notes]
        if self._delete_many(ids):
            self._exit_selection_mode()

    def _delete_many(self, ids: list[str]) -> bool:
        """메모 여러 개를 지운다. 지우기를 보냈으면 True."""
        if not ids or not self._require_online():
            return False
        # 다른 사람이 편집 중인 메모는 지울 수 없다. 나머지만 지우고 따로 알린다.
        locked = [nid for nid in ids if self._locked_by_other(nid)]
        free = [nid for nid in ids if nid not in locked]
        if not free:
            self._tell_locked(self._locked_by_other(locked[0]))
            return False
        if self._trash_days:
            # 휴지통으로 간다. 되살릴 수 있으므로 묻지 않는다.
            self._delete_with_undo(
                free, i18n.t("main.bulk_trashed", count=len(free)))
        elif confirm.ask(
                self, i18n.t("main.msg_bulk_delete_title"),
                i18n.t("main.msg_bulk_delete_body", count=len(free)),
                detail=i18n.t("main.msg_delete_scope"),
                action=i18n.t("common.btn_delete"), danger=True):
            self._delete_with_undo(
                free, i18n.t("main.bulk_deleted", count=len(free)))
        else:
            return False
        if locked:
            confirm.notify(
                self, i18n.t("main.msg_delete_locked_title"),
                i18n.t("main.msg_bulk_locked_body", count=len(locked)))
        return True

    def delete_notes(self, note_ids: list[str]) -> None:
        """고른 메모들을 지운다(바탕화면의 아이콘과 폴더 창이 함께 쓴다)."""
        ids = [nid for nid in dict.fromkeys(note_ids) if nid in self._notes]
        if len(ids) == 1:
            self._delete_note_confirm(ids[0])
            return
        # 끊긴 동안 이 PC 에서만 쓴 메모는 이 PC 에서 바로 지운다.
        local = [nid for nid in ids
                 if self._notes[nid].get(LOCAL_MARK) == KIND_NEW]
        for nid in local:
            self._delete_local_note(nid)
        self._delete_many([nid for nid in ids if nid not in local])

    # ── 휴지통 ──────────────────────────────────────────────────────────

    def open_trash(self) -> None:
        """휴지통을 메인 창에 보인다(메모 목록과 같은 보기). 공유 PC 에 목록을 묻는다."""
        if not self._trash_days or not self._require_online():
            return
        if self.isHidden() or self.isMinimized():
            self.showNormal()
        self.raise_()
        if self._place != shell.PLACE_TRASH:
            self._exit_selection_mode()
            self._place = shell.PLACE_TRASH
            self._show_view()
            self._refresh_folder_chip()
        self._client.get_trash()

    def _build_trash_bar(self) -> QWidget:
        """휴지통 아래의 막대: 고른 수, 복원, 완전히 삭제, 휴지통 비우기."""
        bar = QWidget()
        bar.setObjectName("TrashBar")
        bar.setStyleSheet(
            "QWidget#TrashBar { background: #FFFFFF; border-top: 1px solid #EFEFEF; }"
            "QWidget#TrashBar QLabel { color: #4B5563; font-size: 12px; }")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 8, 16, 8)
        row.setSpacing(8)
        self._trash_note_lbl = QLabel("")
        row.addWidget(self._trash_note_lbl, 1)
        self._trash_restore_btn = QPushButton(i18n.t("trash.btn_restore"))
        self._trash_purge_btn = QPushButton(i18n.t("trash.btn_purge"))
        self._trash_empty_btn = QPushButton(i18n.t("trash.btn_empty"))
        for b in (self._trash_purge_btn, self._trash_empty_btn):
            b.setProperty("secondary", True)
            theme.refresh_style(b)
        for b in (self._trash_restore_btn, self._trash_purge_btn, self._trash_empty_btn):
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("QPushButton { padding: 6px 14px; min-height: 18px; }")
        self._trash_restore_btn.clicked.connect(
            lambda: self._restore_from_trash(self._trash_selected()))
        self._trash_purge_btn.clicked.connect(
            lambda: self._ask_purge(self._trash_selected()))
        self._trash_empty_btn.clicked.connect(self._ask_empty_trash)
        row.addWidget(self._trash_restore_btn)
        row.addWidget(self._trash_purge_btn)
        row.addWidget(self._trash_empty_btn)
        bar.hide()
        self._trash_bar = bar
        return bar

    def _show_view(self) -> None:
        """목록 자리에 고른 곳의 것(메모 목록, 할 일, 휴지통)을 놓는다."""
        on, todo = self._place == shell.PLACE_TRASH, self._place == shell.PLACE_TODO
        current = self._scroll.widget()
        want = (self._trash_container if on else self._todo_list if todo
                else self._cards_container)
        if current is not want:
            self._scroll.takeWidget()
            current.hide()
            self._scroll.setWidget(want)
            want.show()
        self._trash_bar.setVisible(on)
        self._select_btn.setVisible(not on and not todo)
        self._sort_btn.setVisible(not on)       # 휴지통은 삭제한 차례로만 놓는다
        self._size_btn.setVisible(not todo)     # 할 일은 보기 방식이 하나다
        self._view_toggle.setVisible(not todo)
        if on:
            self._bulk_bar.hide()
            self._apply_trash_filter()
        self._refresh_trash_bar()

    def _trash_selected(self) -> list[str]:
        return [nid for nid, c in self._trash_cards.items() if c.is_selected()]

    def _refresh_trash_bar(self) -> None:
        picked = len(self._trash_selected())
        self._trash_restore_btn.setEnabled(bool(picked))
        self._trash_purge_btn.setEnabled(bool(picked))
        self._trash_empty_btn.setEnabled(bool(self._trash_notes))
        self._trash_note_lbl.setText(
            i18n.t("main.bulk_selected_count", count=picked) if picked
            else i18n.t("trash.note", days=self._trash_days or 0))

    def _apply_trash_filter(self) -> None:
        query = self._search_query
        by_id = {n.get("id"): n for n in self._trash_notes}

        def shown() -> dict[str, bool]:
            out = {}
            for nid in self._trash_cards:
                plain = st.fold(html_to_plain((by_id.get(nid) or {}).get("content") or ""))
                title = next((ln for ln in plain.split("\n") if ln.strip()), "")
                out[nid] = self._search.matches((plain,), (title,))
            return out

        found = self._with_hangul_fallback(shown) if query else {
            nid: True for nid in self._trash_cards}
        visible = 0
        for nid, card in self._trash_cards.items():
            card.setVisible(found[nid])
            visible += found[nid]
        self._show_search_alt()
        self._place_count.setText(i18n.t("main.count_n", count=visible))
        empty = not visible
        self._empty_kind = "trash" if empty else ""
        self._empty_panel.setVisible(empty)
        self._scroll.setVisible(not empty)
        if empty:
            self._empty_title.setText(i18n.t(
                "main.empty_search_title", query=query[:24])
                if query else i18n.t("trash.empty"))
            self._empty_body.setText("")
            self._empty_body.hide()
            self._empty_action.setVisible(bool(query))
            self._empty_action.setText(i18n.t("main.empty_search_clear"))
            self._empty_kind = "search" if query else "trash"
        else:
            self._empty_action.show()

    def _on_trash_list(self, notes: list) -> None:
        """공유 PC 가 보낸 휴지통의 메모로 휴지통 자리의 카드를 다시 놓는다."""
        keep = {nid for nid, c in self._trash_cards.items() if c.is_selected()}
        for card in self._trash_cards.values():
            card.setParent(None)
            card.deleteLater()
        self._trash_cards.clear()
        # 방금 버린 것부터.
        self._trash_notes = sorted(
            (n for n in notes if isinstance(n, dict) and n.get("id")),
            key=lambda n: -int(n.get("deleted_at") or 0))
        s = self._settings
        for note in self._trash_notes:
            nid = note["id"]
            card = NoteCard(note, visible=True)
            card.set_plain(True)
            left = days_left(int(note.get("deleted_at") or 0), self._trash_days or 0)
            card.set_caption(i18n.t("trash.days_left", days=left),
                             str(note.get("deleted_by") or ""))
            card.set_square(s.notes_view_layout == VIEW_GRID)
            card.set_view(s.notes_view_density, s.notes_view_layout)
            card.set_selected(nid in keep)
            card.clicked.connect(self._on_trash_card_clicked)
            card.doubleClicked.connect(self._show_trash_preview)
            card.menuRequested.connect(self._on_trash_card_menu)
            card.deleteRequested.connect(lambda n: self._ask_purge([n]))
            self._trash_cards[nid] = card
            self._trash_layout.addWidget(card)
        self._refresh_view_mode()
        if self._place == shell.PLACE_TRASH:
            self._apply_trash_filter()
        self._refresh_trash_bar()
        self._refresh_rail()

    def _on_trash_card_clicked(self, note_id: str) -> None:
        card = self._trash_cards.get(note_id)
        if card is not None:
            card.set_selected(not card.is_selected())
        self._refresh_trash_bar()

    def _on_trash_card_menu(self, note_id: str, pos: QPoint) -> None:
        card = self._trash_cards.get(note_id)
        if card is not None and not card.is_selected():
            for c in self._trash_cards.values():
                c.set_selected(c is card)
            self._refresh_trash_bar()
        ids = self._trash_selected()
        menu = QMenu(self)
        add_centered_menu_action(menu, svg_icon("undo"), i18n.t("trash.btn_restore"),
                                 lambda: self._restore_from_trash(ids))
        add_centered_menu_action(menu, svg_icon("trash"), i18n.t("trash.btn_purge"),
                                 lambda: self._ask_purge(ids))
        edit_menu.run_menu(menu, pos)
        menu.deleteLater()

    def _show_trash_preview(self, note_id: str) -> None:
        note = next((n for n in self._trash_notes if n.get("id") == note_id), None)
        if note is None:
            return
        if self._trash_preview is None:
            self._trash_preview = TrashPreview(self)
            self._trash_preview.restoreRequested.connect(
                lambda nid: self._restore_from_trash([nid]))
        self._trash_preview.show_note(note, self._trash_days or 0)

    def _ask_purge(self, note_ids: list) -> None:
        if not note_ids:
            return
        if not confirm.ask(self, i18n.t("trash.btn_purge"),
                           i18n.t("trash.purge_body", count=len(note_ids)),
                           detail=i18n.t("trash.purge_detail"),
                           action=i18n.t("trash.btn_purge"), danger=True):
            return
        self._purge_from_trash(list(note_ids))

    def _ask_empty_trash(self) -> None:
        if not self._trash_notes:
            return
        if not confirm.ask(self, i18n.t("trash.btn_empty"),
                           i18n.t("trash.empty_body", count=len(self._trash_notes)),
                           detail=i18n.t("trash.purge_detail"),
                           action=i18n.t("trash.btn_empty"), danger=True):
            return
        self._empty_trash()

    def _on_trash_changed(self) -> None:
        # 휴지통을 보고 있을 때만 다시 묻는다(목록은 공유 PC 가 들고 있다).
        if self._place == shell.PLACE_TRASH and self._connected:
            self._client.get_trash()

    def _restore_from_trash(self, note_ids: list) -> None:
        if not self._require_online():
            return
        for nid in note_ids:
            self._client.restore_note(nid)

    def _purge_from_trash(self, note_ids: list) -> None:
        if not self._require_online():
            return
        for nid in note_ids:
            self._client.purge_note(nid)

    def _empty_trash(self) -> None:
        if self._require_online():
            self._client.empty_trash()

    def _exit_selection_mode(self) -> None:
        if not self._selection_mode:
            return
        # _on_select_mode_toggled 가 두 번 재귀되지 않도록 토글 시그널을 막는다.
        self._select_btn.blockSignals(True)
        self._select_btn.setChecked(False)
        self._select_btn.blockSignals(False)
        self._on_select_mode_toggled(False)

    def _on_card_private_toggled(self, note_id: str, private: bool, *,
                                 agent: str = "") -> None:
        """로컬 사본을 먼저 바꾸는 낙관적 갱신이라, MSG_SET_NOTE_PRIVACY 를
        무시하는 구버전 호스트와 통신해도 최소한 로컬 피드백은 보장된다."""
        if not self._require_online():
            return
        holder = self._locked_by_other(note_id)
        if holder:
            # 다른 사람이 쓰고 있다. 나만 보기로 바꾸면 그 사람의 창이 쓰던 글과
            # 함께 닫힌다. 공유 PC 도 거절하므로 화면을 먼저 바꾸지 않는다.
            self._show_notification(i18n.t("error.locked", holder=holder), True)
            return
        note = self._notes.get(note_id)
        if note is not None:
            note["private_owner"] = (
                self._client.nickname() if private else None)
            c = self._cards.get(note_id)
            if c is not None:
                c.update_from(
                    note,
                    visible=not self._local.state.get_note_state(note_id).hidden,
                )
            w = self._stickies.get(note_id)
            if w is not None:
                w.apply_server_state(note)
        self._client.set_note_privacy(note_id, private, **by_agent(agent))
        self._status.showMessage(
            i18n.t("main.status_note_private_on") if private
            else i18n.t("main.status_note_private_off"),
            4000)

    def _on_card_move_to_folder(self, note_id: str,
                                  folder_id) -> None:
        if not self._require_online():
            return
        holder = self._move_blocked_by(note_id, folder_id)
        if holder:
            self._show_notification(i18n.t("error.locked", holder=holder), True)
            return
        note = self._notes.get(note_id)
        if note is not None:
            note["folder_id"] = folder_id
            c = self._cards.get(note_id)
            if c is not None:
                c.update_from(
                    note,
                    visible=not self._local.state.get_note_state(note_id).hidden,
                )
        self._client.set_note_folder(note_id, folder_id)
        self._sync_note_shown(note_id)
        self._refresh_folder_icons()
        self._apply_search_filter()
        if folder_id is None:
            self._status.showMessage(i18n.t("main.status_note_moved_uncategorized"), 3000)
        else:
            fname = ((self._folders.get(folder_id, {}) or {}).get("name")
                     or i18n.t("main.folder_default_name"))
            self._status.showMessage(
                i18n.t("main.status_note_moved_folder", folder=fname), 3000)

    def _on_card_clicked(self, note_id: str) -> None:
        if self._selection_mode:
            if note_id in self._selected_notes:
                self._selected_notes.discard(note_id)
            else:
                self._selected_notes.add(note_id)
            card = self._cards.get(note_id)
            if card is not None:
                card.set_selected(note_id in self._selected_notes)
            # Shift+Click 이 범위 계산에 쓰도록 마지막 일반 클릭을 anchor 로 기록한다.
            self._selection_anchor = note_id
            self._refresh_bulk_bar()
            return
        if self.toggle_note_out(note_id):
            # 검색해서 연 메모는 찾던 글이 있는 자리를 보인다.
            self._show_found_in_note(note_id, self._search_alt or self._search_query)

    def _show_found_in_note(self, note_id: str, query: str) -> None:
        w = self._stickies.get(note_id)
        if w is not None and (query or "").strip():
            w.show_found(query)

    # ── 목록에서 메모 누르기: 꺼내기와 넣어 두기 ──

    def toggle_note_out(self, note_id: str) -> bool:
        """목록(메인 창, 폴더 창)에서 메모를 눌렀다. 펼쳐진 채 눈앞에 보이면 넣어
        두고, 아니면(숨김, 접힘, 닫힌 폴더 안, 다른 창에 가려짐) 펼쳐서 앞으로
        꺼낸다. 어느 메모든 누를 때 일어나는 일이 같다. 꺼냈으면 True."""
        if note_id not in self._notes:
            return False
        w = self._stickies.get(note_id)
        if w is not None and w.in_view():
            self._put_note_away(note_id)
            return False
        self._take_note_out(note_id)
        return True

    def _take_note_out(self, note_id: str) -> None:
        note = self._notes.get(note_id)
        if note is None:
            return              # 찾기 창이나 알림을 누른 사이 지워졌다
        st = self._local.state.get_note_state(note_id)
        w = self._stickies.get(note_id)
        in_closed = self._folder_closed(note.get("folder_id"))
        if self._all_hidden:
            self._shown_anyway.add(note_id)     # 숨기는 동안에도 꺼낸 메모는 보인다
        if note_id not in self._taken_out:
            # 꺼내기 전 상태. 가려져 있다가 다시 누른 때는 처음 것을 그대로 둔다.
            self._taken_out[note_id] = {
                "folder": in_closed and note_id not in self._peeked,
                "hidden": st.hidden and not in_closed,
                "folded": bool(w is not None and w.is_folded()),
            }
        if in_closed:
            # 닫힌 폴더는 그대로 두고 이 메모만 꺼낸다(폴더 창에서 꺼내 보기와 같다).
            self._peeked.add(note_id)
            self._sync_note_shown(note_id)
        elif st.hidden:
            self._local.state.set_note_state(note_id, hidden=False)
            self._local.save()
            card = self._cards.get(note_id)
            if card is not None:
                card.set_visible(True)
            self._sync_note_shown(note_id)
            self._apply_search_filter()
            self._refresh_folder_icons()
        if w is None:
            return
        w.setWindowOpacity(1.0)
        w.reveal()
        w.bring_to_front()
        w.flash()
        self._note_viewed(note_id)

    def _put_note_away(self, note_id: str) -> None:
        origin = self._taken_out.pop(note_id, None) or {}
        w = self._stickies.get(note_id)
        if origin.get("folder"):
            def back() -> None:
                self._peeked.discard(note_id)
                self._sync_note_shown(note_id, animate=True)
        elif origin.get("folded") and not origin.get("hidden"):
            if w is not None:
                w.fold()
            return
        else:
            def back() -> None:
                self._set_note_visibility(note_id, False)
        if origin.get("folded") and w is not None:
            # 접혀 있던 메모는 다시 접은 뒤 넣는다(다음에 꺼낼 때도 접힌 채로).
            w.fold()
            self._after_fold(w, back)
        else:
            back()

    def _after_fold(self, w, done, tries: int = 0) -> None:
        if (w.is_folded() and not w.fold_busy()) or tries > 40:
            done()
            return
        QTimer.singleShot(50, lambda: self._after_fold(w, done, tries + 1))

    def _toggle_visibility_from_card(self, note_id: str) -> None:
        st = self._local.state.get_note_state(note_id)
        # 현재 hidden 값을 새 visible 로 넘겨 가시 상태를 뒤집는다.
        self._set_note_visibility(note_id, st.hidden)

    def _delete_with_undo(self, note_ids: list[str], message: str) -> None:
        """메모를 지우고 잠깐 '되돌리기'를 보인다.

        되돌리면 같은 내용·색·폴더로 새 메모를 만든다(지운 메모의 이력은
        돌아오지 않는다). 내 바탕화면 위치도 그대로 둔다."""
        pending: dict[str, dict] = {}
        for nid in note_ids:
            note = self._notes.get(nid)
            if note is None:
                continue
            st = self._local.state.get_note_state(nid)
            pending[nid] = {
                "id": nid,
                "content": note.get("content") or "",
                "color": note.get("color") or config.DEFAULT_COLOR,
                "width": int(note.get("width") or config.DEFAULT_NOTE_WIDTH),
                "height": int(note.get("height") or config.DEFAULT_NOTE_HEIGHT),
                "folder_id": note.get("folder_id"),
                "private": bool(note.get("private_owner")),
                "pos": (st.x, st.y), "hidden": st.hidden,
            }
        if not pending:
            return
        # 호스트가 지웠다고 알려 온 메모만 되돌릴 수 있게 한다(_on_note_deleted).
        # 보내자마자 '지웠습니다'와 되돌리기를 띄우면, 호스트가 거절했을 때(다른
        # 사람이 편집 중) 지워지지도 않은 메모를 되돌리기가 한 벌 더 만든다.
        self._undo_timer.stop()
        self._forget_undo()
        self._pending_deletes = pending
        self._delete_message = message
        self._delete_round += 1
        this_round = self._delete_round
        for nid in list(pending):
            self._client.delete_note(nid)
        QTimer.singleShot(
            5000, lambda: self._drop_unconfirmed_deletes(this_round))

    def _drop_unconfirmed_deletes(self, this_round: int) -> None:
        """답이 오지 않은 삭제 요청을 잊는다(그 사이 새로 지운 것은 건드리지 않는다)."""
        if this_round == self._delete_round:
            self._pending_deletes.clear()

    def _forget_undo(self) -> None:
        self._undo_snapshots = []
        self._undo_btn.hide()
        self._refresh_status_bar()

    def _undo_delete(self) -> None:
        snapshots, self._undo_snapshots = self._undo_snapshots, []
        self._undo_timer.stop()
        self._undo_btn.hide()
        self._refresh_status_bar()
        self._status.clearMessage()
        if not self._connected:
            # 끊긴 동안에는 만들 수 없다. 까닭을 알린다.
            self._status.showMessage(
                i18n.t("main.status_offline_no_create"), 5000)
            return
        if self._trash_days:
            # 휴지통에서 그 메모를 그대로 되살린다(이력도 이어진다).
            for snap in snapshots:
                self._client.restore_note(snap["id"])
            return
        me = self._client.nickname()
        for snap in snapshots:
            self._recreate_queue.append(snap)
            folder_id = snap["folder_id"] if snap["folder_id"] in self._folders else None
            self._client.create_note(
                snap["color"], snap["width"], snap["height"],
                folder_id=folder_id,
                private_owner=me if snap["private"] else None,
                quiet=True)

    def _note_title(self, note: dict, limit: int = 40) -> str:
        """목록과 확인창에서 메모를 가리키는 이름: 첫 줄, 없으면 내용의 종류."""
        raw = note.get("content") or ""
        first_line = next((line.strip() for line in html_to_plain(
            with_widgets_as_text(raw)).splitlines() if line.strip()), "")
        if first_line:
            title = first_line
        elif has_non_checkbox_image(raw):
            title = i18n.t("main.note_title_image")
        else:
            title = i18n.t("main.note_title_empty")
        return title[:limit] + "…" if len(title) > limit else title

    def _delete_note_confirm(self, note_id: str) -> None:
        note = self._notes.get(note_id)
        if note is None:
            return
        if note.get(LOCAL_MARK) == KIND_NEW:
            self._delete_local_note(note_id)
            return
        if not self._require_online():
            return
        holder = self._locked_by_other(note_id)
        if holder:
            # 지울 수 없는 까닭을 확인창을 띄우기 전에 알린다.
            self._tell_locked(holder)
            return
        if self._trash_days:
            # 휴지통으로 간다. 되살릴 수 있으므로 묻지 않는다.
            self._delete_with_undo([note_id], i18n.t("main.status_trashed"))
            return
        # 삭제는 모든 참가자에게서 지워지고 되돌릴 수 없다. 무엇을 지우는지와
        # 그 범위를 적고, 기본 단추는 취소로 둔다.
        if confirm.ask(
                self, i18n.t("main.msg_delete_confirm_title"),
                i18n.t("main.msg_delete_confirm_body",
                       title=self._note_title(note, 30)),
                detail=i18n.t("main.msg_delete_scope"),
                action=i18n.t("common.btn_delete"), danger=True):
            self._delete_with_undo([note_id], i18n.t("main.status_deleted"))

    def _refresh_empty_panel(self, total: int, visible: int) -> None:
        """보여 줄 카드가 없으면 목록 자리에 안내를 띄운다."""
        if visible:
            kind = ""
        elif self._host_unreachable():
            kind = "unreachable"
        elif self._search_query:
            kind = "search"
        elif not total:
            kind = "none"
        elif self._list_mode != LIST_ALL:
            kind = self._list_mode
        else:
            kind = "folder"
        self._empty_kind = kind
        self._empty_panel.setVisible(bool(kind))
        self._scroll.setVisible(not kind)
        if not kind:
            return
        new_note = i18n.t("main.btn_new_note")
        self._empty_action.show()       # 빈 휴지통에서는 숨긴다
        if kind == "unreachable":
            ls = self._local.state
            self._empty_title.setText(i18n.t("main.empty_unreachable_title"))
            self._empty_body.setText(i18n.t(
                "main.empty_unreachable_body",
                address=f"{ls.last_host_ip}:{ls.last_host_port}"))
            self._empty_action.setText(i18n.t("main.empty_unreachable_action"))
        elif kind == "search":
            shown = self._search_query
            if len(shown) > 24:
                shown = shown[:24] + "…"
            self._empty_title.setText(
                i18n.t("main.empty_search_title", query=shown))
            self._empty_body.setText("")
            self._empty_action.setText(i18n.t("main.empty_search_clear"))
        elif kind == "none":
            self._empty_title.setText(i18n.t("main.empty_none_title"))
            self._empty_body.setText("")
            self._empty_action.setText(new_note)
        elif kind in (LIST_SHOWN, LIST_HIDDEN, LIST_REMIND, LIST_TODO):
            self._empty_title.setText(i18n.t(f"main.empty_{kind}_title"))
            self._empty_body.setText("")
            self._empty_action.setText(i18n.t("main.empty_show_all"))
        else:
            self._empty_title.setText(i18n.t("main.empty_folder_title"))
            self._empty_body.setText("")
            self._empty_action.setText(new_note)
        self._empty_body.setVisible(bool(self._empty_body.text()))

    def _refresh_count(self) -> None:
        """머리 줄의 메모 수, 옆줄의 수, 목록이 비었을 때의 안내를 맞춘다."""
        total = len(self._notes)
        # isVisible() 은 창이 아직 뜨지 않았으면 늘 False 다. 숨겼는지를 본다.
        if self._place == shell.PLACE_TODO:
            visible = self._refresh_todos()
        else:
            visible = sum(1 for c in self._cards.values() if not c.isHidden())
        if self._place != shell.PLACE_TRASH:
            self._refresh_empty_panel(
                total, self._todo_rows if self._place == shell.PLACE_TODO else visible)
            self._place_count.setText(i18n.t(
                "main.count_todo_n" if self._place == shell.PLACE_TODO else "main.count_n",
                count=visible))
        hidden = sum(1 for nid in self._notes
                     if self._local.state.get_note_state(nid).hidden)
        self._rail.set_counts({shell.PLACE_ALL: total,
                               shell.PLACE_SHOWN: total - hidden,
                               shell.PLACE_HIDDEN: hidden,
                               shell.PLACE_REMIND: len(self._remind_note_ids()),
                               shell.PLACE_TODO: self._open_todo_count()})
        self._refresh_rail()

    # ── 할 일 모아 보기 ──

    def _open_todo_count(self) -> int:
        """모든 메모의 끝나지 않은 할 일 수."""
        return sum(1 for nid in self._notes if nid in self._stickies
                   for _n, checked, _level, _text in self._stickies[nid].todo_items()
                   if not checked)

    def _todo_group(self, note_id: str) -> TodoGroup:
        """그 메모의 끝나지 않은 할 일과 이 목록에서 방금 체크한 것."""
        recent = list(self._todo_recent.get(note_id, ()))
        waiting = [(text, on) for _n, text, on in self._todo_jobs.get(note_id, ())]
        note = self._notes[note_id]
        content = note.get("content") or ""
        title = self._todo_titles.get(note_id)
        if title is None or title[0] is not content:
            title = self._todo_titles[note_id] = (content, self._note_title(note, 80))
        group = TodoGroup(note_id, title[1],
                          note.get("color") or config.DEFAULT_COLOR)
        above: list[int] = []       # 위에 보이는 할 일들의 단계
        for number, checked, level, text in self._stickies[note_id].todo_items():
            if (text, not checked) in waiting:
                waiting.remove((text, not checked))
                checked = not checked       # 곧 그렇게 된다
            if checked and text in recent:
                recent.remove(text)
                shown = True
            else:
                shown = not checked
            while above and above[-1] >= level:
                above.pop()
            if shown:
                group.items.append(TodoItem(number, text, checked, len(above)))
                above.append(level)
        return group

    def _refresh_todos(self) -> int:
        """'할 일' 목록을 다시 놓고, 보이는 끝나지 않은 할 일의 수를 돌려준다. 찾는 말은 할
        일의 글과 메모의 이름, 태그에서 찾는다."""
        ids = self._sorted_note_ids()
        kept = [nid for nid in self._todo_order if nid in self._cards]
        self._todo_order = [nid for nid in ids if nid not in kept] + kept
        groups = [g for g in (self._todo_group(nid) for nid in self._todo_order
                              if nid in self._stickies) if g.items]
        query = self._search
        if query:
            for group in groups:
                title = st.fold(group.title)
                tags = [st.fold(t) for t in self._note_tags(
                    group.note_id, self._notes[group.note_id])]
                group.items = [i for i in group.items
                               if query.matches((st.fold(i.text), title), (title,), tags)]
            groups = [g for g in groups if g.items]
        self._todo_list.set_groups(groups)
        # 방금 모두 체크했어도 그 줄들은 남아 있다. 비었다는 안내는 보일 줄이 없을 때만.
        self._todo_rows = sum(len(g.items) for g in groups)
        return sum(g.remaining() for g in groups)

    _todo_rows = 0

    def _check_todo(self, note_id: str, number: int, text: str, on: bool) -> None:
        w = self._stickies.get(note_id)
        if w is None:
            return
        recent = self._todo_recent.setdefault(note_id, [])
        if on:
            recent.append(text)
        self._todo_jobs.setdefault(note_id, []).append((number, text, on))
        self._run_todo_jobs(note_id)

    # 앞의 체크가 공유 PC 에 닿기를 기다리는 간격과 횟수(3초쯤).
    _TODO_RETRY_MS, _TODO_TRIES = 60, 50

    def _run_todo_jobs(self, note_id: str) -> None:
        """기다리는 체크를 메모에 적는다. 같은 메모의 앞선 체크가 아직 저장되는 중이면 잠시
        뒤에 다시 한다(여러 개를 빠르게 눌러도 빠지지 않는다)."""
        jobs, w = self._todo_jobs.get(note_id), self._stickies.get(note_id)
        if not jobs or w is None:
            self._todo_jobs.pop(note_id, None)
            self._todo_tries.pop(note_id, None)
            return
        started = w.check_todos(jobs)
        if jobs and not started:
            tries = self._todo_tries.get(note_id, 0) + 1
            self._todo_tries[note_id] = tries
            if (not self._connected and not self._can_work_offline()
                    or w.is_locked_by_other() or w.notice_owner_only()
                    or tries > self._TODO_TRIES):
                self._drop_todo_jobs(note_id, self._todo_refusal(note_id, w))
                return
        if jobs:
            QTimer.singleShot(self._TODO_RETRY_MS, lambda: self._run_todo_jobs(note_id))
        else:
            self._todo_jobs.pop(note_id, None)
            self._todo_tries.pop(note_id, None)
        self._refresh_count()

    def _todo_refusal(self, note_id: str, w: StickyNoteWidget) -> str:
        """체크하지 못한 까닭."""
        if not self._connected and not self._can_work_offline():
            return i18n.t("main.status_offline_no_change")
        owner = w.notice_owner_only()
        if owner:
            return i18n.t("notice.only_owner", name=owner)
        holder = self._locked_by_other(note_id)
        return i18n.t("error.locked", holder=holder) if holder else i18n.t("main.todo_busy")

    def _drop_todo_jobs(self, note_id: str, message: str) -> None:
        for _number, text, on in self._todo_jobs.pop(note_id, ()):
            recent = self._todo_recent.get(note_id, [])
            if on and text in recent:
                recent.remove(text)
        self._todo_tries.pop(note_id, None)
        self._status.showMessage(message, 5000)
        self._refresh_count()

    def _open_todo(self, note_id: str, number: int, text: str) -> None:
        """할 일의 글이나 메모 이름을 눌렀다. 메모를 앞으로 꺼내고 그 줄을 보인다."""
        self._take_note_out(note_id)
        w = self._stickies.get(note_id)
        if w is not None and number >= 0:
            w.show_todo(number, text)

    def _hidden_note_ids(self) -> set[str]:
        """바탕화면에 숨겨 둔 메모."""
        notes = self._local.state.notes
        return {nid for nid in self._notes if nid in notes and notes[nid].hidden}

    def _list_mode_counts(self, hidden_ids: set[str]) -> dict[str, int]:
        """메모 수: 전체, 바탕화면에 표시한 것, 숨긴 것, 알림."""
        total = len(self._notes)
        return {LIST_ALL: total, LIST_SHOWN: total - len(hidden_ids),
                LIST_HIDDEN: len(hidden_ids), LIST_REMIND: len(self._remind_note_ids()),
                LIST_TODO: self._open_todo_count()}

    def _on_search_typed(self, *_args) -> None:
        text, _open = self._search_ime.query()
        if len(self._notes) > 80 and text.strip():
            self._search_timer.start()
        else:
            self._search_timer.stop()
            self._apply_search_filter()

    def _note_plain(self, note_id: str, note: dict) -> str:
        """찾기에 쓰는 메모의 평문(접은 모양, search_text.fold). 글이 바뀔 때만 다시
        만든다."""
        content = note.get("content") or ""
        cached = self._plain_cache.get(note_id)
        if cached is not None and cached[0] is content:
            return cached[1]
        plain = st.fold(html_to_plain(with_widgets_as_text(content)))
        self._plain_cache[note_id] = (content, plain)
        return plain

    def _apply_search_filter(self, text: str | None = None) -> None:
        """고른 곳(폴더, 표시·숨김·알림)과 검색어를 AND 로 결합해 카드 가시성을 정한다.
        ``text`` 를 주지 않으면 검색칸의 글(조합 중인 한글 포함)로 찾는다."""
        open_tail = False
        if text is None:
            text, open_tail = self._search_ime.query()
        raw = (text or "").strip()
        self._search_query = raw
        self._search = st.Query.parse(raw, open_tail, i18n.current_language())
        self._search_alt = ""
        if self._place == shell.PLACE_TRASH:
            self._apply_trash_filter()
            return
        if self._place == shell.PLACE_TODO:
            def found() -> dict[str, bool]:
                self._refresh_todos()
                return {"": bool(self._todo_rows)}

            self._with_hangul_fallback(found)
            self._show_search_alt()
            self._refresh_count()
            return
        hidden_ids = self._hidden_note_ids()
        remind_ids = self._remind_note_ids() if self._list_mode == LIST_REMIND else set()

        def shown() -> dict[str, bool]:
            return {nid: self._card_matches(nid, self._notes.get(nid, {}),
                                            hidden_ids, remind_ids)
                    for nid in self._cards}

        visible = self._with_hangul_fallback(shown)
        for note_id, card in self._cards.items():
            card.setVisible(visible[note_id])
        self._show_search_alt()
        self._refresh_count()

    def _with_hangul_fallback(self, shown) -> dict[str, bool]:
        """``shown()`` 으로 거른 결과. 하나도 없고 찾는 말이 영문자뿐이면 한글 자판으로
        친 것으로 보고 한 번 더 거른다(dkssud → 안녕). 그걸로 나오면 그 결과를 쓴다."""
        result = shown()
        if any(result.values()) or not self._search_query:
            return result
        alt = st.hangul_from_keys(self._search_query)
        if not alt:
            return result
        before, self._search = self._search, st.Query.parse(alt)
        again = shown()
        if any(again.values()):
            self._search_alt = alt
            return again
        self._search = before
        return result

    def _show_search_alt(self) -> None:
        """한글로 바꿔 찾았으면 아래 알림 줄에 그 말을 둔다."""
        msg = i18n.t("main.search_as_hangul", query=self._search_alt) if self._search_alt else ""
        current = self._status.currentMessage()
        if msg and current != msg:
            self._status.showMessage(msg)
        elif not msg and self._search_alt_msg and current == self._search_alt_msg:
            self._status.clearMessage()
        self._search_alt_msg = msg

    def _card_matches(self, note_id: str, note: dict, hidden_ids: set | None = None,
                      remind_ids: set | None = None) -> bool:
        """목록에 보일 카드인가: 고른 곳(폴더, 표시, 숨김, 알림)과 찾는 말."""
        query = self._search
        matches = self._note_in_current_folder(note) and (
            not query or self._note_matches(note_id, note, query))
        if not matches or self._list_mode not in (LIST_SHOWN, LIST_HIDDEN, LIST_REMIND):
            return matches
        if self._list_mode == LIST_REMIND:
            ids = remind_ids if remind_ids is not None else self._remind_note_ids()
            return note_id in ids
        ids = hidden_ids if hidden_ids is not None else self._hidden_note_ids()
        return (note_id not in ids) if self._list_mode == LIST_SHOWN else (note_id in ids)

    def _note_tags(self, note_id: str, note: dict) -> list[str]:
        """메모의 #태그(판마다 한 번 읽어 둔다)."""
        from .. import text_detect as td
        version = (note.get("version"), note.get("updated_at"))
        cached = self._tag_cache.get(note_id)
        if cached is not None and cached[0] == version:
            return cached[1]
        tags = td.tags_in(html_to_plain(note.get("content") or ""))
        self._tag_cache[note_id] = (version, tags)
        return tags

    def _note_matches(self, note_id: str, note: dict, query: st.Query) -> bool:
        """나눈 말이 모두 메모에 있는가(search_text.Query). '#태그' 는 그 태그가 든
        메모. 자음만 쓴 말은 제목, 폴더, 태그, @이름의 첫소리로도 찾는다."""
        plain = self._note_plain(note_id, note)

        def texts():
            yield plain
            # 위젯 안의 글(투표 항목, 메뉴, 일정)도 찾는다.
            from .. import widgets
            for nid, data in self._widget_store.values():
                if nid == note_id:
                    kind = widgets.kind_of(data)
                    if kind is not None:
                        yield st.fold(kind.search_text(data))

        tags = [st.fold(t) for t in self._note_tags(note_id, note)]

        def names():
            yield next((ln for ln in plain.split("\n") if ln.strip()), "")
            folder = self._folders.get(note.get("folder_id") or "")
            if folder:
                yield st.fold(folder.get("name") or "")
            yield from tags
            yield from _MENTION.findall(plain)

        return query.matches(texts(), names(), tags)

    def _refresh_tags(self) -> None:
        """옆줄의 태그: 많이 쓴 것부터 열두 개."""
        counts: dict[str, list] = {}
        for nid, note in self._notes.items():
            for tag in self._note_tags(nid, note):
                key = tag.lower()
                entry = counts.setdefault(key, [tag, 0])
                entry[1] += 1
        top = sorted(counts.values(), key=lambda e: (-e[1], sort_key(e[0])))[:12]
        self._rail.set_tags([(t, n) for t, n in top])

    def _choose_tag(self, tag: str) -> None:
        self._search_input.setText("#" + tag)

    def _ensure_sticky(self, note: dict) -> None:
        note_id = note["id"]
        created = note_id not in self._stickies
        if not created:
            w = self._stickies[note_id]
            w.apply_server_state(note)
        else:
            w = StickyNoteWidget(
                note, self._client.nickname(),
                default_font_size=self._settings.default_font_size,
                settings=self._settings,
            )
            w.requestLock.connect(self._on_request_lock)
            w.releaseLock.connect(self._on_release_lock)
            w.commitEdit.connect(self._on_commit_edit)
            w.deleteRequested.connect(self._delete_note_confirm)
            w.hideRequested.connect(
                lambda nid: self._set_note_visibility(nid, False))
            w.historyRequested.connect(self._open_history_for)
            w.duplicateRequested.connect(self.duplicate_note)
            w.privateToggleRequested.connect(
                self._on_card_private_toggled)
            w.positionChanged.connect(self._on_position_changed)
            w.sizeChanged.connect(self._on_size_changed)
            w.foldChanged.connect(self._on_fold_changed)
            w.noticeRequested.connect(self._on_notice_requested)
            w.dateReminderRequested.connect(self._on_date_reminder)
            w.tallyToggled.connect(self._on_tally_toggled)
            w.wrapToggled.connect(self._on_wrap_toggled)
            w.onTopToggled.connect(self._on_top_toggled)
            w.deleteCheckedRequested.connect(self._on_delete_checked)
            w.attachRequested.connect(self._attach_note_to_window)
            w.attachDropped.connect(self._attach_note_by_drop)
            w.attached_hwnd = lambda nid=note_id: self._follower.targets.get(nid, 0)
            w.widgetCreated.connect(self._on_widget_created)
            w.widgetOp.connect(self._on_widget_op)
            w.set_media(self._media)
            w.detachRequested.connect(self._detach_note_from_window)
            w.printRequested.connect(lambda nid, how: self.print_notes([nid], how))
            w.viewed.connect(self._note_viewed)
            w.readListRequested.connect(self._show_read_list)
            w.opacityChanged.connect(self._on_opacity_changed)
            w.reminderRequested.connect(self._on_reminder_requested)
            w.checkResetRequested.connect(self._on_check_reset_requested)
            w.set_dock_resolver(self._resolve_dock_slot)
            w.set_icon_resolver(self._resolve_icon_pos)
            w.set_drop_probe(self._on_icon_dragged)
            w.set_icon_controller(self._icon_ctl)
            self._stickies[note_id] = w
        if w.todo_items() or self._place == shell.PLACE_TODO:
            self._todo_timer.start()        # 할 일의 수와 목록(여러 메모가 와도 한 번)

        st = self._local.state.get_note_state(note_id)
        if created:
            # 위치·크기·접힘은 클라이언트별 로컬 상태다. 저장된 크기가 있으면
            # 서버 기본 크기보다 우선한다.
            w.apply_local_state(st.x, st.y, st.w, st.h, folded=st.folded,
                                dock=st.dock, dock_y=st.dock_y,
                                fold_style=st.fold_style, fold_x=st.fold_x,
                                fold_y=st.fold_y, fold_at=st.fold_at)
            w.set_opacity(self._note_opacity(note_id))
            self._remember_spot(note_id, only_new=True)
            self._refresh_schedule_chips(note_id)
            self._apply_notice(note_id)
            w.set_tally(note_id in self._local.state.tally_notes)
            w.set_word_wrap(self._note_wraps(note_id))
            w.set_keep_top(note_id in self._local.state.top_notes)
            self._apply_widgets(note_id)
            self._apply_attach_chip(note_id)
        elif not w.is_folded():
            w.move(st.x, st.y)
            if st.w and st.h:
                w.resize(st.w, st.h)
        holder = self._locks.get(note_id)
        if holder and holder != self._client.nickname():
            w.set_lock_holder(holder)
        else:
            w.set_lock_holder(None)
        if self._note_shown(note_id):
            w.show()
        else:
            w.hide()

    def _on_request_lock(self, note_id: str) -> None:
        agent = self._agent.lock_name(note_id)
        if agent:
            # 에이전트의 수정은 공유 PC 가 받아 이력에 표시해야 한다. 끊긴 동안에는
            # 이 PC 에만 적는 길로 보내지 않고 할 수 없다고 답한다.
            if not self._connected:
                w = self._stickies.get(note_id)
                if w is not None:
                    w.cancel_pending_lock()
                return
            self._client.acquire_lock(note_id, agent=agent)
            return
        if self._can_work_offline():
            # 공유 PC 에 물을 수 없다. 이 PC 에서만 고친다(다시 붙으면 올릴지 묻는다).
            self._offline_edit_ids.add(note_id)
            w = self._stickies.get(note_id)
            if w is not None:
                w.enter_edit_mode()
            return
        if not self._connected:
            # 끊겼는데 이 PC 에 적어 둘 곳도 없다(파일을 열지 못했다). 요청을
            # 보내도 닿지 않으므로 기다리게 두지 않고 까닭을 알린다.
            w = self._stickies.get(note_id)
            if w is not None:
                w.cancel_pending_lock()
            self._require_online()
            return
        self._client.acquire_lock(note_id)

    def _on_release_lock(self, note_id: str) -> None:
        if note_id in self._offline_edit_ids:
            self._offline_edit_ids.discard(note_id)
            return
        if self._is_local_note(note_id):
            return
        self._client.release_lock(note_id)

    def _on_commit_edit(self, note_id: str, content: str, color: str,
                        w: int, h: int, version: int) -> None:
        if self._drafts is not None and (
                not self._connected or note_id in self._offline_edit_ids
                or self._is_local_note(note_id)):
            self._save_offline(note_id, content, color, w, h)
            return
        self._client.update_note(note_id, content, color, w, h, version)

    def _on_position_changed(self, note_id: str, x: int, y: int) -> None:
        self._local.state.set_note_state(note_id, x=x, y=y)
        self._remember_spot(note_id)
        att = self._follower.attachments.get(note_id)
        hwnd = self._follower.targets.get(note_id)
        w = self._stickies.get(note_id)
        info = wa.window_info(hwnd) if (att is not None and hwnd) else None
        if info is not None and w is not None:
            # 붙은 메모를 옮겼다. 그 창의 가장 가까운 모서리에서 다시 잰다.
            att.corner, att.dx, att.dy = wa.offset_for(info.rect, self._note_physical_pos(w))
            self._local.state.attachments[note_id] = att.to_dict()
        self._local.save()

    # ── 모니터 구성별 자리 ──

    def _remember_spot(self, note_id: str, only_new: bool = False) -> None:
        """지금 모니터 구성에서 이 메모를 둔 자리를 적어 둔다."""
        w = self._stickies.get(note_id)
        if w is None:
            return
        spot = w.layout_spot()
        if spot is None:
            return
        layouts = self._local.state.screen_layouts
        key = self._screen_layouts.key
        spots = layouts.setdefault(key, {})
        if only_new and note_id in spots:
            return
        spots[note_id] = spot
        keep_recent(layouts, key)

    def _remember_all_spots(self) -> None:
        for nid, w in self._stickies.items():
            if w.isVisible():
                self._remember_spot(nid)
        self._local.save()

    def _on_screen_layout_switched(self, _old: str, new: str) -> None:
        """모니터를 꽂거나 뽑았다. 이 구성에서 쓰던 자리가 있으면 그리로 옮긴다.
        바뀌기 전 구성의 자리는 그동안 적어 두었다."""
        saved = dict(self._local.state.screen_layouts.get(new) or {})
        moved = 0
        for nid, spot in saved.items():
            w = self._stickies.get(nid)
            if w is not None and w.isVisible() and w.apply_layout_spot(spot):
                moved += 1
        if moved:
            self.notify(i18n.t("main.layout_restored"))
        # 처음 보는 구성이면 지금 자리(화면 안으로 모은 자리)를 그 구성의 자리로 적는다.
        QTimer.singleShot(400, self._remember_all_spots)

    # ── 알림과 체크 해제 예약(이 PC 만) ──

    # 이보다 늦게 처리하는 회차는 놓친 것으로 본다(꺼져 있었거나 잠들어 있었다).
    _LATE_MS = 2 * 60 * 1000

    def _now(self) -> datetime:
        """지금 때. 시험에서 바꿔 끼운다."""
        return datetime.now()

    def _arm_schedule_timer(self) -> None:
        """다음 분의 0초 조금 뒤에 확인한다. 시계가 바뀌어도 다음 확인에서 맞춰진다."""
        now = self._now()
        wait = 60_000 - (now.second * 1000 + now.microsecond // 1000) + 300
        self._schedule_timer.start(max(1_000, min(61_000, wait)))

    def _on_schedule_tick(self) -> None:
        try:
            self._check_schedules()
        finally:
            self._arm_schedule_timer()

    @staticmethod
    def _schedule_base(entry: dict, now_ms: int) -> datetime:
        """이 때 뒤의 회차부터 본다(건 때, 마지막으로 처리한 회차)."""
        return rm.from_ms(max(entry.get("set_at", 0), entry.get("fired", 0)) or now_ms)

    def _notice_new_day(self, today) -> None:
        """켜 둔 채 날짜가 바뀌었다(자정이 지났다, 잠들었다 깨었다). 오늘에 맞춰 그린
        것(D-day, 달력, 목록의 시각)을 다시 그린다."""
        if today == self._drawn_day:
            return
        self._drawn_day = today
        for w in self._stickies.values():
            w.set_today(today)
        for card in self._cards.values():
            card.refresh_stamp()
        for window in self._folder_windows.values():
            window.refresh_stamps()

    def _check_schedules(self) -> None:
        if self._force_quit:
            return
        now = self._now()
        now_ms = rm.to_ms(now)
        st = self._local.state
        changed = False
        self._ask_about_pcs()
        self._notice_new_day(now.date())
        held, self._held_mentions = self._held_mentions, []
        if held:
            self._show_waiting_mentions(held)
        due, self._held_rings = list(self._held_rings), []
        me = self._client.nickname()
        for source, table in ((self._MINE, st.reminders), (self._SHARED, st.shared_reminders)):
            for nid in list(table):
                entry = table[nid]
                if nid not in self._notes or not isinstance(entry, dict):
                    continue        # 아직 받지 못했거나 휴지통에 있다
                if source == self._SHARED and not rm.is_target(entry, me):
                    continue        # 다른 사람에게 보낸 알림이다
                rule = rm.Rule.from_dict(entry.get("rule"))
                if rule is None:
                    del table[nid]
                    changed = True
                    continue
                try:
                    changed |= self._check_one_schedule(source, table, nid, entry, rule,
                                                        now, now_ms, due)
                except (OSError, OverflowError, ValueError, TypeError):
                    # 이 알림 하나가 잘못됐다. 나머지 알림은 그대로 확인한다.
                    continue
        changed |= self._run_check_resets(now, now_ms)
        if due:
            self._ring_due(due, now, now_ms)
        if changed:
            self._local.save()
        self._refresh_schedule_chips()

    def _check_one_schedule(self, source: str, table: dict, nid: str, entry: dict,
                            rule, now: datetime, now_ms: int, due: list) -> bool:
        """알림 하나: 울릴 때가 지났으면 ``due`` 에 더하고, 미리 알림을 울린다.
        바꾼 것이 있으면 True."""
        changed = False
        hit = 0
        last = rm.last_time(rule, self._schedule_base(entry, now_ms), now)
        if last is not None:
            hit = rm.to_ms(last)
            entry["fired"] = hit
            changed = True
        snooze = entry.get("snooze", 0)
        if snooze and snooze <= now_ms:
            del entry["snooze"]
            hit = max(hit, snooze)
            changed = True
        if hit:
            due.append((hit, source, nid, rule.to_dict()))
            # 공유 알림은 공유 PC 가 가진 것이다. 울린 회차만 적어 둔다.
            if (source == self._MINE and rule.kind == rm.ONCE
                    and not entry.get("snooze")):
                del table[nid]
            return changed
        nxt = rm.next_time(rule, now)
        if rule.lead and nxt is not None:
            lead_at = rm.to_ms(nxt) - rule.lead * 60_000
            if (lead_at <= now_ms and entry.get("set_at", 0) <= lead_at
                    and entry.get("lead") != rm.to_ms(nxt)):
                entry["lead"] = rm.to_ms(nxt)
                changed = True
                self._ring_lead(nid, nxt, now)
        return changed

    def _ring_due(self, due: list, now: datetime, now_ms: int) -> None:
        due.sort()
        late = [d for d in due if now_ms - d[0] > self._LATE_MS]
        fresh = [d for d in due if now_ms - d[0] <= self._LATE_MS]
        if len(late) == 1:
            fresh, late = late + fresh, []
        for item in fresh:
            if not self._ring(*item, now=now):
                self._held_rings.append(item)
        if late and not self._ring_missed(late, now):
            self._held_rings.extend(late)

    def _ring(self, at_ms: int, source: str, nid: str, rule_dict: dict, *,
              now: datetime) -> bool:
        """알림 한 장을 띄운다. 띄우지 못했으면(전체 화면으로 쓰는 중) False."""
        note = self._notes.get(nid)
        rule = rm.Rule.from_dict(rule_dict)
        if note is None or rule is None:
            return True
        at = rm.from_ms(at_ms)
        if rm.to_ms(now) - at_ms > self._LATE_MS:
            sub = reminder_dialog.short_when(at, now)
        elif rule.kind == rm.ONCE:
            sub = reminder_dialog.format_time(at.hour, at.minute)
        else:
            sub = reminder_dialog.describe(rule)
        if source == self._SHARED:
            sender = self._local.state.shared_reminders.get(nid, {}).get("set_by", "")
            if sender and sender != self._client.nickname():
                sub = i18n.t("reminder.sub_from", when=sub, name=sender)
        toast = self._toasts.show_actions(
            self._note_title(note), sub,
            [(i18n.t("reminder.toast_snooze10"), "snooze10", False),
             (i18n.t("reminder.toast_open"), "open", False),
             (i18n.t("reminder.toast_done"), "done", True)],
            menus={"snooze10": [(i18n.t("reminder.toast_snooze60"), "snooze60"),
                                (i18n.t("reminder.toast_morning"), "morning")]})
        if toast is None:
            return False
        toast.action.connect(
            lambda key, s=source, n=nid, r=dict(rule_dict):
            self._on_reminder_action(s, n, r, key))
        self._ring_effects(nid)
        return True

    def _ring_effects(self, nid: str) -> None:
        """알림 소리(설정에서 끌 수 있음)와, 접혀 있는 메모 살짝 흔들기."""
        if getattr(self._settings, "reminder_sound", True):
            play_reminder_sound()
        w = self._stickies.get(nid)
        if w is not None and w.isVisible() and w.is_folded():
            w.shake()

    def _ring_missed(self, late: list, now: datetime) -> bool:
        lines = []
        for at_ms, _source, nid, _rule in late[:5]:
            note = self._notes.get(nid)
            if note is not None:
                lines.append(reminder_dialog.short_when(rm.from_ms(at_ms), now)
                             + "  " + self._note_title(note, 24))
        if not lines:
            return True
        shown = self._toasts.show_actions(
            i18n.t("reminder.missed", count=len(late)), "\n".join(lines), []) is not None
        if shown and getattr(self._settings, "reminder_sound", True):
            play_reminder_sound()
        return shown

    def _ring_lead(self, nid: str, at: datetime, now: datetime) -> None:
        note = self._notes.get(nid)
        if note is None:
            return
        toast = self._toasts.show_actions(
            self._note_title(note),
            i18n.t("reminder.toast_lead", time=reminder_dialog.short_when(at, now)),
            [(i18n.t("reminder.toast_open"), "open", False)], persistent=False)
        if toast is not None:
            toast.action.connect(lambda _key, n=nid: self._reveal_note(n))

    def _on_reminder_action(self, source: str, nid: str, rule_dict: dict, key: str) -> None:
        if key == "open":
            self._reveal_note(nid)
            return
        st = self._local.state
        now = self._now()
        shared = st.shared_reminders.get(nid) if source == self._SHARED else None
        if shared is not None:
            if key == "done":
                shared.pop("snooze", None)
                rule = rm.Rule.from_dict(shared.get("rule"))
                if rule is not None and rule.kind == rm.ONCE and self._connected:
                    # 한 번 알림을 끝냈다. 받는 모두에게서 지운다.
                    self._client.set_reminder(nid, None, done=True)
            elif key in ("snooze10", "snooze60", "morning"):
                minutes = {"snooze10": 10, "snooze60": 60}.get(key)
                shared["snooze"] = rm.to_ms(rm.snooze_until(now, minutes))
            else:
                return
            self._local.save()
            self._refresh_schedule_chips(nid)
            return
        if source == self._SHARED and key == "done":
            return              # 누가 이미 끝내 공유 PC 에서 지웠다
        entry = st.reminders.get(nid)
        if key == "done":
            if entry is None:
                return
            entry.pop("snooze", None)
            rule = rm.Rule.from_dict(entry.get("rule"))
            if rule is None or rule.kind == rm.ONCE:
                del st.reminders[nid]
        elif key in ("snooze10", "snooze60", "morning"):
            if nid not in self._notes:
                return
            if entry is None:
                # 한 번 알림은 울릴 때 지웠다. 미루면 같은 규칙으로 다시 건다.
                entry = st.reminders[nid] = {
                    "rule": dict(rule_dict), "set_at": rm.to_ms(now), "fired": rm.to_ms(now)}
            minutes = {"snooze10": 10, "snooze60": 60}.get(key)
            entry["snooze"] = rm.to_ms(rm.snooze_until(now, minutes))
        else:
            return
        self._local.save()
        self._refresh_schedule_chips(nid)

    def _run_check_resets(self, now: datetime, now_ms: int) -> bool:
        """체크 해제 예약. 바꾼 것이 있으면 True(저장할 것)."""
        st = self._local.state
        changed = False
        for nid in list(st.check_resets):
            entry = st.check_resets[nid]
            note = self._notes.get(nid)
            if note is None:
                continue
            rule = rm.Rule.from_dict(entry.get("rule"))
            if rule is None:
                del st.check_resets[nid]
                changed = True
                continue
            last = rm.last_time(rule, self._schedule_base(entry, now_ms), now)
            if last is not None:
                due_ms = entry["fired"] = rm.to_ms(last)
                changed = True
                if (now_ms - due_ms > self._LATE_MS
                        and int(note.get("updated_at") or 0) > due_ms):
                    # 꺼져 있던 동안 지난 회차인데 그 뒤에 누가 고쳤다(이미 그날 쓰는 중).
                    entry.pop("wait", None)
                    continue
            elif "wait" not in entry:
                continue
            w = self._stickies.get(nid)
            if w is None or not w.has_checked():
                if entry.pop("wait", None) is not None:
                    changed = True
                continue
            if not self._connected or not w.uncheck_all():
                # 누가 편집 중이거나 공유 PC 와 끊겼다. 풀리면 해제한다.
                if "wait" not in entry:
                    entry["wait"] = entry.get("fired") or now_ms
                    changed = True
                continue
            if entry.pop("wait", None) is not None:
                changed = True
        return changed

    def _next_ring_at(self, entry: dict, rule: "rm.Rule", now: datetime) -> datetime | None:
        times = []
        if entry.get("snooze"):
            times.append(rm.from_ms(entry["snooze"]))
        nxt = rm.next_time(rule, now)
        if nxt is not None:
            times.append(nxt)
        return min(times) if times else None

    def _refresh_schedule_chips(self, only: str | None = None) -> None:
        self._refresh_card_marks(only)
        self._refresh_sticky_chips(only)
        if self._list_mode == LIST_REMIND:
            self._apply_search_filter()
        else:
            self._refresh_count()

    def _refresh_sticky_chips(self, only: str | None = None) -> None:
        """메모 머리 줄에 다음 알림과 다음 체크 해제 때를 적는다(매 분, 바꿀 때).
        알림은 나만 건 것과 공유 알림(내가 받거나 내가 건 것) 가운데 먼저 오는 것."""
        now = self._now()
        st = self._local.state
        me = self._client.nickname()
        for nid in ([only] if only else list(self._stickies)):
            w = self._stickies.get(nid)
            if w is None:
                continue
            texts: list = [[], "", [], ""]
            best = None
            for source, entry in ((self._MINE, st.reminders.get(nid)),
                                  (self._SHARED, st.shared_reminders.get(nid))):
                if entry is None:
                    continue
                if source == self._SHARED and not (rm.is_target(entry, me)
                                                   or entry.get("set_by") == me):
                    continue
                rule = rm.Rule.from_dict(entry.get("rule"))
                at = self._next_ring_at(entry, rule, now) if rule else None
                if at is not None and (best is None or at < best[0]):
                    best = (at, source, entry, rule)
            if best is not None:
                at, source, entry, rule = best
                texts[0] = reminder_dialog.when_forms(at, now)
                texts[1] = (reminder_dialog.long_when(at) if rule.kind == rm.ONCE
                            else reminder_dialog.describe(rule))
                if source == self._SHARED:
                    texts[1] = i18n.t("reminder.tip_to", when=texts[1],
                                      who=self._targets_text(entry.get("targets") or []))
            entry = st.check_resets.get(nid)
            rule = rm.Rule.from_dict(entry.get("rule")) if entry else None
            at = rm.next_time(rule, now) if rule else None
            if at is not None:
                texts[2] = reminder_dialog.when_forms(at, now)
                texts[3] = i18n.t("sticky.reset_tip", when=reminder_dialog.describe(rule))
            if any(texts) or any(w.schedule_texts()):
                w.set_schedule(*texts)

    def _on_reminder_requested(self, note_id: str) -> None:
        self._ask_schedule(note_id, reminder_dialog.REMIND)

    def _on_check_reset_requested(self, note_id: str) -> None:
        self._ask_schedule(note_id, reminder_dialog.RESET)

    def _on_date_reminder(self, note_id: str, when, has_time: bool) -> None:
        """본문의 날짜를 눌렀다. 그 때로 알림 창을 연다(시각이 없으면 오전 9시)."""
        at = when if has_time else when.replace(hour=9, minute=0)
        preset = rm.Rule(rm.ONCE, at.date().isoformat(), f"{at.hour:02d}:{at.minute:02d}")
        self._ask_schedule(note_id, reminder_dialog.REMIND, preset=preset)

    def _ask_schedule(self, note_id: str, mode: str, preset: rm.Rule | None = None) -> None:
        note = self._notes.get(note_id)
        if note is None:
            return
        st = self._local.state
        w = self._stickies.get(note_id)
        parent = w if w is not None and w.isVisible() and not w.is_folded() else self
        if mode != reminder_dialog.REMIND:
            entry = st.check_resets.get(note_id)
            rule = rm.Rule.from_dict(entry.get("rule")) if entry else None
            action, new_rule, _targets = reminder_dialog.ask_reminder(parent, rule, mode)
            if action == "clear":
                st.check_resets.pop(note_id, None)
            elif action == "save" and new_rule is not None:
                st.check_resets[note_id] = {"rule": new_rule.to_dict(),
                                            "set_at": rm.to_ms(self._now())}
            else:
                return
            self._local.save()
            self._refresh_schedule_chips(note_id)
            return
        # 알림: 공유 알림이 있으면 그것을, 없으면 이 PC 에만 건 것을 보인다.
        share = self._share_state(note)
        shared = st.shared_reminders.get(note_id) if share is not None else None
        mine = st.reminders.get(note_id)
        if shared is not None:
            rule, targets = rm.Rule.from_dict(shared.get("rule")), list(shared["targets"])
        elif mine is not None:
            rule, targets = rm.Rule.from_dict(mine.get("rule")), None
        else:
            rule, targets = None, ([] if share == reminder_dialog.SHARE_OK else None)
        fresh = rule is None
        if preset is not None:
            rule = preset
        options = {"fresh": True} if fresh and preset is not None else {}
        action, new_rule, new_targets = reminder_dialog.ask_reminder(
            parent, rule, mode, targets=targets, me=self._client.nickname(),
            people=self._reminder_people(targets or []), share=share, **options)
        if action not in ("clear", "save") or (action == "save" and new_rule is None):
            return
        if shared is not None and (action == "clear" or new_targets is None):
            self._client.set_reminder(note_id, None)        # 공유 알림을 거둔다
        if action == "clear" or new_targets is not None:
            st.reminders.pop(note_id, None)
        if action == "save" and new_targets is None:
            st.reminders[note_id] = {"rule": new_rule.to_dict(),
                                     "set_at": rm.to_ms(self._now())}
        elif action == "save":
            # 공유 PC 가 받아 모두에게 알리면(reminder_changed) 머리 줄이 바뀐다.
            self._client.set_reminder(note_id, {"rule": new_rule.to_dict(),
                                                "targets": list(new_targets)})
        self._local.save()
        self._refresh_schedule_chips(note_id)

    # ── 공유 알림(모두, 고른 사람) ──

    _MINE, _SHARED = "mine", "shared"
    _FIRST_SEEN_MS = 24 * 60 * 60 * 1000

    def _share_state(self, note: dict) -> str | None:
        """알림 창의 받는 사람 구역: 감춤(None), 고를 수 있음, 옛 공유 PC, 끊김."""
        if self._solo or self._note_is_private(note):
            return None
        if not self._connected:
            return reminder_dialog.SHARE_OFFLINE
        if not self._shared_ok:
            return reminder_dialog.SHARE_OLD
        return reminder_dialog.SHARE_OK

    def _reminder_people(self, extra: list[str]) -> list[str]:
        """받는 사람으로 고를 수 있는 사람: 나, 그리고 이 PC 가 아는 사람(지금 붙은
        사람, 전에 본 사람, 메모를 만들거나 고친 사람)."""
        me = self._client.nickname()
        names = set(self._local.state.users) | set(self._users) | set(extra)
        for note in self._notes.values():
            names.add(str(note.get("created_by") or ""))
            names.add(str(note.get("updated_by") or ""))
        names.discard("")
        names.discard(me)
        return [me] + sorted(names, key=sort_key)

    def _targets_text(self, targets: list[str]) -> str:
        if not targets:
            return i18n.t("reminder.to_all")
        return i18n.t("reminder.days_sep").join(targets)

    def _merge_shared(self, prev: dict | None, entry: dict, now_ms: int) -> dict:
        """공유 PC 가 보낸 알림에 이 PC 의 처리 상태(울린 회차, 미루기)를 잇는다.

        같은 알림이면 상태를 그대로 두고, 바뀌었으면 새로 센다. 처음 받는 알림은
        하루보다 오래전 회차를 놓친 것으로 치지 않는다(새로 참여한 PC 가 지난
        알림을 한꺼번에 받지 않게)."""
        same = prev is not None and all(
            prev.get(k) == entry[k] for k in ("rule", "targets", "set_by", "set_at"))
        if same:
            return {**entry, **{k: prev[k] for k in ("fired", "snooze", "lead") if k in prev}}
        merged = dict(entry)
        floor = now_ms - self._FIRST_SEEN_MS
        if prev is None and entry["set_at"] < floor:
            merged["fired"] = floor
        return merged

    def takeover_extras(self) -> dict:
        """사본으로 공유를 이어받을 때 새 메모 파일에 함께 넣을 것: 이 PC 가 알던 공유 알림,
        공지, 위젯 데이터(사본에는 메모와 폴더만 있다)."""
        return {"reminders": dict(self._local.state.shared_reminders),
                "notices": dict(self._notices),
                "widgets": dict(self._widget_store)}

    def _take_shared_reminders(self, data: dict) -> None:
        """welcome 의 공유 알림으로 이 PC 의 사본을 맞춘다. 저장은 부르는 쪽이 한다."""
        raw = data.get("reminders")
        self._shared_ok = isinstance(raw, dict)
        st = self._local.state
        now_ms = rm.to_ms(self._now())
        fresh: dict[str, dict] = {}
        for nid, value in (raw if isinstance(raw, dict) else {}).items():
            entry = rm.shared_from_dict(value)
            if isinstance(nid, str) and entry is not None:
                fresh[nid] = self._merge_shared(st.shared_reminders.get(nid), entry, now_ms)
        st.shared_reminders = fresh

    def _on_reminder_changed(self, note_id: str, entry, _by: str, _done: bool) -> None:
        st = self._local.state
        if entry is None:
            if st.shared_reminders.pop(note_id, None) is None:
                return
        else:
            st.shared_reminders[note_id] = self._merge_shared(
                st.shared_reminders.get(note_id), entry, rm.to_ms(self._now()))
        self._local.save()
        self._refresh_schedule_chips(note_id)

    def _reveal_note(self, note_id: str) -> None:
        """알림의 '열기': 숨겼으면 보이고, 접혔으면 펴서 앞으로 부른다."""
        if note_id not in self._notes:
            return
        st = self._local.state.get_note_state(note_id)
        if st.hidden:
            self._set_note_visibility(note_id, True)
        else:
            self._open_folder_of(note_id)
        w = self._stickies.get(note_id)
        if w is not None:
            w.reveal()
        self._note_viewed(note_id)

    def _on_size_changed(self, note_id: str, w: int, h: int) -> None:
        self._local.state.set_note_state(note_id, w=w, h=h)
        self._local.save()

    def _note_opacity(self, note_id: str) -> int:
        """메모 바탕의 불투명도(%): 이 PC 에서 메모마다 정한 값, 없으면 설정의 기본값."""
        own = self._local.state.note_opacity.get(note_id)
        if own is not None:
            return own
        return 100 - clamp_transparency(self._settings.note_transparency)

    def _on_opacity_changed(self, note_id: str, percent: int) -> None:
        if percent == 100 - clamp_transparency(self._settings.note_transparency):
            self._local.state.note_opacity.pop(note_id, None)
        else:
            self._local.state.note_opacity[note_id] = int(percent)
        self._local.save()

    def _on_fold_changed(self, note_id: str, state: dict) -> None:
        self._local.state.set_note_state(note_id, **state)
        self._remember_spot(note_id)
        self._local.save()
        if state.get("folded"):
            self._taken_out.pop(note_id, None)
        self._refresh_card_marks(note_id)
        # 펴거나 벽에 붙이면 더는 아이콘이 아니다. 고른 것에서 뺀다.
        self._icon_ctl.refresh()

    # ── 아이콘 고르기(ui/icon_select.py 의 IconController 가 부른다) ──

    def all_icon_widgets(self) -> dict:
        """메모 창과 폴더 아이콘 전부(아이콘 모양이 아닌 것도)."""
        out = {note_key(nid): w for nid, w in self._stickies.items()}
        out.update({folder_key(fid): icon
                    for fid, icon in self._folder_icons.items()})
        return out

    def icon_widgets(self) -> dict:
        """지금 바탕화면에 아이콘으로 놓여 있는 것들(키 → 창)."""
        out = {note_key(nid): w for nid, w in self._stickies.items()
               if w.isVisible() and w.is_desktop_icon()}
        out.update({folder_key(fid): icon
                    for fid, icon in self._folder_icons.items()
                    if icon.isVisible()})
        return out

    def open_note(self, note_id: str) -> None:
        w = self._stickies.get(note_id)
        if w is not None and w.is_folded():
            w.unfold()
            # 아이콘은 눌려도 앞으로 나오지 않는다. 펴는 메모는 앞으로 부른다.
            w.raise_()
            w.activateWindow()

    def hide_notes(self, note_ids: list[str]) -> None:
        for nid in note_ids:
            if nid in self._notes:
                self._set_note_visibility(nid, False)

    def move_notes_to_folder(self, note_ids: list[str], folder_id: str) -> None:
        for nid in note_ids:
            note = self._notes.get(nid)
            if note is not None and (note.get("folder_id") or None) != folder_id:
                self._on_card_move_to_folder(nid, folder_id)

    def delete_folder(self, folder_id: str) -> None:
        self._delete_folder(folder_id)

    def rename_folder_icon(self, folder_id: str) -> None:
        icon = self._folder_icons.get(folder_id)
        if icon is not None and icon.isVisible():
            icon.begin_rename()

    # ── 폴더 창 ─────────────────────────────────────────────────────────

    def _folder_under_window(self, pos: QPoint) -> str:
        """그 점에 열려 있는 폴더 창의 폴더 id. 없으면 빈 글."""
        for fid, win in self._folder_windows.items():
            if win.isVisible() and win.frameGeometry().contains(pos):
                return fid
        return ""

    def open_folder_window(self, folder_id: str) -> None:
        """폴더에 든 메모를 보여 주는 창을 연다(폴더 아이콘을 두 번 눌렀다)."""
        if folder_id not in self._folders:
            return
        win = self._folder_windows.get(folder_id)
        if win is None:
            win = FolderWindow(folder_id, self._settings,
                               wire_card=self._wire_folder_card,
                               icon=self._app_icon)
            win.noteActivated.connect(self.toggle_note_out)
            win.deleteRequested.connect(self.delete_notes)
            win.visibilityRequested.connect(self._set_notes_visibility)
            self._folder_windows[folder_id] = win
            self._fill_folder_window(folder_id)
            icon = self._folder_icons.get(folder_id)
            if icon is not None:
                # 아이콘 옆에서 열린다. 화면 밖으로 나가면 안으로 들인다.
                area = self._area_at(icon.geometry().center())
                at = icon.geometry().topRight() + QPoint(12, 0)
                at.setX(max(area.left(), min(at.x(), area.right() - win.width())))
                at.setY(max(area.top(), min(at.y(), area.bottom() - win.height() - 40)))
                win.move(at)
        else:
            self._fill_folder_window(folder_id)
        win.show()
        win.raise_()
        win.activateWindow()

    def _folder_items(self, folder_id: str) -> list[dict]:
        """폴더 창에 보일 그 폴더의 메모들(방금 고친 것부터)."""
        notes = [self._notes[nid] for nid in self._folder_note_ids(folder_id)]
        notes.sort(key=lambda n: n.get("updated_at") or 0, reverse=True)
        return [{
            "id": note["id"], "title": self._note_title(note),
            "color": note.get("color") or config.DEFAULT_COLOR,
            "private": bool(note.get("private_owner")),
            "hidden": self._local.state.get_note_state(note["id"]).hidden,
            "content": note.get("content") or "", "note": note,
        } for note in notes]

    def _fill_folder_window(self, folder_id: str) -> None:
        win = self._folder_windows.get(folder_id)
        folder = self._folders.get(folder_id)
        if win is None or folder is None:
            return
        win.set_content(folder.get("name") or "", self._folder_items(folder_id),
                        self._folder_context_for_cards())

    def _refresh_folder_windows(self) -> None:
        for fid, win in list(self._folder_windows.items()):
            if fid not in self._folders:
                # 폴더가 지워졌다. 창도 없앤다.
                del self._folder_windows[fid]
                win.close()
                win.deleteLater()
            elif win.isVisible():
                self._fill_folder_window(fid)

    def _close_folder_windows(self) -> None:
        windows, self._folder_windows = list(self._folder_windows.values()), {}
        for win in windows:
            win.close()
            win.deleteLater()

    def _wire_folder_card(self, card: NoteCard) -> None:
        """폴더 창의 카드 한 장. 누르면 그 메모만 꺼내 보고, 나머지는 메인 창의
        목록에 있는 카드와 똑같이 된다."""
        card.clicked.connect(self.toggle_note_out)
        card.toggleVisibility.connect(self._toggle_visibility_from_card)
        card.deleteRequested.connect(self._delete_note_confirm)
        card.duplicateRequested.connect(self.duplicate_note)
        card.historyRequested.connect(self._open_history_for)
        card.privateToggleRequested.connect(self._on_card_private_toggled)
        card.moveToFolderRequested.connect(self._on_card_move_to_folder)

    def peek_note(self, note_id: str) -> None:
        """폴더 창에서 메모를 열었다. 폴더가 접혀 있어도 그 메모만 바탕화면에
        펼쳐 보인다. 닫으면 다시 폴더 안으로 들어간다."""
        if note_id not in self._notes:
            return
        note = self._notes[note_id]
        state = self._local.state.get_note_state(note_id)
        if state.hidden or self._folder_closed(note.get("folder_id")):
            self._peeked.add(note_id)
        if self._all_hidden:
            self._shown_anyway.add(note_id)     # 숨기는 동안에도 연 메모는 보인다
        self._sync_note_shown(note_id)
        w = self._stickies.get(note_id)
        if w is not None:
            w.setWindowOpacity(1.0)
            w.reveal()

    def _set_notes_visibility(self, note_ids: list, visible: bool) -> None:
        for nid in note_ids:
            if nid in self._notes:
                self._peeked.discard(nid)
                self._set_note_visibility(nid, visible)

    def realign_icons(self) -> None:
        """진짜 바탕화면 아이콘의 자리가 달라졌을 수 있다. 다시 읽고, 같은 칸에
        겹친 우리 아이콘은 가까운 빈 칸으로 비킨다."""
        if self._force_quit:
            return
        self._desktop_grid.refresh()
        self._align_icons()

    def _resolve_icon_pos(self, owner_key: str, pos, screen_rect):
        """아이콘 모양으로 접은 메모와 폴더 아이콘이 서로 겹치지 않는 격자
        자리를 돌려준다. 진짜 바탕화면 아이콘이 놓인 칸도 비킨다."""
        # 놓여 있는 진짜 아이콘의 자리가 오래됐으면 다시 읽는다.
        self._desktop_grid.refresh_items()
        taken = [
            w.pos() for nid, w in self._stickies.items()
            if nid != owner_key and w.isVisible() and w.is_folded()
            and not w.dock_side() and w.fold_style() == FOLD_ICON
        ]
        taken += [
            fw.pos() for fid, fw in self._folder_icons.items()
            if "folder:" + fid != owner_key and fw.isVisible()
        ]
        return snap_icon_pos(pos, screen_rect, taken)

    @staticmethod
    def _area_key(area: QRect) -> tuple:
        return area.left(), area.top(), area.width(), area.height()

    def _area_at(self, pos: QPoint) -> QRect:
        """그 점이 놓인(없으면 주) 화면의 작업 영역."""
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        return (screen.availableGeometry() if screen is not None
                else QRect(0, 0, 1920, 1080))

    def _grid_before(self, area: QRect) -> nf.IconGrid | None:
        """이 화면의 아이콘들을 마지막으로 맞춰 놓은 격자. 이번 실행에서 맞춘
        적이 없으면 지난 실행이 적어 둔 것이다. 그것도 없으면(이 기능이 없던
        버전에서 올라왔다, 화면 구성이 달라졌다) None 이고, 아이콘은 지금 있는
        곳에서 가장 가까운 칸으로 간다."""
        key = self._area_key(area)
        if key in self._grids_used:
            return self._grids_used[key]
        saved = self._local.state.icon_grids
        raw = saved.get(",".join(str(v) for v in key))
        if raw is not None:
            return nf.IconGrid(
                area=QRect(area),
                cell=QSize(int(round(raw[0])), int(round(raw[1]))),
                icon=float(nf.ICON_DEFAULT), x0=area.left() + raw[2],
                y0=area.top() + raw[3], dx=raw[0], dy=raw[1])
        return None

    def _align_icons(self) -> None:
        """아이콘으로 접힌 메모와 메모 폴더 아이콘을 지금의 바탕화면 격자에 맞춘다.

        바탕화면 아이콘의 크기가 바뀌면 진짜 아이콘들은 제 칸을 지킨 채 칸의
        크기만 달라진다. 우리 아이콘도 같은 칸으로 옮기고 크기를 맞춘다."""
        if self._force_quit or not self._icons_loaded:
            return
        items: list[tuple[QPoint, str, str]] = []
        for nid, w in self._stickies.items():
            if w.wants_icon_spot():
                items.append((w.icon_spot(), "note", nid))
        for fid, icon in self._folder_icons.items():
            items.append((icon.icon_spot(), "folder", fid))
        items.sort(key=lambda item: (item[0].x(), item[0].y(), item[2]))
        placed: dict[tuple, list[QPoint]] = {}
        moved = False
        for pos, kind, key in items:
            area = self._area_at(pos + QPoint(8, 8))
            grid = nf.icon_grid(area)
            before = self._grid_before(area)
            if before is not None and not before.same_shape(grid):
                target = nf.move_to_grid(pos, before, grid)
            else:
                target = grid.pos_of(*grid.cell_at(pos))
            taken = placed.setdefault(self._area_key(area), [])
            target = snap_icon_pos(target, area, taken, grid=grid)
            taken.append(target)
            if kind == "note":
                w = self._stickies[key]
                if target != pos or w.size() != grid.cell:
                    w.move_icon(target)
                    moved = True
            else:
                icon = self._folder_icons[key]
                icon.place(target.x(), target.y())
                state = self._local.state.folder_icons.get(key)
                if state is not None and (state.x, state.y) != (target.x(), target.y()):
                    state.x, state.y = target.x(), target.y()
                    moved = True
                icon.update()
        self._remember_grids()
        if moved:
            self._local.save()

    def _remember_grids(self) -> None:
        """지금의 격자를 적어 둔다(다음에 격자가 바뀌었을 때 견줄 기준)."""
        saved = self._local.state.icon_grids
        changed = False
        for screen in QGuiApplication.screens():
            area = screen.availableGeometry()
            grid = nf.icon_grid(area)
            key = self._area_key(area)
            self._grids_used[key] = grid
            value = [grid.dx, grid.dy, grid.x0 - area.left(), grid.y0 - area.top()]
            name = ",".join(str(v) for v in key)
            if saved.get(name) != value:
                saved[name] = value
                changed = True
        if changed:
            self._local.save()

    def _folder_under(self, pos: QPoint) -> str:
        """그 점 아래에 있는 메모 폴더 아이콘의 폴더 id. 없으면 빈 글."""
        for fid, icon in self._folder_icons.items():
            if icon.isVisible() and icon.geometry().contains(pos):
                return fid
        return ""

    def _on_icon_dragged(self, note_id: str, pos: QPoint, dropped: bool) -> bool:
        """아이콘으로 접힌 메모를 끄는 동안과 놓았을 때. 메모 폴더 아이콘 위에
        놓으면 그 폴더로 옮긴다(받았으면 참)."""
        # 폴더 아이콘 위나, 열어 둔 폴더 창 위에 놓으면 그 폴더로 들어간다.
        target = self._folder_under(pos) or self._folder_under_window(pos)
        for fid, icon in self._folder_icons.items():
            icon.set_drop_hover(fid == target and not dropped)
        if not dropped or not target:
            return False
        note = self._notes.get(note_id) or {}
        if (note.get("folder_id") or None) != target:
            self._on_card_move_to_folder(note_id, target)
        # 함께 끌던 메모도 그 폴더로 들어간다.
        self._icon_ctl.dropped_on_folder(note_key(note_id), target)
        return True

    # ── 바탕 화면 폴더 아이콘 ───────────────────────────────────────────

    def _folder_closed(self, folder_id) -> bool:
        """아이콘으로 접어 둔(닫힌) 폴더인가. 그 폴더의 메모는 바탕 화면에
        나오지 않는다."""
        if not folder_id or folder_id not in self._folders:
            return False
        state = self._local.state.folder_icons.get(folder_id)
        return state is not None and not state.opened

    def _note_shown(self, note_id: str) -> bool:
        """이 메모가 지금 바탕 화면에 나와야 하는가."""
        if self._all_hidden and note_id not in self._shown_anyway:
            return False            # '모든 메모 잠시 숨기기'
        if note_id in self._follower.hidden:
            return False            # 붙은 창이 닫혔거나 내려져 있다
        if note_id in self._peeked:
            return True
        if self._local.state.get_note_state(note_id).hidden:
            return False
        note = self._notes.get(note_id) or {}
        return not self._folder_closed(note.get("folder_id"))

    def _sync_note_shown(self, note_id: str, animate: bool = False) -> None:
        w = self._stickies.get(note_id)
        if w is None:
            return
        shown = self._note_shown(note_id)
        if animate:
            w.fade_to(shown)
        elif shown != w.isVisible():
            w.setVisible(shown)
        if not shown and note_key(note_id) in self._icon_ctl.selection:
            self._icon_ctl.selection.toggle(note_key(note_id))

    def _folder_note_ids(self, folder_id: str) -> list[str]:
        return [nid for nid, note in self._notes.items()
                if (note.get("folder_id") or None) == folder_id]

    def _folder_note_count(self, folder_id: str) -> int:
        """폴더를 열면 나타날 메모 수(숨긴 메모는 세지 않는다)."""
        return sum(1 for nid in self._folder_note_ids(folder_id)
                   if not self._local.state.get_note_state(nid).hidden)

    def _refresh_folder_icons(self) -> None:
        """폴더 목록과 저장된 상태에 맞춰 폴더 아이콘 창을 만들고 고치고 없앤다."""
        states = self._local.state.folder_icons
        want = [fid for fid in states if fid in self._folders]
        for fid in list(self._folder_icons):
            if fid not in want:
                icon = self._folder_icons.pop(fid)
                icon.close()
                icon.deleteLater()
        for fid in want:
            folder = self._folders[fid]
            state = states[fid]
            icon = self._folder_icons.get(fid)
            if icon is None:
                icon = FolderIconWidget(
                    fid, folder.get("name") or "",
                    folder.get("color") or config.DEFAULT_COLOR,
                    settings=self._settings)
                icon.toggled.connect(self._toggle_folder_icon)
                icon.opened.connect(self.open_folder_window)
                icon.set_icon_controller(self._icon_ctl)
                icon.moved.connect(self._on_folder_icon_moved)
                icon.removeRequested.connect(self._remove_folder_icon)
                icon.deleteRequested.connect(self._delete_folder)
                icon.renamed.connect(self._on_folder_icon_renamed)
                icon.set_slot_resolver(self._resolve_icon_pos)
                icon.place(state.x, state.y)
                self._folder_icons[fid] = icon
            else:
                icon.set_folder(folder.get("name") or "",
                                folder.get("color") or config.DEFAULT_COLOR)
            icon.set_state(opened=state.opened,
                           count=self._folder_note_count(fid))
            if icon.isVisible() == self._all_hidden:
                icon.setVisible(not self._all_hidden)   # '모든 메모 잠시 숨기기'
        self._icon_ctl.refresh()
        self._refresh_folder_windows()

    def _place_folder_icon(self, folder_id: str, at: QPoint | None = None,
                           quiet: bool = False) -> None:
        """폴더를 바탕 화면 아이콘으로 접는다. 그 폴더의 메모는 아이콘을 열 때까지
        바탕 화면에서 사라진다(메모 자체는 그대로다). ``at`` 을 주면 그 자리에서
        가장 가까운 빈 칸에 놓는다."""
        if folder_id not in self._folders:
            return
        if at is not None:
            avail = self._area_at(at)
            grid = nf.icon_grid(avail)
            # 누른 자리가 칸의 한가운데쯤에 오게 한다.
            start = at - QPoint(grid.cell.width() // 2, grid.cell.height() // 2)
        else:
            screen = QApplication.primaryScreen()
            if screen is None:
                return
            avail = screen.availableGeometry()
            grid = nf.icon_grid(avail)
            # Windows 바탕화면 아이콘은 보통 왼쪽에 모여 있다. 겹치지 않게 오른쪽
            # 위에서부터 놓는다.
            start = grid.pos_of(grid.cols() - 1, 0)
        pos = self._resolve_icon_pos("folder:" + folder_id, start, avail)
        self._local.state.folder_icons[folder_id] = FolderIconState(
            x=pos.x(), y=pos.y(), opened=False)
        self._local.save()
        self._refresh_folder_icons()
        for nid in self._folder_note_ids(folder_id):
            self._sync_note_shown(nid, animate=True)
        if not quiet:
            name = self._folders[folder_id].get("name") or ""
            self._status.showMessage(
                i18n.t("main.status_folder_icon_placed", folder=name), 5000)

    def _on_folder_icon_renamed(self, folder_id: str, name: str) -> None:
        """폴더 아이콘의 이름을 그 자리에서 고쳤다."""
        folder = self._folders.get(folder_id)
        if folder is None or not name or name == folder.get("name"):
            return
        if not self._require_online():
            self._refresh_folder_icons()        # 고치기 전의 이름으로 되돌린다
            return
        self._client.update_folder(folder_id, name=name)

    def _remove_folder_icon(self, folder_id: str) -> None:
        if self._local.state.folder_icons.pop(folder_id, None) is None:
            return
        self._local.save()
        self._refresh_folder_icons()
        for nid in self._folder_note_ids(folder_id):
            self._sync_note_shown(nid, animate=True)

    def _toggle_folder_icon(self, folder_id: str) -> None:
        state = self._local.state.folder_icons.get(folder_id)
        if state is None:
            return
        self._set_folder_opened(folder_id, not state.opened)

    def _set_folder_opened(self, folder_id: str, opened: bool,
                           animate: bool = True) -> None:
        state = self._local.state.folder_icons.get(folder_id)
        if state is None or state.opened == opened:
            return
        state.opened = opened
        self._local.save()
        self._refresh_folder_icons()
        for nid in self._folder_note_ids(folder_id):
            if not opened:
                w = self._stickies.get(nid)
                if w is not None:
                    # 편집 중이던 메모는 저장하고 접는다.
                    w.flush_pending_edit()
            self._sync_note_shown(nid, animate=animate)

    def _open_folder_of(self, note_id: str, animate: bool = True) -> None:
        """메모를 보여 달라는 요청이 오면, 그 메모가 든 폴더가 접혀 있을 때 연다."""
        note = self._notes.get(note_id) or {}
        folder_id = note.get("folder_id") or None
        if self._folder_closed(folder_id):
            self._set_folder_opened(folder_id, True, animate=animate)

    def _on_folder_icon_moved(self, folder_id: str, x: int, y: int) -> None:
        state = self._local.state.folder_icons.get(folder_id)
        if state is None:
            return
        state.x, state.y = int(x), int(y)
        self._local.save()

    def _teardown_folder_icons(self) -> None:
        for icon in list(self._folder_icons.values()):
            icon.close()
            icon.deleteLater()
        self._folder_icons.clear()

    def _resolve_dock_slot(self, note_id: str, side: str, y: int,
                           height: int, screen_rect) -> int:
        """같은 화면 같은 벽에 이미 붙어 있는 탭을 피해 자리를 잡는다. ``y`` 와
        ``height`` 는 벽을 따라 잰 자리와 길이다."""
        spans = [
            w.dock_span() for nid, w in self._stickies.items()
            if nid != note_id and w.isVisible() and w.dock_side() == side
            and w.dock_screen_rect() == screen_rect
        ]
        return free_dock_slot(y, height, screen_rect, spans, side)

    def _set_note_visibility(self, note_id: str, visible: bool) -> None:
        self._taken_out.pop(note_id, None)
        if self._all_hidden:
            # 숨기는 동안 표시한 메모는 보이고, 닫은 메모는 다시 감춘다.
            (self._shown_anyway.add if visible else self._shown_anyway.discard)(note_id)
        if not visible and note_id in self._peeked:
            # 폴더 창에서 꺼내 본 메모를 닫았다. 다시 폴더 안으로 들어갈 뿐이고,
            # 숨긴 메모로 바꾸지는 않는다.
            self._peeked.discard(note_id)
            self._sync_note_shown(note_id)
            return
        self._local.state.set_note_state(note_id, hidden=not visible)
        self._local.save()
        if visible:
            # 보이라고 한 메모가 접어 둔 폴더 안에 있으면 폴더를 연다.
            self._open_folder_of(note_id)
        w = self._stickies.get(note_id)
        if w is not None:
            if visible:
                w.setWindowOpacity(1.0)
                w.show()
                w.raise_()
            else:
                w.hide()
        card = self._cards.get(note_id)
        if card is not None:
            card.set_visible(visible)
        # '숨김 N' 의 수와, 숨긴 메모만 보는 중이면 목록도 다시 맞춘다.
        self._apply_search_filter()
        self._refresh_folder_icons()

    def _open_history_for(self, note_id: str) -> None:
        self._ensure_history_viewer()
        self._history_viewer.set_notes(list(self._notes.values()))
        self._history_viewer.select_note(note_id)
        self._history_viewer.show()
        self._history_viewer.raise_()
        self._client.get_history(None)

    def _refresh_status_text(self) -> None:
        """연결 상태, 역할, 닉네임, 접속 인원을 본인 아이콘과 트레이에 적는다."""
        if self._connected and self._solo:
            state, text = "connected", i18n.t("main.state_solo")
        elif self._connected:
            state, text = "connected", i18n.t("main.state_connected")
        elif self._gate:
            state = "connecting"
            text = (i18n.t("main.state_locked") if self._gate == "password"
                    else i18n.t("main.state_held"))
        elif self._was_connected:
            state, text = "disconnected", i18n.t("main.state_disconnected")
        elif self._host_unreachable():
            state, text = "disconnected", i18n.t("main.state_unreachable")
        else:
            state, text = "connecting", i18n.t("main.state_connecting")
        detail = self._client.nickname()
        if self._connected and self._users and not self._solo:
            detail += "   " + i18n.t("main.status_online_count",
                                     count=len(self._users))
        self._conn_badge.set_state(state, text, detail)
        me = self._client.nickname()
        dot = (shell.STATE_SOLO if self._solo and self._connected
               else {"connected": shell.STATE_OK,
                     "disconnected": shell.STATE_OFF}.get(state, shell.STATE_WAIT))
        # 말풍선은 이름과 온라인 여부만. 자세한 상태는 아이콘을 눌러 여는 창에 있다.
        # 혼자 쓸 때도 이 PC 의 공유에 붙어 있어 저장이 되므로 온라인이다.
        online = (i18n.t("me.state_online") if self._connected
                  else i18n.t("me.state_offline"))
        self._me_btn.set_person(
            me, dot, i18n.t("me.tip", name=me, state=online) if me else online)
        self._refresh_tray_state(state, text)

    def _me_role(self) -> str:
        if self._solo:
            return "solo"
        return "host" if self._role == "host" else "guest"

    def _open_me_popup(self) -> None:
        """본인 아이콘: 나, 연결 상태, 주소, 지금 접속한 사람, 접속 정보 바꾸기."""
        if self._me_popup is not None and self._me_popup.isVisible():
            self._me_popup.close()
            return
        ls = self._local.state
        role = self._me_role()
        if role == "host":
            address = f"{_local_lan_ip()}:{ls.last_host_port}"
        elif role == "guest":
            address = f"{ls.last_host_ip}:{ls.last_host_port}"
        else:
            address = ""
        editing: dict[str, str] = {}
        for nid, holder in self._locks.items():
            note = self._notes.get(nid)
            if holder and note is not None:
                editing.setdefault(holder, self._note_title(note, 18))
        state = self._me_btn.state()
        info = shell.MeInfo(nick=self._client.nickname(), role=role,
                            state=shell.STATE_OK if state == shell.STATE_SOLO else state,
                            state_text=self._conn_badge._state.text(),
                            address=address,
                            people=[(n, editing.get(n, "")) for n in self._users])
        popup = shell.MePopup(info, self)
        popup.changeConnectionRequested.connect(self._reset_connection)
        popup.shareRequested.connect(self._start_sharing)
        popup.reconnectRequested.connect(self._reconnect_now)
        popup.destroyed.connect(lambda *_a: setattr(self, "_me_popup", None))
        self._me_popup = popup
        popup.open_below(self._me_btn)

    def _reconnect_now(self) -> None:
        resume = getattr(self._client, "resume", None)
        if callable(resume):
            resume()

    def _refresh_status_bar(self) -> None:
        """상태줄은 잠깐 뜨는 글이나 '되돌리기'가 있을 때만 올라와 보인다."""
        self._status.refresh()

    def _build_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self._app_icon or self.windowIcon()
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip(i18n.t("app.name"))
        self._refresh_status_text()
        menu = QMenu()
        menu.aboutToShow.connect(self._rebuild_tray_menu)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray_menu_dirty = True
        if sys.platform == "darwin":
            # Mac 은 빈 메뉴를 열지 않는다. 열 때 채우는 것만으로는 처음에 열리지 않는다.
            self._rebuild_tray_menu()
        self._apply_tray_visibility()

    def _apply_tray_visibility(self) -> None:
        if self._tray is None:
            return
        if self._settings.show_tray_icon and not self._force_quit:
            self._tray.show()
        else:
            self._tray.hide()

    def _invalidate_tray_menu(self) -> None:
        self._tray_menu_dirty = True

    def _add_tray_item(
        self, menu: QMenu, icon: QIcon | None, text: str,
        handler=None, enabled: bool = True,
    ) -> None:
        if sys.platform == "darwin":
            # Mac 은 메뉴 막대의 메뉴를 스스로 그린다(글만 있는 보통 항목).
            action = menu.addAction(text)
            action.setEnabled(enabled)
            action.setMenuRole(action.MenuRole.NoRole)
            if handler is not None:
                action.triggered.connect(lambda _on=False: handler())
            return
        add_centered_menu_action(menu, icon, text, handler, enabled=enabled)

    def _rebuild_tray_menu(self) -> None:
        if self._tray is None:
            return
        self._fill_tray_menu(self._tray.contextMenu())
        self._tray_menu_dirty = False

    def _fill_tray_menu(self, menu: QMenu) -> None:
        """트레이 메뉴. 자주 쓰는 것부터, 줄마다 아이콘을 둔다.

        예전에는 메모 제목 15개가 가운데를 차지해 메뉴가 화면 절반만큼 길었다.
        메모는 메인 창에서 찾는다."""
        menu.clear()
        menu.setMinimumWidth(196)
        self._add_tray_item(
            menu, svg_icon("plus"), i18n.t("main.btn_new_note"),
            lambda: self._create_note(self._settings.default_note_color))
        if self._all_hidden:
            self._add_tray_item(menu, svg_icon("eye_on"), i18n.t("main.tray_show_notes"),
                                self.toggle_hide_all_notes)
        else:
            self._add_tray_item(menu, svg_icon("eye_off"), i18n.t("main.tray_hide_notes"),
                                self.toggle_hide_all_notes)
        menu.addSeparator()
        self._add_tray_item(menu, svg_icon("window"), i18n.t("main.tray_show_main"),
                            self._show_main_window)
        if not self._solo:
            self._add_tray_item(menu, svg_icon("users"),
                                i18n.t("main.tray_sessions"), self._open_sessions)
        self._add_tray_item(menu, svg_icon("settings"), i18n.t("main.tray_settings"),
                            self._open_settings)
        if self._settings.agent_enabled:
            self._add_tray_item(menu, svg_icon("agent"),
                                i18n.t("main.tray_agent_off"), self._disconnect_agent)
        menu.addSeparator()
        self._add_tray_item(menu, svg_icon("swap"),
                            i18n.t("main.tray_change_connection"),
                            self._reset_connection)
        self._add_tray_item(menu, svg_icon("power"), i18n.t("main.tray_quit"),
                            self._quit_app)

    def _refresh_tray_state(self, state: str, text: str) -> None:
        """트레이 아이콘에 연결 상태를 싣는다: 말풍선에 글자로, 끊겼을 때는
        아이콘 귀퉁이에 붉은 점으로. 메인 창을 닫아 두고 쓰는 동안에도 보인다."""
        if self._tray is None:
            return
        self._tray.setToolTip(
            i18n.t("main.tray_tooltip", app=i18n.t("app.name"), state=text))
        base = self._app_icon or self.windowIcon()
        if base is None or base.isNull():
            return
        if state != "disconnected":
            self._tray.setIcon(base)
            return
        marked = QIcon()
        for size in (16, 20, 24, 32):
            pix = base.pixmap(size, size)
            p = QPainter(pix)
            p.setRenderHint(QPainter.Antialiasing)
            r = size * 0.24
            cx, cy = size - r - 0.5, size - r - 0.5
            p.setPen(QPen(QColor("#FFFFFF"), max(1.0, size / 16)))
            p.setBrush(QColor(theme.COLOR_STATE_OFF))
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.end()
            marked.addPixmap(pix)
        self._tray.setIcon(marked)

    def _on_tray_activated(self, reason) -> None:
        # Mac 에서는 아이콘을 누르면 메뉴가 열린다. 창까지 열지 않는다.
        if reason == QSystemTrayIcon.Trigger and sys.platform != "darwin":
            self._show_main_window()

    def _show_main_window(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def _flush_pending_edits(self) -> None:
        """teardown 전에 호출해, 편집 중이던 내용이 재시작 시 사라지지 않게 한다."""
        self._keep_text_in_flight()
        self._hold_widget_ops()
        for sticky in list(self._stickies.values()):
            try:
                sticky.flush_pending_edit()
            except Exception:
                pass

    def _teardown_stickies(self) -> None:
        """일반 close 흐름을 거치면 local_state 에 hidden 으로 표시돼 다음
        실행 시 사라지므로, 종료 시에는 teardown 으로 파괴한다."""
        for w in list(self._stickies.values()):
            w._teardown = True
            w.close()
            w.deleteLater()
        self._stickies.clear()
        self._teardown_folder_icons()

    def _reset_connection(self) -> None:
        """다음 실행 때 접속 대화상자가 다시 뜨도록 last_mode 만 지운다.
        앱을 종료하거나 현재 세션을 끊지는 않는다."""
        self._local.state.last_mode = ""
        self._local.save()
        confirm.notify(QApplication.activeModalWidget() or self,
                       i18n.t("main.msg_reset_connection_title"),
                       i18n.t("main.msg_reset_connection_body"))

    def is_solo(self) -> bool:
        return self._solo

    def _start_sharing(self) -> None:
        """혼자 쓰던 메모의 공유를 시작한다. 비밀번호를 걸지 묻고, 실제로 바꾸는
        일(다음부터 공유 PC 로 켜지게 적어 두고 다시 켠다)은 main.py 가 한다."""
        if not self._solo:
            return
        password = password_dialog.ask_share_start(
            QApplication.activeModalWidget() or self)
        if password is not None:
            self.shareRequested.emit(password)

    def notify(self, text: str) -> None:
        """화면 오른쪽 아래에 잠깐 알린다(창 밖의 코드가 쓴다)."""
        self._show_notification(text)

    def is_editing(self) -> bool:
        """지금 편집 중인 메모가 있는가."""
        return any(w._edit_mode for w in self._stickies.values())

    def prepare_quit(self) -> None:
        """프로그램이 끝나기 전에 창들이 해 둘 일. 여러 번 불러도 된다.

        Qt 는 종료 요청을 받으면 보이는 창을 하나씩 닫아 본다. 메모 창은 닫기를
        '숨기기'로 받으므로, 이 채비 없이 종료가 시작되면 메모 하나가 숨김으로
        바뀌고 종료는 취소된다."""
        self._force_quit = True
        self._global_keys.stop()
        self._follower.stop()
        if self._quick_find is not None:
            self._quick_find.hide()
        self._gate_timer.stop()
        self._schedule_timer.stop()
        self._desktop_grid.stop()
        self._icon_ctl.stop()
        self._close_folder_windows()
        self._flush_pending_edits()
        self._teardown_stickies()
        self._toasts.close_all()
        if self._tray is not None:
            self._tray.hide()
        # 끝나는 동안에는 AI 에이전트의 요청을 받지 않는다.
        if self._agent_channel is not None:
            self._agent_channel.close()
            self._agent_channel = None

    def _quit_app(self) -> None:
        self.prepare_quit()
        self._client.stop()
        QApplication.quit()

    def nativeEvent(self, event_type, message):  # noqa: N802
        # 메인 창이 뒤에 있을 때 목록의 카드를 누르면, Windows 가 메인 창을 먼저
        # 앞으로 올려 겹쳐 있던 메모를 덮었다가 메모가 다시 앞으로 나왔다(깜빡임).
        # 카드를 누를 때는 메인 창을 앞으로 올리지 않는다. 메모가 앞으로 나온다.
        if nf.is_mouse_activate(message) and self._press_lands_on_card():
            return True, nf.MA_NOACTIVATE
        return super().nativeEvent(event_type, message)

    def _press_lands_on_card(self) -> bool:
        if self.isActiveWindow() or self._selection_mode:
            return False
        widget = QApplication.widgetAt(QCursor.pos())
        while widget is not None and widget is not self:
            if isinstance(widget, NoteCard):
                return widget in self._cards.values()
            if isinstance(widget, QAbstractButton):
                return False
            widget = widget.parentWidget()
        return False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_rail"):
            self._apply_narrow(self.width() < self._narrow_below())
            if not self._narrow:
                self._fit_search_width()

    # 상단바 검색칸의 폭: 창 폭에 비례하되 이 사이, 오른쪽 단추들 자리는 남긴다.
    _SEARCH_MIN, _SEARCH_MAX, _SEARCH_SHARE = 280, 720, 0.46

    def _fit_search_width(self) -> None:
        """검색칸 폭은 창 폭에 비례한다. 상단바가 비좁으면 검색칸이 너무 짧아지지 않게
        시작 자리를 '전체 메모' 줄보다 앞당긴다(창 이름 쪽을 줄인다)."""
        right = 230                                  # 본인 아이콘과 창 단추 자리
        lead = shell.RAIL_WIDTH + 20
        room = self.width() - lead - right
        if room < self._SEARCH_FLOOR:
            lead = max(self._LEAD_FLOOR, lead - (self._SEARCH_FLOOR - room))
            room = self.width() - lead - right
        self._title_bar.set_lead_width(lead)
        width = int(self.width() * self._SEARCH_SHARE)
        self._search_input.setFixedWidth(
            max(min(self._SEARCH_FLOOR, room), min(width, self._SEARCH_MAX, room)))

    _SEARCH_FLOOR, _LEAD_FLOOR = 220, 150
    # 상단바의 앱 아이콘과 이름(다른 창은 22, 15).
    _MARK_SIZE, _TITLE_PX = 26, 17

    def _apply_narrow(self, narrow: bool) -> None:
        """창이 좁으면 옆줄을 위의 펼침 칸으로 접고 검색칸을 목록 위로 옮긴다."""
        if narrow == self._narrow:
            return
        self._narrow = narrow
        # 검색칸을 옮기거나 단추를 숨기면 Qt 가 초점을 다음 단추로 넘긴다. 옮긴 뒤에 되돌린다.
        searching = self._search_input.hasFocus()
        self._rail.setVisible(not narrow)
        self._narrow_bar.setVisible(narrow)
        self._narrow_search.setVisible(narrow)
        self._narrow_settings_btn.setVisible(narrow)
        if narrow:
            self._search_input.setMinimumWidth(0)
            self._search_input.setMaximumWidth(16777215)
            self._narrow_search_row.addWidget(self._search_input, 1)
            self._narrow_search_row.addWidget(self._sort_btn, 0, Qt.AlignVCenter)
            self._title_bar.set_lead_width(0)
        else:
            # 이미 머리 줄에 있을 때(처음 불렸을 때)도 크기 단추 앞에 오도록 먼저 뺀다.
            self._hdr.removeWidget(self._sort_btn)
            self._hdr.insertWidget(self._hdr.indexOf(self._size_btn), self._sort_btn,
                                   0, Qt.AlignVCenter)
            self._title_bar.insert_widget(0, self._search_input)
            # 검색칸이 목록의 '전체 메모'와 같은 세로줄에서 시작한다(비좁으면 앞당긴다).
            self._fit_search_width()
        self._search_input.show()
        if searching:
            self._search_input.setFocus(Qt.OtherFocusReason)

    def closeEvent(self, event) -> None:
        # 트레이가 켜져 있으면 X 로 닫아도 숨기기만 해서 동기화를 유지한다. Mac 은 아이콘을
        # 감춰도 Dock 에서 다시 열 수 있다.
        reopens = (sys.platform == "darwin"
                   or (self._tray is not None and self._tray.isVisible()))
        if (not self._force_quit
                and reopens
                and self._settings.close_main_to_tray):
            event.ignore()
            self.hide()
            if not self._settings.tray_hint_shown:
                self._settings.tray_hint_shown = True
                self._settings.save()
                self._toasts.show_text(i18n.t("main.tray_running_hint"))
            return
        # 프로그램을 끝낸다. 부모 없이 뜬 창(수정 이력, 폴더 창, 설정)이 남아 있으면 Qt 가
        # 끝나지 않고 메모도 단축키도 없는 채로 남았다. 그 창들도 함께 닫는다.
        self.prepare_quit()
        self._client.stop()
        for top in QApplication.topLevelWidgets():
            if top is not self and top.isVisible() and not isinstance(top, QMenu):
                top.close()
        super().closeEvent(event)

