"""메모에 보여 주는 파일의 종류를 내용으로 확인하고, 슬라이드를 쪽 그림으로 만든다.

* 동영상: 담는 틀(MP4, MOV, AVI, MKV, WebM, WMV)의 첫 바이트를 본다. 확장자만 바꾼 재생
  목록(m3u8 등)은 재생기가 그 안의 주소를 열 수 있으므로 받지 않는다. 넣을 때와 재생할 때
  모두 본다(파일은 다른 PC 가 보낸 것일 수 있다).
* 슬라이드(PPT): 이 PC 의 PowerPoint 로 쪽마다 그림을 만든다. 글꼴과 서식이 그대로
  나온다. 원래 파일이 아니라 베낀 파일을 읽기 전용으로 열고, 매크로는 끄고, 이미 떠 있는
  PowerPoint 는 닫지 않는다.
* PDF: QtPdf 로 쪽마다 그림을 만든다.

쪽 그림을 만드는 함수는 일꾼 스레드에서 부른다."""
from __future__ import annotations

import contextlib
import os
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

VIDEO_EXTS = frozenset("mp4 m4v mov wmv avi mkv webm".split())
PPT_EXTS = frozenset("ppt pptx pptm pps ppsx".split())
PDF_EXTS = frozenset(("pdf",))

# 쪽 그림의 긴 변(픽셀).
PAGE_PX = 1920
JPEG_QUALITY = 90
# PNG 가 이보다 작으면 JPEG 로 바꿀 것 없이 쓴다(글자가 또렷하다).
PNG_OK = 300 * 1024
# PowerPoint 가 이만큼 답이 없으면 그만둔다(초).
PPT_STALL = 120

E_PASSWORD = "password"
E_EMPTY = "empty"
E_PAGES = "pages"
E_APP = "app"
E_UNREADABLE = "unreadable"


class MediaError(Exception):
    """파일을 쓸 수 없다. ``key`` 는 위젯의 실패 까닭(widgets.media.FAILS)이다."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def ext_of(path: str | Path) -> str:
    return os.path.splitext(str(path))[1].lstrip(".").lower()


# ── 동영상인가 ──

_ISO_BOXES = (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")


def video_format(head: bytes) -> str:
    """첫 바이트로 본 담는 틀: "mp4", "avi", "mkv", "wmv". 모르면 ""."""
    if len(head) >= 12 and head[4:8] in _ISO_BOXES:
        return "mp4"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "mkv"
    if head[:4] == b"\x30\x26\xb2\x75":
        return "wmv"
    return ""


def is_video(path: str | Path) -> bool:
    try:
        with open(path, "rb") as f:
            return bool(video_format(f.read(16)))
    except OSError:
        return False


# ── 쪽 그림 ──

def page_size(width: float, height: float) -> tuple[int, int]:
    """긴 변이 PAGE_PX 인 쪽 그림의 크기."""
    if width <= 0 or height <= 0:
        return PAGE_PX, PAGE_PX * 9 // 16
    k = PAGE_PX / max(width, height)
    return max(1, round(width * k)), max(1, round(height * k))


def pack_page(image) -> bytes:
    """쪽 그림을 적을 바이트. 사진이 많은 쪽은 JPEG 가 훨씬 작다."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage

    def save(fmt: str, quality: int, im) -> bytes:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        im.save(buf, fmt, quality)
        return bytes(buf.data())

    png = save("PNG", -1, image)
    if len(png) <= PNG_OK:
        return png
    jpeg = save("JPEG", JPEG_QUALITY, image.convertToFormat(QImage.Format_RGB32))
    return jpeg if jpeg and len(jpeg) < len(png) * 0.6 else png


