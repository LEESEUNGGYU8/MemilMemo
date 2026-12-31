"""위젯을 에이전트의 말로: 내용을 글로 적고, 받은 옵션을 위젯의 동작으로 바꾼다.

화면 부품을 쓰지 않는 순수 함수다. 사람을 대신하는 동작(투표하기, 주문하기, 사다리 시작,
오목 두기)은 여기에 없다. 남의 표와 주문을 없애는 변경은 :func:`plan` 이 거절한다."""
from __future__ import annotations

from datetime import date

from .. import widgets
from ..widgets import graph as graph_kind
from ..widgets import holidays, ladder as ladder_kind, order as order_kind
from ..widgets import vote as vote_kind
from ..widgets.calendar import MAX_DAYS_OFF, PACKS
from ..widgets.dday import dday_label
from ..widgets.graph import clean_value
from ..widgets.media import KINDS as MEDIA, format_size
from ..widgets.omok import to_move
from .common import AgentError

# 종류마다 받는 옵션(widget-add, widget-set). 이름은 명령의 옵션 이름에서 -- 를 뺀 것이다.
FLAGS = {
    "vote": ("title", "item", "add_item", "multi", "single", "anonymous", "close", "reopen"),
    "order": ("item", "add_item", "close", "reopen"),
    "dday": ("title", "date"),
    "calendar": ("country", "show", "day_off", "remove_day_off"),
    "graph": ("title", "chart", "labels", "series"),
    "ladder": ("who", "result"),
    "omok": (),
}
KINDS = tuple(FLAGS)
_ONLY_SET = ("add_item", "single", "close", "reopen", "remove_day_off")
_ALL = sorted({flag for flags in FLAGS.values() for flag in flags})
_REFUSED = {
    "not_allowed": ("not_allowed", "only the person who made the widget changes it"),
    "started": ("not_allowed", "the ladder has started; its entries cannot change"),
    "limit": ("too_long", "the widget cannot hold that many entries"),
    "too_large": ("too_long", "the widget cannot hold that much"),
    "newer": ("unavailable", "the widget was made by a newer version of the app"),
}


def _dash(flag: str) -> str:
    return "--" + flag.replace("_", "-")


def refusal(error: str) -> AgentError:
    """위젯이 거절한 까닭을 오류로."""
    code, message = _REFUSED.get(error, ("usage", f"the widget refused the change ({error})"))
    return AgentError(code, message)


# ── 보여 주기 ────────────────────────────────────────────────────────────

