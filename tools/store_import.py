"""파트너 센터에서 내보낸 목록 CSV 를 채워 '목록 가져오기'에 올릴 폴더를 만든다.

    python tools/store_import.py etc/store/export/listing-1.2.0.csv etc/store/import-1.3.0 --section 9

글은 etc/store/listing.md 에서, 그림은 etc/store/<언어>/01…10 과 dist/promo 의 대표 그림에서 읽는다.
설명은 스토어에 있는 글을 유지하고 listing.md 에 새로 생긴 '- ' 줄만 제자리에 더한다. 검색어와 로고는 바꾸지 않는다.
"""
import argparse
import csv
import io
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# CSV 의 열 이름 -> (listing.md 의 제목, 그림 폴더)
LANGS = {
    "ko-kr": ("한국어", "ko"),
    "en-us": ("English", "en"),
    "ja-jp": ("日本語", "ja"),
    "zh-hans": ("简体中文", "zh-Hans"),
    "zh-hant": ("繁體中文", "zh-Hant"),
    "es": ("Español", "es"),
}
LIMITS = {"Description": 10000, "ReleaseNotes": 1500, "ShortDescription": 270, "SortTitle": 255}
FEATURES = 20
FEATURE_LIMIT = 200


def read_csv(path):
    return list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8-sig"), newline="")))


def after(text, heading):
    """heading 으로 시작하는 줄의 다음 글."""
    found = re.search(rf"^{heading}.*$", text, re.M)
    if not found:
        raise SystemExit(f"listing.md 에서 찾지 못함: {heading}")
    return text[found.end():]


def fenced(text):
    return re.search(r"```\n(.*?)\n```", text, re.S).group(1).strip()


def texts(section):
    """언어마다 (짧은 설명, 설명의 '- ' 줄, 제품 기능, 정렬 제목, 새로운 기능)."""
    full = (ROOT / "etc/store/listing.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    info = full[full.index("\n## 2. "):full.index("\n## 3. ")]
    news = full[full.index(f"\n## {section}. "):]
    news = news[news.index("### 이 버전의 새로운 기능"):]
    made = {}
    for column, (title, _) in LANGS.items():
        part = re.split(r"\n### ", after(info, f"### {title}"))[0]
        heads = list(re.finditer(r"^\*\*.+?\*\*.*$", part, re.M))
        short = part[heads[1].end():heads[2].start()].strip()
        body = part[heads[2].end():heads[4].start()].strip().split("\n")
        made[column] = {
            "short": short,
            "bullets": [line for line in body if line.startswith("- ")],
            "features": fenced(part[heads[4].end():]).split("\n"),
            "sort": heads[5].group(0).split(": ", 1)[1].strip(),
            "news": fenced(after(news, title)),
        }
    return made


def merged(current, bullets):
    """current 에 없는 bullets 를 그 앞 줄 바로 다음에 더한다."""
    lines = current.split("\n")
    added = []
    for before, bullet in zip([None, *bullets], bullets, strict=False):
        if bullet not in lines:
            lines.insert(lines.index(before) + 1, bullet)
            added.append(bullet)
    return "\n".join(lines), added


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exported", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--section", type=int, required=True, help="listing.md 에서 새로운 기능이 있는 절")
    args = parser.parse_args()

    rows = read_csv(args.exported)
    head = rows[0]
    field = {row[0]: row for row in rows[1:] if row[0]}
    made = texts(args.section)
    if args.out.exists():
        raise SystemExit(f"이미 있는 폴더: {args.out}")

    images = args.out / "images"
    images.mkdir(parents=True)
    hero = "store-hero-1920x1080.png"
    shutil.copy2(ROOT / "dist/promo" / hero, images / hero)

    for column, (_, folder) in LANGS.items():
        at = head.index(column)
        text = made[column]

        def put(name, value, at=at):
            field[name][at] = value

        description, added = merged(field["Description"][at], text["bullets"])
        put("Description", description)
        put("ReleaseNotes", text["news"])
        put("ShortDescription", text["short"])
        put("SortTitle", text["sort"])
        for number in range(1, FEATURES + 1):
            put(f"Feature{number}", text["features"][number - 1] if number <= len(text["features"]) else "")
        shots = sorted((ROOT / "etc/store" / folder).glob("[01][0-9]-*.png"))
        (images / folder).mkdir()
        for number, shot in enumerate(shots, 1):
            shutil.copy2(shot, images / folder / shot.name)
            put(f"DesktopScreenshot{number}", f"{args.out.name}/images/{folder}/{shot.name}")
        put("PromoImage1920x1080", f"{args.out.name}/images/{hero}")

        for name, limit in LIMITS.items():
            if not 0 < len(field[name][at]) <= limit:
                raise SystemExit(f"{column} {name}: {len(field[name][at])}자")
        if any(len(line) > FEATURE_LIMIT for line in text["features"]) or len(text["features"]) > FEATURES:
            raise SystemExit(f"{column}: 제품 기능이 한도를 넘음")
        print(column, "그림", len(shots), "기능", len(text["features"]), "설명에 더한 줄", len(added))

    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\r\n").writerows(rows)
    (args.out / "listing.csv").write_bytes(b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"))


if __name__ == "__main__":
    main()
