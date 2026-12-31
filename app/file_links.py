"""메모 안의 파일·폴더·웹·메일 링크: 경로와 href 변환, 종류 판정, 공유 경로 찾기.

화면 코드가 없는 순수 로직이다. 링크는 본문 HTML 에 ``<a href="file://...">``
로 저장한다. 폴더는 href 끝에 ``/`` 를 붙여 두어, 종류(아이콘)를 정할 때
파일 시스템이나 네트워크를 건드리지 않게 한다(그릴 때마다 꺼진 PC 의 공유
폴더를 찾아가면 화면이 멈춘다).

메모는 같은 내부망의 다른 사람이 쓴 것일 수 있다. 그래서 열 수 있는 주소를
파일·폴더와 http(s), 메일 주소로만 제한하고, 실행 파일과 스크립트는 열기 전에 묻는다."""
from __future__ import annotations

import ntpath
import os
import platform
import posixpath
import re
import sys
import unicodedata
from urllib.parse import SplitResult, quote, unquote, urlsplit

KIND_FOLDER = "folder"
KIND_WEB = "web"
KIND_MAIL = "mail"
KIND_PDF = "pdf"
KIND_WORD = "word"
KIND_HWP = "hwp"
KIND_SHEET = "sheet"
KIND_SLIDE = "slide"
KIND_TEXT = "text"
KIND_IMAGE = "image"
KIND_VIDEO = "video"
KIND_AUDIO = "audio"
KIND_ARCHIVE = "archive"
KIND_CODE = "code"
KIND_APP = "app"
KIND_FILE = "file"

KINDS = (
    KIND_FOLDER, KIND_WEB, KIND_MAIL, KIND_PDF, KIND_WORD, KIND_HWP, KIND_SHEET,
    KIND_SLIDE, KIND_TEXT, KIND_IMAGE, KIND_VIDEO, KIND_AUDIO, KIND_ARCHIVE,
    KIND_CODE, KIND_APP, KIND_FILE,
)

_EXT_GROUPS = {
    KIND_PDF: "pdf",
    KIND_WORD: "doc docx docm dot dotx odt rtf",
    KIND_HWP: "hwp hwpx hwt hml",
    KIND_SHEET: "xls xlsx xlsm xlsb xlt xltx csv ods cell",
    KIND_SLIDE: "ppt pptx pptm pps ppsx odp key show",
    KIND_TEXT: "txt md log ini cfg conf",
    KIND_IMAGE: "png jpg jpeg gif bmp webp svg ico tif tiff heic psd ai",
    KIND_VIDEO: "mp4 mkv avi mov wmv webm m4v flv",
    KIND_AUDIO: "mp3 wav flac m4a ogg wma aac",
    KIND_ARCHIVE: "zip 7z rar tar gz tgz bz2 alz egg iso",
    KIND_CODE: ("py js ts jsx tsx html htm css json xml yml yaml sql c cpp h "
                "hpp cs java kt go rs php rb sh"),
    KIND_APP: ("exe msi bat cmd com scr pif ps1 vbs vbe js jse wsf wsh hta "
               "jar reg lnk url cpl msc appref-ms"),
}
EXT_KIND: dict[str, str] = {}
for _kind, _exts in _EXT_GROUPS.items():
    for _ext in _exts.split():
        # js 는 코드로도 실행 파일로도 걸린다. 여는 순간 실행되므로 실행 쪽이 이긴다.
        if _ext in EXT_KIND and _kind != KIND_APP:
            continue
        EXT_KIND[_ext] = _kind

# 여는 것이 곧 실행이거나 PC 설정을 바꾸는 형식. 열기 전에 경로를 보여 주고
# 묻는다. 아이콘은 코드나 문서로 보여도 연결 프로그램이 곧바로 실행하는 것
# (파이썬·셸 스크립트 등)도 함께 묻는다.
_RUNS_WHEN_OPENED = """
    msp mst ps1xml ps2 ps2xml psc1 psc2 psd1 psm1 cdxml pssc vb ws wsc sct
    jnlp scf inf ins isp application appinstaller appx appxbundle msix
    msixbundle gadget chm hlp rdp settingcontent-ms library-ms
    searchconnector-ms search-ms website theme themepack deskthemepack
    diagcab diagcfg diagpkg wsb xbap xll ade adp mde accde accdr
    py pyw pyz pyzw pyc pyo sh rb pl
    ppkg msu vsto ahk au3 a3x vhd vhdx iso img xla xlam ppa ppam wll slk iqy job
    mda accda
"""
EXEC_EXTS = (frozenset(_EXT_GROUPS[KIND_APP].split())
             | frozenset(_RUNS_WHEN_OPENED.split()))