def describe(data: dict, today: date) -> tuple[dict, list[str]]:
    """위젯 하나의 내용: (JSON 값, 글 줄들)."""
    kind = data.get("kind")
    out: dict = {"kind": kind, "made_by": data.get("owner", "")}
    text: list[str] = []
    if kind == "vote":
        total = len({v for o in data["options"] for v in o["voters"]})
        out.update(title=data["question"], multi=data["multi"], anonymous=data["anonymous"],
                   closed=data["closed"], voters=total, items=[])
        text.append(f"title: {data['question'] or '(none)'}")
        text.append(", ".join(["several choices" if data["multi"] else "one choice",
                               "anonymous" if data["anonymous"] else "names shown",
                               "closed" if data["closed"] else "open", f"{total} voted"]))
        for option in data["options"]:
            row = {"text": option["text"], "votes": len(option["voters"])}
            line = f"- {option['text']}: {row['votes']}"
            if not data["anonymous"]:
                # 익명 투표에서는 화면에도 이름이 없다. 에이전트에게도 알리지 않는다.
                row["names"] = list(option["voters"])
                line += f" ({', '.join(option['voters'])})" if option["voters"] else ""
            out["items"].append(row)
            text.append(line)
    elif kind == "order":
        totals = order_kind.item_totals(data)
        out.update(closed=data["closed"], people=len(data["orders"]),
                   items=[{"text": item, "quantity": totals.get(item, 0),
                           "names": order_kind.who_ordered(data, item)}
                          for item in data["menu"]])
        text.append(f"{'closed' if data['closed'] else 'open'}, {len(data['orders'])} ordered")
        text += [f"- {row['text']}: {row['quantity']}"
                 + (f" ({row['names']})" if row["names"] else "") for row in out["items"]]
    elif kind == "dday":
        label = dday_label(date.fromisoformat(data["date"]), today) if data["date"] else ""
        out.update(title=data["label"], date=data["date"], count=label)
        text.append(f"title: {data['label'] or '(none)'}")
        text.append(f"date: {data['date'] or '(none)'}" + (f", {label}" if label else ""))
    elif kind == "calendar":
        shown = [p for p in PACKS if data["packs"].get(p)]
        out.update(country=data["country"], show=shown, days_off=data["days_off"])
        text.append(f"country: {data['country']}, shows: {', '.join(shown) or 'nothing'}")
        text += [f"- day off {d['date']}" + (f" {d['label']}" if d["label"] else "")
                 for d in data["days_off"]]
    elif kind == "graph":
        out.update(title=data["title"], chart=data["chart"], labels=data["labels"],
                   series=data["series"])
        text.append(f"title: {data['title'] or '(none)'}, chart: {data['chart']}")
        text.append("labels: " + ", ".join(data["labels"]))
        text += [f"- {s['name'] or '(no name)'}: "
                 + ", ".join("" if v is None else f"{v:g}" for v in s["values"])
                 for s in data["series"]]
    elif kind == "ladder":
        ends = ladder_kind.outcome(data)
        out.update(started=data["started"], who=data["participants"], results=data["results"])
        text.append("started" if data["started"] else "not started")
        if ends:
            out["outcome"] = {who: data["results"][ends[i]]
                              for i, who in enumerate(data["participants"])}
            text += [f"- {who}: {result or '(empty)'}" for who, result in out["outcome"].items()]
        else:
            text.append("who: " + ", ".join(data["participants"]))
            text.append("results: " + ", ".join(r or "(empty)" for r in data["results"]))
    elif kind == "omok":
        winner = data["winner"]
        out.update(black=data["black"], white=data["white"], moves=len(data["moves"]),
                   winner=winner)
        text.append(f"black: {data['black'] or '(nobody)'}, white: "
                    f"{data['white'] or '(nobody)'}, {len(data['moves'])} moves, "
                    + (f"result: {winner}" if winner else f"next: {to_move(data)}"))
    elif kind in MEDIA:
        out.update(name=data["name"], state=data["state"])
        line = f"file: {data['name']}, {data['state']}"
        if kind == "video" and data.get("duration"):
            out["seconds"] = round(data["duration"] / 1000)
            line += f", {out['seconds']} s"
        elif kind == "slides":
            out["pages"] = len(data.get("pages") or [])
            line += f", {out['pages']} pages"
        elif kind == "file" and data.get("file"):
            out["bytes"] = data["file"][1]
            line += f", {format_size(out['bytes'])}"
        if data["state"] == "failed":
            out["error"] = data.get("error", "")
            line += f" ({out['error']})"
        text.append(line)
    return out, text


# ── 옵션 읽기 ────────────────────────────────────────────────────────────

def _day(raw) -> str:
    try:
        return date.fromisoformat(str(raw or "").strip()).isoformat()
    except ValueError:
        raise AgentError("usage", f"`{raw}` is not a date", "write it as YYYY-MM-DD") from None


def _day_off(raw) -> dict:
    day, _, label = str(raw).strip().partition(" ")
    return {"date": _day(day), "label": label.strip()}


def _strings(raw, name: str, most: int, *, distinct: bool = True) -> list[str]:
    items = [" ".join(str(x).split()) for x in (raw if isinstance(raw, list) else [raw])]
    if len(items) > most:
        raise AgentError("too_long", f"{_dash(name)} can be given at most {most} times")
    if distinct and (len(set(items)) != len(items) or not all(items)):
        raise AgentError("usage", f"every {_dash(name)} must be different and not empty")
    return items


def _labels(raw) -> list[str]:
    return [part.strip() for part in str(raw).split(",")]


