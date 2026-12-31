"""스티커 메모 가져오기: SNT(복합 파일 안의 RTF)와 plum.sqlite(WAL 모드) 읽기, 지운 메모
찾기(베타), 메밀메모 저장 형식으로 바꾸기, 가져오기 창.

사용자의 실제 스티커 메모는 쓰지 않는다. SNT 는 Windows 의 복합 파일 구현(ole32)으로,
RTF 는 스티커 메모와 같은 RichEdit(msftedit)로 만들고, plum.sqlite 는 연결을 연 채
WAL 에 쌓이게 만든다(스티커 메모처럼 합치지 않는다)."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import os
import sqlite3
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import i18n  # noqa: E402
from app.local_state import LocalState, LocalStateStore  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.sticky_import import (  # noqa: E402
    KIND_PLUM, KIND_SNT, Source, read_source, source_for_file,
)
from app.sticky_import import model as sm  # noqa: E402
from app.sticky_import.plum import NOTE_COLUMNS, parse_position, parse_text, read_plum  # noqa: E402
from app.sticky_import.rtf import parse_rtf  # noqa: E402
from app.sticky_import.snt import guid_time, read_snt  # noqa: E402
from app.ui import confirm, rich_text as R, theme  # noqa: E402
from app.ui import sticky_import_dialog as sid  # noqa: E402
from app.ui.sticky_note import StickyNoteWidget  # noqa: E402

WINDOWS = sys.platform == "win32"
needs_windows = pytest.mark.skipif(not WINDOWS, reason="Windows 의 ole32, msftedit 로 만든다")
UTC = dt.timezone.utc
GREGORIAN = dt.datetime(1582, 10, 15, tzinfo=UTC)
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def esc(text: str) -> str:
    """한글을 RichEdit 처럼 cp949 의 \\'xx 로."""
    out = []
    for ch in text:
        if ord(ch) < 0x80:
            out.append(ch)
        else:
            out.extend(f"\\'{b:02x}" for b in ch.encode("cp949"))
    return "".join(out)


def runs(p: sm.Paragraph) -> list[tuple]:
    return [(r.text, r.bold, r.italic, r.underline, r.strike, r.size, r.valign) for r in p.runs]


# ── RTF ─────────────────────────────────────────────────────────────────

def test_rtf_reads_formats_lists_and_korean():
    rtf = ("{\\rtf1\\ansi\\ansicpg949\\deff0\\nouicompat{\\fonttbl{\\f0\\fnil\\fcharset129 "
           + esc("맑은 고딕") + ";}{\\f1\\fnil\\fcharset2 Symbol;}}\r\n"
           "{\\*\\generator Riched20 10.0.26100}\\viewkind4\\uc1 \r\n"
           "\\pard\\f0\\fs20 " + esc("한글") + " \\b " + esc("굵게") + "\\b0  \\i i\\i0  "
           "\\ul u\\ulnone  \\strike s\\strike0\\par\r\n"
           "\\fs40 " + esc("큰") + "\\fs14  " + esc("작은") + "\\fs20\\par\r\n"
           "\\pard\\qc " + esc("가운데") + "\\par\r\n"
           "\\pard\\sl480\\slmult1 " + esc("두 줄") + "\\par\r\n"
           "\\pard{\\pntext\\f1\\'B7\\tab}{\\*\\pn\\pnlvlblt\\pnf1\\pnindent0{\\pntxtb\\'B7}}"
           "\\fi-360\\li360 one\\par\r\n"
           "{\\pntext\\f1\\'B7\\tab}two\\par\r\n"
           "\\pard{\\pntext\\f0 1.\\tab}{\\*\\pn\\pnlvlbody\\pnf0\\pnindent0\\pnstart1\\pndec{\\pntxta.}}"
           "\\fi-360\\li1080 deep\\par\r\n"
           "\\pard{\\*\\pn\\pnlvlcont}\\li360 cont\\par\r\n"
           "\\pard x\\super 2\\nosupersub  H\\sub 2\\nosupersub O \\caps up\\caps0\\par\r\n"
           "\\pard a\\line b \\zzz7 c{\\*\\unknown hidden}\\~d\\par\r\n"
           "\\pard \\u-10179?\\u-8704?\\u54620?\\par\r\n}\r\n\0")
    result = parse_rtf(rtf.encode("latin-1"))
    assert result.complete
    p = result.paragraphs
    assert runs(p[0]) == [("한글 ", False, False, False, False, 1.0, ""),
                          ("굵게", True, False, False, False, 1.0, ""),
                          (" ", False, False, False, False, 1.0, ""),
                          ("i", False, True, False, False, 1.0, ""),
                          (" ", False, False, False, False, 1.0, ""),
                          ("u", False, False, True, False, 1.0, ""),
                          (" ", False, False, False, False, 1.0, ""),
                          ("s", False, False, False, True, 1.0, "")]
    assert [(r.text, r.size) for r in p[1].runs] == [("큰", 2.0), (" 작은", 0.7)]
    assert (p[2].text, p[2].align) == ("가운데", sm.ALIGN_CENTER)
    assert (p[3].text, p[3].line_spacing) == ("두 줄", 2.0)
    assert [(q.text, q.list_kind, q.level) for q in p[4:8]] == [
        ("one", sm.LIST_BULLET, 0), ("two", sm.LIST_BULLET, 0), ("deep", sm.LIST_NUMBER, 2),
        ("cont", sm.LIST_NONE, 0)]
    assert [(r.text, r.valign) for r in p[8].runs] == [
        ("x", ""), ("2", "super"), (" H", ""), ("2", "sub"), ("O UP", "")]
    # 모르는 제어어와 모르는 곳(\*)은 건너뛰고 글은 남긴다. \line 은 문단 안의 줄바꿈.
    assert p[9].text == "a\u2028b c\u00a0d"
    # 기본 다국어 평면 밖의 글자는 대리 쌍 둘로 온다.
    assert p[10].text == "\U0001F600\ud55c"


def test_rtf_cut_short_still_gives_the_text():
    result = parse_rtf(b"{\\rtf1\\ansi\\ansicpg949 {\\b " + esc("남은 글").encode() + b"\\b0  and more")
    assert not result.complete
    assert result.paragraphs[0].text == "남은 글 and more"


# RichEdit 로 실제와 같은 RTF 를 만든다(스티커 메모가 쓰는 컨트롤).

