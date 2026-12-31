"""남이 보낸 메모 하나가 앱을 멈추거나, 묻지 않고 프로그램을 열게 하지 못하는가."""
from __future__ import annotations

import base64
import dataclasses
import io
import os
import random
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QColor, QImage, QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import file_insert as fi  # noqa: E402
from app import file_links as fl  # noqa: E402
from app import html_guard, i18n, media_files, text_diff  # noqa: E402
from app.ui import link_open, rich_text, theme  # noqa: E402
from app.ui.rich_text import RichTextEdit  # noqa: E402
from app.widgets import png as wpng  # noqa: E402

from .two_pcs import World  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    i18n.set_language("ko")
    theme.apply_theme(app, "")
    yield app


def _seconds(work) -> float:
    start = time.perf_counter()
    work()
    return time.perf_counter() - start


# ── 본문을 거르는 곳 ──

class _Doc(QTextDocument):
    """바깥 것을 달라고 하면 적어 둔다(아무것도 열지 않는다)."""

    def __init__(self, html):
        super().__init__()
        self.asked = []
        self.setHtml(html)
        block = self.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fmt = it.fragment().charFormat()
                if fmt.isImageFormat():
                    self.asked.append(fmt.toImageFormat().name())
                it += 1
            block = block.next()

    def loadResource(self, _kind, url):  # noqa: N802
        self.asked.append(url.toString())
        return None

    def outside(self):
        return [a for a in self.asked
                if a and not a.startswith(("data:image/", "x-sticky-bullet:"))]


@pytest.mark.parametrize("piece", [
    r'<img alt=">" src="\\evil\s\a.png">',
    r'<img "src"="\\evil\s\a.png">',
    '<"link" rel="stylesheet" type="text/css" href="//evil/s/a.css">',
    '<p title=">" style="background-image:url(//evil/a.png)">x</p>',
    '<p "style"="background-image:url(//evil/a.png)">x</p>',
    '<"style">@import "//evil/a.css";</style>x',
    '<style>@im\\70ort "//evil/a.css";</style>x',
    "<!-- --><img src=//evil/b>",
    "<! x ><img src=//evil/d>",
    '<img a\x1c" src=//evil/g b="\x1c>',
    '<style>p{}<link rel="stylesheet" type="text/css" href="//evil/a.css"></style>',
])
def test_tags_are_read_the_way_qt_reads_them(piece):
    """옛 버전은 바깥 것을 막지 않는다. 공유 PC 가 저장하기 전에 걸러 주어야 한다."""
    assert _Doc(piece).outside()                    # 거르지 않으면 밖을 연다
    assert not _Doc(html_guard.clean(piece)).outside()


def test_random_tags_never_reach_outside():
    rng = random.Random(20261226)
    parts = ["<", ">", '"', "'", "/", "=", " ", "img", "src", "<style>", "</style>", "<!--",
             "-->", "<!", "x", "&quot;", "&#60;", "<p ", "<img src=", "\t", "\xa0", "<td>",
             "//evil/z.png", "url(//evil/y)", '@import "//evil/x";', "data:image/png;base64,AA",
             '<link rel="stylesheet" type="text/css" href=', "\\", "style", "background-image:"]
    risky = 0
    for _ in range(6000):
        html = "".join(rng.choice(parts) for _ in range(rng.randint(3, 18)))
        risky += bool(_Doc(html).outside())
        cleaned = html_guard.clean(html)
        assert not _Doc(cleaned).outside(), html
    assert risky > 300


def test_nested_tables_do_not_freeze_the_app():
    deep = html_guard.clean("<table><tr><td>" * 40 + "안쪽 글")
    doc = QTextDocument()

    def draw():
        doc.setHtml(deep)
        doc.setTextWidth(300)
        doc.size()
    assert _seconds(draw) < 1
    assert "안쪽 글" in doc.toPlainText()
    assert _seconds(lambda: doc.setHtml(html_guard.clean("<div>" * 20000 + "x"))) < 2