def pdf_pages(path: Path, limit: int, cancelled: Callable[[], bool],
              report: Callable[[int, int], None]) -> Iterator[tuple[bytes, int, int]]:
    """PDF 의 쪽마다 (그림, 폭, 높이)."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtPdf import QPdfDocument

    doc = QPdfDocument()
    try:
        error = doc.load(str(path))
        if error == QPdfDocument.Error.IncorrectPassword:
            raise MediaError(E_PASSWORD)
        if error != QPdfDocument.Error.None_:
            raise MediaError(E_UNREADABLE)
        total = doc.pageCount()
        _check_count(total, limit)
        for i in range(total):
            if cancelled():
                return
            report(i, total)
            points = doc.pagePointSize(i)
            w, h = page_size(points.width(), points.height())
            drawn = doc.render(i, QSize(w, h))
            if drawn.isNull():
                raise MediaError(E_UNREADABLE)
            page = QImage(w, h, QImage.Format_RGB32)
            page.fill(0xFFFFFFFF)
            p = QPainter(page)
            p.drawImage(0, 0, drawn)
            p.end()
            yield pack_page(page), w, h
        report(total, total)
    finally:
        doc.close()


def _check_count(total: int, limit: int) -> None:
    if total <= 0:
        raise MediaError(E_EMPTY)
    if total > limit:
        raise MediaError(E_PAGES)


def has_powerpoint() -> bool:
    """이 PC 에 PowerPoint 가 있는가."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CLSID"):
            return True
    except OSError:
        return False


# 바쁘다고 거절한 부름(다른 창이 열려 있다): 조금 뒤에 다시 한다.
_BUSY = {0x80010001, 0x8001010A, 0x800AC472}
_OLE = b"\xd0\xcf\x11\xe0"


def _hresult(error: BaseException) -> int:
    code = getattr(error, "hresult", None)
    if code is None:
        code = getattr(error, "winerror", None) or 0
    return int(code) & 0xFFFFFFFF


# 매크로를 담을 수 없는 형식.
_NO_MACROS = frozenset(("pptx", "ppsx", "odp"))


def _patient(call, cancelled: Callable[[], bool], tries: int = 60):
    """PowerPoint 가 바쁘다고 하면 기다렸다가 다시 부른다."""
    for left in range(tries, 0, -1):
        try:
            return call()
        except Exception as error:
            if _hresult(error) not in _BUSY or left == 1 or cancelled():
                raise
            time.sleep(0.25)
    return None


