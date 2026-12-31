"""스토어로 보내는 길: 스토어판의 '평가하기'와 소개 사이트의 유입 측정 링크."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from app import i18n, packaging
from app.settings import AppSettings
from app.ui import confirm
from app.ui.settings_dialog import SettingsDialog

DOCS = Path(__file__).resolve().parent.parent / "docs"
PAGES = {"ko": DOCS, "en": DOCS / "en", "ja": DOCS / "ja", "es": DOCS / "es",
         "zh-hans": DOCS / "zh-hans", "zh-hant": DOCS / "zh-hant"}
STORE_PAGE = f"https://apps.microsoft.com/detail/{packaging.STORE_ID}"


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _korean():
    before = i18n.current_language()
    i18n.set_language("ko")
    yield
    i18n.set_language(before)


def _about(monkeypatch, store: bool) -> SettingsDialog:
    monkeypatch.setattr(packaging, "is_packaged", lambda: store)
    return SettingsDialog(AppSettings(), role="host")


def test_the_store_edition_opens_the_review_page(qapp, monkeypatch):
    opened, told = [], []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toString()) or True)
    monkeypatch.setattr(confirm, "notify", lambda *a, **k: told.append(a[1:]))
    dlg = _about(monkeypatch, True)
    assert dlg._rate_btn.text() == "평가하기" and not dlg._rate_btn.isHidden()
    assert dlg._check_update_btn.isHidden()
    dlg._rate_btn.click()
    assert opened == ["ms-windows-store://review/?ProductId=9MVF2H21PKRJ"] and told == []
    dlg.deleteLater()


def test_a_blocked_store_is_reported(qapp, monkeypatch):
    """회사 정책으로 스토어를 막은 PC 에서 눌러도 아무 일이 없는 것처럼 보이지 않는다."""
    told = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)
    monkeypatch.setattr(confirm, "notify", lambda *a, **k: told.append(a[1:]))
    dlg = _about(monkeypatch, True)
    dlg._rate_btn.click()
    assert told == [("평가하기", "Microsoft Store를 열 수 없습니다.")]
    dlg.deleteLater()


@pytest.mark.skipif(sys.platform != "win32", reason="설치판의 업데이트는 Windows 전용")
def test_the_installer_edition_has_no_review_button(qapp, monkeypatch):
    dlg = _about(monkeypatch, False)
    assert dlg._rate_btn.isHidden() and not dlg._check_update_btn.isHidden()
    dlg.deleteLater()


@pytest.mark.parametrize("store", [True, pytest.param(False, marks=pytest.mark.skipif(
    sys.platform != "win32", reason="설치판의 업데이트는 Windows 전용"))])
def test_the_about_buttons_have_one_width(qapp, monkeypatch, store):
    dlg = _about(monkeypatch, store)
    left = dlg._rate_btn if store else dlg._check_update_btn
    assert left.minimumWidth() == left.maximumWidth() == dlg._release_notes_btn.minimumWidth()
    width = left.minimumWidth()
    for state in ("checking", "latest", "failed", ""):      # 글이 바뀌어도 잘리지 않는다
        dlg.set_update_state(state)
        assert store or left.sizeHint().width() <= width
    dlg.deleteLater()


@pytest.mark.parametrize("lang", PAGES)
@pytest.mark.parametrize("page", ["index.html", "guide.html"])
def test_store_links_on_the_site_say_where_they_came_from(lang, page):
    """누르는 링크에는 언어별 캠페인 ID 가 있다. 검색 엔진에 주는 주소에는 붙이지 않는다."""
    html = (PAGES[lang] / page).read_text(encoding="utf-8")
    links = re.findall(rf'href="({re.escape(STORE_PAGE)}[^"]*)"', html)
    assert links
    for link in links:
        assert re.fullmatch(rf"{re.escape(STORE_PAGE)}\?cid=site-{lang}(&amp;.+)?", link)
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        assert "cid=" not in block