def _richedit_rtf(items: list[tuple[str, dict | None, dict | None]]) -> bytes:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LoadLibraryW.restype = wintypes.HMODULE
    kernel32.LoadLibraryW.argtypes = [wintypes.LPCWSTR]
    if not kernel32.LoadLibraryW("msftedit.dll"):
        pytest.skip("msftedit 없음")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
        wintypes.HINSTANCE, wintypes.LPVOID]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.DestroyWindow.argtypes = [wintypes.HWND]

    class PARAFORMAT2(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwMask", wintypes.DWORD),
                    ("wNumbering", wintypes.WORD), ("wEffects", wintypes.WORD),
                    ("dxStartIndent", wintypes.LONG), ("dxRightIndent", wintypes.LONG),
                    ("dxOffset", wintypes.LONG), ("wAlignment", wintypes.WORD),
                    ("cTabCount", ctypes.c_short), ("rgxTabs", wintypes.LONG * 32),
                    ("dySpaceBefore", wintypes.LONG), ("dySpaceAfter", wintypes.LONG),
                    ("dyLineSpacing", wintypes.LONG), ("sStyle", ctypes.c_short),
                    ("bLineSpacingRule", ctypes.c_ubyte), ("bOutlineLevel", ctypes.c_ubyte),
                    ("wShadingWeight", wintypes.WORD), ("wShadingStyle", wintypes.WORD),
                    ("wNumberingStart", wintypes.WORD), ("wNumberingStyle", wintypes.WORD),
                    ("wNumberingTab", wintypes.WORD), ("wBorderSpace", wintypes.WORD),
                    ("wBorderWidth", wintypes.WORD), ("wBorders", wintypes.WORD)]

    class CHARFORMAT2W(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwMask", wintypes.DWORD),
                    ("dwEffects", wintypes.DWORD), ("yHeight", wintypes.LONG),
                    ("yOffset", wintypes.LONG), ("crTextColor", wintypes.DWORD),
                    ("bCharSet", ctypes.c_ubyte), ("bPitchAndFamily", ctypes.c_ubyte),
                    ("szFaceName", wintypes.WCHAR * 32), ("wWeight", wintypes.WORD),
                    ("sSpacing", ctypes.c_short), ("crBackColor", wintypes.DWORD),
                    ("lcid", wintypes.DWORD), ("dwReserved", wintypes.DWORD),
                    ("sStyle", ctypes.c_short), ("wKerning", wintypes.WORD),
                    ("bUnderlineType", ctypes.c_ubyte), ("bAnimation", ctypes.c_ubyte),
                    ("bRevAuthor", ctypes.c_ubyte), ("bUnderlineColor", ctypes.c_ubyte)]

    callback_type = ctypes.WINFUNCTYPE(wintypes.DWORD, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_ubyte), wintypes.LONG,
                                       ctypes.POINTER(wintypes.LONG))

    class EDITSTREAM(ctypes.Structure):
        _pack_ = 4      # richedit.h 는 pack(4). 없으면 x64 에서 콜백 자리가 어긋난다.
        _fields_ = [("dwCookie", ctypes.c_size_t), ("dwError", wintypes.DWORD),
                    ("pfnCallback", callback_type)]

    wm_user = 0x400
    hwnd = user32.CreateWindowExW(0, "RICHEDIT50W", "", 0x4, 0, 0, 600, 600,
                                  None, None, None, None)
    assert hwnd
    try:
        text = "\r".join(label for label, _p, _c in items)
        buf = ctypes.create_unicode_buffer(text)
        user32.SendMessageW(hwnd, 0x000C, 0, ctypes.addressof(buf))
        # 스티커 메모처럼 기본 글자를 10pt(\fs20)로.
        base = CHARFORMAT2W()
        base.cbSize = ctypes.sizeof(CHARFORMAT2W)
        base.dwMask, base.yHeight = 0x80000000, 200
        user32.SendMessageW(hwnd, 0xB1, 0, -1)
        user32.SendMessageW(hwnd, wm_user + 68, 1, ctypes.addressof(base))
        pos = 0
        for label, para, char in items:
            a, b = pos, pos + len(label)
            pos = b + 1
            user32.SendMessageW(hwnd, 0xB1, a, b)
            if para:
                pf = PARAFORMAT2()
                pf.cbSize = ctypes.sizeof(PARAFORMAT2)
                if "num" in para:
                    pf.dwMask |= 0x20 | 0x2000 | 0x8000 | 0x4000 | 0x1 | 0x4
                    pf.wNumbering, pf.wNumberingStyle, pf.wNumberingStart = para["num"], 0x200, 1
                    pf.wNumberingTab = 360
                    pf.dxStartIndent, pf.dxOffset = para.get("indent", 0), 360
                if "align" in para:
                    pf.dwMask |= 0x8
                    pf.wAlignment = para["align"]
                if "rule" in para:
                    pf.dwMask |= 0x100
                    pf.bLineSpacingRule = para["rule"]
                    pf.dyLineSpacing = para.get("spacing", 0)
                assert user32.SendMessageW(hwnd, wm_user + 71, 0, ctypes.addressof(pf))
            if char:
                cf = CHARFORMAT2W()
                cf.cbSize = ctypes.sizeof(CHARFORMAT2W)
                cf.dwMask, cf.dwEffects = char.get("mask", 0), char.get("effects", 0)
                cf.yHeight = char.get("height", 0)
                user32.SendMessageW(hwnd, wm_user + 68, 1, ctypes.addressof(cf))
        chunks: list[bytes] = []

        @callback_type
        def cb(_cookie, pbuff, cb_, pcb):
            chunks.append(ctypes.string_at(pbuff, cb_))
            pcb[0] = cb_
            return 0

        es = EDITSTREAM(0, 0, cb)
        user32.SendMessageW(hwnd, wm_user + 74, 2, ctypes.addressof(es))
    finally:
        user32.DestroyWindow(hwnd)
    return b"".join(chunks)


