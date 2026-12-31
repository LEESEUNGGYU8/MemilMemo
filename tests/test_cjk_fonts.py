"""중국어 화면의 글꼴: 앱에 넣은 줄인 Noto Sans SC, TC 와 폴백 차례.

줄인 까닭과 만드는 법은 tools/make_cjk_fonts.py 에 있다. 여기서는 앱이 쓰는 모양을
지키는지 본다: 표준 문자 집합을 모두 담는지, 이름 붙은 굵기가 앱이 쓰는 다섯 개뿐인지,
굵기마다 실제로 굵어지는지, 없는 한자는 같은 글자체의 시스템 글꼴로 가는지."""
from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import QApplication

from app import config
from app.ui import theme
from tools import make_cjk_fonts


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def han(monkeypatch):
    # 화면 언어의 폴백 상태를 시험이 끝나면 되돌린다.
    monkeypatch.setattr(theme, "_han_families", ())
    return theme


def _family(path) -> str:
    fid = QFontDatabase.addApplicationFont(str(path))
    assert fid >= 0, path
    return QFontDatabase.applicationFontFamilies(fid)[0]


@pytest.mark.parametrize("path, family, charset", [
    (config.FONT_PATH_SC, "Noto Sans SC", make_cjk_fonts.gb2312_hanzi),
    (config.FONT_PATH_TC, "Noto Sans TC", make_cjk_fonts.big5_hanzi),
])
def test_subset_font_has_its_standard_charset_and_only_the_weights_the_app_uses(
        qapp, path, family, charset):
    assert path.exists() and path.stat().st_size < 10 * 2**20
    assert _family(path) == family
    metrics = QFontMetrics(QFont(family))
    chars = charset()
    assert len(chars) in (6763, 13053)
    missing = [c for c in chars if not metrics.inFontUcs4(c)]
    assert missing == []
    for c in (ord("A"), ord("é"), 0x3001, 0x3002, 0xFF0C, 0xFF1A, 0x300C, 0x3042):
        assert metrics.inFontUcs4(c), hex(c)
    # 이름 붙은 굵기가 많을수록 등록할 때 메모리가 그만큼 더 든다. Thin 은 축의 기본값이라
    # 남는다(메모리는 더 들지 않는다). 늘어놓는 차례는 운영체제마다 다르다.
    assert sorted(QFontDatabase.styles(family)) == sorted(
        ["Thin", "Regular", "Medium", "SemiBold", "Bold", "ExtraBold"])


def _ink(family: str, weight: int) -> int:
    img = QImage(240, 40, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    f = QFont(family)
    f.setPixelSize(20)
    f.setWeight(QFont.Weight(weight))
    p.setFont(f)
    p.drawText(QRect(0, 0, 240, 40), Qt.AlignVCenter, "设置 設定 Aa")
    p.end()
    return sum(255 - (img.pixel(x, y) & 0xFF) for y in range(40) for x in range(240))


@pytest.mark.parametrize("path", [config.FONT_PATH_SC, config.FONT_PATH_TC])
def test_every_weight_the_app_uses_is_heavier_than_the_last(qapp, path):
    family = _family(path)
    inks = [_ink(family, w) for w in (400, 500, 600, 700, 800)]
    # Mac 의 Qt 는 ExtraBold 를 Bold 로 그린다.
    assert inks == sorted(inks) and len(set(inks)) >= (4 if sys.platform == "darwin" else 5)


def test_chinese_screens_register_noto_and_fall_back_to_the_same_script(qapp, han):
    family = han.load_application_fonts("zh-Hans")
    assert family == "Noto Sans SC"
    order = han.fallback_families(family)
    chinese, korean = han.local_names(["Microsoft YaHei UI", "Malgun Gothic"])
    assert order[:2] == ["Noto Sans SC", chinese]
    # 맑은 고딕(한국 한자 자형)과 Pretendard(한국식 구두점)는 그 뒤.
    assert order.index(chinese) < order.index(korean)
    assert order.index(chinese) < order.index("Pretendard Variable")
    assert han.font_stack(family).startswith(f'"Noto Sans SC", "{chinese}", ')
    assert han.content_font_stack().startswith("'Noto Sans SC', 'Microsoft YaHei UI', ")

    assert han.load_application_fonts("zh-Hant") == "Noto Sans TC"
    assert han.fallback_families("Noto Sans TC")[:2] == [
        "Noto Sans TC", *han.local_names(["Microsoft JhengHei UI"])]


def test_other_languages_keep_the_pretendard_stack(qapp, han):
    han.load_application_fonts("zh-Hans")
    family = han.load_application_fonts("ko")
    assert family == "Pretendard Variable"
    assert han.fallback_families(family) == [
        "Pretendard Variable", "Pretendard JP Variable",
        *han.local_names(["Malgun Gothic", "Meiryo", "Segoe UI"])]
    assert han.content_font_stack() == ("'Pretendard Variable', 'Pretendard JP Variable', "
                                        "'Malgun Gothic', 'Meiryo', sans-serif")


def test_app_font_carries_the_chinese_fallback_only_on_chinese_screens(qapp, han):
    before = QFont(qapp.font())
    try:
        family = han.load_application_fonts("zh-Hant")
        han.apply_theme(qapp, family)
        assert qapp.font().families()[:2] == [
            "Noto Sans TC", *han.local_names(["Microsoft JhengHei UI"])]
        family = han.load_application_fonts("ko")
        han.apply_theme(qapp, family)
        assert qapp.font().families() == ["Pretendard Variable"]
    finally:
        qapp.setFont(before)
        qapp.setStyleSheet("")
