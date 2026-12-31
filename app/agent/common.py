"""에이전트 명령들이 함께 쓰는 것: 오류, 때 읽기, 알림 규칙을 글로."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from .. import reminders as rm

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NTH = ("1st", "2nd", "3rd", "4th", "last")       # 다섯째 요일은 그 달의 마지막 그 요일이다
# 매월 반복의 기준(memil 의 말 → 알림 규칙의 값).
MONTHLY_BY = {"date": rm.BY_DATE, "weekday": rm.BY_NTH, "last": rm.BY_LAST}
_REL = re.compile(r"^\+(\d{1,4})([mhd])$")
_HM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
# 날을 가리키는 말. 모델은 사용자가 쓴 말을 그대로 보내기도 한다(앱의 여섯 언어).
_NEAR = {word: n for n, words in enumerate((
    "today 오늘 今日 今天 hoy", "tomorrow 내일 明日 明天 mañana manana",
    "모레 明後日 后天 後天")) for word in words.split()}
_WEEK = {word: n for n, words in enumerate((
    "monday 월요일 月曜日 月曜 lunes", "tuesday 화요일 火曜日 火曜 martes",
    "wednesday 수요일 水曜日 水曜 miércoles miercoles", "thursday 목요일 木曜日 木曜 jueves",
    "friday 금요일 金曜日 金曜 viernes", "saturday 토요일 土曜日 土曜 sábado sabado",
    "sunday 일요일 日曜日 日曜 domingo 星期天 周天 週天")) for word in words.split()}
_WEEK.update({day: n for n, day in enumerate(DAYS)})
_WEEK.update({head + day: n for head in ("星期", "周", "週")
              for n, day in enumerate("一二三四五六日")})
_YMD = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def now_text(now: datetime) -> str:
    """``2026-12-30 21:46 wed``"""
    return now.strftime("%Y-%m-%d %H:%M ") + DAYS[now.weekday()]


class AgentError(Exception):
    def __init__(self, code: str, message: str, next: str = "", **extra) -> None:  # noqa: A002
        super().__init__(message)
        self.code, self.message, self.next, self.extra = code, message, next, extra


def step_weight(cmd: str, args: dict) -> tuple[int, int]:
    """이 명령이 한도에 세는 (변경 수, 휴지통으로 보내는 메모 수)."""
    if args.get("dry_run") or cmd in ("window", "open"):
        return 0, 0
    if cmd == "trash":
        count = len(args.get("ids") or [])
        return count, count
    return (max(1, len(args.get("paths") or [])) if cmd == "attach" else 1), 0


def when_text(ms) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


_AGO = re.compile(r"^(\d{1,4})([mhd])$")


def parse_since(raw, now: datetime) -> datetime:
    """``memil changes --since`` 의 때. 없으면 하루 전이다. 읽지 못하면 AgentError(bad_time)."""
    text = str(raw or "").strip()
    if not text:
        return now - timedelta(days=1)
    hint = ("use `YYYY-MM-DD`, `YYYY-MM-DDTHH:MM`, `HH:MM` (today), `today`, `yesterday`, or "
            "`90m`, `2h`, `3d` for that long ago; now is " + now.strftime("%Y-%m-%d %H:%M"))
    low = text.lower()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    ago, clock = _AGO.match(low.removeprefix("-")), _HM.match(low)
    if low in ("today", "yesterday"):
        at = midnight - timedelta(days=low == "yesterday")
    elif ago:
        n = int(ago.group(1))
        at = now - {"m": timedelta(minutes=n), "h": timedelta(hours=n),
                    "d": timedelta(days=n)}[ago.group(2)]
    elif clock:
        at = midnight.replace(hour=int(clock.group(1)), minute=int(clock.group(2)))
    else:
        try:
            at = datetime.fromisoformat(text)
        except ValueError:
            raise AgentError("bad_time", f"cannot read the time `{text}`", hint) from None
        if at.tzinfo is not None:
            at = at.astimezone().replace(tzinfo=None)
    if at > now + timedelta(minutes=5):
        raise AgentError("bad_time", f"`{text}` is in the future", hint)
    if at.year < 2000:
        raise AgentError("bad_time", f"`{text}` is too long ago", hint)
    return at


def describe_rule(rule: rm.Rule) -> str:
    """알림 규칙을 한 줄로(영문)."""
    if rule.kind == rm.ONCE:
        text = f"once {rule.date} {rule.time}"
    elif rule.kind == rm.WEEKLY:
        text = f"weekly {','.join(DAYS[d] for d in rule.days)} {rule.time}"
    elif rule.kind == rm.MONTHLY and rule.monthly == rm.BY_LAST:
        text = f"monthly on the last day {rule.time}"
    elif rule.kind == rm.MONTHLY and rule.monthly == rm.BY_NTH and rule.base():
        nth = NTH[min(4, rm.nth_of(rule.base()))]
        text = f"monthly on the {nth} {DAYS[rule.base().weekday()]} {rule.time}"
    else:
        text = f"{rule.kind} {rule.time}"
    if rule.kind != rm.ONCE and rule.date:
        text += f" from {rule.date}"
    if rule.lead:
        text += f", {rule.lead} min early"
    return text


def parse_when(tokens: list[str], now: datetime, *, repeat: str | None = None,
               days: str | None = None, lead: int | None = None,
               by: str | None = None) -> rm.Rule:
    """``memil remind`` 의 때를 알림 규칙으로. 읽지 못하면 AgentError(bad_time)."""
    text = " ".join(tokens or []).replace("T", " ").strip().lower()
    hint = ("use `YYYY-MM-DD HH:MM`, `YYYY-MM-DD`, `HH:MM`, `today HH:MM`, "
            "`tomorrow HH:MM`, `monday HH:MM` or `+10m`/`+2h`/`+1d`; now is " + now_text(now))
    if not text:
        raise AgentError("bad_time", "a time is required",
                         f"{hint}; `memil read ID` shows what is set, --clear removes it")
    day: str | None = None
    clock: str | None = None
    named: int | None = None            # 요일로 적은 날
    rel = _REL.match(text)
    if rel:
        amount = int(rel.group(1))
        delta = {"m": timedelta(minutes=amount), "h": timedelta(hours=amount),
                 "d": timedelta(days=amount)}[rel.group(2)]
        at = now.replace(second=0, microsecond=0) + delta
        day, clock = at.date().isoformat(), f"{at.hour:02d}:{at.minute:02d}"
    else:
        for part in text.split():
            if part in _NEAR:
                day = (now.date() + timedelta(days=_NEAR[part])).isoformat()
            elif part in _WEEK:
                named = _WEEK[part]
            elif _YMD.match(part):
                day = part
            elif _HM.match(part):
                h, m = part.split(":")
                clock = f"{int(h):02d}:{m}"
            else:
                raise AgentError("bad_time", f"cannot read the time `{part}`", hint)
    kind = repeat or rm.ONCE
    if clock is None:
        clock = "09:00"
    if named is not None:
        if day is not None:
            raise AgentError("bad_time", "give a weekday or a date, not both", hint)
        # 다가오는 그 요일. 오늘이 그 요일이면 시각이 남았을 때만 오늘이다.
        h, m = (int(x) for x in clock.split(":"))
        ahead = (named - now.weekday()) % 7
        if not ahead and now.replace(hour=h, minute=m, second=0, microsecond=0) <= now:
            ahead = 7
        day = (now.date() + timedelta(days=ahead)).isoformat()
    if day is None:
        h, m = (int(x) for x in clock.split(":"))
        today = now.replace(hour=h, minute=m, second=0, microsecond=0)
        # 요일이나 날짜를 정하는 반복(매주, 매월, 매년)은 오늘이 기준이다.
        later = kind in (rm.ONCE, rm.DAILY, rm.WEEKDAYS) and today <= now
        day = (now.date() + timedelta(days=1 if later else 0)).isoformat()
    week: list[int] = []
    if kind == rm.WEEKLY:
        names = [DAYS[_WEEK[d]] if d in _WEEK else d[:3]
                 for d in map(str.strip, (days or "").lower().split(",")) if d]
        if not names:
            names = [DAYS[datetime.fromisoformat(day).weekday()]]
        for name in names:
            if name not in DAYS:
                raise AgentError("bad_time", f"unknown day `{name}`",
                                 "use mon,tue,wed,thu,fri,sat,sun")
            week.append(DAYS.index(name))
    elif days:
        raise AgentError("usage", "--days goes with --repeat weekly")
    if by and kind != rm.MONTHLY:
        raise AgentError("usage", "--by goes with --repeat monthly")
    rule = rm.Rule.from_dict({"kind": kind, "date": day, "time": clock, "days": week,
                              "lead": lead or 0,
                              "monthly": MONTHLY_BY.get(by or "date", rm.BY_DATE)})
    if rule is None:
        raise AgentError("bad_time", "that date or time is not valid", hint)
    if rm.next_time(rule, now) is None:
        raise AgentError("bad_time", "that time has already passed", hint)
    return rule