@needs_windows
def test_rtf_from_richedit_all_list_kinds_and_formats():
    items: list[tuple[str, dict | None, dict | None]] = [
        ("보통 글", None, None),
        ("굵은 글", None, {"mask": 0x1, "effects": 0x1}),
        ("큰 글", None, {"mask": 0x80000000, "height": 400}),
        ("가운데", {"align": 3}, None),
        ("오른쪽", {"align": 2}, None),
        ("양쪽", {"align": 4}, None),
        # 스티커 메모의 Ctrl+2 와 같은 꼴(배수 규칙, 20 이 한 줄). 규칙 1, 2 는 RTF 에 \sl0 으로 적힌다.
        ("두 줄 간격", {"rule": 5, "spacing": 40}, None),
        ("위첨자", None, {"mask": 0x00030000, "effects": 0x00020000}),
        ("아래첨자", None, {"mask": 0x00030000, "effects": 0x00010000}),
        ("caps", None, {"mask": 0x80, "effects": 0x80}),
    ]
    # RichEdit 의 목록 23종(tomListBullet .. tomListNumberAsHindi3). 1 만 글머리다.
    for kind in range(1, 24):
        items.append((f"kind {kind:02d}", {"num": kind}, None))
        items.append(("gap", None, None))
    items.append(("깊은 번호", {"num": 2, "indent": 720}, None))
    rtf = _richedit_rtf(items)
    result = parse_rtf(rtf)
    assert result.complete
    by_text = {p.text: p for p in result.paragraphs}
    assert runs(by_text["보통 글"]) == [("보통 글", False, False, False, False, 1.0, "")]
    assert by_text["굵은 글"].runs[0].bold
    assert by_text["큰 글"].runs[0].size == 2.0
    assert by_text["가운데"].align == sm.ALIGN_CENTER
    assert by_text["오른쪽"].align == sm.ALIGN_RIGHT
    assert by_text["양쪽"].align == sm.ALIGN_JUSTIFY
    assert by_text["두 줄 간격"].line_spacing == 2.0
    assert by_text["위첨자"].runs[0].valign == "super"
    assert by_text["아래첨자"].runs[0].valign == "sub"
    assert "CAPS" in by_text
    for kind in range(1, 24):
        p = by_text[f"kind {kind:02d}"]
        assert p.list_kind == (sm.LIST_BULLET if kind == 1 else sm.LIST_NUMBER), kind
        assert p.level == 0
    assert by_text["gap"].list_kind == sm.LIST_NONE
    assert (by_text["깊은 번호"].list_kind, by_text["깊은 번호"].level) == (sm.LIST_NUMBER, 2)


# ── SNT ─────────────────────────────────────────────────────────────────

def v1_name(when: dt.datetime, seq: int = 0) -> str:
    """GUID v1 의 앞 20자(스티커 메모 SNT 의 저장소 이름)."""
    delta = when - GREGORIAN
    ticks = (delta.days * 86400 + delta.seconds) * 10 ** 7 + delta.microseconds * 10 + seq
    low, mid = ticks & 0xFFFFFFFF, (ticks >> 32) & 0xFFFF
    hi = ((ticks >> 48) & 0x0FFF) | 0x1000
    return f"{low:08x}-{mid:04x}-{hi:04x}-b"


def metafile(records: list[dict]) -> bytes:
    """옛 스티커 메모(x64)와 같은 꼴: 머리 뒤에 184바이트 레코드가 메모마다 하나. 레코드 끝의
    Id 둘 가운데 첫째는 다음 메모, 둘째가 자기 메모다. 첫 레코드의 첫 Id 는 첫 글자가 0."""
    head = bytearray(0x40)
    struct.pack_into("<I", head, 0x2C, len(records))
    out = bytes(head)
    for k, rec in enumerate(records):
        body = bytearray(184)
        body[0:8] = b"\x2c" + b"\x00" * 7
        struct.pack_into("<I", body, 8, 1)
        struct.pack_into("<4i", body, 0x1C, *rec["rect"])
        w = rec["shown"]
        struct.pack_into("<8H", body, 0x2C, w.year, w.month, w.isoweekday() % 7, w.day, w.hour,
                         w.minute, w.second, w.microsecond // 1000)
        struct.pack_into("<I", body, 0x3C, rec["color"])
        nxt = records[(k + 1) % len(records)]["name"]
        ids = (nxt + "\0" + rec["name"] + "\0").encode("utf-16-le")
        if k == 0:
            ids = b"\0\0" + ids[2:]
        body[0x64:0x64 + len(ids)] = ids
        out += bytes(body)
    return out


def make_snt(path: Path, notes: list[dict], *, delete: tuple[str, ...] = (),
             meta: list[dict] | None = None) -> None:
    """Windows 의 복합 파일 구현으로 SNT 를 만든다. ``delete`` 의 메모는 만든 뒤 지운다."""
    import ctypes
    from ctypes import POINTER, byref, c_void_p, wintypes
    ole32 = ctypes.OleDLL("ole32")
    try:
        ole32.CoInitialize(None)
    except OSError:
        pass
    mode = 0x2 | 0x10        # 읽고 쓰기, 혼자 쓰기

    def vcall(obj, index, *args, argtypes=()):
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(vtbl[index])
        return fn(obj, *args)

    create_types = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                    POINTER(c_void_p))

    def write_stream(stg, name: str, data: bytes) -> None:
        out = c_void_p()
        vcall(stg, 3, name, mode | 0x1000, 0, 0, byref(out), argtypes=create_types)
        written = wintypes.ULONG()
        buf = ctypes.create_string_buffer(data, len(data))
        vcall(out, 4, buf, len(data), byref(written),
              argtypes=(c_void_p, wintypes.ULONG, POINTER(wintypes.ULONG)))
        vcall(out, 2)

    root = c_void_p()
    ole32.StgCreateDocfile(str(path), mode | 0x1000, 0, byref(root))
    write_stream(root, "Version", struct.pack("<I", 2))
    for note in notes:
        stg = c_void_p()
        vcall(root, 5, note["name"], mode | 0x1000, 0, 0, byref(stg), argtypes=create_types)
        write_stream(stg, "0", note["rtf"])
        write_stream(stg, "1", bytes.fromhex("11200400000000000000"))
        write_stream(stg, "3", (note["text"] + "\0").encode("utf-16-le"))
        vcall(stg, 2)
    write_stream(root, "Metafile", metafile(meta if meta is not None else notes))
    vcall(root, 9, 0, argtypes=(wintypes.DWORD,))
    for name in delete:
        vcall(root, 12, name, argtypes=(wintypes.LPCWSTR,))
    vcall(root, 9, 0, argtypes=(wintypes.DWORD,))
    vcall(root, 2)


def snt_note(name: str, text: str, *, color: int = 0, rect=(100, 100, 280, 265),
             shown: dt.datetime | None = None, rtf_body: str | None = None) -> dict:
    body = rtf_body if rtf_body is not None else esc(text)
    rtf = ("{\\rtf1\\ansi\\ansicpg949\\deff0{\\fonttbl{\\f0\\fnil\\fcharset129 Font;}}"
           "\\viewkind4\\uc1\\pard\\f0\\fs20 " + body + "\\par\r\n}\r\n\0").encode("latin-1")
    return {"name": name, "rtf": rtf, "text": text, "color": color, "rect": rect,
            "shown": shown or dt.datetime(2026, 12, 2, 4, 0, tzinfo=UTC)}


def test_guid_time_reads_the_v1_timestamp():
    when = dt.datetime(2026, 12, 2, 4, 14, 19, 901502, tzinfo=UTC)
    assert guid_time(v1_name(when)) == when
    assert guid_time("not-a-guid") is None
    assert guid_time("d8c22e75-ee06-41f1-b") is None      # v4 는 시각이 아니다


