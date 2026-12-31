"""달력 위젯의 공휴일, 기념일, 세무 신고일. 화면 코드가 없는 순수 로직이다.

표는 앱 안에 있고 앱 업데이트로 고친다(인터넷에서 받지 않는다). 나중에 정해진
임시공휴일은 다음 업데이트에서 더하고, 그 사이에는 사용자가 달력에 '쉬는 날'을
넣는다.

한국(KR)
- 날짜가 정해진 공휴일과 대체공휴일은 「공휴일에 관한 법률」과 「관공서의 공휴일에
  관한 규정」을 따라 계산한다. 2026 년부터 노동절(5월 1일)과 제헌절(7월 17일)이
  공휴일이고 대체공휴일도 적용된다(2026-04-28 국무회의 의결, 5월 1일 시행).
- 대체공휴일: 설날과 추석 연휴는 일요일이나 다른 공휴일과 겹치면 연휴 다음의 첫
  평일. 3.1절, 노동절, 어린이날, 부처님오신날, 제헌절, 광복절, 개천절, 한글날,
  성탄절은 토요일, 일요일, 다른 공휴일과 겹치면 그 다음의 첫 평일. 신정, 현충일,
  선거일은 대체공휴일이 없다. 대체공휴일끼리 겹치면 그다음 평일로 미룬다.
- 음력 명절(설날, 부처님오신날, 추석)은 미리 계산한 표다(아래 _KR_LUNAR).
- 선거일은 확인한 것만 넣는다(2026-06-03 지방선거, 2028-04-12 국회의원선거). 2030 년
  선거일은 법으로 계산은 되지만 아직 공식 발표가 없어 넣지 않았다.
- 표가 있는 해: 2026~2032 년(:func:`covered`).

일본(JP): 국민의 축일에 관한 법률의 규칙으로 계산한다(정해진 날, 해피 먼데이, 춘분과
추분, 대체 휴일, 국민의 휴일). 춘분과 추분은 1980~2099 년에 맞는 근사식을 쓴다.
2022~2099 년.

미국(US): 연방 공휴일(5 U.S.C. 6103). 날짜가 정해진 공휴일이 토요일이면 앞 금요일,
일요일이면 다음 월요일에 쉰다(observed). 2021 년부터(준틴스).

새 달력의 나라는 Windows 의 '국가 또는 지역'을 따르고, 표가 없는 나라면 앱 언어를
따른다(:func:`default_country`)."""
from __future__ import annotations

import functools
import sys
from datetime import date, timedelta

from .holiday_names import LANGS, NAMES, TAGS

# 달력에서 고르는 지역. 홍콩과 대만이 있어 화면에는 '지역'이라고 쓴다.
COUNTRIES = ("KR", "JP", "US", "CN", "TW", "HK", "ES", "MX")
# 달력이 월요일부터 시작하는 지역. 나머지는 일요일부터다. CLDR(QLocale) 의 첫 요일을
# 따랐다(2026-12-02 확인. zh_CN, es_ES 는 월요일, ko, ja, en_US, zh_TW, zh_HK, es_MX 는 일요일).
MONDAY_FIRST = frozenset({"CN", "ES"})
# 지역을 모를 때 앱 언어로 고르는 곳.
_LANGUAGE_COUNTRY = {"ko": "KR", "ja": "JP", "en": "US", "zh-Hans": "CN", "zh-Hant": "TW",
                     "es": "ES"}

# 한국 음력 명절의 양력 날짜: (설날, 부처님오신날, 추석) 당일.
# 출처: 한국천문연구원 천문우주지식정보 '월력요항' 자료
#   https://astro.kasi.re.kr/kor/life/post/calendarData?search_year=2026 (2027, 2028 도 같은 주소)
#   (2026-11-25 확인. 2028 년은 공식 발표 전 자료로 표시돼 있다)
# 2029~2032 년: 위키백과 "Public holidays in South Korea" 의 연도별 표
#   https://en.wikipedia.org/wiki/Public_holidays_in_South_Korea (2026-11-25 확인)
_KR_LUNAR = {
    2026: (date(2026, 2, 17), date(2026, 5, 24), date(2026, 9, 25)),
    2027: (date(2027, 2, 7), date(2027, 5, 13), date(2027, 9, 15)),
    2028: (date(2028, 1, 27), date(2028, 5, 2), date(2028, 10, 3)),
    2029: (date(2029, 2, 13), date(2029, 5, 20), date(2029, 9, 22)),
    2030: (date(2030, 2, 3), date(2030, 5, 9), date(2030, 9, 12)),
    2031: (date(2031, 1, 23), date(2031, 5, 28), date(2031, 10, 1)),
    2032: (date(2032, 2, 11), date(2032, 5, 16), date(2032, 9, 19)),
}
# 임기 만료에 따른 선거일(공휴일). 위 한국천문연구원 자료에서 확인한 것만.
_KR_ELECTIONS = {
    date(2026, 6, 3): "kr.election_local",
    date(2028, 4, 12): "kr.election_assembly",
}
# 노동절과 제헌절이 공휴일이 된 해.
_KR_2026 = 2026

