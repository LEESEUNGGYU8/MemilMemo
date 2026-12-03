"""고르는 창의 목록 판: 둥근 스크롤 막대가 줄과 떨어져 제대로 그려지고, 묶음 머리는
고를 수 없으며 줄의 글보다 크다. 둘째 묶음부터는 머리 위에 가벼운 선을 긋는다."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QListWidgetItem, QStyleOptionViewItem  # noqa: E402

from app.ui import theme  # noqa: E402
from app.ui import pick_list  # noqa: E402
from app.ui.pick_list import PickList, is_heading  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, "")
    yield app


def test_pick_list_scrollbar_is_rounded_and_apart_from_rows(qapp):
    lst = PickList()
    lst.resize(260, 200)
    first = lst.add_heading("메모 30개")
    for i in range(30):
        lst.addItem(QListWidgetItem(f"메모 {i}"))
    second = lst.add_heading("삭제된 메모 1개")
    lst.show()
    for _ in range(3):
        qapp.processEvents()
    bar = lst.verticalScrollBar()
    assert isinstance(bar, theme.RoundedScrollBar) and bar.maximum() > 0
    handle = bar._slider_rect()
    # QSS 의 width 는 margin 을 포함한다. 손잡이 폭이 0 이하가 되면 막대가 그려지지 않는다.
    assert handle.width() == 8 and handle.left() >= 5
    assert is_heading(first) and is_heading(second)
    assert first.flags() == Qt.NoItemFlags
    delegate = lst.itemDelegate()
    option = QStyleOptionViewItem()
    option.font = lst.font()
    top = delegate.sizeHint(option, lst.indexFromItem(first)).height()
    later = delegate.sizeHint(option, lst.indexFromItem(second)).height()
    assert later > top                      # 둘째 묶음부터 위를 넓게 띄운다
    assert pick_list.HEAD_PX > 13 and pick_list.HEAD_BOTTOM >= 8
    assert top - pick_list.FIRST_TOP - pick_list.HEAD_BOTTOM >= pick_list.HEAD_PX

    # 둘째 머리 위에 선이 있고, 첫 머리 위에는 없다.
    def line_at(item) -> bool:
        rect = lst.visualItemRect(item)
        y = rect.top() + pick_list.LINE_ABOVE
        image = lst.viewport().grab().toImage()
        x = rect.center().x()
        return image.pixelColor(x, y).name().upper() == pick_list.LINE_COLOR
    lst.scrollToItem(second)
    qapp.processEvents()
    assert line_at(second)
    lst.scrollToItem(first)
    qapp.processEvents()
    assert not line_at(first)
    lst.close()