@needs_windows
def test_snt_reads_notes_with_colors_positions_and_times(tmp_path):
    t0 = dt.datetime(2026, 12, 2, 4, 26, 2, tzinfo=UTC)
    notes = [
        snt_note(v1_name(t0), "파랑 메모", color=1, rect=(1254, 377, 1434, 542)),
        snt_note(v1_name(t0 + dt.timedelta(seconds=5)), "서식 메모", color=3,
                 rect=(10, 20, 263, 445), rtf_body="\\b " + esc("굵게") + "\\b0\\par\\qc mid"),
        snt_note(v1_name(t0 + dt.timedelta(seconds=9)), "흰색 메모", color=5),
    ]
    path = tmp_path / "StickyNotes.snt"
    # 메타 레코드는 창 순서라 메모 순서와 다르다.
    make_snt(path, notes, meta=[notes[2], notes[0], notes[1]])
    before = digest(path)
    result = read_snt(path.read_bytes())
    assert digest(path) == before
    assert [n.title() for n in result.notes] == ["파랑 메모", "굵게", "흰색 메모"]
    blue, styled, white = result.notes
    assert (blue.color, blue.pos, blue.size) == ("#BAE1FF", (1254, 377), (180, 165))
    assert (styled.color, styled.pos, styled.size) == ("#BAFFC9", (10, 20), (253, 425))
    assert white.color == "#F5F5F5"
    assert blue.created == t0 and blue.key == f"snt:{notes[0]['name']}"
    assert blue.modified is not None
    assert [p.align for p in styled.paragraphs] == [sm.ALIGN_LEFT, sm.ALIGN_CENTER]
    assert styled.paragraphs[0].runs[0].bold
    assert result.recovered == []


@needs_windows
def test_snt_without_a_meta_record_is_yellow_and_unplaced(tmp_path):
    t0 = dt.datetime(2026, 1, 1, tzinfo=UTC)
    notes = [snt_note(v1_name(t0), "하나", color=2), snt_note(v1_name(t0, 1), "둘", color=4)]
    path = tmp_path / "a.snt"
    make_snt(path, notes, meta=[notes[0]])
    first, second = read_snt(path.read_bytes()).notes
    assert (first.color, second.color) == ("#E0BBE4", sm.COLOR_YELLOW)
    assert second.pos is None and second.size is None


@needs_windows
def test_snt_finds_deleted_notes_without_junk(tmp_path):
    t0 = dt.datetime(2026, 3, 1, tzinfo=UTC)
    long_text = "긴 지운 메모 " + "내용이 길다 " * 500           # 4KB 를 넘어 일반 섹터에 들어간다
    notes = [
        snt_note(v1_name(t0), "남는 메모 하나"),
        snt_note(v1_name(t0, 1), "작은 지운 메모"),
        snt_note(v1_name(t0, 2), long_text),
        snt_note(v1_name(t0, 3), "남는 메모 둘"),
    ]
    path = tmp_path / "StickyNotes.snt"
    make_snt(path, notes, delete=(notes[1]["name"], notes[2]["name"]))
    plain = read_snt(path.read_bytes())
    assert [n.title() for n in plain.notes] == ["남는 메모 하나", "남는 메모 둘"]
    assert plain.recovered == []
    found = read_snt(path.read_bytes(), recover=True).recovered
    texts = sorted(sm.normalize(n.text) for n in found)
    assert texts == sorted([sm.normalize(long_text), "작은 지운 메모"])
    assert all(n.deleted and n.key.startswith("snt-deleted:") for n in found)


def test_snt_that_is_not_a_compound_file_is_refused(tmp_path):
    path = tmp_path / "x.snt"
    path.write_bytes(b"hello" * 200)
    with pytest.raises(ValueError):
        read_source(Source(KIND_SNT, path))
    assert source_for_file(path) is None


# ── plum.sqlite ─────────────────────────────────────────────────────────

def ticks(when: dt.datetime) -> int:
    delta = when - dt.datetime(1, 1, 1, tzinfo=UTC)
    return (delta.days * 86400 + delta.seconds) * 10 ** 7 + delta.microseconds * 10


def gid(n: int) -> str:
    return f"{n:08x}-1111-2222-3333-444444444444"


def line(n: int, text: str) -> str:
    return f"\\id={gid(1000 + n)} {text}"


