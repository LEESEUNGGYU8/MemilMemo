"""동영상 재생기와 슬라이드 보기: 메모 안의 판을 누르면 움직이는 것.

재생과 쪽 넘기기는 이 PC 의 화면에서만 바뀐다. 공유 PC 와 끊겨 있거나 고칠 수 없는 메모여도
이미 받아 둔 파일은 재생하고 넘길 수 있다."""
from __future__ import annotations

import time
import weakref

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QAbstractScrollArea

from .base import Ctx
from .editor import WidgetEditor
from .media import READY
from .texts import tr

SEEK_STEP = 5000            # ←/→ 로 옮기는 재생 위치(ms)
VOLUME_STEP = 10
DIGIT_WAIT_MS = 1500        # 쪽 번호를 치는 동안 Enter 를 기다리는 시간


class VideoPlayer(QObject):
    """동영상 하나의 재생. 화면(메모 안, 전체 화면)은 ``frame`` 을 그린다.

    디코딩은 Qt 가 다른 스레드에서 한다. 화면 픽셀로 바꾸는 일이 밀리면 장면을 건너뛰어
    앱의 다른 화면이 굼떠지지 않게 한다."""

    changed = Signal()                  # 상태, 위치, 길이, 소리
    frameChanged = Signal()
    broken = Signal()                   # 재생할 수 없다

    # 마지막에 정한 소리 크기(이번 실행 동안 새로 여는 동영상에도 쓴다).
    _volume = 100
    _muted = False
    _playing: "weakref.ref[VideoPlayer] | None" = None

    def __init__(self, path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer, QVideoSink
        self._states = QMediaPlayer.PlaybackState
        self._status = QMediaPlayer.MediaStatus
        self.frame: QImage | None = None
        self.spare = False              # 화면이 바쁘다(크기를 끄는 중). 장면을 더 건너뛴다
        self._cost = 0.0
        self._last = 0.0
        self._failed = False
        self._resume_at = -1
        self._player = QMediaPlayer(self)
        self._devices = QMediaDevices(self)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(self._level(VideoPlayer._volume))
        self._audio.setMuted(VideoPlayer._muted)
        self._sink = QVideoSink(self)
        self._player.setAudioOutput(self._audio)
        self._player.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.positionChanged.connect(lambda _v: self.changed.emit())
        self._player.durationChanged.connect(lambda _v: self.changed.emit())
        self._player.playbackStateChanged.connect(lambda _v: self.changed.emit())
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)
        # 이어폰을 꽂거나 빼면 새 기본 장치로 옮긴다.
        self._devices.audioOutputsChanged.connect(
            lambda: self._audio.setDevice(QMediaDevices.defaultAudioOutput()))
        self._player.setSource(QUrl.fromLocalFile(str(path)))

    @staticmethod
    def _level(percent: int) -> float:
        """0~100 을 소리 크기로(귀에 고르게 들리게)."""
        from PySide6.QtMultimedia import QtAudio
        return QtAudio.convertVolume(percent / 100.0, QtAudio.LogarithmicVolumeScale,
                                     QtAudio.LinearVolumeScale)

    # ── 상태 ──

    def playing(self) -> bool:
        return self._player.playbackState() == self._states.PlayingState

    def position(self) -> int:
        return self._player.position()

    def duration(self) -> int:
        return self._player.duration()

    def volume(self) -> int:
        return VideoPlayer._volume

    def muted(self) -> bool:
        return VideoPlayer._muted

    def fill(self, view: dict) -> None:
        """그리는 쪽이 보는 값들."""
        view.update(frame=self.frame, playing=self.playing(), pos=self.position(),
                    duration=self.duration(), volume=self.volume(), muted=self.muted())

    # ── 조작 ──

    def play(self) -> None:
        if self._failed:
            return
        other = VideoPlayer._playing() if VideoPlayer._playing is not None else None
        if other is not None and other is not self:
            other.pause()               # 소리가 겹치지 않게 하나만 재생한다
        VideoPlayer._playing = weakref.ref(self)
        self._audio.setVolume(self._level(VideoPlayer._volume))
        self._audio.setMuted(VideoPlayer._muted)
        if self._player.mediaStatus() == self._status.EndOfMedia:
            self._player.setPosition(0)
        self._player.play()

    def pause(self) -> None:
        if self.playing():
            self._player.pause()

    def toggle(self) -> None:
        self.pause() if self.playing() else self.play()

    def seek(self, ms: int) -> None:
        top = self.duration()
        self._player.setPosition(max(0, min(int(ms), top) if top > 0 else int(ms)))
        self.changed.emit()

    def step(self, ms: int) -> None:
        self.seek(self.position() + ms)

    def set_volume(self, percent: int) -> None:
        VideoPlayer._volume = max(0, min(100, int(percent)))
        VideoPlayer._muted = False
        self._audio.setMuted(False)
        self._audio.setVolume(self._level(VideoPlayer._volume))
        self.changed.emit()

    def toggle_mute(self) -> None:
        if VideoPlayer._volume == 0:
            self.set_volume(50)
            return
        VideoPlayer._muted = not VideoPlayer._muted
        self._audio.setMuted(VideoPlayer._muted)
        self.changed.emit()

    def close(self) -> None:
        """파일을 놓는다."""
        self._player.stop()
        self._player.setSource(QUrl())
        self._sink.setVideoFrame(self._blank())

    @staticmethod
    def _blank():
        from PySide6.QtMultimedia import QVideoFrame
        return QVideoFrame()

    # ── 알림 ──

    def _on_frame(self, frame) -> None:
        if not frame.isValid():
            return
        now = time.perf_counter()
        # 바꾸는 데 든 시간만큼은 쉰다(4K 처럼 큰 영상에서 화면 스레드를 다 쓰지 않게).
        if self.playing() and now - self._last < self._cost * (5 if self.spare else 1):
            return
        image = frame.toImage()
        self._last = time.perf_counter()
        self._cost = min(0.2, self._last - now)
        if not image.isNull():
            self.frame = image
            self.frameChanged.emit()

    def _on_status(self, status) -> None:
        if status == self._status.InvalidMedia:
            self._on_error()
        else:
            self.changed.emit()

    def _on_error(self, *_args) -> None:
        if not self._failed:
            self._failed = True
            self.broken.emit()


