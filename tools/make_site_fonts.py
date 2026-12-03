"""소개 사이트의 중국어 쪽(docs/zh-hans, docs/zh-hant)에 쓰는 글꼴을 만든다.

앱의 중국어 화면과 같은 Noto Sans SC, TC 를 쓰되, 쪽에 있는 글자만 남겨 woff2 로 줄인다.
굵기 축(wght)은 그대로 두어 사이트가 쓰는 400~800 을 모두 그린다. 남기지 않은 글자는
site.css 의 다음 글꼴(PingFang, Microsoft YaHei UI, JhengHei UI)로 그린다.

중국어 쪽의 글을 바꾸면 다시 돌린다(tests/test_site_fonts.py 가 빠진 글자를 찾는다).
  python tools/make_site_fonts.py            # etc/fonts/noto 의 원본, 없으면 앱의 줄인 글꼴
  python tools/make_site_fonts.py SRC_DIR
결과: docs/assets/fonts/NotoSansSC-site.woff2, NotoSansTC-site.woff2 (SIL OFL 1.1, 같은 폴더의
OFL.txt). fontTools 와 brotli 가 필요하다(개발할 때만).

모든 쪽의 언어 줄에 있는 '简体中文', '繁體中文' 은 따로 작은 글꼴(*-langs.woff2)로 그린다.
간체와 번체 이름이 쪽마다 같은 모양이 되고, 다른 언어 쪽은 몇 KB 만 받는다."""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "assets" / "fonts"

# (출력 파일, 원본 파일, 앱의 줄인 글꼴, 쪽 폴더, 언어 줄 글꼴, 언어 줄 이름)
FONTS = (
    ("NotoSansSC-site.woff2", "NotoSansSC[wght].ttf", "NotoSansSC-Subset.ttf", "zh-hans",
     "NotoSansSC-langs.woff2", "简体中文"),
    ("NotoSansTC-site.woff2", "NotoSansTC[wght].ttf", "NotoSansTC-Subset.ttf", "zh-hant",
     "NotoSansTC-langs.woff2", "繁體中文"),
)
# 화면에 그리지 않는 JSON-LD 와, 언어 줄 글꼴로 그리는 언어 줄은 뺀다.
_SKIP = re.compile(r'<script type="application/ld\+json">.*?</script>|<nav class="langs".*?</nav>',
                   re.S)


def page_chars(folder: str) -> set[int]:
    """그 언어 쪽들의 글자. 장면 글(스크립트 안의 문자열)도 화면에 그려지므로 _SKIP 을 뺀 파일
    전체를 본다. 늘 쓰는 ASCII 는 모두 넣는다."""
    codes = set(range(0x20, 0x7F))
    for page in sorted((ROOT / "docs" / folder).glob("*.html")):
        text = _SKIP.sub("", page.read_text(encoding="utf-8"))
        codes.update(ord(c) for c in text if ord(c) >= 0xA0)
    return codes


def build(src: Path, out: Path, codes: set[int]) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont

    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]
    options.name_IDs = ["*"]          # 저작권과 OFL 안내(이름 표 0, 13, 14)를 남긴다
    options.name_languages = ["*"]
    options.notdef_outline = True
    options.hinting = False
    font = TTFont(src)
    sub = subset.Subsetter(options)
    sub.populate(unicodes=codes)
    sub.subset(font)
    out.parent.mkdir(parents=True, exist_ok=True)
    font.flavor = "woff2"
    font.save(out)


def main(argv: list[str]) -> int:
    src_dir = Path(argv[1]) if len(argv) > 1 else ROOT / "etc" / "fonts" / "noto"
    app_dir = ROOT / "Resources" / "Font" / "Noto"
    for out_name, original, app_subset, folder, langs_name, label in FONTS:
        src = src_dir / original
        if not src.exists():
            src = app_dir / app_subset
        for out, codes in ((OUT_DIR / out_name, page_chars(folder)),
                           (OUT_DIR / langs_name, {ord(c) for c in label})):
            build(src, out, codes)
            print(f"{out.relative_to(ROOT)}  {len(codes)}자  {out.stat().st_size // 1024}KB  ({src.name})")
    shutil.copyfile(app_dir / "OFL.txt", OUT_DIR / "OFL.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