def name(key: str, lang: str = "ko") -> str:
    """이름 키를 그 언어의 이름으로. ``key@tag`` 는 꼬리 꼴(옮겨 쉬는 날, 연휴, 다음 날)."""
    i = LANGS.index(lang) if lang in LANGS else 0
    base, _sep, tag = key.partition("@")
    row = NAMES.get(base)
    if row is None:
        return key
    text = row[i]
    form = TAGS.get(tag)
    return form[i].format(name=text) if form else text


def _join(keys: list[str], lang: str) -> str:
    return ", ".join(name(k, lang) for k in keys)


def _named(table: dict[date, list[str]], lang: str) -> dict[date, str]:
    return {d: _join(keys, lang) for d, keys in sorted(table.items())}


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """그 달의 n 째 요일(월=0). n 이 -1 이면 마지막."""
    if n < 0:
        last = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1))
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def covered(country: str, year: int) -> bool:
    """이 해의 공휴일 표가 있는가."""
    if country == "KR":
        return year in _KR_LUNAR
    if country == "JP":
        return 2022 <= year <= 2099
    if country == "US":
        return 2021 <= year <= 2200
    if country == "CN":
        return year in _CN_OFF
    if country == "TW":
        return year in _TW_OFF
    if country == "HK":
        return year in _HK_OFF
    if country == "ES":
        return year in _ES_YEARS
    if country == "MX":
        return _MX_FIRST <= year <= 2200
    return False


# ── 한국 ──

_KR_SUB_ANY = frozenset((
    "kr.independence", "kr.labor", "kr.children", "kr.buddha", "kr.constitution",
    "kr.liberation", "kr.foundation", "kr.hangul", "kr.christmas"))
_KR_SUB_SUNDAY = frozenset((
    "kr.seollal", "kr.seollal_holiday", "kr.chuseok", "kr.chuseok_holiday"))


def _kr_base(year: int) -> dict[date, list[str]]:
    days: dict[date, list[str]] = {}

    def add(d: date, key: str) -> None:
        days.setdefault(d, []).append(key)

    add(date(year, 1, 1), "kr.new_year")
    add(date(year, 3, 1), "kr.independence")
    if year >= _KR_2026:
        add(date(year, 5, 1), "kr.labor")
    add(date(year, 5, 5), "kr.children")
    add(date(year, 6, 6), "kr.memorial")
    if year >= _KR_2026:
        add(date(year, 7, 17), "kr.constitution")
    add(date(year, 8, 15), "kr.liberation")
    add(date(year, 10, 3), "kr.foundation")
    add(date(year, 10, 9), "kr.hangul")
    add(date(year, 12, 25), "kr.christmas")
    lunar = _KR_LUNAR.get(year)
    if lunar:
        seollal, buddha, chuseok = lunar
        add(seollal - timedelta(days=1), "kr.seollal_holiday")
        add(seollal, "kr.seollal")
        add(seollal + timedelta(days=1), "kr.seollal_holiday")
        add(buddha, "kr.buddha")
        add(chuseok - timedelta(days=1), "kr.chuseok_holiday")
        add(chuseok, "kr.chuseok")
        add(chuseok + timedelta(days=1), "kr.chuseok_holiday")
    for d, key in _KR_ELECTIONS.items():
        if d.year == year:
            add(d, key)
    return days


def _kr_lunar_end(year: int, d: date) -> date:
    """d 가 설날이나 추석 연휴 안이면 그 연휴의 마지막 날, 아니면 d."""
    lunar = _KR_LUNAR.get(year)
    if lunar:
        for center in (lunar[0], lunar[2]):
            if abs((d - center).days) <= 1:
                return center + timedelta(days=1)
    return d


@functools.lru_cache(maxsize=64)
def _kr(year: int) -> tuple[tuple[date, tuple[str, ...]], ...]:
    base = _kr_base(year)
    taken = set(base)
    subs: list[date] = []
    for d in sorted(base):
        keys = base[d]
        any_day = any(k in _KR_SUB_ANY for k in keys)
        sunday_only = any(k in _KR_SUB_SUNDAY for k in keys)
        if not (any_day or sunday_only):
            continue
        overlap = len(keys) >= 2
        lost = (overlap or (any_day and d.weekday() >= 5)
                or (sunday_only and d.weekday() == 6))
        if not lost:
            continue
        ref = _kr_lunar_end(year, d) if sunday_only else d
        cand = ref + timedelta(days=1)
        while cand.weekday() >= 5 or cand in taken:
            cand += timedelta(days=1)
        taken.add(cand)
        subs.append(cand)
    table = {d: list(keys) for d, keys in base.items()}
    for d in subs:
        table.setdefault(d, []).append("kr.substitute")
    return tuple((d, tuple(table[d])) for d in sorted(table))