def _series(raw, points: int) -> list[dict]:
    rows = []
    for text in _strings(raw, "series", graph_kind.MAX_SERIES, distinct=False):
        name, eq, values = text.rpartition("=")
        if not eq:
            name, values = "", text
        numbers = []
        for cell in values.split(","):
            cell = cell.strip()
            value = clean_value(_number(cell)) if cell else None
            if cell and value is None:
                raise AgentError("usage", f"`{cell}` in --series is not a number",
                                 "write it as \"Name=1,2,3\"; leave a value empty to skip it")
            numbers.append(value)
        if len(numbers) != points:
            raise AgentError("usage", f"--series `{name}` has {len(numbers)} values for "
                             f"{points} labels")
        rows.append({"name": name.strip(), "values": numbers})
    return rows


def _number(cell: str):
    try:
        return float(cell)
    except ValueError:
        return None


def _given(args: dict, flag: str) -> bool:
    """빈 글도 준 것이다(제목을 비운다)."""
    return args.get(flag) not in (None, False, [])


def check_flags(kind: str, args: dict, *, new: bool) -> None:
    """이 종류가 받지 않는 옵션을 받았으면 알린다."""
    allowed = [f for f in FLAGS[kind] if not (new and f in _ONLY_SET)]
    for flag in _ALL:
        if _given(args, flag) and flag not in allowed:
            takes = ", ".join(_dash(f) for f in allowed) or "no options"
            raise AgentError("usage", f"{_dash(flag)} does not go with a {kind} widget",
                             f"{kind} takes {takes}")


def _country(raw) -> str:
    code = str(raw).strip().upper()
    if code not in holidays.COUNTRIES:
        raise AgentError("usage", f"unknown country `{raw}`",
                         "use one of: " + ", ".join(holidays.COUNTRIES))
    return code


def _packs(raw) -> dict[str, bool]:
    names = [p.strip().lower() for p in str(raw).split(",") if p.strip()]
    wrong = [p for p in names if p not in PACKS and p != "none"]
    if wrong:
        raise AgentError("usage", f"unknown --show `{wrong[0]}`",
                         "use holidays, observances, tax (separated by commas) or none")
    return {p: p in names for p in PACKS}


def build(kind: str, args: dict, owner: str) -> dict:
    """``widget-add`` 의 옵션으로 새 위젯의 데이터를 만든다."""
    check_flags(kind, args, new=True)
    options: dict = {}
    title = " ".join(str(args.get("title") or "").split())
    if kind == "vote":
        items = _strings(args.get("item") or [], "item", vote_kind.MAX_OPTIONS)
        if len(items) < 2:
            raise AgentError("usage", "a vote needs at least two --item")
        options = {"question": title, "options": items, "multi": bool(args.get("multi")),
                   "anonymous": bool(args.get("anonymous"))}
    elif kind == "order":
        options = {"menu": _strings(args.get("item") or [], "item", order_kind.MAX_ITEMS)}
    elif kind == "dday":
        if not args.get("date"):
            raise AgentError("usage", "a dday needs --date YYYY-MM-DD")
        options = {"label": title, "date": _day(args["date"])}
    elif kind == "calendar":
        if args.get("country"):
            options["country"] = _country(args["country"])
        if args.get("show"):
            options["packs"] = _packs(args["show"])
    elif kind == "graph":
        if not args.get("labels") or not args.get("series"):
            raise AgentError("usage", "a graph needs --labels and at least one --series")
        labels = _labels(args["labels"])
        if len(labels) > graph_kind.MAX_POINTS:
            raise AgentError("too_long", f"a graph holds at most {graph_kind.MAX_POINTS} labels")
        options = {"title": title, "chart": args.get("chart") or "bar", "labels": labels,
                   "series": _series(args["series"], len(labels))}
    elif kind == "ladder":
        who = _strings(args.get("who") or [], "who", ladder_kind.MAX_PEOPLE)
        results = _strings(args.get("result") or [], "result", ladder_kind.MAX_PEOPLE,
                           distinct=False) if args.get("result") else []
        if len(who) < 2 or len(results) > len(who):
            raise AgentError("usage", "a ladder needs at least two --who, and no more --result "
                             "than --who")
        options = {"participants": who, "results": results}
    data = widgets.get(kind).new_data(owner, **options)
    if kind == "calendar" and args.get("day_off"):
        days = args["day_off"] if isinstance(args["day_off"], list) else [args["day_off"]]
        if len(days) > MAX_DAYS_OFF:
            raise AgentError("too_long", f"at most {MAX_DAYS_OFF} days off")
        data["days_off"] = [_day_off(d) for d in days]
        data = widgets.get(kind).validate(data)
    return data


