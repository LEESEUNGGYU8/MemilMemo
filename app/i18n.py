"""국제화(i18n) 지원.

언어는 앱 시작 시 한 번 결정되며, 실행 중 바꾸려면 다시 시작해야 한다.
이미 만들어진 위젯의 텍스트는 갱신하지 않기 때문이다.

새 언어 추가: ``app/locales/<code>.py`` 에 ``STRINGS`` 를 정의해
``app/locales/__init__.py`` 의 ``TABLES`` 에 등록한 뒤, 아래
:data:`SUPPORTED_LANGUAGES` 와 :data:`LANGUAGE_NAMES` 에 추가한다."""
from __future__ import annotations

import sys

from PySide6.QtCore import QLocale

from . import mac_keys
from .locales import TABLES
from .locales.mac import STRINGS as MAC_STRINGS

# 지원 언어(ISO 639-1 코드, 중국어는 BCP 47 의 글자 체계까지). 첫 번째가 기준 언어이자
# 폴백 대상이다.
SUPPORTED_LANGUAGES = ("ko", "en", "ja", "zh-Hans", "zh-Hant", "es")
DEFAULT_LANGUAGE = SUPPORTED_LANGUAGES[0]

LANGUAGE_NAMES = {
    "ko": "한국어",
    "en": "English",
    "ja": "日本語",
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
    "es": "Español",
}

_current = DEFAULT_LANGUAGE


def language_for_locale(locale: QLocale) -> str:
    """Windows 의 표시 언어에 맞는 앱 언어. 중국어는 번체 글자를 쓰는 곳(대만, 홍콩,
    마카오)이면 번체, 아니면 간체다."""
    code = locale.name().split("_", 1)[0].lower()
    if code == "zh":
        traditional = (locale.script() == QLocale.Script.TraditionalHanScript
                       or locale.territory() in (QLocale.Country.Taiwan,
                                                 QLocale.Country.HongKong,
                                                 QLocale.Country.Macao))
        return "zh-Hant" if traditional else "zh-Hans"
    return code if code in SUPPORTED_LANGUAGES else "en"


def detect_os_language() -> str:
    system = QLocale.system()
    if sys.platform == "darwin":
        # Mac 의 지역 이름은 언어와 지역 설정을 섞은 것이라('en_KR'), 사용자가 정한 언어
        # 차례에서 첫 번째를 본다.
        wanted = system.uiLanguages()
        if wanted:
            return language_for_locale(QLocale(wanted[0]))
    return language_for_locale(system)


def resolve_language(saved: str | None) -> str:
    if saved and saved in SUPPORTED_LANGUAGES:
        return saved
    return detect_os_language()


def set_language(code: str) -> None:
    global _current
    _current = code if code in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def current_language() -> str:
    return _current


def t(key: str, /, **kwargs) -> str:
    """키가 현재 언어 사전에 없으면 기준 언어로, 그래도 없으면 키 문자열 자체로 폴백.
    macOS 에서는 거기에 맞는 글이 있으면 그것을, 단축키는 그 기호로 적는다."""
    table = TABLES.get(_current) or TABLES[DEFAULT_LANGUAGE]
    text = table.get(key)
    if text is None:
        text = TABLES[DEFAULT_LANGUAGE].get(key, key)
    if sys.platform == "darwin":
        text = mac_keys.in_text(MAC_STRINGS.get(_current, {}).get(key, text))
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text
