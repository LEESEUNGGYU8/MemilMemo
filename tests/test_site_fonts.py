"""소개 사이트의 중국어 글꼴(docs/assets/fonts)에 중국어 쪽의 글자가 모두 들어 있는지 본다.

빠지면 그 글자만 시스템 글꼴로 그려져 모양이 섞인다. 고치려면 tools/make_site_fonts.py 를
다시 돌린다."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

pytest.importorskip("fontTools")
pytest.importorskip("brotli")

import make_site_fonts  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402


@pytest.mark.parametrize("out_name, folder", [(f[0], f[3]) for f in make_site_fonts.FONTS])
def test_site_font_covers_page(out_name, folder):
    font = TTFont(ROOT / "docs" / "assets" / "fonts" / out_name)
    have = set(font.getBestCmap())
    # 원본 글꼴에 없는 글자(한글 같은)는 시스템 글꼴로 그려도 된다. 한자와 중국어 문장 부호만 본다.
    need = {c for c in make_site_fonts.page_chars(folder)
            if 0x3000 <= c <= 0x303F or 0x4E00 <= c <= 0x9FFF or 0xFF00 <= c <= 0xFFEF}
    missing = "".join(sorted(chr(c) for c in need - have))
    assert not missing, f"{out_name} 에 없는 글자: {missing}"


@pytest.mark.parametrize("langs_name, label", [(f[4], f[5]) for f in make_site_fonts.FONTS])
def test_langs_font_covers_label(langs_name, label):
    font = TTFont(ROOT / "docs" / "assets" / "fonts" / langs_name)
    assert {ord(c) for c in label} <= set(font.getBestCmap())
    # 언어 줄의 이름이 바뀌면 글꼴도 다시 만들어야 한다.
    for page in (ROOT / "docs").rglob("*.html"):
        if "nav class=\"langs\"" in page.read_text(encoding="utf-8"):
            assert f">{label}</a>" in page.read_text(encoding="utf-8"), page


def test_site_font_keeps_weight_axis():
    for out_name, _src, _app, _folder, langs_name, _label in make_site_fonts.FONTS:
        for name in (out_name, langs_name):
            font = TTFont(ROOT / "docs" / "assets" / "fonts" / name)
            axes = {a.axisTag: (a.minValue, a.maxValue) for a in font["fvar"].axes}
            lo, hi = axes["wght"]
            assert lo <= 400 and hi >= 800, name