# ── 설정 바꾸기 ──────────────────────────────────────────────────────────

def settings_of(data: dict) -> dict:
    """사람이 정한 것만(표, 주문, 놀이의 진행, 크기를 뺀다)."""
    kind = data.get("kind")
    if kind == "vote":
        return {"title": data["question"], "items": [o["text"] for o in data["options"]],
                "multi": data["multi"], "anonymous": data["anonymous"],
                "closed": data["closed"]}
    if kind == "order":
        return {"items": list(data["menu"]), "closed": data["closed"]}
    if kind == "dday":
        return {"title": data["label"], "date": data["date"]}
    if kind == "calendar":
        return {"country": data["country"], "packs": dict(data["packs"]),
                "days_off": [dict(d) for d in data["days_off"]]}
    if kind == "graph":
        return {k: data[k] for k in ("title", "chart", "labels", "series")}
    if kind == "ladder":
        return {"who": list(data["participants"]), "results": list(data["results"])}
    return {}


def wanted(data: dict, args: dict) -> dict:
    """``widget-set`` 의 옵션을 지금 설정에 적용한 새 설정."""
    kind = data["kind"]
    if kind not in FLAGS or not FLAGS[kind]:
        raise AgentError("usage", f"a {kind} widget has nothing to set")
    check_flags(kind, args, new=False)
    if not any(_given(args, f) for f in FLAGS[kind]):
        raise AgentError("usage", "say what to change",
                         f"{kind} takes " + ", ".join(_dash(f) for f in FLAGS[kind]))
    out = settings_of(data)
    if args.get("title") is not None and "title" in out:
        out["title"] = " ".join(str(args["title"]).split())
    if kind in ("vote", "order"):
        most = vote_kind.MAX_OPTIONS if kind == "vote" else order_kind.MAX_ITEMS
        if args.get("item"):
            out["items"] = _strings(args["item"], "item", most)
        if args.get("add_item"):
            out["items"] = _strings(out["items"] + _strings(args["add_item"], "add_item", most),
                                    "item", most)
        if args.get("close") and args.get("reopen"):
            raise AgentError("usage", "give --close or --reopen, not both")
        if args.get("close") or args.get("reopen"):
            out["closed"] = bool(args.get("close"))
    if kind == "vote":
        if args.get("multi") and args.get("single"):
            raise AgentError("usage", "give --multi or --single, not both")
        if args.get("multi") or args.get("single"):
            out["multi"] = bool(args.get("multi"))
        if args.get("anonymous"):
            out["anonymous"] = True
    elif kind == "dday" and args.get("date"):
        out["date"] = _day(args["date"])
    elif kind == "calendar":
        if args.get("country"):
            out["country"] = _country(args["country"])
        if args.get("show"):
            out["packs"] = _packs(args["show"])
        days = {d["date"]: d["label"] for d in out["days_off"]}
        for raw in args.get("remove_day_off") or []:
            if days.pop(_day(raw), None) is None:
                raise AgentError("no_match", f"{raw} is not a day off in this calendar")
        for raw in args.get("day_off") or []:
            item = _day_off(raw)
            days[item["date"]] = item["label"]
        out["days_off"] = [{"date": d, "label": days[d]} for d in sorted(days)]
    elif kind == "graph":
        if args.get("chart"):
            out["chart"] = args["chart"]
        if args.get("labels"):
            out["labels"] = _labels(args["labels"])
            if not args.get("series") and len(out["labels"]) != len(data["labels"]):
                raise AgentError("usage", "the number of labels changes, so give --series too")
        if args.get("series"):
            out["series"] = _series(args["series"], len(out["labels"]))
    elif kind == "ladder":
        if args.get("who"):
            out["who"] = _strings(args["who"], "who", ladder_kind.MAX_PEOPLE)
        if args.get("result"):
            out["results"] = _strings(args["result"], "result", ladder_kind.MAX_PEOPLE,
                                      distinct=False)
        if len(out["who"]) < 2:
            raise AgentError("usage", "a ladder needs at least two --who")
        out["results"] = (out["results"] + [""] * len(out["who"]))[:len(out["who"])]
    return out