class MediaEditor(WidgetEditor):
    """두 종류의 공통: 파일이 오는 것을 지켜보고, 글쇠를 받는다."""

    OUTSIDE = (*WidgetEditor.OUTSIDE, "mode")

    def __init__(self, *args, **kwargs) -> None:
        self._hub = None
        super().__init__(*args, **kwargs)
        self.canvas.setFocusPolicy(Qt.ClickFocus)
        self.canvas.installEventFilter(self)

    def ctx(self) -> Ctx:
        # 고칠 수 없는 메모에서도 재생하고 쪽을 넘긴다.
        return Ctx(self.viewer, self.today, self.background, True, self.view)

    def ready(self) -> bool:
        return self.current().get("state") == READY

    def set_hub(self, hub) -> None:
        """파일을 얻는 곳(ui/media_hub.MediaHub)."""
        if hub is self._hub:
            return
        if self._hub is not None:
            self._hub.changed.disconnect(self._on_file)
        self._hub = hub
        self.view["hub"] = hub
        if hub is not None:
            hub.changed.connect(self._on_file)
            self._prepare()
        self.canvas.refresh()

    def set_data(self, data) -> None:
        super().set_data(data)
        self._prepare()

    def _prepare(self) -> None:
        if self._hub is not None and self.ready():
            self._hub.prepare(self.kind, self.current())

    def _on_file(self, digest: str) -> None:
        if any(digest == h for h, _size in self.kind.files(self.current())):
            self.file_changed(digest)
            self.canvas.update()

    def file_changed(self, digest: str) -> None: ...

    def set_work(self, work, adrift: bool = False) -> None:
        """이 PC 가 이 위젯의 파일을 준비하는 중인가: (글, 0~1) 또는 None."""
        self.view["work"] = work
        self.view["adrift"] = adrift
        self.canvas.update()

    def trigger(self, action: dict, rect=None) -> None:
        if "op" not in action and action.get("local") not in self.OUTSIDE:
            self.act(action.get("local"))
            self.canvas.refresh()
            return
        super().trigger(action, rect)

    def act(self, name: str) -> None:
        raise NotImplementedError

    def open_full(self, from_start: bool = False) -> None:
        raise NotImplementedError

    def shut_down(self) -> None:
        """본문에서 빠졌다. 전체 화면을 닫고 파일을 놓는다."""
        raise NotImplementedError

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        # ShortcutOverride 를 받아 두어야 메모의 단축키(방향키, Space)로 가지 않는다.
        if obj is self.canvas and event.type() == QEvent.ShortcutOverride \
                and self.ready() and self.knows_key(event):
            event.accept()
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self._back_to_text()
            event.accept()
        elif self.ready() and self.knows_key(event):
            self.press_key(event)
            event.accept()
        else:
            super().keyPressEvent(event)

    def _back_to_text(self) -> None:
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QAbstractScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            parent.setFocus()

    def knows_key(self, event) -> bool:
        return False

    def press_key(self, event) -> None: ...


