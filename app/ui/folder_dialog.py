from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import config, i18n
from . import window_frame
from .icons import color_swatch_icon
from .theme import check_qss, color_name, refresh_style

SWATCH = 30            # 색 단추 한 칸. 여덟 칸과 틈이 이름 입력칸의 폭 안에 든다.
SWATCH_GAP = 2
SWATCH_ICON = 24       # 지름 20 의 동그라미(color_swatch_icon 은 둘레 2px 를 비운다)


class FolderEditDialog(QDialog):
    def __init__(
        self,
        *,
        title: str = "새 폴더",
        name: str = "",
        color: str = config.DEFAULT_COLOR,
        private: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(360)

        self._selected_color = color
        self._color_buttons: dict[str, QToolButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        # 줄 이름은 왼쪽 칸에, 입력칸과 색 단추는 오른쪽 칸에 둔다. 색 단추는 이름
        # 입력칸의 왼쪽 끝에서 시작해 그 폭 안에 든다.
        form = QGridLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(12)
        form.setColumnMinimumWidth(0, 50)
        form.setColumnStretch(1, 1)
        name_lbl = QLabel(i18n.t("folder.label_name"))
        name_lbl.setStyleSheet("font-size: 12px; color: #6B6B6B;")
        form.addWidget(name_lbl, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
        self._name_edit = QLineEdit(name)
        self._name_edit.setPlaceholderText(i18n.t("folder.placeholder_name"))
        self._name_edit.setMinimumHeight(30)
        form.addWidget(self._name_edit, 0, 1)

        color_lbl = QLabel(i18n.t("folder.label_color"))
        color_lbl.setStyleSheet("font-size: 12px; color: #6B6B6B;")
        # 첫 줄 색 단추의 가운데에 맞춘다.
        color_lbl.ensurePolished()
        color_lbl.setContentsMargins(
            0, max(0, (SWATCH - color_lbl.sizeHint().height()) // 2), 0, 0)
        form.addWidget(color_lbl, 1, 0, Qt.AlignLeft | Qt.AlignTop)

        swatches = QGridLayout()
        swatches.setContentsMargins(0, 0, 0, 0)
        swatches.setSpacing(SWATCH_GAP)
        for index, hex_color in enumerate(config.COLORS):
            btn = QToolButton()
            btn.setFixedSize(SWATCH, SWATCH)
            btn.setIcon(color_swatch_icon(hex_color, SWATCH_ICON))
            btn.setIconSize(QSize(SWATCH_ICON, SWATCH_ICON))
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setStyleSheet(
                "QToolButton { border: 1px solid transparent; padding: 0; "
                "border-radius: 7px; background: transparent; }"
                "QToolButton:hover { background: rgba(0,0,0,0.06); }"
                "QToolButton:checked { border: 2px solid #1F1F1F; }"
            )
            btn.setToolTip(color_name(hex_color))
            btn.clicked.connect(lambda _=False, c=hex_color: self._select(c))
            self._color_buttons[hex_color] = btn
            swatches.addWidget(btn, *divmod(index, config.COLOR_COLUMNS))
        form.addLayout(swatches, 1, 1, Qt.AlignLeft | Qt.AlignTop)
        root.addLayout(form)
        self._refresh_color_buttons()

        self._private_check = QCheckBox(i18n.t("folder.private_toggle"))
        self._private_check.setChecked(private)
        root.addWidget(self._private_check)
        # 운영체제의 강조색(파랑)이 아니라 앱의 체크 상자 모양(DESIGN.md).
        self.setStyleSheet(check_qss())

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        ok = buttons.button(QDialogButtonBox.Ok)
        cancel = buttons.button(QDialogButtonBox.Cancel)
        ok.setText(i18n.t("folder.btn_save"))
        cancel.setText(i18n.t("folder.btn_cancel"))
        cancel.setProperty("secondary", True)
        refresh_style(cancel)
        ok.setMinimumWidth(110)
        cancel.setMinimumWidth(110)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        window_frame.install(self, window_frame.DIALOG)

    def _select(self, color: str) -> None:
        self._selected_color = color
        self._refresh_color_buttons()

    def _refresh_color_buttons(self) -> None:
        for c, b in self._color_buttons.items():
            b.setChecked(c == self._selected_color)

    def name(self) -> str:
        return self._name_edit.text().strip()

    def color(self) -> str:
        return self._selected_color

    def private(self) -> bool:
        return self._private_check.isChecked()