def _ops(data: dict, target: dict) -> list[dict]:
    """지금 설정을 ``target`` 으로 바꾸는 위젯의 동작들."""
    kind, now, ops = data["kind"], settings_of(data), []
    if kind == "vote":
        if any(now[k] != target[k] for k in ("title", "items", "multi", "anonymous")):
            ops.append({"op": "configure", "question": target["title"],
                        "options": target["items"], "multi": target["multi"],
                        "anonymous": target["anonymous"]})
    elif kind == "order":
        if now["items"] != target["items"]:
            ops.append({"op": "set_menu", "menu": target["items"]})
    elif kind == "dday":
        if now != target:
            ops.append({"op": "set", "label": target["title"], "date": target["date"]})
    elif kind == "calendar":
        if now["country"] != target["country"]:
            ops.append({"op": "set_country", "country": target["country"]})
        ops += [{"op": "set_pack", "pack": p, "on": bool(target["packs"].get(p))}
                for p in PACKS if now["packs"].get(p) != target["packs"].get(p)]
        have = {d["date"]: d["label"] for d in now["days_off"]}
        want = {d["date"]: d["label"] for d in target["days_off"]}
        ops += [{"op": "remove_day_off", "date": d} for d in have if d not in want]
        ops += [{"op": "add_day_off", "date": d, "label": label} for d, label in want.items()
                if have.get(d) != label]
    elif kind == "graph":
        if any(now[k] != target[k] for k in ("title", "labels", "series")):
            ops.append({"op": "set_data", "labels": target["labels"],
                        "series": target["series"], "title": target["title"]})
        if now["chart"] != target["chart"]:
            ops.append({"op": "set_kind", "chart": target["chart"]})
    elif kind == "ladder":
        if now != target:
            ops.append({"op": "set_entries", "participants": target["who"],
                        "results": target["results"]})
    if "closed" in target and now["closed"] != target["closed"]:
        ops.append({"op": "close" if target["closed"] else "reopen"})
    return ops


def _answers(data: dict) -> int:
    """사람들이 넣은 표나 주문의 수."""
    if data["kind"] == "vote":
        return sum(len(o["voters"]) for o in data["options"])
    if data["kind"] == "order":
        return sum(qty for lines in data["orders"].values() for qty in lines.values())
    return 0


def plan(data: dict, target: dict, user: str, now_ms: int) -> tuple[list[dict], dict]:
    """``target`` 으로 바꾸는 동작들과 바뀐 뒤의 데이터. 공유 PC 와 같은 규칙으로 먼저
    적용해 본다. 표나 주문이 없어지거나 익명이 풀리는 변경은 거절한다."""
    kind = widgets.usable_kind(data)
    if kind is None:
        raise refusal("newer")
    ops, work = _ops(data, target), data
    for op in ops:
        work, error = kind.apply_op(work, op, user, now_ms)
        if error:
            raise refusal(error)
    lost = _answers(data) - _answers(work)
    if lost > 0:
        raise AgentError("not_allowed", f"this would throw away {lost} vote(s) or order(s) that "
                         "people already gave", "keep those items, or tell the user")
    if data.get("anonymous") and not work.get("anonymous") and _answers(data):
        raise AgentError("not_allowed", "people voted anonymously; agents do not show their "
                         "names", "tell the user")
    return ops, work