def _kr_observances(year: int) -> dict[date, list[str]]:
    return {date(year, 4, 5): ["kr.arbor"], date(year, 5, 8): ["kr.parents"],
            date(year, 5, 15): ["kr.teachers"], date(year, 10, 1): ["kr.armed_forces"]}


# ── 일본 ──

def _jp_equinox(year: int, base: float) -> int:
    """국립천문대 계산과 맞는 근사식(1980~2099 년)."""
    y = year - 1980
    return int(base + 0.242194 * y - int(y / 4))


def vernal_equinox(year: int) -> date:
    return date(year, 3, _jp_equinox(year, 20.8431))


def autumnal_equinox(year: int) -> date:
    return date(year, 9, _jp_equinox(year, 23.2488))


@functools.lru_cache(maxsize=64)
def _jp(year: int) -> tuple[tuple[date, tuple[str, ...]], ...]:
    if not covered("JP", year):
        return ()
    national = {
        date(year, 1, 1): "jp.new_year",
        nth_weekday(year, 1, 0, 2): "jp.coming_of_age",
        date(year, 2, 11): "jp.foundation",
        date(year, 2, 23): "jp.emperor",
        vernal_equinox(year): "jp.vernal",
        date(year, 4, 29): "jp.showa",
        date(year, 5, 3): "jp.constitution",
        date(year, 5, 4): "jp.greenery",
        date(year, 5, 5): "jp.children",
        nth_weekday(year, 7, 0, 3): "jp.marine",
        date(year, 8, 11): "jp.mountain",
        nth_weekday(year, 9, 0, 3): "jp.aged",
        autumnal_equinox(year): "jp.autumnal",
        nth_weekday(year, 10, 0, 2): "jp.sports",
        date(year, 11, 3): "jp.culture",
        date(year, 11, 23): "jp.labor_thanks",
    }
    table = {d: [k] for d, k in national.items()}
    # 국민의 휴일: 앞날과 다음 날이 모두 축일인 날(축일이 아닌 날만).
    for d in sorted(national):
        mid = d + timedelta(days=1)
        if mid not in national and mid + timedelta(days=1) in national:
            table.setdefault(mid, []).append("jp.citizens")
    # 대체 휴일: 축일이 일요일이면 그 뒤로 가장 가까운, 축일이 아닌 날.
    for d in sorted(national):
        if d.weekday() == 6:
            cand = d + timedelta(days=1)
            while cand in national:
                cand += timedelta(days=1)
            if cand not in table:
                table[cand] = ["jp.substitute"]
    return tuple((d, tuple(table[d])) for d in sorted(table))


def _jp_observances(year: int) -> dict[date, list[str]]:
    return {date(year, 3, 3): ["jp.hinamatsuri"], nth_weekday(year, 5, 6, 2): ["jp.mothers"],
            nth_weekday(year, 6, 6, 3): ["jp.fathers"], date(year, 7, 7): ["jp.tanabata"],
            date(year, 11, 15): ["jp.shichigosan"], date(year, 12, 25): ["jp.christmas"]}


# ── 미국 ──

def _us_fixed(year: int) -> dict[date, str]:
    days = {date(year, 1, 1): "us.new_year", date(year, 7, 4): "us.independence",
            date(year, 11, 11): "us.veterans", date(year, 12, 25): "us.christmas"}
    if year >= 2021:
        days[date(year, 6, 19)] = "us.juneteenth"
    return days


@functools.lru_cache(maxsize=64)
def _us(year: int) -> tuple[tuple[date, tuple[str, ...]], ...]:
    if not covered("US", year):
        return ()
    table: dict[date, list[str]] = {}
    fixed = _us_fixed(year)
    for d, key in fixed.items():
        table.setdefault(d, []).append(key)
    for d, key in ((nth_weekday(year, 1, 0, 3), "us.mlk"),
                   (nth_weekday(year, 2, 0, 3), "us.washington"),
                   (nth_weekday(year, 5, 0, -1), "us.memorial"),
                   (nth_weekday(year, 9, 0, 1), "us.labor"),
                   (nth_weekday(year, 10, 0, 2), "us.columbus"),
                   (nth_weekday(year, 11, 3, 4), "us.thanksgiving")):
        table.setdefault(d, []).append(key)
    # 옮겨 쉬는 날. 다음 해 1월 1일이 토요일이면 올해 12월 31일에 쉰다.
    candidates = list(fixed.items())
    nxt = date(year + 1, 1, 1)
    if nxt.weekday() == 5:
        candidates.append((nxt, "us.new_year"))
    for d, key in candidates:
        if d.weekday() == 5:
            obs = d - timedelta(days=1)
        elif d.weekday() == 6:
            obs = d + timedelta(days=1)
        else:
            continue
        if obs.year == year:
            table.setdefault(obs, []).append(key + "@observed")
    return tuple((d, tuple(table[d])) for d in sorted(table))


