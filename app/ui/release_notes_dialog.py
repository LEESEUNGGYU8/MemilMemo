"""업데이트 내역 창(설정 > 정보 > '업데이트 내역').

왼쪽에 버전 목록, 오른쪽에 그 버전에서 바뀐 점을 보인다(DESIGN.md '목록 판', '미리 보기 판').
버전은 짧아서 목록 판을 글에 맞게 좁힌다. 글은 앱에 들어 있는 ``app.release_notes`` 에서 읽는다
(인터넷이 없어도, 스토어판에서도 보인다)."""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import config, i18n
from ..release_notes import Release, releases
from . import window_frame
from .pick_list import PREVIEW_QSS, PickList
from .theme import RoundedScrollBar, refresh_style

# 미리 보기 판(읽기만 하는 QPlainTextEdit)과 같은 모양의 글 판. 글에 묶음 이름과 글머리가 있어
# 서식 있는 글을 그린다.
NOTES_QSS = PREVIEW_QSS.replace("QPlainTextEdit", "QTextBrowser").replace(
    "color: #1F1F1F;", "color: #1F1F1F; font-size: 13px;")
LIST_SIDE = 4 + 10      # 목록 판의 안쪽 여백과 줄의 안쪽 여백(pick_list.PANEL_QSS, 테마)
LIST_BAR = 16           # 버전이 많아져 막대가 생겨도 글이 가려지지 않게 비워 둔다
LIST_MIN = 112
BULLET_W = 14           # 글머리 칸의 폭
# 글 위의 여백을 더 두어 제목이 목록 첫 줄의 글과 같은 높이에 온다(DESIGN.md '놓는 차례').
# 첫 문단의 margin-top 은 QTextDocument 가 무시하므로 바깥 틀의 위 여백으로 준다.
TITLE_TOP = 8


def _date_text(release: Release) -> str:
    d = release.date
    return i18n.t("print.date_ymd", y=d.year, m=d.month, d=d.day)


def notes_html(release: Release) -> str:
    """한 버전의 글. 제목(버전, 14px 700), 날짜(12px), 묶음 이름(12px 600)과 글머리 줄(13px)."""
    parts = [
        '<div style="font-size: 14px; font-weight: 700; color: #1F1F1F;">'
        f'{html.escape(release.version)}</div>',
        '<div style="font-size: 12px; color: #6B6B6B; margin-top: 2px;">'
        f'{html.escape(_date_text(release))}</div>',
    ]
    for index, section in enumerate(release.sections):
        top = 14 if index or section.title else 10
        if section.title:
            parts.append(
                f'<div style="font-size: 12px; font-weight: 600; color: #6B6B6B; '
                f'margin-top: {top}px;">{html.escape(section.title)}</div>')
            top = 6
        # 글머리는 표의 왼쪽 칸에 둔다. 줄이 넘쳐도 둘째 줄이 글의 세로줄에서 시작하고,
        # 점과 글 사이가 글꼴의 빈칸 폭에 매이지 않는다.
        rows = "".join(
            f'<tr><td width="{BULLET_W}" style="color: #6B6B6B; padding-bottom: 4px;">•</td>'
            f'<td style="padding-bottom: 4px;">{html.escape(item)}</td></tr>'
            for item in section.items)
        parts.append(f'<table width="100%" cellspacing="0" cellpadding="0" '
                     f'style="margin-top: {top}px;">{rows}</table>')
    return "".join(parts)


class ReleaseNotesDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(i18n.t("release_notes.window_title"))
        self.resize(640, 520)
        self.setMinimumSize(480, 380)
        self._releases = releases(i18n.current_language())

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(10)
        self._list = PickList()
        self._list.setAccessibleName(i18n.t("release_notes.list_name"))
        for release in self._releases:
            item = QListWidgetItem(release.version)
            item.setData(Qt.UserRole, release.version)
            self._list.addItem(item)
        self._list.ensurePolished()
        widest = max((QFontMetrics(self._list.font()).horizontalAdvance(r.version)
                      for r in self._releases), default=0)
        self._list.setFixedWidth(max(LIST_MIN, widest + 2 * LIST_SIDE + 2 + LIST_BAR))
        self._list.currentRowChanged.connect(self._show)
        body.addWidget(self._list)

        self._notes = QTextBrowser()
        self._notes.setAccessibleName(i18n.t("release_notes.notes_name"))
        self._notes.setOpenLinks(False)
        self._notes.setVerticalScrollBar(RoundedScrollBar())
        self._notes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._notes.setStyleSheet(NOTES_QSS)
        body.addWidget(self._notes, 1)
        root.addLayout(body, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addStretch(1)
        close = QPushButton(i18n.t("sessions.btn_close"))
        close.setProperty("secondary", True)
        refresh_style(close)
        close.setCursor(Qt.PointingHandCursor)
        close.setAutoDefault(False)
        close.setMinimumWidth(96)
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        root.addLayout(bottom)

        # 지금 쓰는 버전을 고른다(없으면 가장 새 버전).
        versions = [r.version for r in self._releases]
        row = versions.index(config.APP_VERSION) if config.APP_VERSION in versions else 0
        if versions:
            self._list.setCurrentRow(row)
        self._list.setFocus(Qt.OtherFocusReason)
        window_frame.install(self, window_frame.DIALOG)

    def _show(self, row: int) -> None:
        if not 0 <= row < len(self._releases):
            self._notes.clear()
            return
        doc = self._notes.document()
        doc.setHtml(notes_html(self._releases[row]))
        frame = doc.rootFrame().frameFormat()
        frame.setTopMargin(doc.documentMargin() + TITLE_TOP)
        doc.rootFrame().setFrameFormat(frame)
        # 글 커서를 맨 앞으로. 끝에 두면 창이 뜰 때 커서가 보이도록 아래로 굴러간다.
        self._notes.moveCursor(QTextCursor.Start)
        self._notes.verticalScrollBar().setValue(0)

    def show_version_row(self, row: int) -> None:
        self._list.setCurrentRow(row)

    def shown_version(self) -> str:
        item = self._list.currentItem()
        return item.data(Qt.UserRole) if item is not None else ""
