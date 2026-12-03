"""중국어 화면용 글꼴(Noto Sans SC, TC)을 앱에 넣을 크기로 줄인다.

원본은 Google Fonts 저장소의 가변 글꼴이다(SIL OFL 1.1, 예약 이름은 'Source' 뿐이라
줄인 글꼴도 'Noto Sans SC/TC' 이름을 그대로 쓴다).
  https://github.com/google/fonts/tree/main/ofl/notosanssc  NotoSansSC[wght].ttf
  https://github.com/google/fonts/tree/main/ofl/notosanstc  NotoSansTC[wght].ttf
  2026-12-02 에 받음. 판 2.004. 원본은 저장소에 올리지 않고 etc/fonts/noto 에 둔다.

왜 줄이는가
  Windows 의 Qt 는 가변 글꼴을 등록할 때 이름 붙은 굵기(Thin~Black 9개)마다 글꼴을 따로
  읽어, 등록만으로 파일 크기의 약 10배가 든다(원본 SC 186MB, TC 121MB). 그래서
  1) 앱이 쓰는 굵기 400, 500, 600, 700, 800 의 이름만 남긴다. 그림은 화소 하나 다르지
     않다(굵기 축은 그대로다).
  2) 한자는 그 글자체의 표준 문자 집합만 남긴다. 간체는 GB 2312(6,763자), 번체는
     Big5(13,053자). 없는 글자는 시스템의 Microsoft YaHei UI, JhengHei UI 로 그린다.
  3) 앱의 중국어 문구에 쓴 글자는 집합 밖이라도 넣는다.

쓰는 법
  python tools/make_cjk_fonts.py            # etc/fonts/noto 의 원본으로 만든다
  python tools/make_cjk_fonts.py SRC_DIR

fontTools 가 필요하다(개발할 때만. 앱은 쓰지 않는다)."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "Resources" / "Font" / "Noto"
WEIGHTS = (400.0, 500.0, 600.0, 700.0, 800.0)

# 한자 말고 늘 넣는 글자: 라틴과 그 확장, 구두점, 기호, 원 숫자, 도형, CJK 기호와 구두점,
# 가나, 반각과 전각.
_BASE_RANGES = (
    (0x20, 0x7E), (0xA0, 0x17F), (0x2000, 0x206F), (0x20A0, 0x20BF), (0x2100, 0x214F),
    (0x2190, 0x21FF), (0x2200, 0x22FF), (0x2460, 0x24FF), (0x2500, 0x257F), (0x25A0, 0x25FF),
    (0x2600, 0x26FF), (0x3000, 0x303F), (0x3040, 0x30FF), (0xFE30, 0xFE4F), (0xFF00, 0xFFEF),
)

# (출력 파일, 원본 파일, 문자 집합 이름, 앱 언어 코드)
FONTS = (
    ("NotoSansSC-Subset.ttf", "NotoSansSC[wght].ttf", "gb2312", "zh_hans"),
    ("NotoSansTC-Subset.ttf", "NotoSansTC[wght].ttf", "big5", "zh_hant"),
)


def _is_hanzi(code: int) -> bool:
    return 0x3400 <= code <= 0x9FFF or 0xF900 <= code <= 0xFAFF


def gb2312_hanzi() -> set[int]:
    """GB 2312 의 한자 6,763자(16~87 구)."""
    out = set()
    for hi in range(0xB0, 0xF8):
        for lo in range(0xA1, 0xFF):
            try:
                ch = bytes((hi, lo)).decode("gb2312")
            except UnicodeDecodeError:
                continue
            if len(ch) == 1 and _is_hanzi(ord(ch)):
                out.add(ord(ch))
    return out


def big5_hanzi() -> set[int]:
    """Big5 의 상용자와 차상용자 13,053자."""
    out = set()
    for hi in range(0xA4, 0xFA):
        for lo in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            try:
                ch = bytes((hi, lo)).decode("big5")
            except UnicodeDecodeError:
                continue
            if len(ch) == 1 and _is_hanzi(ord(ch)):
                out.add(ord(ch))
    return out


def app_text_chars(module: str) -> set[int]:
    """앱 문구 사전(``app.locales.<module>``)에 쓴 글자. 아직 없으면 빈 집합."""
    sys.path.insert(0, str(ROOT))
    try:
        table = importlib.import_module(f"app.locales.{module}").STRINGS
    except (ImportError, AttributeError):
        return set()
    finally:
        sys.path.pop(0)
    return {ord(ch) for text in table.values() for ch in str(text)}


def base_chars() -> set[int]:
    out: set[int] = set()
    for lo, hi in _BASE_RANGES:
        out.update(range(lo, hi + 1))
    return out


def make(src: Path, out: Path, chars: set[int]) -> tuple[int, int]:
    from fontTools import subset
    from fontTools.ttLib import TTFont

    font = TTFont(src)
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.glyph_names = False
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=sorted(chars))
    sub.subset(font)
    font["fvar"].instances = [i for i in font["fvar"].instances
                              if i.coordinates.get("wght") in WEIGHTS]
    out.parent.mkdir(parents=True, exist_ok=True)
    font.save(out)
    return len(font.getBestCmap()), out.stat().st_size


def main(argv: list[str]) -> int:
    src_dir = Path(argv[0]) if argv else ROOT / "etc" / "fonts" / "noto"
    sets = {"gb2312": gb2312_hanzi(), "big5": big5_hanzi()}
    for out_name, src_name, charset, module in FONTS:
        src = src_dir / src_name
        if not src.exists():
            print(f"원본이 없습니다: {src}")
            return 1
        chars = base_chars() | sets[charset] | app_text_chars(module)
        mapped, size = make(src, OUT_DIR / out_name, chars)
        print(f"{out_name}: 글자 {mapped:,}개, {size / 2**20:.1f}MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