def test_ordinary_nested_tables_stay():
    html = "<table><tr><td>" * 6 + "글" + "</td></tr></table>" * 6
    assert html_guard.clean(html) == html
    twice = (html + "<p>사이</p>") * 5
    assert html_guard.clean(twice) == twice


@pytest.mark.parametrize("piece", ["<", "<img ", '<a "', "<style>", "<p a=b ", "<!--", "</p ",
                                   "<b></i>", '<img src="data:image/png;base64,AAAAAAAAAAAAAAAAAAAA" '],
                         ids=["lt", "img", "quote", "style", "attr", "comment", "close", "pairs", "src"])
def test_reading_a_note_takes_time_in_proportion_to_its_size(piece):
    html = "<p>x</p>" + piece * (300_000 // len(piece))
    for work in (html_guard.clean, rich_text.has_non_marker_image, wpng.widgets_as_text):
        assert _seconds(lambda w=work: w(html)) < 3, work


# ── 메모 하나가 다른 메모를 막지 않는가 ──

def _put(world, note_id, content):
    note = world.repo.get_note(world.nid)
    world.repo.insert_note(dataclasses.replace(note, id=note_id, content=content))


def test_one_bad_note_does_not_stop_the_others(qapp, tmp_path):
    world = World(qapp, tmp_path, files=False)
    try:
        bad = ['<p>hi <a href="http://[">x</a></p>', '<p><a href="file://[x/y">x</a></p>',
               '<p><a href="http://\u2100/">x</a></p>',
               '<p><img src="data:image/png;base64,AAAA" width="-9" height="nan"></p>']
        for i, content in enumerate(bad):
            _put(world, f"bad{i}", content)
        for i in range(3):
            _put(world, f"good{i}", "글")
        guest = world.guest()
        wanted = {f"bad{i}" for i in range(len(bad))} | {f"good{i}" for i in range(3)}
        assert wanted <= set(guest._stickies) and wanted <= set(guest._cards)
    finally:
        world.close()


def test_a_note_that_cannot_be_drawn_is_skipped(qapp, tmp_path, monkeypatch, capsys):
    from app.ui import main_window
    world = World(qapp, tmp_path, files=False)
    try:
        for i in range(3):
            _put(world, f"n{i}", "글")
        real = main_window.StickyNoteWidget

        def picky(note, *a, **k):
            if note["id"] == "n1":
                raise ValueError("그릴 수 없다")
            return real(note, *a, **k)
        monkeypatch.setattr(main_window, "StickyNoteWidget", picky)
        guest = world.guest()
        assert {"n0", "n2"} <= set(guest._stickies) and "n1" not in guest._stickies
        assert "n1" in guest._cards
        capsys.readouterr()
    finally:
        world.close()


# ── 링크 ──

@pytest.mark.parametrize("href", ["http://[", "file://[x/y", "https://a]b/", "http://\u2100/"])
def test_malformed_addresses_are_not_links(href):
    assert not fl.is_web(href) and not fl.is_file_href(href) and not fl.is_supported(href)
    assert fl.kind_of(href) and fl.display_name(href) is not None
    assert fl.href_to_path(href) is None and not fl.needs_confirm(href)


def test_pasting_a_malformed_address_keeps_the_text(qapp):
    edit = RichTextEdit()
    edit.insertPlainText("http://[server]:8080/x")
    assert edit.linkify_range(0, 100) == 0
    assert edit.toPlainText() == "http://[server]:8080/x"


@pytest.mark.parametrize("tail", ["/.", "/%2E", "%5C.", "/./.", "/x/.."])
def test_a_program_cannot_hide_its_name(tail, monkeypatch):
    monkeypatch.setattr(fl, "_on_mac", lambda: False)
    href = "file://srv/share/a.bat" + tail
    assert fl.href_to_path(href) == r"\\srv\share\a.bat"
    assert fl.needs_confirm(href) and fl.kind_of(href) == fl.KIND_APP


def test_device_paths_and_streams(monkeypatch):
    monkeypatch.setattr(fl, "_on_mac", lambda: False)
    assert fl.href_to_path("file://%3F/C:/a.bat/.") is None
    assert fl.href_to_path("file://./pipe/x") is None
    assert fl.needs_confirm("file:///C:/a.txt:b.exe")
    for path in (r"C:\일\보고서.xlsx", r"\\srv\공유\a b.hwp", "C:\\", r"C:\일"):
        assert fl.href_to_path(fl.path_to_href(path)) == path
        assert not fl.needs_confirm(fl.path_to_href(path))
    assert fl.needs_confirm("file:///C:/a.ppkg") and fl.needs_confirm("file:///C:/a.iso")


def test_a_folder_named_like_a_program_opens_only_as_a_folder(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "startfile", lambda *a: calls.append(a), raising=False)
    link_open._start(r"\\srv\share\naver.com", True)
    link_open._start(r"\\srv\share\일", True)
    link_open._start(r"C:\a.xlsx", False)
    assert calls == [(r"\\srv\share\naver.com", "explore"), (r"\\srv\share\일",), (r"C:\a.xlsx",)]


# ── 그림 ──

def _png(side: int) -> str:
    image = QImage(side, side, QImage.Format_RGB32)
    image.fill(QColor("#336699"))
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "PNG")
    return "data:image/png;base64," + bytes(buf.data().toBase64()).decode()


