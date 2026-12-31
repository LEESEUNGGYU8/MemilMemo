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
    # 첫 장은 전체 모습, 그다음은 소개 페이지와 같은 차례(AI 에이전트, 함께 쓰기, 알림, 메모 쓰기, 바탕화면).
    # 스토어는 열 장까지 받는다. 비슷한 장면은 한 장에 모은다: writing(서식, Excel 표), attach(링크, 동영상, 슬라이드).
    # 이 둘은 기본으로 찍히지 않으므로 capture_screenshots.py 에 --only writing,attach 를 따로 준다.
    "ko": [
        ("hero", "사무실 PC끼리 같이 쓰는 바탕화면 메모",
         "외부 인터넷 접속 없이 내부망 안에서만 동기화됩니다."),
        ("agent", "AI 에이전트로 메모 관리",
         "AI 에이전트에 요청해 메모를 생성하고 수정하며, 알림도 설정할 수 있습니다."),
        ("together", "메모 이력 실시간 확인 및 복원",
         "편집 중인 사용자를 표시하고, 수정 이력에서 원하는 시점으로 복원합니다."),
        ("notice", "공지와 읽음 확인, @이름 알림",
         "원하는 메모를 공지로 지정해 열람 여부를 확인하고, 참여자를 멘션할 수 있습니다."),
        ("reminders", "메모 알림과 체크 해제 예약",
         "메모에 알림을 설정하여, 정해진 시간과 주기에 원하는 사람에게 리마인드가 가능합니다."),
        ("writing", "할 일 목록, 서식, Excel 표",
         "체크박스, 글머리 기호, 글자 색, 형광펜을 지원하며, 복사한 Excel 셀은 표로 추가됩니다."),
        ("widgets", "메모 안의 위젯",
         "다양한 위젯을 메모 안에 생성해 함께 사용할 수 있습니다."),
        ("attach", "파일 첨부와 링크",
         "동영상과 PowerPoint, PDF는 메모 안에서 확인하고, 파일과 폴더는 링크로 바로 열 수 있습니다."),
        ("fold-steps", "메모 접기 및 화면 가장자리 고정",
         "쪽지나 아이콘으로 접고, 화면 끝으로 끌어 탭으로 고정합니다."),
    ],
    "en": [
        ("hero", "Desktop sticky notes shared across office PCs",
         "Syncs only inside your local network. No internet connection needed."),
        ("agent", "Manage notes with an AI agent",
         "Ask an AI agent to create and edit notes or set reminders."),
        ("together", "See who is editing and restore any version",
         "Shows who is editing a note and restores it from the edit history."),
        ("notice", "Notices, read receipts, and @mentions",
         "Make any note a notice to see who has read it, and mention participants."),
        ("reminders", "Reminders and scheduled unchecking",
         "Set a reminder on a note to remind the people you choose at a set time and interval."),
        ("writing", "Checklists, formatting, and Excel tables",
         "Checkboxes, bullets, text colors, and highlighting. Copied Excel cells become a table."),
        ("widgets", "Widgets inside notes",
         "Create a variety of widgets inside a note and use them together."),
        ("attach", "File attachments and links",
         "Play videos and page through PowerPoint and PDF files in a note, or open files and folders from links."),
        ("fold-steps", "Fold notes and dock them to the screen edge",
         "Fold a note into a slip or an icon, or drag it to the edge as a tab."),
    ],
    "ja": [
        ("hero", "オフィスのPC同士で共有するデスクトップメモ",
         "インターネットに接続せず、社内ネットワークの中だけで同期します。"),
        ("agent", "AI エージェントでメモを管理",
         "AI エージェントに頼んで、メモの作成や編集、通知の設定ができます。"),
        ("together", "編集履歴の確認と復元",
         "編集中のユーザーを表示し、編集履歴から好きな時点に復元します。"),
        ("notice", "お知らせ、既読確認、@メンション",
         "好きなメモをお知らせに指定して既読を確認し、参加者をメンションできます。"),
        ("reminders", "メモの通知とチェック解除の予約",
         "メモに通知を設定して、決まった時間と周期で、知らせたい人にリマインドできます。"),
        ("writing", "チェックリスト、書式、Excelの表",
         "チェックボックス、箇条書き、文字色、蛍光ペンに対応し、コピーしたExcelのセルは表になります。"),
        ("widgets", "メモの中のウィジェット",
         "さまざまなウィジェットをメモの中に作成して、みんなで使えます。"),
        ("attach", "ファイルの添付とリンク",
         "動画、PowerPoint、PDFはメモの中で表示でき、ファイルやフォルダーはリンクからすぐに開けます。"),
        ("fold-steps", "メモの折りたたみと画面端への固定",
         "付箋やアイコンに折りたたみ、画面の端にドラッグしてタブとして固定します。"),
    ],
    "zh-Hans": [
        ("hero", "办公室电脑之间共享的桌面便签",
         "无需连接互联网，只在局域网内同步。"),
        ("agent", "用 AI 智能体管理便签",
         "可以让 AI 智能体新建和修改便签，并设置提醒。"),
        ("together", "实时查看编辑状态，恢复历史版本",
         "显示正在编辑的用户，并可从编辑记录恢复到任意时间点。"),
        ("notice", "公告、已读确认与 @提及",
         "可将任意便签设为公告并查看谁已读，还可以 @提及参与者。"),
        ("reminders", "便签提醒与定时取消勾选",
         "为便签设置提醒，按指定的时间和周期提醒指定的人。"),
        ("writing", "待办清单、格式与 Excel 表格",
         "支持复选框、项目符号、文字颜色和荧光笔，复制的 Excel 单元格会粘贴为表格。"),
        ("widgets", "便签中的小组件",
         "可以在便签中创建各种小组件，与大家一起使用。"),
        ("attach", "文件附件与链接",
         "视频、PowerPoint 和 PDF 可在便签中查看，文件和文件夹可通过链接直接打开。"),
        ("fold-steps", "折叠便签并停靠在屏幕边缘",
         "将便签折叠成纸条或图标，或拖到屏幕边缘停靠。"),
    ],
    "zh-Hant": [
        ("hero", "辦公室電腦之間共用的桌面便利貼",
         "不需連上網際網路，只在區域網路內同步。"),
        ("agent", "用 AI 代理管理便利貼",
         "可以請 AI 代理新增和修改便利貼，並設定提醒。"),
        ("together", "即時查看編輯狀態，還原歷史版本",
         "顯示正在編輯的使用者，並可從編輯記錄還原到任何時間點。"),
        ("notice", "公告、已讀確認與 @提及",
         "可將任何便利貼設為公告並查看誰已讀，也能 @提及參與者。"),
        ("reminders", "便利貼提醒與排程取消勾選",
         "為便利貼設定提醒，在指定的時間和週期提醒指定的人。"),
        ("writing", "待辦清單、格式與 Excel 表格",
         "支援核取方塊、項目符號、文字色彩和螢光筆，複製的 Excel 儲存格會貼上為表格。"),
        ("widgets", "便利貼中的小工具",
         "可以在便利貼中建立各種小工具，與大家一起使用。"),
        ("attach", "檔案附件與連結",
         "影片、PowerPoint 和 PDF 可在便利貼中檢視，檔案和資料夾可透過連結直接開啟。"),
        ("fold-steps", "摺疊便利貼並停靠在螢幕邊緣",
         "將便利貼摺疊成紙條或圖示，或拖到螢幕邊緣停靠。"),
    ],
    "es": [
        ("hero", "Notas de escritorio compartidas entre los PC de la oficina",
         "Se sincronizan solo dentro de tu red local, sin conexión a internet."),
        ("agent", "Gestiona las notas con un agente de IA",
         "Pide a un agente de IA que cree y edite notas o ponga recordatorios."),
        ("together", "Mira quién edita y restaura cualquier versión",
         "Muestra quién está editando una nota y la restaura desde el historial de cambios."),
        ("notice", "Anuncios, confirmación de lectura y @menciones",
         "Convierte cualquier nota en un anuncio para ver quién la ha leído y menciona a los participantes."),
        ("reminders", "Recordatorios y desmarcado programado",
         "Pon un recordatorio en una nota para avisar a quien elijas a la hora y con la frecuencia que quieras."),
        ("writing", "Listas de tareas, formato y tablas de Excel",
         "Casillas, viñetas, colores de texto y resaltado. Las celdas copiadas de Excel se convierten en una tabla."),
        ("widgets", "Widgets dentro de las notas",
         "Crea distintos widgets dentro de una nota y úsalos en equipo."),
        ("attach", "Archivos adjuntos y vínculos",
         "Mira vídeos, PowerPoint y PDF dentro de la nota y abre archivos y carpetas desde vínculos."),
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
