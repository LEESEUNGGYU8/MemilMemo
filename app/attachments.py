"""메모에 넣은 파일(동영상, 슬라이드)을 본문과 따로 보관하는 곳.

본문(메모 파일)에는 위젯 그림과 파일의 표시(SHA-256)만 남고, 파일은 메모 폴더의
``attachments`` 에 내용의 해시를 이름으로 한 벌씩 놓인다. 같은 파일을 여러 메모에 넣어도
한 벌이다. 메모 파일이 커지지 않아 저장, 백업, 이력이 파일 크기의 영향을 받지 않는다.

지키는 것

- 한 번 놓인 파일은 고치지 않는다. 옆에 다 쓰고 디스크에 내린 뒤 해시를 맞춰 보고 나서
  제자리로 옮긴다. 쓰다 꺼져도 반쪽짜리 파일이 제 이름으로 남지 않는다.
- 지우기는 서두르지 않는다. 어느 메모 파일(지금 것, 업데이트 전 사본, 복원 전 사본)에서도
  쓰지 않는 채로 며칠이 지난 것만 지운다. 확인할 수 없는 메모 파일이 하나라도 있으면
  아무것도 지우지 않는다(:func:`sweep`).
- 백업 폴더에는 백업한 메모 파일이 쓰는 파일을 함께 베껴 둔다(:func:`back_up`). 원본이
  사라지거나 상하면 거기서 되살린다(:func:`heal`).

Qt 없이 돈다. 일꾼 스레드에서 불러도 된다."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path

FOLDER = "attachments"
# 파일 하나의 한도. 이보다 큰 파일은 링크로 건다.
MAX_BYTES = 200 * 1024 * 1024
# 디스크에 이만큼은 남긴다.
KEEP_FREE = 500 * 1024 * 1024
# 아무 데서도 쓰지 않게 된 파일을 지우기까지 두는 시간. 참여 PC 에서는 공유 PC 에서
# 받아 둔 것이라 더 오래 둔다(공유를 이어받을 때 쓴다).
GRACE_HOST = 7 * 24 * 3600
GRACE_GUEST = 30 * 24 * 3600
# 쓰다 만 파일을 버리는 나이.
_STALE_PART = 24 * 3600
_CHUNK = 1024 * 1024
_FLUSH_EVERY = 8 * 1024 * 1024

_HASH = re.compile(r"[0-9a-f]{64}\Z")
_HASHES = re.compile(r"(?<![0-9a-zA-Z])[0-9a-f]{64}(?![0-9a-zA-Z])")

E_TOO_BIG = "too_big"
E_NO_SPACE = "no_space"
E_UNREADABLE = "unreadable"
E_EMPTY = "empty"


class StoreError(Exception):
    """파일을 보관하지 못했다. ``key`` 는 위의 까닭 가운데 하나."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


class Cancelled(Exception):
    """부른 쪽이 그만두게 했다."""


def valid_hash(value) -> bool:
    return isinstance(value, str) and _HASH.match(value) is not None


def hashes_in(text) -> set[str]:
    """글(위젯 데이터의 JSON) 안의 파일 표시. 모르는 새 형식의 데이터에 든 것도 찾도록
    모양만 본다. 넉넉히 찾는 쪽이 안전하다(지우지 않을 뿐이다)."""
    return set(_HASHES.findall(text)) if isinstance(text, str) else set()


