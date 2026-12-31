"""메모에 넣은 파일을 돌보는 일: 백업 폴더에 함께 베끼기, 없어진 것 되살리기, 쓰지 않는
것 걷어 내기(app/attachments.py).

파일이 크고 백업 폴더가 네트워크에 있을 수 있어 일꾼 스레드에서 하나씩 한다. 지금 메모가
쓰는 파일은 화면 스레드에서 물어 넘긴다(메모 파일의 연결을 나눠 쓰지 않는다)."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import attachments as at
from . import opened_files
from .background import Job

# 켠 뒤 처음 걷어 내기까지, 그 뒤로 되풀이하는 간격.
FIRST_SWEEP_MS = 10 * 60 * 1000
SWEEP_MS = 24 * 60 * 60 * 1000
# 앱이 끝날 때 하던 일을 기다리는 한도(초). 베끼던 것은 쓰다 만 파일로 남아 버려진다.
STOP_WAIT = 3.0


class AttachmentCare(QObject):
    """``used()`` 는 지금 메모들이 쓰는 파일(모르면 None), ``backup_dir()`` 은 백업 폴더
    (없으면 None), ``extra`` 는 되살릴 때 더 찾아볼 파일 폴더들."""

    # 되살린 파일들의 해시. 화면과 참여 PC 가 다시 읽는다.
    healed = Signal(list)
    # 백업 폴더에 두지 못한 파일의 수.
    backupIncomplete = Signal(int)

    def __init__(self, store: at.BlobStore, data_dir: Path,
                 used: Callable[[], set[str] | None], *,
                 backup_dir: Callable[[], Path | None] = lambda: None,
                 extra: Iterable[Path] = (), grace: float = at.GRACE_HOST,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self._data_dir = Path(data_dir)
        self._used = used
        self._backup_dir = backup_dir
        self._extra = [Path(p) for p in extra]
        self._grace = grace
        self._todo: list[tuple[Callable[[Job], object], Callable[[object], None]]] = []
        self._job: Job | None = None
        self._stopped = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._sweep_again)

    def start(self) -> None:
        """없어진 것을 찾아 되살리고, 걷어 내기를 예약한다."""
        self.heal()
        self._timer.start(FIRST_SWEEP_MS)

    def stop(self) -> None:
        self._stopped = True
        self._timer.stop()
        self._todo.clear()
        if self._job is not None:
            self._job.cancel()
            self._job.wait(STOP_WAIT)
            self._job = None

    def busy(self) -> bool:
        return self._job is not None or bool(self._todo)

    # ── 일 ──

    def heal(self, more: Iterable[Path] = ()) -> None:
        """지금 메모가 쓰는데 없는 파일을 백업 폴더 등에서 되살린다. ``more`` 는 더
        찾아볼 백업 폴더(복원한 백업이 있던 폴더)."""
        used = self._used()
        if not used:
            return
        folders = [Path(p) / at.FOLDER for p in more]
        target = self._backup_dir()
        if target is not None:
            folders.append(Path(target) / at.FOLDER)
        folders += self._extra
        sources = [at.BlobStore(p) for p in dict.fromkeys(folders) if p != self.store.root]

        def work(job: Job):
            return at.heal(self.store, used, sources, job.cancelled)[0]

        self._add(work, lambda found: found and self.healed.emit(sorted(found)))

    def after_backup(self, _path: str = "") -> None:
        """메모 파일을 백업했다. 그 메모가 쓰는 파일도 백업 폴더에 둔다."""
        used, target = self._used(), self._backup_dir()
        if target is None or not used:
            return
        dest = at.BlobStore(Path(target) / at.FOLDER)

        def work(job: Job):
            # 원본이 사라졌으면 백업에 있던 것으로 먼저 되살린다.
            found = at.heal(self.store, used, [dest], job.cancelled)[0]
            return found, len(at.back_up(self.store, dest, used, job.cancelled))

        def done(result) -> None:
            found, failed = result
            if found:
                self.healed.emit(sorted(found))
            if failed:
                self.backupIncomplete.emit(failed)

        self._add(work, done)

    def sweep(self) -> None:
        """쓰지 않게 된 지 오래된 파일을 지운다. 확인하지 못한 메모 파일이 있으면
        아무것도 지우지 않는다. 열어 보려고 만든 사본은 메모와 상관없이 하루면 지운다."""
        copies = self.store.root / opened_files.FOLDER
        self._add(lambda _job: opened_files.purge(copies), lambda _none: None)
        live = self._used()
        if live is None:
            return
        target = self._backup_dir()
        folder, grace = self._data_dir, self._grace

        def work(_job: Job):
            kept = at.kept_by(at.databases_in(folder))
            if kept is None:
                return []
            kept |= live
            if target is None:
                return at.sweep(self.store, kept, grace)
            if not Path(target).is_dir() and not Path(target).is_relative_to(folder):
                return []           # 백업 폴더(네트워크, 이동식 디스크)에 지금 닿지 않는다
            backed = at.kept_by(at.databases_in(Path(target)))
            if backed is None:
                return []
            dest = at.BlobStore(Path(target) / at.FOLDER)
            # 백업만 쓰는 파일은 백업 폴더에 한 벌이 있을 때만 여기서 지운다.
            alone = {d for d in backed if not dest.has(d)}
            removed = at.sweep(self.store, kept | alone, grace)
            at.sweep(dest, backed | kept, at.GRACE_HOST)
            return removed

        self._add(work, lambda _removed: None)

    def _sweep_again(self) -> None:
        self.sweep()
        self._timer.start(SWEEP_MS)

    # ── 하나씩 ──

    def _add(self, work, done) -> None:
        if self._stopped:
            return
        self._todo.append((work, done))
        self._next()

    def _next(self) -> None:
        if self._job is not None or not self._todo or self._stopped:
            return
        work, done = self._todo.pop(0)
        job = Job(work, self, "memil-files")
        self._job = job

        def over(result=None, ok=True) -> None:
            self._job = None
            job.deleteLater()
            if ok and not self._stopped:
                done(result)
            self._next()

        job.finished.connect(lambda result: over(result))
        job.failed.connect(lambda _error: over(ok=False))
        job.start()