def _bare(event) -> bool:
    """Ctrl, Alt 없이 눌렀는가(숫자판은 그냥 누른 것으로 친다)."""
    return not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)


class VideoEditor(MediaEditor):
    """메모 안 동영상 재생기."""

    KEYS = frozenset((Qt.Key_Space, Qt.Key_K, Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down,
                      Qt.Key_Home, Qt.Key_End, Qt.Key_M, Qt.Key_F))

    def __init__(self, *args, **kwargs) -> None:
        self.player: VideoPlayer | None = None
        self._resume = 0                # 파일을 놓았다가 다시 열 때 이어 볼 자리
        self._play_when_ready = False
        self._full = None
        super().__init__(*args, **kwargs)
        self.view["volume"] = VideoPlayer._volume
        self.view["muted"] = VideoPlayer._muted

    # ── 재생기 ──

    def _open(self) -> bool:
        """재생기를 연다. 파일이 아직 없으면 청하고 False."""
        if self.player is not None:
            return True
        hub, ref = self._hub, self.current().get("file")
        if hub is None or ref is None:
            return False
        if not hub.have(ref):
            hub.fetch(ref)
            return False
        from ..media_files import is_video
        path = hub.path(ref)
        if not is_video(path):
            self.view["note"] = tr("media.cannot_play")
            return False
        self.player = VideoPlayer(path, self)
        self.player.changed.connect(self._sync)
        self.player.frameChanged.connect(self._sync)
        self.player.broken.connect(self._on_broken)
        if self._resume:
            self.player.seek(self._resume)
        return True

    def _sync(self) -> None:
        if self.player is not None:
            self.player.spare = bool(self.view.get("resizing"))
            self.player.fill(self.view)
            self.canvas.update()

    def _on_broken(self) -> None:
        self.release()
        self.view["note"] = tr("media.cannot_play")
        self.canvas.update()

    def release(self) -> None:
        """재생을 멈추고 파일을 놓는다(메모를 숨겼다, 위젯을 지웠다)."""
        self._play_when_ready = False
        player, self.player = self.player, None
        if player is None:
            return
        at_end = player.duration() > 0 and player.position() >= player.duration() - 200
        self._resume = 0 if at_end else player.position()
        player.changed.disconnect(self._sync)
        player.frameChanged.disconnect(self._sync)
        player.close()
        player.deleteLater()
        self.view["playing"] = False
        self.canvas.update()

    def file_changed(self, digest: str) -> None:
        ref = self.current().get("file")
        if ref is None or digest != ref[0] or self._hub is None:
            return
        if self._hub.have(ref):
            self.view.pop("note", None)
            if self._play_when_ready:
                self._play_when_ready = False
                self.play()
        elif self._play_when_ready:
            self._show_waiting(ref)

    def _show_waiting(self, ref) -> None:
        note = self._hub.note(ref)
        share = self._hub.share(ref)
        if share is not None:
            note = f"{note} {int(share * 100)}%"
        self.view["note"] = note

    def set_data(self, data) -> None:
        before = self._data.get("file") if isinstance(self._data, dict) else None
        super().set_data(data)
        if self.player is not None and self.current().get("file") != before:
            self.release()
            self.view.pop("frame", None)

    # ── 조작 ──

    def play(self) -> None:
        if self._open():
            self.player.play()
            return
        ref = self.current().get("file")
        if self._hub is not None and ref is not None and not self._hub.have(ref):
            self._play_when_ready = True
            self._show_waiting(ref)
            self.canvas.update()

    def act(self, name: str) -> None:
        if name == "toggle":
            if self.player is not None:
                self.player.toggle()
            elif self._play_when_ready:
                self._play_when_ready = False
                self.view.pop("note", None)
            else:
                self.play()
        elif name == "mute":
            if self._open():
                self.player.toggle_mute()
        elif name == "full":
            self.open_full()

    def open_full(self, from_start: bool = False) -> None:
        from ..ui.media_window import VideoWindow
        if not self._open():
            self.play()
            return
        if self._full is None:
            self._full = VideoWindow(self, self)
            self._full.closed.connect(self._full_closed)
        self._full.present()

    def shut_down(self) -> None:
        if self._full is not None:
            self._full.close()
        self.release()

    def _full_closed(self) -> None:
        self._full = None
        self._sync()

    def knows_key(self, event) -> bool:
        return _bare(event) and event.key() in self.KEYS

    def press_key(self, event) -> None:
        key = event.key()
        if key in (Qt.Key_Space, Qt.Key_K):
            if not event.isAutoRepeat():
                self.act("toggle")
        elif key == Qt.Key_F:
            self.act("full")
        elif key == Qt.Key_M:
            self.act("mute")
        elif self._open():
            player = self.player
            if key in (Qt.Key_Left, Qt.Key_Right):
                player.step(SEEK_STEP if key == Qt.Key_Right else -SEEK_STEP)
            elif key in (Qt.Key_Up, Qt.Key_Down):
                player.set_volume(player.volume()
                                  + (VOLUME_STEP if key == Qt.Key_Up else -VOLUME_STEP))
            elif key == Qt.Key_Home:
                player.seek(0)
            elif key == Qt.Key_End:
                player.seek(player.duration())
        self.canvas.update()

    # ── 재생 위치와 소리 크기를 끌기 ──

    def _slider_at(self, pos) -> str:
        width, data = self.canvas.width(), self.current()
        if self.kind.seek_rect(data, width).contains(pos):
            return "seek"
        volume = self.kind.volume_rect(width, self.canvas.height())
        return "volume" if volume is not None and volume.contains(pos) else ""

    def drag_to(self, name: str, x: float, width: float, height: float) -> None:
        """막대를 이 자리로 끌었다(메모 안과 전체 화면이 함께 쓴다)."""
        if not self._open():
            return
        if name == "seek":
            total = self.player.duration() or self.current()["duration"]
            self.player.seek(round(max(0.0, min(1.0, x / max(1.0, width))) * total))
        else:
            r = self.kind.volume_rect(width, height)
            if r is not None:
                self.player.set_volume(round(100 * max(0.0, min(
                    1.0, (x - r.x() - 5) / (r.width() - 10)))))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.canvas and self.ready():
            t = event.type()
            if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) \
                    and event.button() == Qt.LeftButton:
                name = self._slider_at(event.position())
                if name:
                    self.view["seeking" if name == "seek" else "sounding"] = True
                    self.canvas.setFocus(Qt.MouseFocusReason)
                    self.drag_to(name, event.position().x(), self.canvas.width(),
                                 self.canvas.height())
                    return True
            elif t == QEvent.MouseMove:
                for key, name in (("seeking", "seek"), ("sounding", "volume")):
                    if self.view.get(key):
                        self.drag_to(name, event.position().x(), self.canvas.width(),
                                     self.canvas.height())
                        return True
                name = self._slider_at(event.position())
                if self.view.get("seek_hover") != (name == "seek"):
                    self.view["seek_hover"] = name == "seek"
                    self.canvas.update()
                if name:
                    self.canvas.setCursor(Qt.PointingHandCursor)
                    self.canvas._set_view("hover", None)
                    self.canvas.setToolTip("")
                    return True
            elif t == QEvent.MouseButtonRelease and (
                    self.view.get("seeking") or self.view.get("sounding")):
                self.view["seeking"] = self.view["sounding"] = False
                self.canvas.update()
                return True
            elif t == QEvent.Leave:
                self.view["seek_hover"] = False
        return super().eventFilter(obj, event)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if self._full is None:
            self.release()