def test_big_pictures_do_not_fill_the_memory(qapp, monkeypatch):
    monkeypatch.setattr(rich_text, "_DISPLAY_TOTAL_PX", 1_000_000)
    monkeypatch.setattr(rich_text, "_DISPLAY_MAX_PX", 400_000)
    monkeypatch.setattr(rich_text, "_FULL_CACHE_BYTES", 5_000_000)
    edit = RichTextEdit()
    edit.setHtml("<p>" + "".join(f'<img src="{_png(900 + i)}">' for i in range(6)) + "</p>")
    assert len(edit._display_res) == 6
    assert sum(w * h for w, h in edit._display_res.values()) <= 1_000_000
    assert all(w * h <= 400_000 for w, h in edit._display_res.values())
    assert sum(i.sizeInBytes() for i in edit._full_cache.values()) <= 5_000_000
    # 적힌 크기는 바뀌지 않는다.
    assert 'width="' not in edit.toHtml() or 'width="905"' in edit.toHtml()


def test_an_ordinary_picture_keeps_every_pixel(qapp):
    edit = RichTextEdit()
    edit.setHtml(f'<p><img src="{_png(1200)}"></p>')
    assert list(edit._display_res.values()) == [(1200, 1200)]


def _gif(frames: int) -> str:
    image_mod = pytest.importorskip("PIL.Image")
    pages = [image_mod.new("RGB", (40, 30), (i * 60 % 255, 20, 90)) for i in range(frames)]
    out = io.BytesIO()
    pages[0].save(out, "GIF", save_all=True, append_images=pages[1:], duration=20, loop=0)
    return "data:image/gif;base64," + base64.b64encode(out.getvalue()).decode()


def test_moving_pictures_move_only_while_they_are_shown(qapp):
    edit = RichTextEdit()
    edit.setHtml(f'<p><img src="{_gif(4)}"></p>')
    driver = edit._anim if hasattr(edit, "_anim") else next(
        v for v in vars(edit).values() if isinstance(v, rich_text.AnimationDriver))
    (movie, _buf), = driver._movies.values()
    assert movie.state() == movie.MovieState.Paused
    from PySide6.QtCore import Qt
    edit.setAttribute(Qt.WA_DontShowOnScreen)
    edit.show()
    seen, loops, last = set(), 0, -1
    end = time.monotonic() + 5
    while time.monotonic() < end and loops < 2:
        qapp.processEvents()
        now = movie.currentFrameNumber()
        loops += now < last
        last = now
        seen.add(now)
        time.sleep(0.002)
    assert loops >= 2 and len(seen) == 4            # 끝까지 갔다가 처음으로 돌아온다
    edit.hide()
    assert movie.state() == movie.MovieState.Paused


# ── 이력 비교 ──

