"""Microsoft Store 등록 화면에 올릴 스크린샷과 아이콘을 만든다.

    python tools/capture_screenshots.py --set readme --lang ko --out etc/shots/store-ko
    python tools/store_shots.py --lang ko --source etc/shots/store-ko --out etc/store/ko

스토어는 PNG, 1366x768 이상의 그림을 받는다(데스크톱용 10장까지). 소개 페이지용
장면(capture_screenshots.py 의 readme 묶음)을 1920x1080 바탕에 제목과 함께 올린다.
실제 화면은 찍지 않는다.

``--icon`` 을 주면 아이콘도 함께 만든다: 300x300(1:1 앱 타일 아이콘 칸)과
1080x1080, 2160x2160(1:1 박스 아트 칸. 둘 중 하나만 올린다)."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
)

from app import config  # noqa: E402
from app.ui import theme  # noqa: E402

WIDTH, HEIGHT = 1920, 1080
INK, INK_SOFT = "#1F2937", "#4B5563"
BG_TOP, BG_BOTTOM = "#FBFAF6", "#F1EDE0"
# 장면이 들어갈 자리와, 흐려지지 않게 키우는 한도.
AREA = QRectF(100, 262, WIDTH - 200, 740)
MAX_SCALE = 1.3

# (장면 파일, 제목, 한 줄 설명). 글은 소개 페이지의 것과 같다.
SCENES = {
    # 첫 장은 전체 모습, 그다음은 소개 페이지와 같은 차례(함께 쓰기, 알림, 메모 쓰기, 바탕화면).
    "ko": [
        ("hero", "사무실 PC끼리 같이 쓰는 바탕화면 메모",
         "외부 인터넷 접속 없이 내부망 안에서만 동기화됩니다."),
        ("together", "메모 이력 실시간 확인 및 복원",
         "편집 중인 사용자를 표시하고, 수정 이력에서 원하는 시점으로 복원합니다."),
        ("notice", "공지와 읽음 확인, @이름 알림",
         "원하는 메모를 공지로 지정해 열람 여부를 확인하고, 참여자를 멘션할 수 있습니다."),
        ("reminders", "메모 알림과 체크 해제 예약",
         "메모에 알림을 설정하여, 정해진 시간과 주기에 원하는 사람에게 리마인드가 가능합니다."),
        ("editing", "할 일 목록과 서식",
         "체크박스, 글머리 기호, 글자 색, 형광펜, 이미지, 표를 지원합니다."),
        ("sheet", "Excel 셀을 표로 추가",
         "셀 범위를 복사해 메모에 붙여넣으면 병합과 정렬, 굵은 글씨까지 유지됩니다."),
        ("widgets", "메모 안의 위젯",
         "다양한 위젯을 메모 안에 생성해 함께 사용할 수 있습니다."),
        ("media", "동영상과 슬라이드",
         "동영상은 메모 안에서 재생하고, PowerPoint와 PDF는 한 쪽씩 넘겨 확인합니다."),
        ("links", "파일과 폴더 바로 가기 링크",
         "공유 폴더의 파일과 폴더를 링크로 추가하고, 종류별 아이콘으로 구분합니다."),
        ("fold-steps", "메모 접기 및 화면 가장자리 고정",
         "쪽지나 아이콘으로 접고, 화면 끝으로 끌어 탭으로 고정합니다."),
    ],
    "en": [
        ("hero", "Desktop sticky notes shared across office PCs",
         "Syncs only inside your local network. No internet connection needed."),
        ("together", "See who is editing and restore any version",
         "Shows who is editing a note and restores it from the edit history."),
        ("notice", "Notices, read receipts, and @mentions",
         "Make any note a notice to see who has read it, and mention participants."),
        ("reminders", "Reminders and scheduled unchecking",
         "Set a reminder on a note to remind the people you choose at a set time and interval."),
        ("editing", "Checklists and formatting",
         "Checkboxes, bullets, text colors, highlighting, images, and tables."),
        ("sheet", "Excel cells as a table",
         "Paste copied cells into a note and they become a table, with merged cells, alignment, and bold text kept."),
        ("widgets", "Widgets inside notes",
         "Create a variety of widgets inside a note and use them together."),
        ("media", "Videos and slides",
         "Play videos inside a note, and page through PowerPoint and PDF files."),
        ("links", "Links to files and folders",
         "Add links to files and folders on shared drives, each with its own icon."),
        ("fold-steps", "Fold notes and dock them to the screen edge",
         "Fold a note into a slip or an icon, or drag it to the edge as a tab."),
    ],
    "ja": [
        ("hero", "オフィスのPC同士で共有するデスクトップメモ",
         "インターネットに接続せず、社内ネットワークの中だけで同期します。"),
        ("together", "編集履歴の確認と復元",
         "編集中のユーザーを表示し、編集履歴から好きな時点に復元します。"),
        ("notice", "お知らせ、既読確認、@メンション",
         "好きなメモをお知らせに指定して既読を確認し、参加者をメンションできます。"),
        ("reminders", "メモの通知とチェック解除の予約",
         "メモに通知を設定して、決まった時間と周期で、知らせたい人にリマインドできます。"),
        ("editing", "チェックリストと書式",
         "チェックボックス、箇条書き、文字色、蛍光ペン、画像、表に対応します。"),
        ("sheet", "Excelのセルを表として貼り付け",
         "コピーしたセル範囲をメモに貼り付けると、結合、配置、太字を保ったまま表になります。"),
        ("widgets", "メモの中のウィジェット",
         "さまざまなウィジェットをメモの中に作成して、みんなで使えます。"),
        ("media", "動画とスライド",
         "動画はメモの中で再生でき、PowerPointとPDFは1ページずつめくって表示できます。"),
        ("links", "ファイルとフォルダーへのリンク",
         "共有フォルダーのファイルとフォルダーをリンクで追加し、種類別のアイコンで区別します。"),
        ("fold-steps", "メモの折りたたみと画面端への固定",
         "付箋やアイコンに折りたたみ、画面の端にドラッグしてタブとして固定します。"),
    ],
    "zh-Hans": [
        ("hero", "办公室电脑之间共享的桌面便签",
         "无需连接互联网，只在局域网内同步。"),
        ("together", "实时查看编辑状态，恢复历史版本",
         "显示正在编辑的用户，并可从编辑记录恢复到任意时间点。"),
        ("notice", "公告、已读确认与 @提及",
         "可将任意便签设为公告并查看谁已读，还可以 @提及参与者。"),
        ("reminders", "便签提醒与定时取消勾选",
         "为便签设置提醒，按指定的时间和周期提醒指定的人。"),
        ("editing", "待办清单与格式",
         "支持复选框、项目符号、文字颜色、荧光笔、图片和表格。"),
        ("sheet", "将 Excel 单元格粘贴为表格",
         "把复制的单元格区域粘贴到便签，即可成为表格，并保留合并、对齐和粗体。"),
        ("widgets", "便签中的小组件",
         "可以在便签中创建各种小组件，与大家一起使用。"),
        ("media", "视频与幻灯片",
         "在便签中播放视频，并逐页翻阅 PowerPoint 和 PDF。"),
        ("links", "文件和文件夹快捷链接",
         "以链接形式添加共享文件夹中的文件和文件夹，并按类型显示不同图标。"),
        ("fold-steps", "折叠便签并停靠在屏幕边缘",
         "将便签折叠成纸条或图标，或拖到屏幕边缘停靠。"),
    ],
    "zh-Hant": [
        ("hero", "辦公室電腦之間共用的桌面便利貼",
         "不需連上網際網路，只在區域網路內同步。"),
        ("together", "即時查看編輯狀態，還原歷史版本",
         "顯示正在編輯的使用者，並可從編輯記錄還原到任何時間點。"),
        ("notice", "公告、已讀確認與 @提及",
         "可將任何便利貼設為公告並查看誰已讀，也能 @提及參與者。"),
        ("reminders", "便利貼提醒與排程取消勾選",
         "為便利貼設定提醒，在指定的時間和週期提醒指定的人。"),
        ("editing", "待辦清單與格式",
         "支援核取方塊、項目符號、文字色彩、螢光筆、圖片和表格。"),
        ("sheet", "將 Excel 儲存格貼上為表格",
         "把複製的儲存格範圍貼到便利貼，就會成為表格，並保留合併、對齊和粗體。"),
        ("widgets", "便利貼中的小工具",
         "可以在便利貼中建立各種小工具，與大家一起使用。"),
        ("media", "影片與投影片",
         "在便利貼中播放影片，並逐頁翻閱 PowerPoint 和 PDF。"),
        ("links", "檔案與資料夾捷徑連結",
         "以連結方式加入共用資料夾中的檔案和資料夾，並依類型顯示不同圖示。"),
        ("fold-steps", "摺疊便利貼並停靠在螢幕邊緣",
         "將便利貼摺疊成紙條或圖示，或拖到螢幕邊緣停靠。"),
    ],
    "es": [
        ("hero", "Notas de escritorio compartidas entre los PC de la oficina",
         "Se sincronizan solo dentro de tu red local, sin conexión a internet."),
        ("together", "Mira quién edita y restaura cualquier versión",
         "Muestra quién está editando una nota y la restaura desde el historial de cambios."),
        ("notice", "Anuncios, confirmación de lectura y @menciones",
         "Convierte cualquier nota en un anuncio para ver quién la ha leído y menciona a los participantes."),
        ("reminders", "Recordatorios y desmarcado programado",
         "Pon un recordatorio en una nota para avisar a quien elijas a la hora y con la frecuencia que quieras."),
        ("editing", "Listas de tareas y formato",
         "Casillas, viñetas, colores de texto, resaltado, imágenes y tablas."),
        ("sheet", "Celdas de Excel como tabla",
         "Pega celdas copiadas en una nota y obtén una tabla que conserva las celdas combinadas, la alineación y la negrita."),
        ("widgets", "Widgets dentro de las notas",
         "Crea distintos widgets dentro de una nota y úsalos en equipo."),
        ("media", "Vídeos y diapositivas",
         "Reproduce vídeos dentro de una nota y pasa las páginas de archivos de PowerPoint y PDF."),
        ("links", "Vínculos a archivos y carpetas",
         "Añade vínculos a archivos y carpetas compartidos, cada uno con su propio icono."),
        ("fold-steps", "Pliega notas y acóplalas al borde de la pantalla",
         "Pliega una nota en una pestaña o un icono, o arrástrala al borde de la pantalla."),
    ],
}


def _font(family: str, px: int, weight: QFont.Weight) -> QFont:
    f = QFont(family) if family else QFont()
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


# 검색 결과의 카드에는 첫 장만 폭 300픽셀쯤으로 보인다(2026-12-16 웹 스토어에서 확인).
# 그 크기에서도 읽히게 첫 장의 제목은 폭이 허락하는 만큼 키운다.
COVER_PX, COVER_WRAP_BELOW = 96, 78


def cover_title(title: str, family: str) -> tuple[int, list[str]]:
    """첫 장 제목의 글자 크기와 줄. 한 줄로는 작아지는 긴 제목은 두 줄로 나눈다."""
    def fits(lines: list[str]) -> int:
        px = COVER_PX
        while px > 40 and max(_title_width(t, family, px) for t in lines) > WIDTH - 150:
            px -= 1
        return px

    one = fits([title])
    words = title.split(" ")
    if one >= COVER_WRAP_BELOW or len(words) < 2:
        return one, [title]
    cuts = [[" ".join(words[:i]), " ".join(words[i:])] for i in range(1, len(words))]
    best = min(cuts, key=lambda c: abs(_title_width(c[0], family, 80) - _title_width(c[1], family, 80)))
    return min(fits(best), 84), best


def _title_font(family: str, px: int) -> QFont:
    f = _font(family, px, QFont.ExtraBold)
    f.setLetterSpacing(QFont.AbsoluteSpacing, -1.6 * px / 60)
    return f


def _title_width(text: str, family: str, px: int) -> float:
    return QFontMetricsF(_title_font(family, px)).horizontalAdvance(text)


def compose(scene: QImage, title: str, body: str, family: str, cover: bool = False) -> QImage:
    out = QImage(WIDTH, HEIGHT, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setRenderHint(QPainter.TextAntialiasing)
    grad = QLinearGradient(0, 0, 0, HEIGHT)
    grad.setColorAt(0.0, QColor(BG_TOP))
    grad.setColorAt(1.0, QColor(BG_BOTTOM))
    p.fillRect(0, 0, WIDTH, HEIGHT, grad)

    p.setPen(QColor(INK))
    area, px, lines, top, body_px = AREA, 60, [title], 70, 28
    if cover:
        px, lines = cover_title(title, family)
        top, body_px = 50, 36
    p.setFont(_title_font(family, px))
    for line in lines:
        p.drawText(QRectF(40, top, WIDTH - 80, px * 1.4), Qt.AlignCenter, line)
        top += px * (1.4 if line is lines[-1] else 1.16)
    p.setPen(QColor(INK_SOFT))
    p.setFont(_font(family, body_px, QFont.Medium))
    p.drawText(QRectF(80, top + 10, WIDTH - 160, body_px * 1.64), Qt.AlignCenter, body)
    if cover:
        top += 10 + body_px * 1.64 + 34
        area = QRectF(AREA.x(), top, AREA.width(), HEIGHT - 50 - top)

    scale = min(area.width() / scene.width(), area.height() / scene.height(),
                MAX_SCALE)
    w, h = scene.width() * scale, scene.height() * scale
    x = area.center().x() - w / 2.0
    y = area.center().y() - h / 2.0
    radius = 18.0
    p.setPen(Qt.NoPen)
    for i in range(1, 19):
        p.setBrush(QColor(31, 41, 55, 4))
        grow = i * 1.3
        p.drawRoundedRect(QRectF(x - grow, y - grow + 12, w + 2 * grow,
                                 h + 2 * grow), radius + grow, radius + grow)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(x, y, w, h), radius, radius)
    p.setClipPath(shape)
    p.drawImage(QRectF(x, y, w, h), scene)
    p.setClipping(False)
    p.end()
    return out


def write_icon(path: Path, side: int = 300) -> None:
    source = QImage(str(config.ICON_PATH))
    if source.isNull():
        raise SystemExit(f"아이콘을 읽지 못했습니다: {config.ICON_PATH}")
    source.scaled(side, side, Qt.KeepAspectRatio,
                  Qt.SmoothTransformation).save(str(path), "PNG")


# 스토어의 1:1 박스 아트 칸이 받는 크기.
BOX_ART_SIDES = (1080, 2160)


def write_box_art(folder: Path) -> list[Path]:
    """1:1 박스 아트. 아이콘 그림(1024)보다 크므로 늘리지 않고 벡터에서 바로 그린다."""
    import make_icon                    # tools/make_icon.py (이 파일과 같은 폴더)

    written = []
    for side in BOX_ART_SIDES:
        path = folder / f"icon-{side}.png"
        if not make_icon.frame(side).save(str(path), "PNG"):
            raise SystemExit(f"쓰지 못했습니다: {path}")
        written.append(path)
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lang", default="ko", choices=sorted(SCENES))
    ap.add_argument("--source", required=True,
                    help="capture_screenshots.py --set readme 로 찍은 폴더")
    ap.add_argument("--out", required=True)
    ap.add_argument("--icon", action="store_true",
                    help="앱 아이콘(300)과 박스 아트(1080, 2160)도 만든다")
    args = ap.parse_args()

    app = QGuiApplication.instance() or QGuiApplication([])
    family = theme.load_application_fonts(args.lang)
    source, out = Path(args.source), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # 차례가 바뀌면 옛 번호의 그림이 남는다(예: 02-together). 이번에 쓰지 않는
    # 'NN-이름.png' 는 지운다. 아이콘(icon-*.png)은 건드리지 않는다.
    wanted = {f"{i:02d}-{name}.png"
              for i, (name, _t, _b) in enumerate(SCENES[args.lang], start=1)}
    for old in out.glob("[0-9][0-9]-*.png"):
        if old.name not in wanted:
            old.unlink()
            print(f"지움  {old}")
    for i, (name, title, body) in enumerate(SCENES[args.lang], start=1):
        scene = QImage(str(source / f"{name}.png"))
        if scene.isNull():
            raise SystemExit(f"장면이 없습니다: {source / (name + '.png')}")
        path = out / f"{i:02d}-{name}.png"
        if not compose(scene, title, body, family, cover=i == 1).save(str(path), "PNG"):
            raise SystemExit(f"쓰지 못했습니다: {path}")
        print(f"{path}  {WIDTH}x{HEIGHT}  {path.stat().st_size:,} bytes")
    if args.icon:
        icon = out / "icon-300.png"
        write_icon(icon)
        print(icon)
        for path in write_box_art(out):
            print(path)
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