class Plum:
    """스티커 메모처럼 연결을 연 채 쓰는 plum.sqlite(합치지 않아 모두 WAL 에 쌓인다)."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(folder / "plum.sqlite"), isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA wal_autocheckpoint=0")
        cols = ", ".join(
            f"{c} TEXT PRIMARY KEY" if c == "Id" else
            f"{c} TEXT" if c in ("Text", "WindowPosition", "Theme", "ParentId", "RemoteId",
                                 "ChangeKey", "CreationNoteIdAnchor") else f"{c} INTEGER"
            for c in NOTE_COLUMNS)
        self.conn.execute(f"CREATE TABLE Note ({cols})")
        self.conn.execute(
            "CREATE TABLE Media (LocalFileRelativePath TEXT, MimeType TEXT, AltText TEXT, "
            "IsOrphaned INTEGER, Height INTEGER, Width INTEGER, Id TEXT PRIMARY KEY, "
            "ParentId TEXT, CreatedAt INTEGER, DeletedAt INTEGER, UpdatedAt INTEGER)")
        self.clock = dt.datetime(2026, 5, 1, 9, 0, tzinfo=UTC)

    def tick(self) -> int:
        self.clock += dt.timedelta(minutes=1)
        return ticks(self.clock)

    def add(self, nid: str, text: str, **extra) -> None:
        now = self.tick()
        row = {"Text": text, "Id": nid, "Theme": "Yellow", "IsOpen": 1, "CreatedAt": now,
               "UpdatedAt": now, **extra}
        names = ", ".join(row)
        self.conn.execute(f"INSERT INTO Note ({names}) VALUES ({', '.join('?' * len(row))})",
                          list(row.values()))

    def edit(self, nid: str, text: str) -> None:
        self.conn.execute("UPDATE Note SET Text = ?, UpdatedAt = ? WHERE Id = ?",
                          (text, self.tick(), nid))

    def remove(self, nid: str) -> None:
        self.conn.execute("DELETE FROM Note WHERE Id = ?", (nid,))

    def close(self) -> None:
        self.conn.close()


def test_parse_text_reads_toggles_and_keeps_unknown_backslashes():
    text = "\n".join([
        line(1, "첫 줄"),
        line(2, "\\b 굵게\\b0  보통 \\i 기울\\i0  \\ul 밑\\ul0  \\strike 취소\\strike0"),
        f"\\id={gid(1003)}\\l 목록\\l0 ",
        line(4, "경로 C:\\Users\\me\\file"),
        f"\\id={gid(1005)}",
    ])
    paras = parse_text(text)
    assert [p.text for p in paras] == ["첫 줄", "굵게 보통 기울 밑 취소", "목록", "경로 C:\\Users\\me\\file"]
    assert [(r.text, r.bold, r.italic, r.underline, r.strike) for r in paras[1].runs] == [
        ("굵게", True, False, False, False), (" 보통 ", False, False, False, False),
        ("기울", False, True, False, False), (" ", False, False, False, False),
        ("밑", False, False, True, False), (" ", False, False, False, False),
        ("취소", False, False, False, True)]
    assert paras[2].list_kind == sm.LIST_BULLET
    assert paras[0].list_kind == paras[3].list_kind == sm.LIST_NONE


def test_parse_position_is_relative_to_its_monitor():
    monitor, pos, size = parse_position(
        "ManagedPosition=DeviceId:\\\\?\\DISPLAY#ABC#5&1&UID1#{e6f07b5f};Position=1189,29;Size=320,300")
    assert monitor == "\\\\?\\DISPLAY#ABC#5&1&UID1#{e6f07b5f}"
    assert (pos, size) == ((1189, 29), (320, 300))
    assert parse_position("ManagedPosition=") == ("", None, None)


def build_plum(folder: Path) -> Plum:
    db = Plum(folder)
    # 지금 있는 메모: 두 번 고쳤다(옛 판은 지운 메모로 나오면 안 된다). 그림 하나.
    db.add(gid(1), line(1, "첫 판"), Theme="Blue",
           WindowPosition="ManagedPosition=DeviceId:\\\\?\\DISPLAY#TEST#1;Position=100,200;Size=320,300")
    db.edit(gid(1), line(1, "첫 줄") + "\n" + line(2, "둘째"))
    db.edit(gid(1), "\n".join([line(1, "첫 줄"), line(2, "\\b 굵게\\b0  보통"),
                               f"\\id={gid(1003)}\\l 목록 하나\\l0 "]))
    (folder / "media").mkdir()
    (folder / "media" / "m1.png").write_bytes(PNG)
    db.conn.execute("INSERT INTO Media (LocalFileRelativePath, MimeType, Id, ParentId, CreatedAt) "
                    "VALUES ('m1.png', 'image/png', 'm1', ?, ?)", (gid(1), db.tick()))
    # 닫아 둔 메모.
    db.add(gid(5), line(5, "닫아 둔 메모"), IsOpen=0, Theme="Charcoal")
    # 지운 메모: 세 판 뒤에 지웠다. 마지막 판만 나와야 한다.
    db.add(gid(2), line(1, "B 첫 판"))
    db.edit(gid(2), line(1, "B 둘째 판"))
    db.edit(gid(2), line(1, "B 마지막 판"))
    db.remove(gid(2))
    # 넘침 쪽에 걸친 긴 메모를 지웠다.
    db.add(gid(3), line(1, "C " + "가나다라마바사 " * 2500))
    db.remove(gid(3))
    # 지움 표시만 한 메모(동기화 전).
    db.add(gid(4), line(1, "D 지움 표시"))
    db.conn.execute("UPDATE Note SET DeletedAt = ? WHERE Id = ?", (db.tick(), gid(4)))
    # 지금 메모의 글과 같은 글을 담은 지운 메모(찌꺼기로 걸러야 한다).
    db.add(gid(6), line(1, "첫 줄"))
    db.remove(gid(6))
    return db


def test_plum_reads_active_notes_without_touching_the_files(tmp_path, qapp):
    folder = tmp_path / "LocalState"
    db = build_plum(folder)
    try:
        wal = folder / "plum.sqlite-wal"
        assert wal.stat().st_size > (folder / "plum.sqlite").stat().st_size
        before = {p.name: digest(p) for p in folder.iterdir() if p.is_file()}
        result = read_plum(folder)
        assert {p.name: digest(p) for p in folder.iterdir() if p.is_file()} == before
    finally:
        db.close()
    assert [n.key for n in result.notes] == [f"plum:{gid(1)}", f"plum:{gid(5)}"]
    note, closed = result.notes
    assert [p.text for p in note.paragraphs] == ["첫 줄", "굵게 보통", "목록 하나"]
    assert note.paragraphs[1].runs[0].bold and not note.paragraphs[1].runs[1].bold
    assert note.paragraphs[2].list_kind == sm.LIST_BULLET
    assert (note.color, note.pos, note.size) == ("#BAE1FF", (100, 200), (320, 300))
    assert note.monitor == "\\\\?\\DISPLAY#TEST#1"
    assert [(i.data, i.mime) for i in note.images] == [(PNG, "image/png")]
    assert note.created == dt.datetime(2026, 5, 1, 9, 1, tzinfo=UTC)
    assert not note.hidden
    assert closed.hidden and closed.color == "#3A3A3A"
    assert result.recovered == []


def test_plum_recovers_deleted_notes_once_each(tmp_path, qapp):
    folder = tmp_path / "LocalState"
    db = build_plum(folder)
    try:
        result = read_plum(folder, recover=True)
    finally:
        db.close()
    found = {n.key: n for n in result.recovered}
    assert set(found) == {f"plum:{gid(2)}", f"plum:{gid(3)}", f"plum:{gid(4)}"}
    assert found[f"plum:{gid(2)}"].text == "B 마지막 판"
    long_note = found[f"plum:{gid(3)}"]
    assert long_note.text == "C " + "가나다라마바사 " * 2500
    assert not long_note.partial
    assert found[f"plum:{gid(4)}"].text == "D 지움 표시"
    assert all(n.deleted for n in found.values())


def test_plum_source_from_picked_files(tmp_path):
    folder = tmp_path / "LocalState"
    db = build_plum(folder)
    try:
        for name in ("plum.sqlite", "plum.sqlite-wal"):
            src = source_for_file(folder / name)
            assert src is not None and (src.kind, src.path) == (KIND_PLUM, folder)
        assert len(read_source(Source(KIND_PLUM, folder)).notes) == 2
    finally:
        db.close()


def test_drop_duplicates_keeps_the_longest_version():
    def note(text, key):
        return sm.ImportedNote(source=sm.SOURCE_SNT, key=key, paragraphs=sm.plain_paragraphs(text),
                               deleted=True)
    active = [note("지금 있는 메모의 글", "a")]
    kept = sm.drop_duplicates(active, [
        note("지금 있는 메모", "x"),            # 지금 메모의 일부: 뺀다
        note("지운 메모", "y"),
        note("지운 메모 더 긴 판", "z"),         # 같은 메모의 더 긴 판이 남는다
        note("   ", "w"),
    ])
    assert [n.key for n in kept] == ["z"]


# ── 저장 형식 ───────────────────────────────────────────────────────────

def styled_note() -> sm.ImportedNote:
    P, Rn = sm.Paragraph, sm.Run
    return sm.ImportedNote(source=sm.SOURCE_SNT, key="snt:x", images=[sm.Image(PNG, "image/png")],
                           paragraphs=[
        P([Rn("제목", bold=True, size=2.0)], align=sm.ALIGN_CENTER),
        P([Rn("글머리")], list_kind=sm.LIST_BULLET),
        P([Rn("번호 하나")], list_kind=sm.LIST_NUMBER),
        P([Rn("딸린 번호")], list_kind=sm.LIST_NUMBER, level=1),
        P([Rn("번호 둘")], list_kind=sm.LIST_NUMBER),
        P([Rn("H"), Rn("2", valign="sub"), Rn("O"), Rn(" 오른쪽")], align=sm.ALIGN_RIGHT),
    ])


def test_note_html_uses_the_saved_list_format(qapp):
    html = sid.note_html(styled_note(), 11)
    doc = QTextDocument()
    doc.setHtml(html)
    blocks = []
    block = doc.begin()
    while block.isValid():
        blocks.append(block)
        block = block.next()
    # 그림이 맨 위, 그다음 글.
    first = blocks[0].begin().fragment().charFormat()
    assert first.isImageFormat() and first.toImageFormat().name().startswith("data:image/png")
    assert [b.text() for b in blocks[1:]] == [
        "제목", "\ufffc  글머리", "1. 번호 하나", "1. 딸린 번호", "2. 번호 둘", "H2O 오른쪽"]
    assert blocks[1].blockFormat().alignment() & Qt.AlignHCenter
    assert blocks[1].begin().fragment().charFormat().fontPointSize() == 22
    marker = blocks[2].begin().fragment().charFormat().toImageFormat()
    assert R.marker_code_for_url(marker.name()) == R.MARKER_CIRCLE
    assert [b.blockFormat().indent() for b in blocks[2:6]] == [0, 0, 1, 0]
    assert R.NUMBER_ANCHOR in blocks[3].begin().fragment().charFormat().anchorNames()
    assert blocks[6].blockFormat().alignment() & Qt.AlignRight


def test_note_html_opens_as_lists_in_a_note(qapp):
    """메모 창에 넣으면 보통 메모처럼 목록으로 바뀐다."""
    note = styled_note()
    note.images = []
    w = StickyNoteWidget({"id": "s1", "version": 1, "color": "#FFE066", "width": 300,
                          "height": 320, "content": sid.note_html(note, 11)},
                         "지우", settings=AppSettings())
    try:
        w.apply_local_state(200, 160)
        w.show()
        qapp.processEvents()
        shape = []
        block = w._text.document().begin()
        while block.isValid():
            shape.append((w._marker_code(block), w._text.block_level(block), block.text()))
            block = block.next()
        assert shape == [
            (R.MARKER_NONE, 0, "제목"), (R.MARKER_CIRCLE, 0, "글머리"),
            (R.MARKER_NUMBER, 0, "번호 하나"), (R.MARKER_NUMBER, 1, "딸린 번호"),
            (R.MARKER_NUMBER, 0, "번호 둘"), (R.MARKER_NONE, 0, "H2O 오른쪽")]
    finally:
        w._teardown = True
        w.close()


def test_note_size_and_position_stay_on_screen(qapp):
    note = sm.ImportedNote(source=sm.SOURCE_SNT, key="k", size=(20, 5000), pos=(-90000, 40))
    size = sid.note_size(note)
    assert size == (160, sid.MAX_NOTE_SIDE)
    spot = sid.note_position(note, size)
    area = QApplication.primaryScreen().availableGeometry()
    assert area.contains(spot)
    assert sid.note_position(sm.ImportedNote(source="snt", key="k"), size) is None
    assert sid.note_size(sm.ImportedNote(source="snt", key="k")) == (280, 260)


# ── 창과 가져오기 ───────────────────────────────────────────────────────

@needs_windows
def test_dialog_lists_notes_and_groups_imported_ones(tmp_path, qapp, monkeypatch):
    t0 = dt.datetime(2026, 2, 1, tzinfo=UTC)
    notes = [snt_note(v1_name(t0), "새 메모"), snt_note(v1_name(t0, 1), "가져온 메모")]
    path = tmp_path / "StickyNotes.snt"
    make_snt(path, notes)
    dlg = sid.StickyImportDialog(imported={f"snt:{notes[1]['name']}"},
                                 sources=[Source(KIND_SNT, path)])
    texts = [dlg._list.item(i).text() for i in range(dlg._list.count())]
    assert texts == ["메모 1개", "새 메모", "가져온 메모 1개", "가져온 메모"]
    assert [n.title() for n in dlg.checked_notes()] == ["새 메모"]
    assert dlg._import_btn.text() == "1개 가져오기"
    assert dlg.options() == {"private": True, "folder": True, "place": True}
    got = []
    dlg.importRequested.connect(lambda n, o: got.append((n, o)))
    dlg._import()
    assert [n.title() for n in got[0][0]] == ["새 메모"]

    shown = []
    monkeypatch.setattr(confirm, "notify", lambda *a, **k: shown.append(a))
    junk = tmp_path / "x.txt"
    junk.write_text("hi")
    assert not dlg.add_file(junk)
    assert shown
    dlg.deleteLater()


def test_dialog_without_sources_says_so(qapp):
    from PySide6.QtWidgets import QCheckBox
    dlg = sid.StickyImportDialog(sources=[])
    assert not dlg._pick.isEnabled()
    assert dlg._pick.currentText() == i18n.t("sticky.empty")
    assert not dlg._import_btn.isEnabled()
    # 어떻게 가져올지는 설정의 '인계'에서 고른다. 창에는 목록의 체크만 있다.
    assert not dlg.findChildren(QCheckBox)
    assert dlg.options() == {"private": True, "folder": True, "place": True}
    # 목록 줄의 체크는 운영체제의 강조색이 아니라 앱의 모양(DESIGN.md).
    assert "QListWidget::indicator" in dlg.styleSheet()
    dlg.deleteLater()


@needs_windows
def test_dialog_takes_the_choices_from_settings(tmp_path, qapp, monkeypatch):
    seen = []
    real = sid.read_source

    def spy(src, *, recover=False):
        seen.append(recover)
        return real(src, recover=recover)

    monkeypatch.setattr(sid, "read_source", spy)
    path = tmp_path / "StickyNotes.snt"
    make_snt(path, [snt_note(v1_name(dt.datetime(2026, 2, 1, tzinfo=UTC)), "메모")])
    dlg = sid.StickyImportDialog(
        sources=[Source(KIND_SNT, path)],
        options={"recover": True, "private": False, "folder": False, "junk": 1})
    assert seen == [True]
    assert dlg.options() == {"private": False, "folder": False, "place": True}
    dlg.deleteLater()


def test_settings_has_a_handover_page_that_opens_the_import(qapp, monkeypatch):
    from app import shell_menu
    from app.ui import settings_dialog
    from app.ui.settings_dialog import SettingsDialog
    monkeypatch.setattr(settings_dialog, "set_windows_autostart", lambda v: True)
    monkeypatch.setattr(shell_menu, "set_registered", lambda *a, **k: True)
    settings = AppSettings()
    settings.save = lambda path=None: None
    assert (settings.sticky_recover, settings.sticky_private, settings.sticky_folder,
            settings.sticky_place) == (False, True, True, True)
    dlg = SettingsDialog(settings, role="host")
    titles = [dlg._nav.button(i).text() for i in range(dlg._pages.count())]
    index = titles.index(i18n.t("settings.tab_handover"))
    assert titles[index - 1] == i18n.t("settings.tab_backup")
    page = dlg._pages.widget(index)
    buttons = {b.text(): b for b in page.findChildren(settings_dialog.QPushButton)}
    assert i18n.t("settings.btn_sticky_import") in buttons
    # 백업 쪽에는 더 두지 않는다.
    backup = dlg._pages.widget(titles.index(i18n.t("settings.tab_backup")))
    assert i18n.t("settings.btn_sticky_import") not in {
        b.text() for b in backup.findChildren(settings_dialog.QPushButton)}
    # 누르면 저장하기 전이라도 지금 고른 것으로 연다.
    got = []
    dlg.stickyImportRequested.connect(got.append)
    dlg._sticky_recover.setChecked(True)
    dlg._sticky_place.setChecked(False)
    buttons[i18n.t("settings.btn_sticky_import")].click()
    assert got == [{"recover": True, "private": True, "folder": True, "place": False}]
    assert settings.sticky_recover is False
    dlg._sticky_folder.setChecked(False)
    dlg._on_accept()
    assert (settings.sticky_recover, settings.sticky_folder, settings.sticky_place) == (
        True, False, False)
    dlg.deleteLater()

    # 혼자 쓰는 동안은 '나만 보기'를 묻지 않고 나만 보는 메모로 만든다.
    solo = SettingsDialog(AppSettings(sticky_private=False), role="host", solo=True)
    page = solo._pages.widget(index)
    labels = [lbl.text() for lbl in page.findChildren(settings_dialog.QLabel)]
    assert i18n.t("folder.private_toggle") not in labels
    assert i18n.t("sticky.opt_folder") in labels
    assert solo.handover_values()["private"] is True
    solo.deleteLater()


def test_import_queues_notes_like_offline_drafts(qapp, tmp_path):
    from app.ui.main_window import MainWindow
    calls = []
    client = SimpleNamespace(
        nickname=lambda: "지우",
        create_folder=lambda *a, **k: calls.append(("folder", a, k)),
        create_note=lambda *a, **k: calls.append(("note", a, k)))
    store = LocalStateStore(tmp_path / "local.json")
    fake = SimpleNamespace(
        _client=client, _recreate_queue=[], _local=store,
        _settings=SimpleNamespace(default_font_size=12), _require_online=lambda: True,
        _status=SimpleNamespace(showMessage=lambda *a: None))
    shown = sm.ImportedNote(source="plum", key="plum:a", paragraphs=sm.plain_paragraphs("보이는"),
                            pos=(50, 60), size=(300, 280))
    closed = sm.ImportedNote(source="plum", key="plum:b", paragraphs=sm.plain_paragraphs("닫힌"),
                             hidden=True, color="#BAE1FF")
    MainWindow._import_sticky_notes(fake, [shown, closed],
                                    {"private": True, "folder": True, "place": True})
    folder = calls[0]
    assert folder[0] == "folder" and folder[1][0] == "스티커 메모" and folder[1][2] is True
    made = [c for c in calls if c[0] == "note"]
    assert [(c[1][0], c[1][1], c[1][2], c[2]["private_owner"], c[2]["quiet"]) for c in made] == [
        (sm.COLOR_YELLOW, 300, 280, "지우", True), ("#BAE1FF", 280, 260, "지우", True)]
    assert all(c[2]["folder_id"] == folder[2]["folder_id"] for c in made)
    first, second = fake._recreate_queue
    assert first["hidden"] is False and first["private"] is True
    assert second["hidden"] is True
    assert "보이는" in first["content"]
    assert set(LocalStateStore(tmp_path / "local.json").state.sticky_imported) == {"plum:a", "plum:b"}

    calls.clear()
    fake._recreate_queue = []
    MainWindow._import_sticky_notes(fake, [shown], {"private": False, "folder": False, "place": False})
    assert [c[0] for c in calls] == ["note"]
    assert calls[0][2]["private_owner"] is None and calls[0][2]["folder_id"] is None
    assert fake._recreate_queue[0]["hidden"] is True


@needs_windows
def test_import_through_the_main_window_puts_formatted_text_in_notes(qapp, tmp_path, monkeypatch):
    """실제 메인 창: SNT 를 읽어 가져오면 폴더와 메모가 만들어지고, 메모가 생기면 자리와
    숨김이 정해지고, 잠금을 받으면 서식 있는 글이 올라간다. 올라간 글은 메모 창에서
    목록과 굵게로 열린다."""
    from app.network.client_base import ClientBase
    from app.ui.main_window import MainWindow

    class Client(ClientBase):
        def __init__(self):
            super().__init__("지우")
            self.calls: list[tuple] = []

        def create_folder(self, name, color, private=False, folder_id=None):
            self.calls.append(("folder", name, private, folder_id))

        def create_note(self, color, width, height, folder_id=None, private_owner=None,
                        quiet=False):
            self.calls.append(("create", color, width, height, folder_id, private_owner, quiet))

        def acquire_lock(self, note_id):
            self.calls.append(("lock", note_id))

        def release_lock(self, note_id):
            self.calls.append(("release", note_id))

        def update_note(self, note_id, content, color, width, height, expected_version):
            self.calls.append(("update", note_id, content))

        def of(self, kind):
            return [c for c in self.calls if c[0] == kind]

    monkeypatch.setattr(StickyNoteWidget, "bring_to_front",
                        lambda self, *, start_editing=False: None)
    t0 = dt.datetime(2026, 11, 28, 1, 0, tzinfo=UTC)
    body = ("\\b " + esc("장보기") + "\\b0\\par\\pard{\\pntext\\f1\\'B7\\tab}{\\*\\pn\\pnlvlblt\\pnf1"
            "{\\pntxtb\\'B7}}\\fi-360\\li360 " + esc("우유") + "\\par{\\pntext\\f1\\'B7\\tab}"
            + esc("계란") + "\\par")
    path = tmp_path / "StickyNotes.snt"
    make_snt(path, [snt_note(v1_name(t0), "장보기", color=3, rtf_body=body, rect=(40, 50, 300, 290)),
                    snt_note(v1_name(t0, 1), "두 번째", color=1)])
    notes = read_source(Source(KIND_SNT, path), recover=False).notes
    assert len(notes) == 2

    client = Client()
    win = MainWindow(client=client, local_state=LocalStateStore(tmp_path / "local_state.json"),
                     role="guest", settings=AppSettings())
    try:
        client.connectionChanged.emit(True)
        client._dispatch("welcome", {"users": ["지우"], "host": "지우", "folders": [], "locks": {},
                                     "heartbeat_ms": 3000, "notes": []})
        qapp.processEvents()
        win._import_sticky_notes(notes, {"private": True, "folder": True, "place": True})

        (folder,) = client.of("folder")
        assert folder[1] == i18n.t("sticky.folder_name") and folder[2] is True
        made = client.of("create")
        assert [(c[1], c[4], c[5], c[6]) for c in made] == [
            ("#BAFFC9", folder[3], "지우", True), ("#BAE1FF", folder[3], "지우", True)]
        client._dispatch("folder_created", {"folder": {
            "id": folder[3], "name": folder[1], "color": "#FFE066", "private_owner": "지우"}})
        now = int(dt.datetime.now().timestamp() * 1000)
        for i, c in enumerate(made):
            client._dispatch("note_created", {"note": {
                "id": f"s{i}", "version": 1, "color": c[1], "width": c[2], "height": c[3],
                "content": "", "created_by": "지우", "private_owner": "지우",
                "folder_id": folder[3], "updated_at": now}})
        qapp.processEvents()
        assert [c[1] for c in client.of("lock")] == ["s0", "s1"]
        first = win._local.state.get_note_state("s0")
        assert not first.hidden
        screen = qapp.primaryScreen().availableGeometry()
        assert screen.contains(first.x, first.y)

        client._dispatch("lock_granted", {"note_id": "s0"})
        (update,) = client.of("update")
        assert update[1] == "s0" and ("s0",) == tuple(c[1] for c in client.of("release"))
        assert set(win._local.state.sticky_imported) == {n.key for n in notes}

        # 공유 PC 가 돌려준 글을 메모 창이 열면 글머리 목록과 굵게가 된다.
        client._dispatch("note_updated", {"note": {
            "id": "s0", "version": 2, "color": "#BAFFC9", "width": made[0][2],
            "height": made[0][3], "content": update[2], "created_by": "지우",
            "private_owner": "지우", "folder_id": folder[3], "updated_at": now + 1}})
        qapp.processEvents()
        sticky = win._stickies["s0"]
        doc = sticky._text.document()
        blocks = [doc.findBlockByNumber(i) for i in range(doc.blockCount())]
        assert [(sticky._marker_code(b), b.text()) for b in blocks] == [
            (R.MARKER_NONE, "장보기"), (R.MARKER_CIRCLE, "우유"), (R.MARKER_CIRCLE, "계란")]
        assert blocks[0].begin().fragment().charFormat().fontWeight() >= 600
    finally:
        win._force_quit = True
        win._teardown_stickies()
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_local_state_keeps_imported_keys(tmp_path):
    store = LocalStateStore(tmp_path / "s.json")
    store.state.sticky_imported["snt:x"] = 5
    store.save()
    assert LocalStateStore(tmp_path / "s.json").state.sticky_imported == {"snt:x": 5}
    assert LocalState().sticky_imported == {}


def test_locales_have_the_same_sticky_keys():
    from app.locales import TABLES
    extra = {"settings.btn_sticky_import", "settings.tab_handover", "settings.section_sticky"}
    keys = [{k for k in table if k.startswith("sticky.") or k in extra}
            for table in TABLES.values()]
    assert all(extra <= k for k in keys)
    assert keys[0] and all(k == keys[0] for k in keys)


def test_candidates_find_both_versions_when_appdata_is_redirected(tmp_path, monkeypatch):
    """시험 실행처럼 APPDATA 를 돌려 띄워도 이 계정의 Windows 7 판 SNT 를 찾는다.
    Windows 10, 11 판이 먼저 온다."""
    import app.sticky_import as si
    real_local, real_roaming = tmp_path / "real" / "Local", tmp_path / "real" / "Roaming"
    state = real_local / "Packages" / si._PACKAGE / "LocalState"
    state.mkdir(parents=True)
    (state / "plum.sqlite").write_bytes(b"SQLite format 3" + bytes(1))
    snt = real_roaming / "Microsoft" / "Sticky Notes" / "StickyNotes.snt"
    snt.parent.mkdir(parents=True)
    snt.write_bytes(b"x")
    monkeypatch.setattr(si, "_real_folders",
                        lambda: (real_local, real_roaming, tmp_path / "real" / "me"))
    monkeypatch.setenv("LOCALAPPDATA", str(real_local))
    monkeypatch.setenv("APPDATA", str(tmp_path / "isolated"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "isolated-home"))
    monkeypatch.setenv("SystemDrive", str(tmp_path / "drive"))
    assert [(s.kind, s.path) for s in si.candidates()] == [(KIND_PLUM, state), (KIND_SNT, snt)]


def test_source_names_tell_the_two_versions_apart():
    home = Path(r"C:\Users\a\AppData")
    state = home / "Local" / "Packages" / "P" / "LocalState"
    snt = home / "Roaming" / "Microsoft" / "Sticky Notes" / "StickyNotes.snt"
    old = Path(r"C:\Windows.old\Users\a\AppData\Roaming\Microsoft\Sticky Notes\StickyNotes.snt")
    assert sid._source_label(Source(KIND_PLUM, state)) == "Windows 10, 11 스티커 메모"
    assert sid._source_label(Source(KIND_SNT, snt)) == "Windows 7 스티커 메모"
    assert (sid._source_label(Source(KIND_SNT, state / "Legacy" / "ThresholdNotes.snt"))
            == "Windows 7 스티커 메모 사본")
    assert sid._source_label(Source(KIND_SNT, old)) == "이전 Windows의 Windows 7 스티커 메모"
    assert (sid._source_label(Source(KIND_PLUM, state), picked=True)
            == "plum.sqlite의 Windows 10, 11 스티커 메모")
    assert (sid._source_label(Source(KIND_SNT, Path("old") / "old.snt"), picked=True)
            == "old.snt의 Windows 7 스티커 메모")