@pytest.mark.parametrize("before, after", [
    ("a " * 500, "a. " * 500), ("a " * 20000, "a. " * 20000), ("\n" * 9000, "x\n" * 9000),
    ("가나 다라\n" * 4000, "가나 마바\n" * 4000)], ids=["words", "long", "lines", "every"])
def test_comparing_versions_ends_in_time(before, after):
    result = []
    assert _seconds(lambda: result.extend(text_diff.diff(before, after))) < 2
    assert "".join(t for k, t in result if k != text_diff.INSERT) == before
    assert "".join(t for k, t in result if k != text_diff.DELETE) == after


def test_comparing_versions_finds_the_changed_words():
    before = "주간 회의\n월요일 10시 회의실\n자료 준비"
    after = "주간 회의\n화요일 10시 회의실 B\n자료 준비\n끝"
    assert text_diff.diff(before, after) == [
        ("equal", "주간 회의\n"), ("delete", "월요일"), ("insert", "화요일"),
        ("equal", " 10시 회의실"), ("insert", " B"), ("equal", "\n자료 준비"), ("insert", "\n끝")]
    rng = random.Random(3)
    for _ in range(300):
        a = "".join(rng.choice("가 나\n다.") for _ in range(rng.randint(0, 40)))
        b = "".join(rng.choice("가 나\n다.") for _ in range(rng.randint(0, 40)))
        d = text_diff.diff(a, b)
        assert "".join(t for k, t in d if k != "insert") == a
        assert "".join(t for k, t in d if k != "delete") == b


# ── 받은 파일 ──

def test_a_mail_with_a_huge_header_is_read_quickly(tmp_path):
    path = tmp_path / "a.eml"
    path.write_bytes(b"Subject: hi\r\nFrom: " + b'"' * 40000 + b"\r\nTo: " + b"a," * 40000
                     + b"\r\n\r\nbody\r\n" + b"x" * 9000)
    mail = {}
    assert _seconds(lambda: mail.update(fi.read_mail(str(path)))) < 3
    assert mail["subject"] == "hi" and mail["body"].startswith("body")


def test_cutting_headers_leaves_the_rest_alone():
    data = (b"Subject: =?utf-8?B?7JWI64WV?=\r\n more\r\nTo: a@b.c\r\n\r\n"
            b"-- \r\n" + b"y" * 5000 + b"\r\n")
    out = fi._short_headers(data)
    assert out.startswith(data[:60])
    plain = b"Subject: a\r\n\r\n" + b"y" * 9000 + b"\r\n"
    assert fi._short_headers(plain) == plain


class _Slides:
    def __init__(self, refuse):
        self.__dict__.update(refuse=refuse, opened=False, level=1)
        self.Presentations = self

    def __setattr__(self, name, value):
        if name == "AutomationSecurity":
            if self.refuse:
                raise OSError("바쁘다")
            self.__dict__["level"] = value
        else:
            self.__dict__[name] = value

    def __getattr__(self, name):
        if name == "AutomationSecurity":
            return self.__dict__["level"]
        raise AttributeError(name)

    def Open(self, *_a):  # noqa: N802
        self.__dict__["opened"] = self.__dict__["level"]
        raise OSError("여기까지만 본다")


@pytest.mark.skipif(os.name != "nt", reason="PowerPoint 는 Windows 에서만 쓴다")
@pytest.mark.parametrize("ext, refuse, opened", [
    ("pptm", True, False), ("ppt", True, False), ("pptx", True, 1), ("pptm", False, 3)])
def test_macros_are_off_before_a_deck_is_opened(tmp_path, monkeypatch, ext, refuse, opened):
    client = pytest.importorskip("comtypes.client")
    app = _Slides(refuse)
    monkeypatch.setattr(client, "GetActiveObject", lambda *a, **k: app)
    monkeypatch.setattr(client, "CreateObject", lambda *a, **k: app)
    path = tmp_path / f"a.{ext}"
    path.write_bytes(b"PK\x03\x04 test")
    with pytest.raises(media_files.MediaError):
        list(media_files.ppt_pages(path, ext, 10, lambda: False, lambda *_: None))
    assert app.opened == opened
