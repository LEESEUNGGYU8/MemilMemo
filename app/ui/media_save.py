"""메모의 동영상과 슬라이드를 원래 파일로 저장하는 '파일 저장…'."""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths
from PySide6.QtWidgets import QFileDialog, QWidget

from .. import i18n
from .. import media_files as mf
from ..background import Job
from ..widgets.texts import tr

_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_VIDEO_EXT = {"mp4": "mp4", "avi": "avi", "mkv": "mkv", "wmv": "wmv"}


def file_name(data: dict, head: bytes = b"") -> str:
    """저장할 이름. 이름은 다른 PC 가 보낸 글이다: 폴더를 가리키는 글자를 빼고, 확장자는
    이 종류의 것만 쓴다(동영상이라며 실행 파일 이름으로 저장하게 하지 않는다)."""
    name = _BAD.sub("_", str(data.get("name") or "")).strip(" .")[-120:]
    ext = mf.ext_of(name)
    if data.get("kind") == "video":
        good, fallback = mf.VIDEO_EXTS, _VIDEO_EXT.get(mf.video_format(head), "mp4")
    elif data.get("source") == "pdf":
        good, fallback = mf.PDF_EXTS, "pdf"
    else:
        good, fallback = mf.PPT_EXTS, "pptx"
    stem = name or tr("kind." + str(data.get("kind")))
    return stem if ext in good else f"{stem}.{fallback}"


class _Save(QObject):
    """파일이 올 때까지 기다렸다가 베낀다. 다 되면 스스로 사라진다."""

    def __init__(self, parent: QWidget, hub, ref, dest: str, tell: Callable[[str], None],
                 done: Callable[[str], None] | None) -> None:
        super().__init__(parent)
        self._hub, self._ref, self._dest, self._tell = hub, ref, dest, tell
        self._done = done
        self._job: Job | None = None
        hub.changed.connect(self._on_changed)
        if hub.have(ref):
            self._copy()
        else:
            hub.fetch(ref)
            tell(hub.note(ref))

    def _on_changed(self, digest: str) -> None:
        if digest != self._ref[0] or self._job is not None:
            return
        if self._hub.have(self._ref):
            self._copy()
        elif self._hub.share(self._ref) is None:
            self._end(self._hub.note(self._ref))        # 받지 못했다

    def _copy(self) -> None:
        store, digest, dest = self._hub.store, self._ref[0], self._dest
        store.use(digest)
        self._job = Job(lambda _job: store.copy_to(digest, dest), self, "memil-save").start()
        self._job.finished.connect(lambda _r: self._saved())
        self._job.failed.connect(lambda _e: self._end(i18n.t("attach.save_failed")))

    def _saved(self) -> None:
        self._end(i18n.t("attach.saved"))
        if self._done is not None:
            self._done(self._dest)

    def _end(self, text: str) -> None:
        self._hub.changed.disconnect(self._on_changed)
        self._tell(text)
        self.deleteLater()


def save_media(parent: QWidget, hub, data: dict, tell: Callable[[str], None],
               done: Callable[[str], None] | None = None) -> None:
    """저장할 곳을 묻고 베낀다. ``done`` 은 다 저장한 뒤 그 경로로 부른다."""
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
        f"{ext.upper()} (*.{ext})")
    if path:
        _Save(parent, hub, ref, path, tell, done)