# macOS 에서 여는 것이 곧 실행이거나 설정을 바꾸는 형식. 거기서만 더 묻는다.
MAC_EXEC_EXTS = frozenset("""
    app command tool pkg mpkg dmg workflow action scpt applescript scptd terminal prefpane
    mobileconfig provisionprofile inetloc fileloc webloc saver kext plugin bundle qlgenerator
    mdimporter osax component driver shortcut zsh bash csh ksh
""".split())
# macOS 가 파일 하나로 다루는 폴더(번들). 폴더라고 여기면 묻지 않고 앱을 켜게 된다.
_MAC_BUNDLES = MAC_EXEC_EXTS | frozenset("rtfd pages numbers key photoslibrary".split())
EXT_KIND.update({"app": KIND_APP, "command": KIND_APP, "pkg": KIND_APP, "mpkg": KIND_APP,
                 "dmg": KIND_ARCHIVE, "pages": KIND_WORD, "numbers": KIND_SHEET})

_WEB_SCHEMES = ("http", "https")
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
_MAIL_RE = re.compile(r"^[A-Za-z0-9._%+'\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+$")
_MAIL_FIELDS = ("subject", "body", "cc", "bcc")
_MAIL_MAX = 2000
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def split(href: str) -> SplitResult:
    """주소를 나눈다. 나눌 수 없는 주소('http://[')는 아무 주소도 아닌 것으로 본다.

    남이 쓴 메모에 그런 링크 하나가 들어 있다고 메모를 그리다가 멈추면 안 된다."""
    try:
        return urlsplit(href or "")
    except ValueError:
        return SplitResult("", "", href or "", "", "")


def is_web(href: str) -> bool:
    return split(href).scheme.lower() in _WEB_SCHEMES


def is_file_href(href: str) -> bool:
    return split(href).scheme.lower() == "file"


def is_mail(href: str) -> bool:
    return (href or "").lower().startswith("mailto:") and mail_href(href) is not None


def mail_href(text: str) -> str | None:
    """메일 주소나 ``mailto:`` 주소를 열어도 되는 꼴로 다시 적는다. 아니면 None.

    메일 앱에 파일을 붙이라는 말(attach) 같은 것이 섞여 올 수 있다. 받는 사람과 제목,
    글, 참조만 남긴다."""
    raw = (text or "").strip()
    if raw.lower().startswith("mailto:"):
        raw = raw[7:]
    elif "?" in raw:
        return None
    if len(raw) > _MAIL_MAX:
        return None
    to, _, query = raw.partition("?")
    people = [unquote(p).strip() for p in to.split(",")]
    if not all(_MAIL_RE.match(p) for p in people):
        return None
    kept = []
    for part in query.split("&"):
        name, eq, value = part.partition("=")
        if eq and name.lower() in _MAIL_FIELDS:
            kept.append(f"{name.lower()}={quote(unquote(value), safe='@,')}")
    href = "mailto:" + ",".join(quote(p, safe="@+'") for p in people)
    return href + ("?" + "&".join(kept) if kept else "")


def is_supported(href: str) -> bool:
    """열어 줄 수 있는 주소인가. 그 밖의 스킴(프로토콜 처리기 등)은 열지 않는다."""
    return is_web(href) or is_file_href(href) or is_mail(href)


def _on_mac() -> bool:
    return sys.platform == "darwin"


def is_unc(path: str) -> bool:
    p = (path or "").replace("/", "\\")
    return p.startswith("\\\\") and len(p) > 2 and p[2] not in "\\?."


def is_local_drive(path: str) -> bool:
    return bool(_DRIVE_RE.match(path or ""))