def _us_observances(year: int) -> dict[date, list[str]]:
    return {date(year, 2, 14): ["us.valentine"], date(year, 3, 17): ["us.st_patrick"],
            nth_weekday(year, 5, 6, 2): ["us.mothers"], nth_weekday(year, 6, 6, 3): ["us.fathers"],
            date(year, 10, 31): ["us.halloween"], date(year, 12, 24): ["us.christmas_eve"],
            date(year, 12, 31): ["us.new_years_eve"]}


# ── 음력(중국, 대만, 홍콩) ──

# 중국 음력 명절의 양력 날짜(UTC+8). 한국 표와 하루 다른 해가 있다(2027, 2028 설).
# 출처: 홍콩 천문대 양력 음력 대조표
#   https://www.hko.gov.hk/en/gts/time/calendar/text/files/T2026e.txt (T2027e~T2032e 도 같은 꼴)
#   (2026-12-02 확인)
# (除夕, 春节, 元宵, 清明, 佛诞, 端午, 七夕, 中秋, 重阳, 그해 1월의 腊八)
_LUNAR_FIELDS = ("eve", "spring", "lantern", "qingming", "buddha", "dragon_boat", "qixi",
                 "mid_autumn", "double_ninth", "laba")
_LUNAR_ROWS = {
    2026: ((2, 16), (2, 17), (3, 3), (4, 5), (5, 24), (6, 19), (8, 19), (9, 25), (10, 18), (1, 26)),
    2027: ((2, 5), (2, 6), (2, 20), (4, 5), (5, 13), (6, 9), (8, 8), (9, 15), (10, 8), (1, 15)),
    2028: ((1, 25), (1, 26), (2, 9), (4, 4), (5, 2), (5, 28), (8, 26), (10, 3), (10, 26), (1, 4)),
    2029: ((2, 12), (2, 13), (2, 27), (4, 4), (5, 20), (6, 16), (8, 16), (9, 22), (10, 16), (1, 22)),
    2030: ((2, 2), (2, 3), (2, 17), (4, 5), (5, 9), (6, 5), (8, 5), (9, 12), (10, 5), (1, 11)),
    2031: ((1, 22), (1, 23), (2, 6), (4, 5), (5, 28), (6, 24), (8, 24), (10, 1), (10, 24), (1, 1)),
    2032: ((2, 10), (2, 11), (2, 25), (4, 4), (5, 16), (6, 12), (8, 12), (9, 19), (10, 12), (1, 20)),
}


def lunar(year: int) -> dict[str, date]:
    """그해의 음력 명절 날짜(표가 없으면 빈 사전). 중원(음력 7월 15일)은 칠석의 8일 뒤."""
    row = _LUNAR_ROWS.get(year)
    if row is None:
        return {}
    out = {k: date(year, m, d) for k, (m, d) in zip(_LUNAR_FIELDS, row)}
    out["ghost"] = out["qixi"] + timedelta(days=8)
    return out