class _Watch:
    """답이 없는 PowerPoint 를 끝낸다. 이 앱이 켠 것이고 화면에 보이지 않을 때만 끝낸다."""

    def __init__(self, pid: int, ours: bool) -> None:
        self._pid, self._ours = pid, ours
        self._beat = time.monotonic()
        self._stop = threading.Event()
        self.fired = False
        self._thread = threading.Thread(target=self._run, daemon=True, name="memil-ppt-watch")
        self._thread.start()

    def beat(self) -> None:
        self._beat = time.monotonic()

    def close(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(2.0):
            if time.monotonic() - self._beat < PPT_STALL:
                continue
            self.fired = True
            if self._ours and self._pid and not _has_window(self._pid):
                _end_process(self._pid)
            return


def _has_window(pid: int) -> bool:
    """그 프로세스의 창이 화면에 보이는가(사용자가 쓰기 시작했다)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _param):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return bool(found)


def _end_process(pid: int) -> None:
    import ctypes
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x0001, False, pid)
    if handle:
        kernel32.TerminateProcess(handle, 1)
        kernel32.CloseHandle(handle)


def _pid_of(app) -> int:
    import ctypes
    from ctypes import wintypes
    pid = wintypes.DWORD()
    with contextlib.suppress(Exception):
        ctypes.windll.user32.GetWindowThreadProcessId(int(app.HWND), ctypes.byref(pid))
    return int(pid.value)


def ppt_pages(path: Path, ext: str, limit: int, cancelled: Callable[[], bool],
              report: Callable[[int, int], None]) -> Iterator[tuple[bytes, int, int]]:
    """PPT 의 쪽마다 (그림, 폭, 높이). 숨긴 슬라이드는 뺀다(PowerPoint 의 쇼와 같다)."""
    import comtypes
    import comtypes.client
    from PySide6.QtGui import QImage

    with open(path, "rb") as f:
        head = f.read(8)
    if ext not in ("ppt", "pps") and head[:4] == _OLE:
        raise MediaError(E_PASSWORD)            # 암호를 건 pptx 는 zip 이 아니라 OLE 파일이다

    comtypes.CoInitialize()
    work = Path(tempfile.mkdtemp(prefix="memil-slides-"))
    app = deck = watch = None
    ours = False
    security = None
    try:
        copy = work / f"slides.{ext}"
        shutil.copyfile(path, copy)
        try:
            try:
                comtypes.client.GetActiveObject("PowerPoint.Application", dynamic=True)
            except Exception:
                ours = True
            app = _patient(lambda: comtypes.client.CreateObject(
                "PowerPoint.Application", dynamic=True), cancelled)
            watch = _Watch(_pid_of(app), ours)
            blocked = False
            with contextlib.suppress(Exception):
                security = _patient(lambda: app.AutomationSecurity, cancelled)
                _patient(lambda: setattr(app, "AutomationSecurity", 3), cancelled)
                blocked = int(_patient(lambda: app.AutomationSecurity, cancelled)) == 3
            if not blocked and ext not in _NO_MACROS:
                raise MediaError(E_APP)     # 매크로를 막지 못했다. 받은 파일일 수 있어 열지 않는다
            # 암호를 묻는 창 대신 오류가 나게 틀린 암호를 붙인다. 암호가 없는 파일은
            # 이 값을 쓰지 않는다.
            deck = _patient(lambda: app.Presentations.Open(
                f"{copy}::memil::memil", -1, 0, 0), cancelled)
        except MediaError:
            raise
        except Exception as error:
            raise MediaError(_open_error(error)) from error
        watch.beat()
        w, h = page_size(float(deck.PageSetup.SlideWidth), float(deck.PageSetup.SlideHeight))
        shown = []
        for i in range(1, int(deck.Slides.Count) + 1):
            if not deck.Slides(i).SlideShowTransition.Hidden:
                shown.append(i)
        _check_count(len(shown), limit)
        for n, i in enumerate(shown):
            if cancelled():
                return
            report(n, len(shown))
            out = work / "page.png"
            _patient(lambda i=i: deck.Slides(i).Export(str(out), "PNG", w, h), cancelled)
            watch.beat()
            image = QImage(str(out))
            out.unlink(missing_ok=True)
            if image.isNull():
                raise MediaError(E_APP)
            yield pack_page(image), image.width(), image.height()
        report(len(shown), len(shown))
    except MediaError:
        raise
    except GeneratorExit:
        raise
    except Exception as error:
        raise MediaError(E_APP) from error
    finally:
        if watch is not None:
            watch.close()
        if deck is not None:
            with contextlib.suppress(Exception):
                deck.Saved = -1
                deck.Close()
        if app is not None:
            with contextlib.suppress(Exception):
                if security is not None:
                    app.AutomationSecurity = security
            with contextlib.suppress(Exception):
                # 그사이 사용자가 이 PowerPoint 로 다른 파일을 열었으면 닫지 않는다.
                if ours and int(app.Presentations.Count) == 0 and not app.Visible:
                    app.Quit()
        deck = app = None
        shutil.rmtree(work, ignore_errors=True)
        with contextlib.suppress(Exception):
            comtypes.CoUninitialize()


def _open_error(error: BaseException) -> str:
    """열지 못한 까닭. 암호가 틀렸다는 것은 글로만 알 수 있다."""
    text = " ".join(str(a) for a in getattr(error, "args", ())).lower()
    words = ("password", "암호", "パスワード", "密码", "密碼", "contraseña")
    return E_PASSWORD if any(w in text for w in words) else E_APP


def pages(path: Path, ext: str, limit: int, cancelled: Callable[[], bool],
          report: Callable[[int, int], None]) -> Iterator[tuple[bytes, int, int]]:
    if ext in PDF_EXTS:
        return pdf_pages(path, limit, cancelled, report)
    return ppt_pages(path, ext, limit, cancelled, report)
