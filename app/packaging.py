"""이 실행이 MSIX 패키지(스토어판) 안에서 도는가.

패키지 앱은 설치 폴더가 읽기 전용이고, AppData 와 HKCU 에 쓰는 것이 앱 전용
자리로 돌려진다. 돌려진 것은 다른 프로그램(탐색기, Windows 의 시작 프로그램
목록, 그림 뷰어)이 보지 못하고 앱을 제거하면 지워진다. 그래서 스토어판은

* 메모를 AppData 밖에 두고(``config.app_data_dir``),
* 레지스트리에 적어서 되는 기능(자동 실행 값, 우클릭 메뉴)을 쓰지 않고,
* 새 버전을 스스로 받아 설치하지 않는다(스토어가 한다).

설치판에서는 여기 값이 늘 거짓이라 아무것도 달라지지 않는다."""
from __future__ import annotations

import ctypes
import os
import sys
from functools import lru_cache

_ERROR_INSUFFICIENT_BUFFER = 122

# 스토어의 제품 ID 와 평가 창을 여는 주소. 평가는 스토어에서 받은 사람만 남길 수 있어
# 스토어판에서만 쓴다. 별점을 앱에서 먼저 묻지 않고 바로 스토어로 보낸다(스토어 규정).
STORE_ID = "9MVF2H21PKRJ"
STORE_REVIEW_URL = f"ms-windows-store://review/?ProductId={STORE_ID}"


@lru_cache(maxsize=1)
def package_full_name() -> str:
    """패키지 전체 이름. 패키지 밖에서 돌면 빈 글자다."""
    if sys.platform != "win32":
        return ""
    try:
        get_name = ctypes.windll.kernel32.GetCurrentPackageFullName
        get_name.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p]
        get_name.restype = ctypes.c_long
        length = ctypes.c_uint32(0)
        # 패키지 밖이면 APPMODEL_ERROR_NO_PACKAGE(15700)가 온다.
        if get_name(ctypes.byref(length), None) != _ERROR_INSUFFICIENT_BUFFER:
            return ""
        buf = ctypes.create_unicode_buffer(length.value)
        if get_name(ctypes.byref(length), buf) != 0:
            return ""
        return buf.value
    except Exception:
        return ""


def keeps_to_itself(path: str) -> bool:
    """방금 쓴 이 파일을 Windows 가 이 패키지만 보는 자리로 돌려놓았는가.

    패키지로 도는 프로그램이 AppData 아래에 새로 만든 파일은 ``Packages\\<이름>\\LocalCache`` 로
    간다. 파일의 실제 경로를 물으면 그 자리가 나온다."""
    name = package_full_name()
    if not name:
        return False
    real = os.path.realpath(path).lower().replace("/", "\\")
    return f"\\packages\\{name.split('_')[0].lower()}_" in real


def is_packaged() -> bool:
    return bool(package_full_name())


def updates_itself() -> bool:
    """새 버전을 스스로 받아 설치하는가. 스토어판은 스토어가 올리고, 배포하는 설치 파일은
    Windows 용뿐이라 다른 운영체제에서 켠 앱은 받을 것이 없다."""
    return sys.platform == "win32" and not is_packaged()
