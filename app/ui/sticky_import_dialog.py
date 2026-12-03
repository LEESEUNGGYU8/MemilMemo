"""스티커 메모에서 인계하는 창과, 읽은 메모를 메밀메모 저장 형식으로 바꾸는 부분.

찾은 곳(이 사용자의 스티커 메모 폴더, 옛 Windows 의 SNT, Windows.old)을 고르거나 파일을
골라(끌어다 놓아도 된다) 메모 목록을 보고, 고른 메모를 새 메모로 만든다. 가져오는 일은
부르는 쪽(main_window)이 끊긴 동안 쓴 메모를 올리는 길(``_recreate_queue``)로 한다.
어떻게 가져올지(지운 메모 찾기, 나만 보기, 새 폴더, 자리)는 설정의 '인계'에서 정한다.

저장 형식은 ``StickyNote._marker_save_html`` 과 같다: 글머리는 줄 앞의 마커 그림과 빈칸
둘, 번호는 이름 붙은 앵커의 'N.' 과 빈칸 하나, 단계는 블록의 들여쓰기 값. 그래서 메모를
열면 보통 메모처럼 목록으로 바뀐다. 그림은 스티커 메모처럼 메모 위쪽에 둔다."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QFont, QGuiApplication, QImage, QTextBlockFormat, QTextCharFormat, QTextCursor,
    QTextDocument, QTextImageFormat,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import config, i18n
from ..datetime_fmt import fmt_relative
from ..sticky_import import (
    KIND_PLUM, ImportedNote, ReadResult, Source, candidates, read_source, source_for_file,
)
from ..sticky_import import model as sm
from ..sticky_import.monitors import interface_name, same_device
from . import confirm, window_frame
from .icons import color_swatch_icon
from .pick_list import PREVIEW_QSS, PickList
from .rich_text import (
    CHECKBOX_HEIGHT, CHECKBOX_WIDTH, MARKER_CIRCLE, NUMBER_ANCHOR, bytes_to_data_url,
    image_to_data_url, marker_url_for_code,
)
from .theme import RoundedScrollBar, check_qss, refresh_style

MIN_FONT_PT, MAX_FONT_PT = 6, 96
MAX_NOTE_SIDE = 1600

_ALIGN = {sm.ALIGN_CENTER: Qt.AlignHCenter, sm.ALIGN_RIGHT: Qt.AlignRight | Qt.AlignAbsolute,
          sm.ALIGN_JUSTIFY: Qt.AlignJustify}


# ── 저장 형식으로 ──

def _image_url(image: sm.Image) -> str:
    raw = image.data
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        # 움직이는 그림은 바이트 그대로 둔다(메모가 첫 장면만 그리지 않게).
        return bytes_to_data_url(raw, "gif")
    img = QImage()
    if not img.loadFromData(raw):
        return ""
    return image_to_data_url(img)


def note_html(note: ImportedNote, default_pt: int) -> str:
    """메밀메모가 저장하는 꼴의 HTML."""
    doc = QTextDocument()
    font = QFont(QGuiApplication.font())
    font.setPointSize(int(default_pt))
    doc.setDefaultFont(font)
    cur = QTextCursor(doc)
    first = True

    def block(fmt: QTextBlockFormat) -> None:
        nonlocal first
        if first:
            cur.setBlockFormat(fmt)
            first = False
        else:
            cur.insertBlock(fmt, QTextCharFormat())

    for image in note.images:
        url = _image_url(image)
        if not url:
            continue
        block(QTextBlockFormat())
        fmt = QTextImageFormat()
        fmt.setName(url)
        cur.insertImage(fmt)

    counters = [0] * (sm.MAX_LEVEL + 1)
    for para in note.paragraphs:
        bf = QTextBlockFormat()
        if para.align in _ALIGN:
            bf.setAlignment(_ALIGN[para.align])
        level = max(0, min(sm.MAX_LEVEL, para.level))
        if para.list_kind:
            bf.setIndent(level)
        block(bf)
        plain = QTextCharFormat()
        if para.list_kind == sm.LIST_NUMBER:
            counters[level] += 1
            for deeper in range(level + 1, len(counters)):
                counters[deeper] = 0
            label = QTextCharFormat()
            label.setAnchor(True)
            label.setAnchorNames([NUMBER_ANCHOR])
            label.setFontUnderline(False)
            cur.insertText(f"{counters[level]}.", label)
            cur.insertText(" ", plain)
        elif para.list_kind == sm.LIST_BULLET:
            for deeper in range(level, len(counters)):
                counters[deeper] = 0
            marker = QTextImageFormat()
            marker.setName(marker_url_for_code(MARKER_CIRCLE) or "")
            marker.setWidth(float(CHECKBOX_WIDTH))
            marker.setHeight(float(CHECKBOX_HEIGHT))
            marker.setVerticalAlignment(QTextCharFormat.AlignMiddle)
            cur.insertImage(marker)
            cur.insertText("  ", plain)
        else:
            counters = [0] * (sm.MAX_LEVEL + 1)
        for run in para.runs:
            cf = QTextCharFormat()
            if run.bold:
                cf.setFontWeight(QFont.Bold)
            if run.italic:
                cf.setFontItalic(True)
            if run.underline:
                cf.setFontUnderline(True)
            if run.strike:
                cf.setFontStrikeOut(True)
            if run.size != 1.0:
                cf.setFontPointSize(float(max(MIN_FONT_PT, min(MAX_FONT_PT, round(default_pt * run.size)))))
            if run.valign == "super":
                cf.setVerticalAlignment(QTextCharFormat.AlignSuperScript)
            elif run.valign == "sub":
                cf.setVerticalAlignment(QTextCharFormat.AlignSubScript)
            cur.insertText(run.text.replace("\n", " "), cf)
    return doc.toHtml()


def note_size(note: ImportedNote) -> tuple[int, int]:
    if not note.size:
        return config.DEFAULT_NOTE_WIDTH, config.DEFAULT_NOTE_HEIGHT
    w, h = note.size
    return (max(config.MIN_NOTE_WIDTH, min(MAX_NOTE_SIDE, int(w))),
            max(config.MIN_NOTE_HEIGHT, min(MAX_NOTE_SIDE, int(h))))


def note_position(note: ImportedNote, size: tuple[int, int]) -> QPoint | None:
    """스티커 메모에서 있던 자리(화면 좌표). 그 자리가 화면 밖이면 가장 가까운 화면
    안으로 들인다. 자리를 모르면 None."""
    if note.pos is None:
        return None
    x, y = note.pos
    screens = QGuiApplication.screens()
    if note.monitor:
        # plum 은 모니터의 왼쪽 위 기준이다. 그 모니터를 못 찾으면 주 모니터 기준.
        base = next((s for s in screens if same_device(interface_name(s.name()), note.monitor)),
                    QGuiApplication.primaryScreen())
        if base is not None:
            origin = base.geometry().topLeft()
            x, y = x + origin.x(), y + origin.y()
    rect = QRect(QPoint(x, y), QSize(*size))
    home = next((s for s in screens if s.availableGeometry().intersects(rect)),
                QGuiApplication.primaryScreen())
    if home is None:
        return QPoint(x, y)
    area = home.availableGeometry()
    x = max(area.left(), min(x, area.right() - min(size[0], area.width()) + 1))
    y = max(area.top(), min(y, area.bottom() - min(size[1], area.height()) + 1))
    return QPoint(x, y)


def preview_text(note: ImportedNote) -> str:
    """오른쪽 미리 보기: 글머리와 번호를 글자로."""
    lines = []
    counters = [0] * (sm.MAX_LEVEL + 1)
    for para in note.paragraphs:
        lead = ""
        level = max(0, min(sm.MAX_LEVEL, para.level))
        if para.list_kind == sm.LIST_NUMBER:
            counters[level] += 1
            lead = "    " * level + f"{counters[level]}. "
        elif para.list_kind == sm.LIST_BULLET:
            lead = "    " * level + "• "
        else:
            counters = [0] * (sm.MAX_LEVEL + 1)
        lines.append(lead + para.text.replace(" ", "\n"))
    text = "\n".join(lines).strip()
    extra = []
    if note.images:
        extra.append(i18n.t("copies.images", count=len(note.images)))
    when = note.modified or note.created
    if when is not None:
        extra.append(i18n.t("sticky.edited", when=fmt_relative(int(when.timestamp() * 1000))))
    if note.partial:
        extra.append(i18n.t("sticky.partial"))
    if extra:
        text = (text + "\n\n" if text else "") + "\n".join(extra)
    return text


# ── 창 ──

def _source_label(src: Source, picked: bool = False) -> str:
    """고를 곳의 이름. 어느 판(Windows 10, 11 의 plum, Windows 7 의 SNT)인지 늘 드러낸다."""
    path = str(src.path).lower()
    version = i18n.t("sticky.source_plum" if src.kind == KIND_PLUM else "sticky.source_snt")
    if picked:
        name = "plum.sqlite" if src.kind == KIND_PLUM else src.path.name
        return i18n.t("sticky.source_picked", file=name, name=version)
    if "\\windows.old\\" in path:
        return i18n.t("sticky.source_old_windows", name=version)
    if src.kind != KIND_PLUM and path.endswith("thresholdnotes.snt"):
        return i18n.t("sticky.source_plum_legacy")
    return version


OPTION_KEYS = ("recover", "private", "folder", "place")
DEFAULT_OPTIONS = {"recover": False, "private": True, "folder": True, "place": True}


class StickyImportDialog(QDialog):
    importRequested = Signal(list, dict)   # 가져올 메모들, {"private", "folder", "place"}

    def __init__(self, *, imported: set[str] | None = None, options: dict | None = None,
                 sources: list[Source] | None = None, parent: QWidget | None = None):
        """``imported`` 는 전에 가져온 메모의 열쇠들(목록 아래에 따로, 고르지 않은 채 둔다).
        ``options`` 는 설정의 '인계'에서 고른 것(``OPTION_KEYS``). ``recover`` 이면 지운
        메모도 찾아 목록에 따로 묶는다."""
        super().__init__(parent)
        merged = dict(DEFAULT_OPTIONS)
        merged.update({k: bool(v) for k, v in (options or {}).items() if k in OPTION_KEYS})
        self._options = merged
        self.setWindowTitle(i18n.t("sticky.window_title"))
        self.resize(680, 520)
        self.setMinimumSize(540, 400)
        self.setAcceptDrops(True)
        self._imported = set(imported or ())
        self._sources: list[Source] = list(candidates() if sources is None else sources)
        self._picked: list[Source] = []
        self._result: ReadResult | None = None
        self._rows: list[ImportedNote | None] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._pick = QComboBox()
        self._pick.setAccessibleName(i18n.t("sticky.window_title"))
        top.addWidget(self._pick, 1)
        self._file_btn = QPushButton(i18n.t("restore.btn_file"))
        self._file_btn.setProperty("secondary", True)
        refresh_style(self._file_btn)
        self._file_btn.setCursor(Qt.PointingHandCursor)
        self._file_btn.setAutoDefault(False)
        self._file_btn.clicked.connect(self._pick_file)
        top.addWidget(self._file_btn)
        root.addLayout(top)

        # 체크 상자는 운영체제의 강조색이 아니라 앱의 모양으로(목록 줄의 체크도).
        self.setStyleSheet(check_qss())

        # 목록 판과 미리 보기 판은 같은 높이로 나란히 둔다(DESIGN.md '목록 판').
        body = QHBoxLayout()
        body.setSpacing(10)
        self._list = PickList()
        self._list.setAccessibleName(i18n.t("sticky.list_name"))
        self._list.setMinimumWidth(240)
        self._list.currentRowChanged.connect(self._show_note)
        self._list.itemChanged.connect(lambda _item: self._refresh_button())
        body.addWidget(self._list, 5)
        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setAccessibleName(i18n.t("copies.preview_name"))
        self._preview.setVerticalScrollBar(RoundedScrollBar())
        self._preview.setStyleSheet(PREVIEW_QSS)
        body.addWidget(self._preview, 6)
        root.addLayout(body, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addStretch(1)
        self._import_btn = QPushButton(i18n.t("copies.btn_import_none"))
        self._import_btn.setCursor(Qt.PointingHandCursor)
        self._import_btn.setMinimumWidth(130)
        self._import_btn.clicked.connect(self._import)
        bottom.addWidget(self._import_btn)
        close = QPushButton(i18n.t("sessions.btn_close"))
        close.setProperty("secondary", True)
        refresh_style(close)
        close.setCursor(Qt.PointingHandCursor)
        close.setMinimumWidth(96)
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        root.addLayout(bottom)

        self._pick.currentIndexChanged.connect(lambda _i: self._load())
        self._fill_pick()
        window_frame.install(self, window_frame.DIALOG)

    # ── 고를 곳 ──

    def _all_sources(self) -> list[Source]:
        return self._picked + self._sources

    def _fill_pick(self, select: Source | None = None) -> None:
        pick = self._pick
        pick.blockSignals(True)
        pick.clear()
        for src in self._all_sources():
            label = _source_label(src, picked=src in self._picked)
            pick.addItem(label)
            pick.setItemData(pick.count() - 1, str(src.path), Qt.ToolTipRole)
        empty = not self._all_sources()
        pick.setEnabled(not empty)
        if empty:
            pick.addItem(i18n.t("sticky.empty"))
        index = self._all_sources().index(select) if select in self._all_sources() else 0
        pick.setCurrentIndex(index)
        pick.blockSignals(False)
        self._load()

    def _current_source(self) -> Source | None:
        sources = self._all_sources()
        index = self._pick.currentIndex()
        return sources[index] if 0 <= index < len(sources) else None

    def add_file(self, path: str | Path) -> bool:
        """고르거나 끌어다 놓은 파일을 넣고 고른다. 스티커 메모 파일이 아니면 알린다."""
        src = source_for_file(Path(path))
        if src is None:
            confirm.notify(self, i18n.t("sticky.window_title"), i18n.t("sticky.err_not_sticky"),
                           icon=QMessageBox.Warning)
            return False
        known = next((s for s in self._all_sources() if s.kind == src.kind and s.path == src.path), None)
        if known is None:
            self._picked.insert(0, src)
            known = src
        self._fill_pick(known)
        return True

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, i18n.t("restore.btn_file"), "", i18n.t("sticky.file_filter"))
        if path:
            self.add_file(path)

    @staticmethod
    def _dropped_file(event) -> str:
        data = event.mimeData()
        if not data.hasUrls():
            return ""
        files = [u.toLocalFile() for u in data.urls() if u.isLocalFile()]
        return files[0] if len(files) == 1 and Path(files[0]).is_file() else ""

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._dropped_file(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        path = self._dropped_file(event)
        if path:
            event.acceptProposedAction()
            self.add_file(path)

    # ── 목록 ──

    def _load(self) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        self._preview.clear()
        self._rows = []
        self._result = None
        src = self._current_source()
        failed = False
        if src is not None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._result = read_source(src, recover=self._options["recover"])
            except (OSError, ValueError):
                failed = True
            finally:
                QApplication.restoreOverrideCursor()
        result = self._result
        if result is not None:
            fresh = [n for n in result.notes if n.key not in self._imported]
            done = [n for n in result.notes if n.key in self._imported]
            deleted = [n for n in result.recovered if n.key not in self._imported]
            groups = [("sticky.group_notes", fresh, True), ("sticky.group_deleted", deleted, False),
                      ("sticky.group_done", done, False)]
            many = sum(1 for _k, notes, _c in groups if notes) > 1
            for heading, notes, checked in groups:
                if not notes:
                    continue
                if many:
                    self._list.add_heading(i18n.t(heading, count=len(notes)))
                    self._rows.append(None)
                notes = sorted(notes, key=lambda n: (n.modified or n.created).timestamp()
                               if (n.modified or n.created) else 0, reverse=True)
                for note in notes:
                    title = note.title() or i18n.t(
                        "main.note_title_image" if note.images else "main.note_title_empty")
                    item = QListWidgetItem(color_swatch_icon(note.color, 14), title)
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
                    self._list.addItem(item)
                    self._rows.append(note)
        if failed:
            self._preview.setPlainText(i18n.t("sticky.err_read"))
        elif result is not None and not self._rows:
            self._preview.setPlainText(i18n.t("sticky.no_notes"))
        self._list.blockSignals(False)
        first = next((i for i, n in enumerate(self._rows) if n is not None), -1)
        if first >= 0:
            self._list.setCurrentRow(first)
        self._refresh_button()

    def _show_note(self, row: int) -> None:
        note = self._rows[row] if 0 <= row < len(self._rows) else None
        self._preview.setPlainText(preview_text(note) if note is not None else "")

    def checked_notes(self) -> list[ImportedNote]:
        out = []
        for i, note in enumerate(self._rows):
            item = self._list.item(i)
            if note is not None and item is not None and item.checkState() == Qt.Checked:
                out.append(note)
        return out

    def _refresh_button(self) -> None:
        count = len(self.checked_notes())
        self._import_btn.setEnabled(count > 0)
        self._import_btn.setText(i18n.t("copies.btn_import", count=count) if count
                                 else i18n.t("copies.btn_import_none"))

    def options(self) -> dict:
        """가져오는 방법(설정의 '인계'에서 고른 것)."""
        return {k: self._options[k] for k in ("private", "folder", "place")}

    def _import(self) -> None:
        notes = self.checked_notes()
        if notes:
            self.importRequested.emit(notes, self.options())
            self.accept()


__all__ = ["DEFAULT_OPTIONS", "OPTION_KEYS", "StickyImportDialog", "note_html", "note_position", "note_size", "preview_text"]
