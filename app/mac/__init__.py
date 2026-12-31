"""macOS 에서만 도는 낮은 층.

Windows 쪽이 ``ctypes.windll`` 로 하는 일을 여기서는 AppKit, CoreGraphics, Carbon 으로 한다.
Qt 를 부르지 않으며(창은 ``winId()`` 로 받은 번호로 다룬다) 새 패키지도 쓰지 않는다.

* ``objc``: Objective-C 메시지 보내기, 글과 목록 바꾸기
* ``windows``: 창의 층과 차례, 다른 프로그램의 창 목록
* ``hotkeys``: 어디서나 쓰는 단축키와 마우스 단추
* ``login``: 로그인할 때 켜기
* ``volumes``: 연결한 공유 폴더(SMB)와 그 네트워크 주소
"""
from __future__ import annotations

import sys


def is_mac() -> bool:
    return sys.platform == "darwin"