def easter(year: int) -> date:
    """그레고리력 부활절(익명의 그레고리력 계산법)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    w = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * w) // 451
    month, day = divmod(h + w - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _days(*items: tuple[tuple[int, int, int], str]) -> dict[date, list[str]]:
    out: dict[date, list[str]] = {}
    for (y, m, d), key in items:
        out.setdefault(date(y, m, d), []).append(key)
    return out


def _run(first: tuple[int, int, int], last: tuple[int, int, int], key: str,
         *named: tuple[tuple[int, int, int], str]) -> dict[date, list[str]]:
    """first~last 를 모두 쉬는 날로. named 에 든 날은 그 이름, 나머지는 key 의 연휴."""
    names = {date(*d): k for d, k in named}
    out: dict[date, list[str]] = {}
    d, end = date(*first), date(*last)
    while d <= end:
        out[d] = [names.get(d, key + "@break")]
        d += timedelta(days=1)
    return out


def _merge(*tables: dict[date, list[str]]) -> dict[date, list[str]]:
    out: dict[date, list[str]] = {}
    for table in tables:
        for d, keys in table.items():
            out.setdefault(d, []).extend(keys)
    return out


# ── 중국 본토 ──
# 법정 휴일은 《全国年节及纪念日放假办法》(国令第795号, 2025-01-01 시행). 해마다 国务院办公厅
# 통지로 이어 쉬는 날(调休)과 주말에 일하는 날을 정하므로, 통지가 나온 해만 넣는다.
# 2026: 国办发明电〔2025〕7号 https://www.gov.cn/zhengce/content/202511/content_7047090.htm
# 2027: 国办发明电〔2026〕10号 https://www.gov.cn/zhengce/content/202611/content_7085101.htm
# (2026-12-02 확인. 다음 해 통지는 보통 11월 초에 나온다)
_CN_OFF = {
    2026: _merge(
        _run((2026, 1, 1), (2026, 1, 3), "cn.new_year", ((2026, 1, 1), "cn.new_year")),
        _run((2026, 2, 15), (2026, 2, 23), "cn.spring",
             ((2026, 2, 16), "cn.eve"), ((2026, 2, 17), "cn.spring")),
        _run((2026, 4, 4), (2026, 4, 6), "cn.qingming", ((2026, 4, 5), "cn.qingming")),
        _run((2026, 5, 1), (2026, 5, 5), "cn.labor", ((2026, 5, 1), "cn.labor")),
        _run((2026, 6, 19), (2026, 6, 21), "cn.dragon_boat", ((2026, 6, 19), "cn.dragon_boat")),
        _run((2026, 9, 25), (2026, 9, 27), "cn.mid_autumn", ((2026, 9, 25), "cn.mid_autumn")),
        _run((2026, 10, 1), (2026, 10, 7), "cn.national", ((2026, 10, 1), "cn.national")),
    ),
    2027: _merge(
        _run((2027, 1, 1), (2027, 1, 3), "cn.new_year", ((2027, 1, 1), "cn.new_year")),
        _run((2027, 2, 5), (2027, 2, 13), "cn.spring",
             ((2027, 2, 5), "cn.eve"), ((2027, 2, 6), "cn.spring")),
        _run((2027, 4, 3), (2027, 4, 5), "cn.qingming", ((2027, 4, 5), "cn.qingming")),
        _run((2027, 5, 1), (2027, 5, 5), "cn.labor", ((2027, 5, 1), "cn.labor")),
        _days(((2027, 6, 9), "cn.dragon_boat"), ((2027, 9, 15), "cn.mid_autumn")),
        _run((2027, 10, 1), (2027, 10, 7), "cn.national", ((2027, 10, 1), "cn.national")),
    ),
}
# 주말이지만 일하는 날(调休上班).
_CN_WORK = {
    2026: ((1, 4), (2, 14), (2, 28), (5, 9), (9, 20), (10, 10)),
    2027: ((1, 31), (2, 14), (5, 8), (9, 26), (10, 9)),
}


def _cn_observances(year: int) -> dict[date, list[str]]:
    out = _days(((year, 3, 8), "cn.womens"), ((year, 3, 12), "cn.arbor"),
                ((year, 5, 4), "cn.youth"), ((year, 6, 1), "cn.children"),
                ((year, 8, 1), "cn.army"), ((year, 9, 10), "cn.teachers"))
    moon = lunar(year)
    for field, key in (("lantern", "cn.lantern"), ("qixi", "cn.qixi"),
                       ("double_ninth", "cn.double_ninth"), ("laba", "cn.laba")):
        if field in moon:
            out.setdefault(moon[field], []).append(key)
    return out


# ── 대만 ──
# 紀念日及節日實施條例(2025-05-28 시행) https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=D0020095
# 토요일 휴일은 앞 근무일, 일요일 휴일은 다음 근무일에 쉰다(補假). 해마다 행정원
# 인사행정총처(DGPA)가 정부 기관 근무일 달력을 낸다. 낸 해만 넣는다.
# 2026(115年) https://www.dgpa.gov.tw/information?uid=41&pid=12573 (쉬는 날 120일)
# 2027(116年) https://www.dgpa.gov.tw/information?uid=30&pid=12982 (쉬는 날 121일)
# (2026-12-02 확인. 다음 해 달력은 6월 30일까지 나온다)
_TW_OFF = {
    2026: _days(
        ((2026, 1, 1), "tw.founding"),
        ((2026, 2, 15), "tw.small_eve"), ((2026, 2, 16), "tw.eve"),
        ((2026, 2, 17), "tw.spring"), ((2026, 2, 18), "tw.spring"), ((2026, 2, 19), "tw.spring"),
        ((2026, 2, 20), "tw.small_eve@observed"),
        ((2026, 2, 27), "tw.peace@observed"), ((2026, 2, 28), "tw.peace"),
        ((2026, 4, 3), "tw.children@observed"), ((2026, 4, 4), "tw.children"),
        ((2026, 4, 5), "tw.qingming"), ((2026, 4, 6), "tw.qingming@observed"),
        ((2026, 5, 1), "tw.labor"),
        ((2026, 6, 19), "tw.dragon_boat"),
        ((2026, 9, 25), "tw.mid_autumn"),
        ((2026, 9, 28), "tw.teachers"),
        ((2026, 10, 9), "tw.national@observed"), ((2026, 10, 10), "tw.national"),
        ((2026, 10, 25), "tw.retrocession"), ((2026, 10, 26), "tw.retrocession@observed"),
        ((2026, 12, 25), "tw.constitution"),
    ),
    2027: _days(
        ((2027, 1, 1), "tw.founding"),
        ((2027, 2, 4), "tw.small_eve"), ((2027, 2, 5), "tw.eve"),
        ((2027, 2, 6), "tw.spring"), ((2027, 2, 7), "tw.spring"), ((2027, 2, 8), "tw.spring"),
        ((2027, 2, 9), "tw.spring@observed"), ((2027, 2, 10), "tw.spring@observed"),
        ((2027, 2, 28), "tw.peace"), ((2027, 3, 1), "tw.peace@observed"),
        ((2027, 4, 4), "tw.children"), ((2027, 4, 5), "tw.qingming"),
        ((2027, 4, 6), "tw.children@observed"),
        ((2027, 4, 30), "tw.labor@observed"), ((2027, 5, 1), "tw.labor"),
        ((2027, 6, 9), "tw.dragon_boat"),
        ((2027, 9, 15), "tw.mid_autumn"),
        ((2027, 9, 28), "tw.teachers"),
        ((2027, 10, 10), "tw.national"), ((2027, 10, 11), "tw.national@observed"),
        ((2027, 10, 25), "tw.retrocession"),
        ((2027, 12, 24), "tw.constitution@observed"), ((2027, 12, 25), "tw.constitution"),
        # 2028 년 1월 1일(토)의 補假.
        ((2027, 12, 31), "tw.founding@observed"),
    ),
}


def _tw_observances(year: int) -> dict[date, list[str]]:
    out = _days(((year, 3, 8), "tw.womens"), ((year, 3, 12), "tw.arbor"),
                ((year, 3, 29), "tw.youth"), ((year, 8, 8), "tw.fathers"),
                ((year, 9, 3), "tw.armed_forces"), ((year, 11, 12), "tw.sun_yat_sen"))
    out.setdefault(nth_weekday(year, 5, 6, 2), []).append("tw.mothers")
    moon = lunar(year)
    for field, key in (("lantern", "tw.lantern"), ("buddha", "tw.buddha"), ("qixi", "tw.qixi"),
                       ("ghost", "tw.ghost"), ("double_ninth", "tw.double_ninth")):
        if field in moon:
            out.setdefault(moon[field], []).append(key)
    return out


# ── 홍콩 ──
# 일반 공휴일(General Holidays Ordinance, Cap. 149). 해마다 정부 공보로 다음 해 목록을 낸다.
# 일요일과 겹치면 다음 날(음력 설은 초나흘, 성탄절은 성탄 후 둘째 평일)에 쉬고, 토요일과
# 겹치면 옮기지 않는다. 낸 해만 넣는다.
# 2026 https://www.info.gov.hk/gia/general/202505/16/P2025051300353.htm (중문 ...354.htm)
# 2027 https://www.info.gov.hk/gia/general/202605/15/P2026051400300.htm (중문 ...304.htm)
# (2026-12-02 확인. 다음 해 목록은 5월 중순에 나온다)
_HK_OFF = {
    2026: _days(
        ((2026, 1, 1), "hk.new_year"),
        ((2026, 2, 17), "hk.lny1"), ((2026, 2, 18), "hk.lny2"), ((2026, 2, 19), "hk.lny3"),
        ((2026, 4, 3), "hk.good_friday"), ((2026, 4, 4), "hk.good_friday@next"),
        ((2026, 4, 6), "hk.ching_ming@next"), ((2026, 4, 7), "hk.easter_monday@next"),
        ((2026, 5, 1), "hk.labour"),
        ((2026, 5, 25), "hk.buddha@next"),
        ((2026, 6, 19), "hk.tuen_ng"),
        ((2026, 7, 1), "hk.establishment"),
        ((2026, 9, 26), "hk.mid_autumn@next"),
        ((2026, 10, 1), "hk.national"),
        ((2026, 10, 19), "hk.chung_yeung@next"),
        ((2026, 12, 25), "hk.christmas"), ((2026, 12, 26), "hk.boxing"),
    ),
    2027: _days(
        ((2027, 1, 1), "hk.new_year"),
        ((2027, 2, 6), "hk.lny1"), ((2027, 2, 8), "hk.lny3"), ((2027, 2, 9), "hk.lny4"),
        ((2027, 3, 26), "hk.good_friday"), ((2027, 3, 27), "hk.good_friday@next"),
        ((2027, 3, 29), "hk.easter_monday"),
        ((2027, 4, 5), "hk.ching_ming"),
        ((2027, 5, 1), "hk.labour"),
        ((2027, 5, 13), "hk.buddha"),
        ((2027, 6, 9), "hk.tuen_ng"),
        ((2027, 7, 1), "hk.establishment"),
        ((2027, 9, 16), "hk.mid_autumn@next"),
        ((2027, 10, 1), "hk.national"),
        ((2027, 10, 8), "hk.chung_yeung"),
        ((2027, 12, 25), "hk.christmas"), ((2027, 12, 27), "hk.boxing"),
    ),
}


def _hk_observances(year: int) -> dict[date, list[str]]:
    out = _days(((year, 12, 24), "hk.christmas_eve"))
    out.setdefault(easter(year), []).append("hk.easter")
    out.setdefault(nth_weekday(year, 5, 6, 2), []).append("hk.mothers")
    out.setdefault(nth_weekday(year, 6, 6, 3), []).append("hk.fathers")
    moon = lunar(year)
    for field, key in (("lantern", "hk.lantern"), ("qixi", "hk.qixi"),
                       ("mid_autumn", "hk.mid_autumn")):
        if field in moon:
            out.setdefault(moon[field], []).append(key)
    return out


# ── 스페인 ──
# 전국 휴일은 RD 2001/1983 45조. 1월 6일과 성목요일 등은 지방이 바꿀 수 있어, 해마다
# 노동총국이 BOE 에 낸 목록에서 모든 지방이 쉬는 날만 넣는다. 지방에 따라 쉬는 날
# (성목요일, 부활절 월요일, 일요일 휴일의 다음 월요일 등)은 넣지 않는다. 낸 해만 넣는다.
# 2026 BOE-A-2025-21667 https://www.boe.es/diario_boe/txt.php?id=BOE-A-2025-21667
# 2027 BOE-A-2026-21254 https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-21254
# (2026-12-02 확인. 다음 해 목록은 10월에 나온다)
_ES_YEARS = (2026, 2027)


def _es(year: int) -> dict[date, list[str]]:
    if year not in _ES_YEARS:
        return {}
    return _days(((year, 1, 1), "es.new_year"), ((year, 1, 6), "es.epiphany"),
                 ((year, 5, 1), "es.labor"), ((year, 8, 15), "es.assumption"),
                 ((year, 10, 12), "es.national"), ((year, 11, 1), "es.all_saints"),
                 ((year, 12, 6), "es.constitution"), ((year, 12, 8), "es.immaculate"),
                 ((year, 12, 25), "es.christmas")) | {
        easter(year) - timedelta(days=2): ["es.good_friday"]}


def _es_observances(year: int) -> dict[date, list[str]]:
    sunday = easter(year)
    out = _days(((year, 2, 14), "es.valentine"), ((year, 3, 19), "es.fathers"),
                ((year, 12, 24), "es.christmas_eve"), ((year, 12, 31), "es.new_years_eve"))
    for d, key in ((sunday - timedelta(days=3), "es.holy_thursday"), (sunday, "es.easter"),
                   (sunday + timedelta(days=1), "es.easter_monday"),
                   (nth_weekday(year, 5, 6, 1), "es.mothers")):
        out.setdefault(d, []).append(key)
    return out


# ── 멕시코 ──
# 연방노동법(LFT) 74조의 쉬는 날. 주말이어도 옮기지 않는다. 6년마다 10월 1일 대통령
# 취임일(DOF 2024-09-30 개정, 다음은 2030 년). 선거일은 늘 일요일이라 넣지 않는다.
#   https://sidof.segob.gob.mx/notas/docFuente/5739950 (2026-12-02 확인)
# 그 개정 뒤의 해부터.
_MX_FIRST = 2025


def _mx(year: int) -> dict[date, list[str]]:
    if year < _MX_FIRST:
        return {}
    out = _days(((year, 1, 1), "mx.new_year"), ((year, 5, 1), "mx.labor"),
                ((year, 9, 16), "mx.independence"), ((year, 12, 25), "mx.christmas"))
    for d, key in ((nth_weekday(year, 2, 0, 1), "mx.constitution"),
                   (nth_weekday(year, 3, 0, 3), "mx.juarez"),
                   (nth_weekday(year, 11, 0, 3), "mx.revolution")):
        out.setdefault(d, []).append(key)
    if (year - 2024) % 6 == 0:
        out.setdefault(date(year, 10, 1), []).append("mx.inauguration")
    return dict(sorted(out.items()))


def _mx_observances(year: int) -> dict[date, list[str]]:
    sunday = easter(year)
    out = _days(((year, 1, 6), "mx.kings"), ((year, 2, 14), "mx.valentine"),
                ((year, 4, 30), "mx.children"), ((year, 5, 5), "mx.puebla"),
                ((year, 5, 10), "mx.mothers"), ((year, 5, 15), "mx.teachers"),
                ((year, 11, 2), "mx.dead"), ((year, 12, 12), "mx.guadalupe"),
                ((year, 12, 24), "mx.christmas_eve"))
    for d, key in ((sunday - timedelta(days=3), "mx.holy_thursday"),
                   (sunday - timedelta(days=2), "mx.good_friday"),
                   (nth_weekday(year, 6, 6, 3), "mx.fathers")):
        out.setdefault(d, []).append(key)
    return out


# ── 바깥에 내놓는 함수 ──

@functools.lru_cache(maxsize=1)
def system_region() -> str:
    """Windows 설정의 '국가 또는 지역'(ISO 3166 두 글자, 대문자). 못 읽으면 빈 글. Mac 은
    '언어 및 지역'의 지역이다."""
    if sys.platform == "darwin":
        from PySide6.QtCore import QLocale
        code = QLocale.territoryToCode(QLocale.system().territory()).upper()
        return code if len(code) == 2 and code.isalpha() else ""
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(16)
        if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, len(buf)) > 0:
            code = buf.value.strip().upper()
            return code if len(code) == 2 and code.isalpha() else ""
    except (AttributeError, OSError):
        pass
    return ""


def default_country(language: str = "ko", region: str | None = None) -> str:
    """새 달력의 나라. 지역에 표가 있으면 그 나라, 없으면 앱 언어의 나라."""
    code = system_region() if region is None else region.upper()
    if code in COUNTRIES:
        return code
    return _LANGUAGE_COUNTRY.get(language, "KR")


def week_starts_monday(country: str) -> bool:
    """그 지역의 달력이 월요일부터 시작하는가."""
    return country in MONDAY_FIRST


def holiday_keys(country: str, year: int) -> dict[date, list[str]]:
    """공휴일(쉬는 날)의 이름 키. 한 날에 둘이 겹치면 둘 다."""
    if not isinstance(year, int) or not 1900 <= year <= 2200:
        return {}
    if country == "KR":
        rows = _kr(year)
    elif country == "JP":
        rows = _jp(year)
    elif country == "US":
        rows = _us(year)
    else:
        table = {"CN": _CN_OFF, "TW": _TW_OFF, "HK": _HK_OFF}.get(country)
        if table is not None:
            found = table.get(year, {})
        elif country == "ES":
            found = _es(year)
        elif country == "MX":
            found = _mx(year)
        else:
            return {}
        return {d: list(found[d]) for d in sorted(found)}
    return {d: list(keys) for d, keys in rows}


def holidays(country: str, year: int, lang: str = "ko") -> dict[date, str]:
    """그 해의 공휴일(대체공휴일, 옮겨 쉬는 날 포함): 날짜 → 이름."""
    return _named(holiday_keys(country, year), lang)


def observance_keys(country: str, year: int) -> dict[date, list[str]]:
    if not isinstance(year, int) or not 1900 <= year <= 2200:
        return {}
    make = {"KR": _kr_observances, "JP": _jp_observances, "US": _us_observances,
            "CN": _cn_observances, "TW": _tw_observances, "HK": _hk_observances,
            "ES": _es_observances, "MX": _mx_observances}.get(country)
    return dict(sorted(make(year).items())) if make else {}


def observances(country: str, year: int, lang: str = "ko") -> dict[date, str]:
    """쉬지 않는 기념일: 날짜 → 이름."""
    return _named(observance_keys(country, year), lang)


def workday_keys(country: str, year: int) -> dict[date, list[str]]:
    """주말이지만 일하는 날(중국의 调休上班). 다른 곳은 없다."""
    if country != "CN" or not isinstance(year, int):
        return {}
    return {date(year, m, d): ["cn.workday"] for m, d in _CN_WORK.get(year, ())}


def workdays(country: str, year: int, lang: str = "ko") -> dict[date, str]:
    return _named(workday_keys(country, year), lang)


def is_business_day(d: date, country: str) -> bool:
    if d in holiday_keys(country, d.year):
        return False
    return d.weekday() < 5 or d in workday_keys(country, d.year)


def next_business_day(d: date, country: str) -> date:
    """d 가 영업일이면 d, 아니면 그다음 영업일(주말과 공휴일을 건너뛴다)."""
    for _ in range(40):
        if is_business_day(d, country):
            return d
        d += timedelta(days=1)
    return d


def tax_date_keys(country: str, year: int) -> dict[date, list[str]]:
    """세무 신고 기한. 기한이 주말이나 공휴일이면 다음 영업일로 옮긴다. 지금은 한국만."""
    if country != "KR" or not isinstance(year, int) or not 1900 <= year <= 2200:
        return {}
    items = [(date(year, m, 10), "kr.tax.withholding") for m in range(1, 13)]
    items += [(date(year, m, 25), "kr.tax.vat") for m in (1, 4, 7, 10)]
    items += [(date(year, 3, 31), "kr.tax.corporate"), (date(year, 5, 31), "kr.tax.income")]
    out: dict[date, list[str]] = {}
    for d, key in items:
        out.setdefault(next_business_day(d, country), []).append(key)
    return dict(sorted(out.items()))


def tax_dates(country: str, year: int, lang: str = "ko") -> dict[date, str]:
    return _named(tax_date_keys(country, year), lang)