def is_posix_path(path: str) -> bool:
    """Mac 의 전체 경로(``/Users/…``)인가."""
    return (path or "").startswith("/") and not path.startswith("//")


def is_local_path(path: str) -> bool:
    """만든 PC 에서만 통하는 경로인가(공유 폴더의 주소가 아닌가)."""
    return is_local_drive(path) or is_posix_path(path)


def is_full_path(path: str) -> bool:
    """이 PC 에서 쓸 수 있는 꼴의 전체 경로인가."""
    return is_local_drive(path) or is_unc(path) or (_on_mac() and is_posix_path(path))


def path_to_href(path: str, is_dir: bool = False) -> str:
    """경로를 ``file:`` href 로 바꾼다. 폴더는 끝에 ``/`` 를 붙인다."""
    p = (path or "").strip().strip('"')
    if _on_mac():
        # macOS 는 파일 이름의 한글을 자모로 나눠 주기도 한다. Windows 가 찾는 꼴로 모은다.
        p = unicodedata.normalize("NFC", p)
    if not is_posix_path(p):
        p = p.replace("\\", "/")
    trailing = p.endswith("/")
    if p.startswith("//"):
        body = p[2:].strip("/")
        host, _, rest = body.partition("/")
        href = "file://" + quote(host, safe="") + "/" + quote(rest, safe="/")
    else:
        href = "file:///" + quote(p.strip("/"), safe="/:")
    if (is_dir or trailing) and not href.endswith("/"):
        href += "/"
    return href


def href_to_path(href: str) -> str | None:
    """``file:`` href 를 경로로 되돌린다. 파일 링크가 아니면 None. 드라이브와 공유 폴더는
    어느 PC 에서나 Windows 꼴이고, Mac 에서 만든 경로는 ``/Users/…`` 그대로다."""
    if not is_file_href(href):
        return None
    parts = split(href)
    host = unquote(parts.netloc or "")
    path = unquote(parts.path or "")
    if host and host.lower() != "localhost":
        full = "//" + host + path
    else:
        # file:///C:/dir → C:/dir, file:////server/share → //server/share
        full = path
        if re.match(r"^/[A-Za-z]:", full):
            full = full[1:]
        elif is_posix_path(full):
            return posixpath.normpath(full)
    win = full.replace("/", "\\")
    if win.startswith(("\\\\?\\", "\\\\.\\")):
        return None             # 장치 경로('\\\\?\\C:\\…'). 이 앱이 만드는 링크에는 없다
    if "\\" in win.lstrip("\\"):
        # 'a.bat\\.' 처럼 적으면 확장자가 없어 보이지만 Windows 는 a.bat 을 연다. 확인하는
        # 이름과 여는 이름이 같도록 여기서 한 번 정리한다.
        win = ntpath.normpath(win)
    if len(win) > 3 and win.endswith("\\") and not win.endswith(":\\"):
        win = win.rstrip("\\")
    return win or None


def is_folder_href(href: str) -> bool:
    return is_file_href(href) and split(href).path.endswith("/")


def _ext_of(name: str) -> str:
    base = name.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    # Windows 는 이름 끝의 점과 빈칸을 떼고 연다('a.cmd.' 와 'a.cmd ' 는 'a.cmd'
    # 다). 그대로 두면 실행 파일인데도 확장자가 없는 것으로 보여 묻지 않고 열린다.
    # 데이터 스트림 표기('a.cmd::$DATA')도 떼고 본다.
    base = base.split(":", 1)[0].rstrip(". ")
    if "." not in base.strip("."):
        return ""
    return base.rsplit(".", 1)[-1].lower()


def kind_of(href: str) -> str:
    """링크의 종류. 표시 글자가 아니라 실제 연결 대상의 주소만 본다."""
    if is_web(href):
        return KIND_WEB
    if is_mail(href):
        return KIND_MAIL
    if not is_file_href(href):
        return KIND_FILE
    if is_folder_href(href):
        return KIND_FOLDER
    path = href_to_path(href) or ""
    return EXT_KIND.get(_ext_of(path), KIND_FILE)


def kind_of_name(name: str) -> str:
    """파일 이름의 종류(아이콘을 정할 때 쓴다)."""
    return EXT_KIND.get(_ext_of(name or ""), KIND_FILE)


