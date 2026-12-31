"""메모 안의 링크를 연다.

네트워크 경로는 상대 PC 가 꺼져 있으면 있는지 확인하는 데만 몇 초가 걸린다.
그동안 화면이 멈추지 않도록 확인은 작업 스레드에서 하고, 실제로 여는 일
(셸 호출)은 화면 스레드에서 한다."""
from __future__ import annotations

import os
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget

from .. import file_links as fl
from .. import i18n
from . import confirm


class _Prober(QObject):
    """경로가 있는지, 폴더인지를 작업 스레드에서 확인해 화면 스레드로 알린다."""

    done = Signal(int, str, bool, bool)

    def __init__(self):
        super().__init__()
        self._seq = 0
        self._waiting: dict[int, object] = {}
        self.done.connect(self._on_done)

    def probe(self, path: str, on_result) -> None:
        self._seq += 1
        token = self._seq
        self._waiting[token] = on_result

        def work() -> None:
            real = path
            try:
                real = _reach(path)
                found = os.path.exists(real)
                is_dir = found and os.path.isdir(real)
            except OSError:
                found = is_dir = False
            self.done.emit(token, real, found, is_dir)

        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, token: int, path: str, found: bool, is_dir: bool) -> None:
        on_result = self._waiting.pop(token, None)
        if on_result is None:
            return
        try:
            on_result(path, found, is_dir)
        except RuntimeError:
            # 기다리는 사이에 메모 창이 닫혔다.
            pass


def _reach(path: str) -> str:
    """이 PC 에서 열 경로(작업 스레드에서 부른다). Mac 은 공유 폴더를 먼저 연결해야 열 수 있다."""
    real = fl.reachable_path(path)
    if sys.platform == "darwin" and fl.is_unc(real):
        from ..mac import volumes
        real = volumes.connect(real) or real
    return real


def _runs(path: str, is_dir: bool) -> bool:
    """여는 것이 곧 실행인가. Mac 에서는 확장자 없는 실행 파일도 터미널에서 돈다."""
    if is_dir and not fl.is_bundle(path):
        return False
    if fl.runs_when_opened(path):
        return True
    return (sys.platform == "darwin" and not is_dir and "." not in fl.base_name(path)
            and os.access(path, os.X_OK))


def _start(path: str, is_dir: bool = False) -> None:
    """운영체제가 정한 프로그램으로 연다. 열지 못하면 OSError."""
    startfile = getattr(os, "startfile", None)
    if startfile is not None and is_dir and fl.runs_when_opened(path):
        # 폴더라고 답한 뒤에 같은 이름의 실행 파일로 바꿔 놓을 수 있다(남의 공유 폴더).
        # 폴더에만 통하는 동작으로 열면 그때는 열리지 않는다.
        startfile(path, "explore")  # noqa: S606
    elif startfile is not None:
        startfile(path)  # noqa: S606 - 사용자가 누른 바로 가기를 연다
    elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
        raise OSError(path)


_prober: _Prober | None = None


def _get_prober() -> _Prober:
    global _prober
    if _prober is None:
        _prober = _Prober()
    return _prober


def _warn(parent: QWidget | None, title: str, body: str) -> None:
    confirm.notify(parent, title, body)


def confirm_run(parent: QWidget | None, path: str) -> bool:
    """실행 파일·스크립트를 열기 전에 실제 경로를 보여 주고 묻는다. 기본 버튼은
    취소다(Enter 한 번에 실행되지 않게)."""
    return confirm.ask(parent, i18n.t("link.confirm_run_title"),
                       i18n.t("link.confirm_run_body", path=path),
                       action=i18n.t("link.btn_run"))


def open_link(parent: QWidget | None, href: str) -> None:
    """링크를 연다. 지원하지 않는 주소는 열지 않고 알린다."""
    if fl.is_web(href):
        QDesktopServices.openUrl(QUrl(href))
        return
    if fl.is_mail(href):
        # 남이 쓴 주소일 수 있다. 받는 사람과 제목, 글, 참조만 남겨서 연다.
        QDesktopServices.openUrl(QUrl(fl.mail_href(href)))
        return
    path = fl.href_to_path(href)
    if not path:
        _warn(parent, i18n.t("link.msg_title"),
              i18n.t("link.msg_unsupported", target=href))
        return

    def on_result(found_path: str, found: bool, is_dir: bool) -> None:
        if not found:
            hint = (i18n.t("link.msg_missing_local")
                    if fl.is_local_path(found_path)
                    else i18n.t("link.msg_missing_network"))
            _warn(parent, i18n.t("link.msg_title"),
                  i18n.t("link.msg_missing", path=fl.shown_path(found_path))
                  + "\n\n" + hint)
            return
        # 링크에 적힌 모양(끝의 '/')이 아니라 실제로 폴더인지로 가린다. 폴더가
        # 아닌데 여는 것이 곧 실행인 형식이면 실제 경로를 보여 주고 묻는다.
        if _runs(found_path, is_dir) and not confirm_run(parent, found_path):
            return
        try:
            _start(found_path, is_dir)
        except OSError as exc:
            _warn(parent, i18n.t("link.msg_title"),
                  i18n.t("link.msg_open_failed", path=found_path,
                         error=str(exc)))

    _get_prober().probe(path, on_result)


def _explorer() -> str:
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    return os.path.join(root, "explorer.exe")


def _reveal(path: str) -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", "-R", path])  # noqa: S603
        return
    # 이름만 적으면 지금 작업 폴더의 explorer.exe 가 먼저 잡힐 수 있다.
    subprocess.Popen([_explorer(), "/select,", path])  # noqa: S603


def reveal_in_folder(parent: QWidget | None, href: str) -> None:
    """파일이 든 폴더를 열고 그 파일을 골라 보인다. 폴더 링크는 그 폴더를 연다."""
    path = fl.href_to_path(href)
    if not path:
        return
    if fl.is_folder_href(href):
        open_link(parent, href)
        return

    def on_result(found_path: str, found: bool, _is_dir: bool) -> None:
        if not found:
            _warn(parent, i18n.t("link.msg_title"),
                  i18n.t("link.msg_missing", path=fl.shown_path(found_path)))
            return
        try:
            _reveal(found_path)
        except OSError as exc:
            _warn(parent, i18n.t("link.msg_title"),
                  i18n.t("link.msg_open_failed", path=found_path,
                         error=str(exc)))

    _get_prober().probe(path, on_result)