def _stop(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise Cancelled


def _fsync(f) -> None:
    f.flush()
    os.fsync(f.fileno())


def _unlink(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        return False


class BlobStore:
    """해시를 이름으로 파일을 보관하는 폴더 하나."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._lock = threading.RLock()
        # 이번 실행에서 넣거나 쓴 파일. 걷어 내는 일과 겹쳐도 지우지 않는다.
        self._used: set[str] = set()

    # ── 자리 ──

    def path(self, digest: str) -> Path:
        if not valid_hash(digest):
            raise ValueError("bad hash")
        return self.root / digest[:2] / digest

    def _incoming(self) -> Path:
        folder = self.root / "incoming"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def size(self, digest: str) -> int:
        """보관한 크기(바이트). 없으면 -1."""
        try:
            return self.path(digest).stat().st_size
        except (OSError, ValueError):
            return -1

    def has(self, digest: str, size: int | None = None) -> bool:
        """가지고 있는가. ``size`` 를 주면 크기까지 맞아야 한다."""
        found = self.size(digest)
        return found >= 0 and (size is None or size == found)

    def all(self) -> list[str]:
        out = []
        try:
            folders = [p for p in self.root.iterdir() if p.is_dir() and len(p.name) == 2]
        except OSError:
            return out
        for folder in folders:
            try:
                out += [p.name for p in folder.iterdir()
                        if valid_hash(p.name) and p.name.startswith(folder.name)]
            except OSError:
                continue
        return sorted(out)

    def use(self, digest: str) -> None:
        """지금 쓰고 있다(걷어 내지 않게)."""
        with self._lock:
            self._used.add(digest)

    def check_room(self, size: int) -> None:
        """이 크기를 더 놓을 수 있는가. 없으면 :class:`StoreError`."""
        if size > MAX_BYTES:
            raise StoreError(E_TOO_BIG)
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self.root).free
        except OSError:
            raise StoreError(E_UNREADABLE) from None
        if free < size + KEEP_FREE:
            raise StoreError(E_NO_SPACE)

    # ── 넣기 ──

    def put_file(self, source: Path | str, *, cancelled: Callable[[], bool] | None = None,
                 progress: Callable[[int, int], None] | None = None) -> tuple[str, int]:
        """파일을 베껴 보관하고 (해시, 크기)를 돌려준다. 원래 파일은 읽기만 한다."""
        source = Path(source)
        try:
            total = source.stat().st_size
        except OSError:
            raise StoreError(E_UNREADABLE) from None
        if total <= 0:
            raise StoreError(E_EMPTY)
        self.check_room(total)
        part = self._incoming() / f"{uuid.uuid4().hex}.part"
        sha, done = hashlib.sha256(), 0
        try:
            try:
                with open(source, "rb") as src, open(part, "wb") as out:
                    while block := src.read(_CHUNK):
                        _stop(cancelled)
                        done += len(block)
                        if done > MAX_BYTES:
                            raise StoreError(E_TOO_BIG)
                        sha.update(block)
                        out.write(block)
                        if progress is not None:
                            progress(done, max(total, done))
                    _fsync(out)
            except OSError:
                raise StoreError(E_UNREADABLE) from None
            if done == 0:
                raise StoreError(E_EMPTY)
            return self._settle(part, sha.hexdigest(), done), done
        finally:
            _unlink(part)

    def put_bytes(self, data: bytes) -> tuple[str, int]:
        if not data:
            raise StoreError(E_EMPTY)
        digest = hashlib.sha256(data).hexdigest()
        with self._lock:
            self._used.add(digest)
        if self.has(digest, len(data)):
            return digest, len(data)
        self.check_room(len(data))
        part = self._incoming() / f"{uuid.uuid4().hex}.part"
        try:
            try:
                with open(part, "wb") as out:
                    out.write(data)
                    _fsync(out)
            except OSError:
                raise StoreError(E_UNREADABLE) from None
            return self._settle(part, digest, len(data)), len(data)
        finally:
            _unlink(part)

    def _settle(self, part: Path, digest: str, size: int) -> str:
        """다 쓴 파일을 제자리로 옮긴다. 이미 온전한 것이 있으면 그것을 쓴다."""
        with self._lock:
            self._used.add(digest)
            dest = self.path(digest)
            if self.has(digest, size) and self.verify(digest):
                return digest
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.replace(part, dest)
            except OSError:
                # 다른 프로그램(백신)이 잠깐 쥐고 있을 수 있다. 한 번 더 해 본다.
                time.sleep(0.2)
                try:
                    os.replace(part, dest)
                except OSError:
                    raise StoreError(E_UNREADABLE) from None
            return digest

    def begin(self, digest: str, size: int) -> "Incoming":
        """다른 PC 에서 조각으로 받을 준비. 받을 수 없으면 :class:`StoreError`."""
        if not valid_hash(digest) or isinstance(size, bool) or not isinstance(size, int) \
                or size <= 0:
            raise StoreError(E_UNREADABLE)
        self.check_room(size)
        try:
            return Incoming(self, digest, size)
        except OSError:
            raise StoreError(E_UNREADABLE) from None

    # ── 읽기 ──

    def read(self, digest: str, offset: int, length: int) -> bytes:
        with open(self.path(digest), "rb") as f:
            f.seek(max(0, offset))
            return f.read(max(0, length))

    def verify(self, digest: str, cancelled: Callable[[], bool] | None = None) -> bool:
        """내용이 이름과 맞는가(끝까지 읽는다)."""
        sha = hashlib.sha256()
        try:
            with open(self.path(digest), "rb") as f:
                while block := f.read(_CHUNK):
                    _stop(cancelled)
                    sha.update(block)
        except (OSError, ValueError):
            return False
        return sha.hexdigest() == digest

    def copy_to(self, digest: str, dest: Path | str) -> None:
        """사용자가 정한 자리로 내보낸다('파일 저장'). 쓰다 만 파일을 남기지 않는다."""
        dest = Path(dest)
        part = dest.with_name(f"{dest.name}.{uuid.uuid4().hex[:8]}.part")
        try:
            shutil.copyfile(self.path(digest), part)
            os.replace(part, dest)
        finally:
            _unlink(part)

    # ── 지우기 ──

    def remove(self, digest: str, *, force: bool = False) -> bool:
        """보관한 파일을 지운다. 이번 실행에서 쓴 것은 ``force`` 가 아니면 지우지 않는다."""
        with self._lock:
            if digest in self._used and not force:
                return False
            try:
                path = self.path(digest)
                path.unlink()
            except (OSError, ValueError):
                return False
            try:
                path.parent.rmdir()          # 비었으면 폴더도
            except OSError:
                pass
            return True

    def drop_partials(self, older_than: float = _STALE_PART) -> None:
        """쓰다 꺼진 파일을 버린다."""
        try:
            parts = list((self.root / "incoming").iterdir())
        except OSError:
            return
        now = time.time()
        for p in parts:
            try:
                if now - p.stat().st_mtime >= older_than:
                    _unlink(p)
            except OSError:
                continue


class Incoming:
    """다른 PC 에서 조각으로 받는 파일 하나. 차례대로만 받는다."""

    def __init__(self, store: BlobStore, digest: str, size: int) -> None:
        self.store = store
        self.digest = digest
        self.size = size
        self.received = 0
        self._flushed = 0
        self.touched = time.monotonic()
        self._sha = hashlib.sha256()
        self._part = store._incoming() / f"{uuid.uuid4().hex}.part"
        self._file = open(self._part, "wb")  # noqa: SIM115  받는 동안 열어 둔다

    def write(self, offset: int, data: bytes) -> bool:
        """조각 하나. 차례가 아니거나 약속한 크기를 넘으면 받지 않는다."""
        if self._file is None or offset != self.received or not data \
                or self.received + len(data) > self.size:
            return False
        try:
            self._file.write(data)
        except OSError:
            raise StoreError(E_NO_SPACE) from None
        self._sha.update(data)
        self.received += len(data)
        self.touched = time.monotonic()
        # 조금씩 디스크로 내려보낸다. 다 받은 뒤 한꺼번에 하면 큰 파일에서 화면이 멈춘다.
        if self.received - self._flushed >= _FLUSH_EVERY:
            self._flushed = self.received
            try:
                _fsync(self._file)
            except OSError:
                raise StoreError(E_NO_SPACE) from None
        return True

    def done(self) -> bool:
        return self.received == self.size

    def finish(self) -> bool:
        """다 받았다. 해시가 맞으면 보관하고, 아니면 버린다."""
        if self._file is None:
            return False
        try:
            _fsync(self._file)
            self._file.close()
            self._file = None
            if not self.done() or self._sha.hexdigest() != self.digest:
                return False
            self.store._settle(self._part, self.digest, self.size)
            return True
        except (OSError, StoreError):
            return False
        finally:
            self.discard()

    def discard(self) -> None:
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass
            self._file = None
        _unlink(self._part)


# ── 어느 메모 파일이 무엇을 쓰는가 ──


def used_by_database(path: Path | str) -> set[str] | None:
    """메모 파일 하나가 쓰는 파일들. 확인할 수 없으면 None(부르는 쪽은 지우지 않는다)."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=2)
    except (sqlite3.Error, ValueError):
        return None
    try:
        conn.text_factory = lambda b: b.decode("utf-8", "replace")
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "note_widgets" not in tables:
            # 메모 파일인 것은 확인돼야 한다(빈 파일이나 다른 파일을 '안 쓴다'로 보지 않는다).
            return set() if tables else None
        out: set[str] = set()
        for row in conn.execute("SELECT data FROM note_widgets"):
            out |= hashes_in(row[0])
        return out
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def databases_in(folder: Path, skip: Iterable[str] = ()) -> list[Path]:
    """폴더와 그 바로 아래의 사본 폴더에 있는 메모 파일들."""
    from .db_update import SNAPSHOT_FOLDER
    out: list[Path] = []
    for where in (folder, folder / SNAPSHOT_FOLDER):
        try:
            out += [p for p in where.iterdir()
                    if p.is_file() and p.suffix == ".sqlite3" and p.name not in skip]
        except OSError:
            continue
    return out


def kept_by(paths: Iterable[Path]) -> set[str] | None:
    """메모 파일들이 쓰는 파일을 모두 모은다. 하나라도 확인할 수 없으면 None."""
    out: set[str] = set()
    for path in paths:
        used = used_by_database(path)
        if used is None:
            return None
        out |= used
    return out


# ── 걷어 내기, 백업, 되살리기 ──

_UNUSED = "unused.json"


def _read_unused(store: BlobStore) -> dict[str, float]:
    try:
        raw = json.loads((store.root / _UNUSED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: float(v) for k, v in raw.items()
            if valid_hash(k) and isinstance(v, (int, float)) and not isinstance(v, bool)}


def _write_unused(store: BlobStore, marks: dict[str, float]) -> None:
    path = store.root / _UNUSED
    if not marks:
        _unlink(path)
        return
    part = path.with_name(_UNUSED + ".part")
    try:
        part.write_text(json.dumps(marks), encoding="utf-8")
        os.replace(part, path)
    except OSError:
        _unlink(part)


def sweep(store: BlobStore, used: set[str] | None, grace: float,
          now: float | None = None) -> list[str]:
    """쓰지 않는 채로 ``grace`` 초가 지난 파일을 지우고 지운 것을 돌려준다.

    처음 보았을 때는 표시만 하고, 그 뒤로 계속 쓰지 않은 것만 지운다. ``used`` 가 None
    이면(확인하지 못한 메모 파일이 있다) 표시도 지우기도 하지 않는다."""
    if used is None:
        return []
    now = time.time() if now is None else now
    marks = _read_unused(store)
    keep: dict[str, float] = {}
    removed: list[str] = []
    for digest in store.all():
        if digest in used:
            continue
        since = marks.get(digest)
        if since is None or since > now:
            keep[digest] = now
        elif now - since < grace or not store.remove(digest):
            keep[digest] = since
        else:
            removed.append(digest)
    if keep != marks:
        _write_unused(store, keep)
    store.drop_partials()
    return removed


def _copy_blob(source: BlobStore, dest: BlobStore, digest: str,
               cancelled: Callable[[], bool] | None) -> bool:
    """한 폴더에서 다른 폴더로 한 벌. 내용이 이름과 맞을 때만 남긴다."""
    size = source.size(digest)
    if size <= 0:
        return False
    try:
        free = shutil.disk_usage(_existing(dest.root)).free
        if free < size + KEEP_FREE:
            return False
        part = dest._incoming() / f"{uuid.uuid4().hex}.part"
    except OSError:
        return False
    sha = hashlib.sha256()
    try:
        with open(source.path(digest), "rb") as src, open(part, "wb") as out:
            while block := src.read(_CHUNK):
                _stop(cancelled)
                sha.update(block)
                out.write(block)
            _fsync(out)
        if sha.hexdigest() != digest:
            return False
        dest._settle(part, digest, size)
        return True
    except (OSError, StoreError):
        return False
    finally:
        _unlink(part)


def _existing(path: Path) -> Path:
    while not path.exists() and path.parent != path:
        path = path.parent
    return path


def back_up(store: BlobStore, target: BlobStore, used: set[str],
            cancelled: Callable[[], bool] | None = None) -> set[str]:
    """``used`` 의 파일을 백업 폴더에도 한 벌씩 둔다. 두지 못한 것을 돌려준다.

    이미 있는 것은 크기만 보고 지나친다. 처음 베낄 때 내용을 확인했고 그 뒤로 고치지
    않는다."""
    failed: set[str] = set()
    for digest in sorted(used):
        _stop(cancelled)
        size = store.size(digest)
        if size >= 0 and target.has(digest, size):
            continue
        if not _copy_blob(store, target, digest, cancelled) and not target.has(digest):
            failed.add(digest)
    return failed


def heal(store: BlobStore, used: set[str], sources: Iterable[BlobStore],
         cancelled: Callable[[], bool] | None = None) -> tuple[set[str], set[str]]:
    """없어진 파일을 다른 폴더(백업, 설치판의 폴더)에서 되살린다.

    (되살린 것, 끝내 없는 것)."""
    healed: set[str] = set()
    missing: set[str] = set()
    sources = list(sources)
    for digest in sorted(used):
        _stop(cancelled)
        if store.has(digest) and store.size(digest) > 0:
            continue
        if any(_copy_blob(s, store, digest, cancelled) for s in sources):
            healed.add(digest)
        else:
            missing.add(digest)
    return healed, missing