def runs_when_opened(path: str) -> bool:
    """이 이름의 파일을 열면 곧바로 실행되거나 PC 설정이 바뀌는가."""
    ext = _ext_of(path or "")
    if ":" in (path or "")[2:] and not is_posix_path(path):
        return True             # 파일에 딸린 데이터 스트림. 확장자로는 알 수 없다
    return ext in EXEC_EXTS or (_on_mac() and ext in MAC_EXEC_EXTS)


def is_bundle(path: str) -> bool:
    """macOS 가 파일 하나로 다루는 폴더(앱, 묶음 문서)인가. 다른 곳에서는 늘 거짓이다."""
    return _on_mac() and _ext_of(path or "") in _MAC_BUNDLES


def needs_confirm(href: str) -> bool:
    """여는 것이 곧 실행인 대상일 수 있는가(실행 파일·스크립트·바로 가기).

    이름만 본다. 링크 끝에 ``/`` 를 붙여 폴더라고 적어 두어도 믿지 않는다
    (``\\\\서버\\공유\\a.bat/`` 처럼 적으면 폴더 아이콘으로 보이지만 열면
    실행된다). 정말 폴더인지는 열 때 확인한다(``link_open``)."""
    if not is_file_href(href):
        return False
    return runs_when_opened(href_to_path(href) or "")


def display_name(href: str) -> str:
    """표시할 내용을 비워 두었을 때 쓸 이름(파일 이름, 폴더 이름, 사이트 주소)."""
    if is_web(href):
        parts = split(href)
        tail = parts.path.rstrip("/")
        return (parts.netloc + tail) if tail else parts.netloc
    if is_mail(href):
        return describe_target(href)
    path = href_to_path(href) or ""
    return base_name(path) or path


def base_name(path: str) -> str:
    """경로의 마지막 이름. ``os.path`` 는 다른 운영체제의 경로를 나누지 못한다."""
    if is_posix_path(path):
        return path.rstrip("/").rsplit("/", 1)[-1]
    return path.rstrip("\\/").replace("/", "\\").rsplit("\\", 1)[-1]


def shown_path(path: str) -> str:
    """화면에 적을 경로. Mac 에서 공유 폴더는 ``smb://서버/공유`` 로 적는다."""
    if _on_mac() and is_unc(path):
        return "smb://" + path.replace("\\", "/").lstrip("/")
    return path


def describe_target(href: str) -> str:
    """사람이 읽을 연결 대상(말풍선·확인 창에 쓴다)."""
    if is_file_href(href):
        return shown_path(href_to_path(href) or href)
    if is_mail(href):
        return ", ".join(unquote(p) for p in href[7:].partition("?")[0].split(","))
    return href


def parse_target(text: str, is_dir: bool | None = None) -> str | None:
    """사용자가 적거나 붙여 넣은 경로·주소를 href 로 바꾼다. 알 수 없으면 None.

    받는 꼴: ``C:\\폴더\\파일``, ``\\\\PC\\공유\\파일``, ``smb://PC/공유/파일``, ``file://...``,
    ``http(s)://...``, ``www.…``, 메일 주소. Mac 에서는 ``/Users/…`` 와 ``~/…`` 도 받는다.
    그 밖의 스킴은 받지 않는다."""
    raw = (text or "").strip().strip('"').strip()
    if not raw:
        return None
    low = raw.lower()
    if low.startswith(("http://", "https://")):
        return raw
    if low.startswith("www."):
        return "https://" + raw
    if low.startswith("file:"):
        path = href_to_path(raw)
        if not path:
            return None
        return path_to_href(path, is_dir=raw.rstrip().endswith("/")
                            if is_dir is None else is_dir)
    if low.startswith("smb://"):
        raw = _smb_path(raw)
        if raw is None:
            return None
    elif _on_mac() and (raw == "~" or raw.startswith("~/")):
        raw = os.path.expanduser(raw)
    if is_full_path(raw):
        folder = raw.endswith(("\\", "/")) if is_dir is None else is_dir
        return path_to_href(raw, is_dir=folder)
    return mail_href(raw)


