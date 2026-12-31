"""메모에 넣은 파일을 원래 파일로 저장하거나(파일 저장…) 이 PC 의 프로그램으로 연다."""
from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths
from PySide6.QtWidgets import QFileDialog, QWidget

from .. import file_links as fl
from .. import i18n, opened_files
from .. import media_files as mf
from ..background import Job
from ..widgets.texts import tr
from . import link_open

_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]')
# 확장자가 붙어도 장치로 열리는 이름들.
_DEVICE = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.IGNORECASE)
_VIDEO_EXT = {"mp4": "mp4", "avi": "avi", "mkv": "mkv", "wmv": "wmv"}
_NO_APP = 1155                  # Windows: 이 형식을 여는 프로그램이 정해져 있지 않다
AGAIN_S = 1.5                   # 두 번 누르기로 두 번 열지 않게


def file_name(data: dict, head: bytes = b"") -> str:
    """저장할 이름. 이름은 다른 PC 가 보낸 글이다: 폴더를 가리키는 글자를 빼고, 확장자는
    이 종류의 것만 쓴다(동영상이라며 실행 파일 이름으로 저장하게 하지 않는다)."""
    name = _BAD.sub("_", str(data.get("name") or "")).strip(" .")[-120:].strip(" .")
    if _DEVICE.match(name):
        name = "_" + name
    stem = name or tr("kind." + str(data.get("kind")))
    ext = mf.ext_of(name)
    if data.get("kind") == "file":
        return f"{stem}.bin" if fl.runs_when_opened(stem) else stem
    if data.get("kind") == "video":
        good, fallback = mf.VIDEO_EXTS, _VIDEO_EXT.get(mf.video_format(head), "mp4")
    elif data.get("source") == "pdf":
        good, fallback = mf.PDF_EXTS, "pdf"
    else:
        good, fallback = mf.PPT_EXTS, "pptx"
    return stem if ext in good else f"{stem}.{fallback}"


class _Task(QObject):
    """파일이 올 때까지 기다렸다가 ``work(보관함, 해시)`` 를 뒤에서 하고, 그 결과로 ``done``
    을 부른다. 다 되면 스스로 사라진다."""

    def __init__(self, parent: QWidget, hub, ref, tell: Callable[[str], None],
                 work: Callable, done: Callable[[object], None], failed: str) -> None:
        super().__init__(parent)
        self._hub, self._ref, self._tell = hub, ref, tell
        self._work, self._done, self._failed = work, done, failed
        self._job: Job | None = None
        hub.changed.connect(self._on_changed)
        if hub.have(ref):
            self._start()
        else:
            hub.fetch(ref)
            tell(hub.note(ref))
            if not hub.waiting(ref):
                self._end()

    def _on_changed(self, digest: str) -> None:
        if digest != self._ref[0] or self._job is not None:
            return
        if self._hub.have(self._ref):
            self._start()
        elif self._hub.share(self._ref) is None:
            self._tell(self._hub.note(self._ref))       # 받지 못했다
            self._end()

    def _start(self) -> None:
        store, digest, work = self._hub.store, self._ref[0], self._work
        store.use(digest)
        self._job = Job(lambda _job: work(store, digest), self, "memil-save").start()
        self._job.finished.connect(self._finished)
        self._job.failed.connect(lambda _e: (self._tell(self._failed), self._end()))

    def _finished(self, result) -> None:
        self._end()
        self._done(result)

    def _end(self) -> None:
        self._hub.changed.disconnect(self._on_changed)
        self.deleteLater()


def save_media(parent: QWidget, hub, data: dict, tell: Callable[[str], None],
               done: Callable[[str], None] | None = None, *, mark: bool = False) -> None:
    """저장할 곳을 묻고 베낀다. ``done`` 은 다 저장한 뒤 그 경로로 부른다. ``mark`` 면 다른
    PC 에서 온 파일이라고 적는다."""
    ref = data.get("file")
    if not ref:
        return
    head = b""
    if hub.have(ref):
        try:
            head = hub.store.read(ref[0], 0, 16)
        except OSError:
            head = b""
    name = file_name(data, head)
    folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    ext = mf.ext_of(name)
    path, _ = QFileDialog.getSaveFileName(
        parent, i18n.t("attach.save_title"), str(Path(folder) / name),
        f"{ext.upper()} (*.{ext})" if ext else i18n.t("sticky.filter_file"))
    if not path:
        return

    def copy(store, digest: str) -> str:
        store.copy_to(digest, path)
        if mark:
            opened_files.mark_from_elsewhere(path)
        return path

    def saved(dest: str) -> None:
        tell(i18n.t("attach.saved"))
        if done is not None:
            done(dest)

    _Task(parent, hub, ref, tell, copy, saved, i18n.t("attach.save_failed"))


def with_file(parent: QWidget, hub, data: dict, tell: Callable[[str], None],
              done: Callable[[str], None]) -> None:
    """보관함에 있는 파일의 경로로 ``done`` 을 부른다. 없으면 받은 뒤에 부른다."""
    if data.get("file"):
        _Task(parent, hub, data["file"], tell, lambda store, digest: str(store.path(digest)),
              done, tr("media.missing"))


_opened: dict[str, float] = {}


def open_media(parent: QWidget, hub, data: dict, tell: Callable[[str], None], *,
               mark: bool = False) -> None:
    """읽기 전용 사본을 만들어 이 PC 의 프로그램으로 연다."""
    ref = data.get("file")
    if not ref:
        return
    now = time.monotonic()
    if now - _opened.get(ref[0], -AGAIN_S) < AGAIN_S:
        return
    _opened[ref[0]] = now
    if not hub.have(ref) and not hub.files.is_open():
        tell(tr("media.open_offline"))
        return
    name = file_name(data)

    def start(path: str) -> None:
        try:
            _launch(path)
        except OSError:
            tell(i18n.t("attach.open_failed"))
        else:
            tell(i18n.t("attach.opened"))

    _Task(parent, hub, ref, tell,
          lambda store, digest: opened_files.prepare(store, digest, name, mark=mark),
          start, i18n.t("attach.open_failed"))


def _launch(path: str) -> None:
    try:
        link_open._start(path)
    except OSError as error:
        if getattr(error, "winerror", None) != _NO_APP:
            raise
        os.startfile(path, "openas")  # noqa: S606 - 여는 프로그램을 고르는 Windows 창
