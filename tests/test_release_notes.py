"""업데이트 내역: 앱에 든 버전별 바뀐 점과 그 창(설정 > 정보 > '업데이트 내역')."""
from __future__ import annotations

import datetime as dt
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config, i18n, release_notes  # noqa: E402
from app.release_notes import en, es, ja, ko, zh_hans, zh_hant  # noqa: E402
from app.ui import theme  # noqa: E402

LANGS = {"ko": ko.TEXT, "en": en.TEXT, "ja": ja.TEXT, "zh-Hans": zh_hans.TEXT,
         "zh-Hant": zh_hant.TEXT, "es": es.TEXT}


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, "")
    yield app


@pytest.fixture
def lang():
    before = i18n.current_language()
    yield i18n.set_language
    i18n.set_language(before)


# ── 글 ──

def test_the_running_version_has_notes():
    # 새 버전을 낼 때 RELEASES 와 세 언어의 글을 함께 더해야 한다.
    versions = [v for v, _ in release_notes.RELEASES]
    assert config.APP_VERSION in versions


def test_releases_are_newest_first_with_dates():
    versions = [v for v, _ in release_notes.RELEASES]
    assert len(set(versions)) == len(versions)
    keys = [tuple(int(p) for p in v.split(".")) for v in versions]
    assert keys == sorted(keys, reverse=True)
    days = [dt.date.fromisoformat(d) for _, d in release_notes.RELEASES]
    assert days == sorted(days, reverse=True)


@pytest.mark.parametrize("code", sorted(LANGS))
def test_every_language_has_every_version_with_the_same_shape(code):
    # 번역이 줄을 빠뜨리거나 더하지 않았는지(묶음 수, 묶음마다 줄 수가 한국어와 같다).
    base = release_notes.parse(ko.TEXT)
    parsed = release_notes.parse(LANGS[code])
    assert list(parsed) == [v for v, _ in release_notes.RELEASES]
    for version, sections in base.items():
        assert [len(s.items) for s in parsed[version]] == [len(s.items) for s in sections], version
        assert [bool(s.title) for s in parsed[version]] == [bool(s.title) for s in sections]


def test_notes_have_no_install_section_or_empty_lines():
    for code, text in LANGS.items():
        for version, sections in release_notes.parse(text).items():
            for section in sections:
                assert section.title not in ("설치", "Install", "インストール")
                assert all(item.strip() for item in section.items), (code, version)


def test_parse_reads_titles_and_items():
    parsed = release_notes.parse("## 2.0.0\n- 하나\n### 묶음\n- 둘\n- 셋\n\n## 1.9.0\n- 넷\n")
    assert [(s.title, s.items) for s in parsed["2.0.0"]] == [("", ("하나",)), ("묶음", ("둘", "셋"))]
    assert parsed["1.9.0"][0].items == ("넷",)


def test_missing_language_falls_back_to_english():
    out = release_notes.releases("xx")
    assert out[0].sections == release_notes.parse(en.TEXT)[out[0].version]


# ── 창 ──

@pytest.mark.parametrize("code", i18n.SUPPORTED_LANGUAGES)
def test_dialog_lists_versions_and_opens_on_the_running_one(qapp, lang, code):
    from app.ui.release_notes_dialog import ReleaseNotesDialog
    lang(code)
    dlg = ReleaseNotesDialog()
    dlg.setAttribute(Qt.WA_DontShowOnScreen)
    dlg.show()
    qapp.processEvents()
    assert dlg.windowTitle() == i18n.t("release_notes.window_title")
    assert [dlg._list.item(i).text() for i in range(dlg._list.count())] == [
        v for v, _ in release_notes.RELEASES]
    assert dlg.shown_version() == config.APP_VERSION
    # 창이 뜬 뒤에도 글은 맨 위부터 보인다.
    assert dlg._notes.verticalScrollBar().value() == 0
    first = release_notes.releases(code)[dlg._list.currentRow()].sections[0].items[0]
    assert first in dlg._notes.toPlainText()
    dlg.show_version_row(dlg._list.count() - 1)
    qapp.processEvents()
    assert dlg.shown_version() == release_notes.RELEASES[-1][0]
    assert dlg._notes.verticalScrollBar().value() == 0
    dlg.close()
    dlg.deleteLater()


def test_dialog_follows_the_design_rules(qapp, lang):
    from app.ui.pick_list import PickList
    from app.ui.release_notes_dialog import NOTES_QSS, ReleaseNotesDialog
    lang("ko")
    dlg = ReleaseNotesDialog()
    dlg.setAttribute(Qt.WA_DontShowOnScreen)
    dlg.resize(dlg.minimumSize())
    dlg.show()
    qapp.processEvents()
    # 목록 판과 글 판: 같은 테두리와 높이, 둥근 막대.
    assert isinstance(dlg._list, PickList)
    assert isinstance(dlg._notes.verticalScrollBar(), theme.RoundedScrollBar)
    assert dlg._notes.styleSheet() == NOTES_QSS
    top = lambda w: w.mapTo(dlg, w.rect().topLeft()).y()  # noqa: E731
    assert top(dlg._list) == top(dlg._notes)
    assert dlg._list.height() == dlg._notes.height()
    # 단추는 흰 닫기 하나, 96px 이상.
    from PySide6.QtWidgets import QPushButton
    buttons = dlg.findChildren(QPushButton)
    assert len(buttons) == 1
    assert buttons[0].property("secondary") and buttons[0].width() >= 96
    dlg.close()
    dlg.deleteLater()


def test_notes_html_escapes_text():
    from app.release_notes import Release, Section
    from app.ui.release_notes_dialog import notes_html
    html = notes_html(Release("9.9.9", dt.date(2030, 1, 2), (Section("", ("<b>꺾쇠</b> & 글",)),)))
    assert "&lt;b&gt;꺾쇠&lt;/b&gt; &amp; 글" in html
    assert "<b>꺾쇠" not in html


def test_about_page_opens_the_release_notes(qapp, lang, monkeypatch):
    from app.settings import AppSettings
    from app.ui import release_notes_dialog
    from app.ui.settings_dialog import SettingsDialog
    lang("ko")
    opened = []
    monkeypatch.setattr(release_notes_dialog.ReleaseNotesDialog, "exec",
                        lambda self: opened.append(self.shown_version()) or 0)
    dlg = SettingsDialog(AppSettings(), role="host")
    button = dlg._release_notes_btn
    assert button.text() == i18n.t("release_notes.window_title")
    assert button.property("secondary")
    button.click()
    assert opened == [config.APP_VERSION]
    dlg.deleteLater()