def _smb_path(url: str) -> str | None:
    """``smb://서버/공유/…`` 를 ``\\\\서버\\공유\\…`` 로. 이름과 비밀번호, 포트는 버린다."""
    host, _, tail = url[6:].partition("/")
    host = unquote(host.rpartition("@")[2]).partition(":")[0]
    tail = unquote(tail)
    if not host or not tail.strip("/"):
        return None
    return "\\\\" + host + "\\" + tail.replace("/", "\\")


# ── 다른 PC 에서도 열리는 경로 찾기 ─────────────────────────────────────

def mapped_drive_unc(path: str) -> str | None:
    """네트워크 드라이브(Z:\\…)의 경로를 ``\\\\서버\\공유\\…`` 로 바꾼다. Mac 에서는 연결한
    공유 폴더(/Volumes/…)가 그것이다."""
    if _on_mac():
        from .mac import volumes
        return volumes.unc_for(path) if is_posix_path(path) else None
    if platform.system() != "Windows" or not is_local_drive(path):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        drive = path[:2]
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        rc = ctypes.windll.mpr.WNetGetConnectionW(drive, buf, ctypes.byref(size))
        if rc != 0 or not buf.value:
            return None
        return buf.value.rstrip("\\") + "\\" + path[3:].lstrip("\\/")
    except Exception:
        return None


def local_shares() -> list[tuple[str, str]]:
    """이 PC 가 공유해 둔 폴더 ``(공유 이름, 로컬 경로)``. 관리용 공유(C$ 등)와
    프린터 공유는 뺀다. 관리자 권한 없이 읽히는 레지스트리에서 가져온다."""
    if platform.system() != "Windows":
        return []
    shares: list[tuple[str, str]] = []
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\LanmanServer\Shares")
    except OSError:
        return []
    try:
        index = 0
        while True:
            try:
                name, value, _type = winreg.EnumValue(key, index)
            except OSError:
                break
            index += 1
            if not name or name.endswith("$"):
                continue
            items = value if isinstance(value, (list, tuple)) else [value]
            fields = {}
            for item in items:
                k, sep, v = str(item).partition("=")
                if sep:
                    fields[k.strip().lower()] = v.strip()
            if fields.get("type", "0") not in ("0", ""):
                continue
            local = fields.get("path", "")
            if local:
                shares.append((name, local))
    finally:
        winreg.CloseKey(key)
    return shares


def share_unc_for(path: str, shares: list[tuple[str, str]] | None = None,
                  computer: str | None = None) -> str | None:
    """``path`` 가 이 PC 의 공유 폴더 안에 있으면 그 네트워크 경로를 돌려준다.
    여러 공유에 걸리면 가장 깊은(구체적인) 공유를 고른다."""
    if not is_local_drive(path):
        return None
    if shares is None:
        shares = local_shares()
    if computer is None:
        computer = os.environ.get("COMPUTERNAME") or platform.node()
    if not computer:
        return None
    norm = ntpath.normcase(ntpath.normpath(path))
    best: tuple[int, str] | None = None
    for name, local in shares:
        root = ntpath.normcase(ntpath.normpath(local))
        if norm == root or norm.startswith(root.rstrip("\\") + "\\"):
            rest = ntpath.normpath(path)[len(root.rstrip("\\")):].lstrip("\\")
            unc = "\\\\" + computer + "\\" + name
            if rest:
                unc += "\\" + rest
            if best is None or len(root) > best[0]:
                best = (len(root), unc)
    return best[1] if best else None


def network_path_for(path: str) -> str | None:
    """다른 PC 에서도 열 수 있는 경로가 있으면 돌려준다(이미 네트워크 경로이면
    그대로). 없으면 None. 이 PC 에서만 통하는 경로라는 뜻이다."""
    if is_unc(path):
        return path
    return mapped_drive_unc(path) or share_unc_for(path)


def reachable_path(path: str) -> str:
    """이 PC 에서 바로 열 수 있는 꼴. Windows 는 공유 폴더의 주소를 그대로 열고, Mac 은 연결된
    자리(/Volumes/…)로 연다. 연결되어 있지 않으면 받은 그대로다."""
    if not _on_mac() or not is_unc(path):
        return path
    from .mac import volumes
    return volumes.path_for(path) or path