class SlidesEditor(MediaEditor):
    """메모 안 슬라이드 보기. PowerPoint 와 같은 글쇠로 넘긴다."""

    NEXT = frozenset((Qt.Key_Right, Qt.Key_Down, Qt.Key_PageDown, Qt.Key_Space, Qt.Key_N))
    PREV = frozenset((Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp, Qt.Key_Backspace, Qt.Key_P))
    ENTER = frozenset((Qt.Key_Return, Qt.Key_Enter))

    def __init__(self, *args, **kwargs) -> None:
        self._digits = ""
        self._show = None
        super().__init__(*args, **kwargs)
        self._digit_timer = QTimer(self)
        self._digit_timer.setSingleShot(True)
        self._digit_timer.setInterval(DIGIT_WAIT_MS)
        self._digit_timer.timeout.connect(self._drop_digits)
        self._look_ahead()

    def set_hub(self, hub) -> None:
        super().set_hub(hub)
        self._look_ahead()

    def count(self) -> int:
        return len(self.current().get("pages", []))

    def page(self) -> int:
        return self.kind.page(self.current(), self.view) if self.ready() else 0

    def go(self, page: int) -> bool:
        """그 쪽(0부터)으로. 없는 쪽이면 움직이지 않는다."""
        if not self.ready() or not 0 <= page < self.count() or page == self.page():
            return False
        self.view["page"] = page
        self._look_ahead()
        self.canvas.update()
        return True

    def _look_ahead(self) -> None:
        """다음 쪽과 이전 쪽을 미리 풀어 둔다."""
        if self._hub is None or not self.ready():
            return
        pages, n = self.current()["pages"], self.page()
        self._hub.ahead([pages[i] for i in (n + 1, n - 1, n + 2) if 0 <= i < len(pages)])

    def act(self, name: str) -> None:
        if name == "next":
            self.go(self.page() + 1)
        elif name == "prev":
            self.go(self.page() - 1)
        elif name == "full":
            self.open_full()

    def open_full(self, from_start: bool = False) -> None:
        """슬라이드 쇼. 지금 쪽부터, ``from_start`` 면 첫 쪽부터."""
        from ..ui.media_window import SlideShowWindow
        if not self.ready():
            return
        if from_start:
            self.go(0)
        if self._show is None:
            self._show = SlideShowWindow(self, self)
            self._show.closed.connect(self._show_closed)
        self._show.present()

    def shut_down(self) -> None:
        if self._show is not None:
            self._show.close()

    def _show_closed(self) -> None:
        self._show = None
        self.canvas.update()

    def _drop_digits(self) -> None:
        self._digits = ""

    def knows_key(self, event) -> bool:
        key = event.key()
        if not _bare(event):
            return False
        return (key in self.NEXT or key in self.PREV or key in self.ENTER
                or key in (Qt.Key_Home, Qt.Key_End, Qt.Key_F5)
                or Qt.Key_0 <= key <= Qt.Key_9)

    def press_key(self, event) -> None:
        key = event.key()
        if key == Qt.Key_F5:
            self.open_full(from_start=not event.modifiers() & Qt.ShiftModifier)
        elif Qt.Key_0 <= key <= Qt.Key_9:
            self._digits = (self._digits + chr(key))[-4:]
            self._digit_timer.start()
        elif key in self.ENTER and self._digits:
            number, self._digits = int(self._digits), ""
            self.go(number - 1)
        else:
            self._digits = ""
            if key in self.NEXT or key in self.ENTER:
                self.go(self.page() + 1)
            elif key in self.PREV:
                self.go(self.page() - 1)
            elif key == Qt.Key_Home:
                self.go(0)
            elif key == Qt.Key_End:
                self.go(self.count() - 1)


class FileEditor(MediaEditor):
    """메모 안의 파일 카드. 누르거나 Enter 를 치면 이 PC 의 프로그램으로 연다."""

    OUTSIDE = (*MediaEditor.OUTSIDE, "open")
    KEYS = frozenset((Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space))

    def act(self, name: str) -> None: ...

    def shut_down(self) -> None: ...

    def knows_key(self, event) -> bool:
        return _bare(event) and event.key() in self.KEYS

    def press_key(self, event) -> None:
        if not event.isAutoRepeat():
            self.localRequested.emit({"local": "open"}, None)
