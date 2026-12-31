"""사람과 관계된 것: 누구를 부를 수 있는가, '@이름' 이 전해졌는가, 공지를 누가 읽었는가.

:class:`~app.agent.bridge.AgentBridge` 가 물려받는다. '@이름' 알림은 앱이 메모를 저장할 때
스스로 보낸다(host_server._send_mentions). 에이전트는 그 결과를 볼 수 없어 글만 적고 불렀다고
답하기 쉬우므로, 누구에게 전해졌고 왜 전해지지 않았는지를 답에 적는다."""
from __future__ import annotations

import re
from collections import Counter

from .. import mentions
from ..text_detect import find_mentions
from . import policy
from .common import AgentError

MAX_PEOPLE = 40         # status 에 적는 사람 수
MAX_UNKNOWN = 5         # 모르는 이름을 이만큼까지 적는다
# 주소 안의 것(https://…/@name)은 부른 것이 아니다.
_AT = re.compile(r"(?<![^\W_])(?<![_/])@([^\W\d_][\w.\-]{0,31})")


class PeopleCommands:
    def _people(self) -> list[dict]:
        """이 사용자 말고 메모를 함께 쓰는 사람들: ``{"name", "connected"}``."""
        win = self._win
        if win._solo:
            return []
        me = self._me()
        # 끊긴 동안에는 누가 붙어 있는지 모른다(명단은 끊기기 전의 것이다).
        return [{"name": name, "connected": bool(win._connected) and name in win._users}
                for name in win._reminder_people([]) if name != me]

    def _callable_people(self) -> list[dict]:
        """에이전트가 부를 수 있는 사람들. 공유 메모를 고칠 수 없으면 아무도 없다."""
        return self._people() if self.shared_level() == policy.WRITE else []

    @staticmethod
    def _names_text(people: list[dict]) -> str:
        shown = ", ".join(p["name"] + (" (connected)" if p["connected"] else "")
                          for p in people[:MAX_PEOPLE])
        more = len(people) - MAX_PEOPLE
        return shown + (f", and {more} more" if more > 0 else "")

    def _targets(self, raw: str) -> list[str]:
        """``--for`` 에 적은 이름들을 아는 사람의 이름으로. 모르는 이름이면 거절한다(조용히
        받으면 아무에게도 울리지 않는 알림이 된다)."""
        known = [self._me()] + [p["name"] for p in self._people()]
        by_key = {name.casefold(): name for name in known}
        out: list[str] = []
        for name in (part.strip() for part in raw.split(",")):
            if not name:
                continue
            found = by_key.get(name.removeprefix("@").casefold())
            if found is None:
                raise AgentError("not_found", f"nobody here is called `{name}`",
                                 "people: " + self._names_text(self._people())
                                 if len(known) > 1 else "no one else has joined yet")
            if found not in out:
                out.append(found)
        return out

    # ── @이름 ────────────────────────────────────────────────────────────

    def _mentions_in(self, before: str | None, after: str) -> tuple[list[str], list[str]]:
        """새로 적은 '@이름' 들: (아는 사람, 모르는 이름). 공유 PC 와 같은 규칙으로 센다."""
        if "@" not in (after or ""):
            return [], []
        known = self._win._reminder_people([])
        new = mentions.new_mentions(before or "", after, known)

        def strangers(content: str) -> Counter:
            text = mentions.plain_of(content)
            taken = {hit.start for hit in find_mentions(text, known)}
            return Counter(m.group(1).rstrip(".-") for m in _AT.finditer(text) if m.start() not in taken)

        old = strangers(before or "")
        unknown = [name for name, n in strangers(after).items() if n > old[name]]
        return [name for name in known if name in new], unknown[:MAX_UNKNOWN]

    def _mention_report(self, note: dict, before: str | None) -> tuple[dict, str]:
        """고친 글에서 부른 사람들에게 무슨 일이 있었는지: (답의 데이터, 한 줄). 부른 적이
        없으면 빈 것."""
        names, unknown = self._mentions_in(before, note.get("content") or "")
        if not names and not unknown:
            return {}, ""
        win, me = self._win, self._me()
        if win._solo or win._note_is_private(note):
            why = ("solo mode, nobody else has these notes" if win._solo
                   else "only the user sees this note")
            shown = [*names, *unknown]
            return ({"notified": [], "later": [], "not_notified": shown, "why": why},
                    "mentions: nobody is notified of " + ", ".join(f"@{n}" for n in shown)
                    + f" ({why})")
        now = [n for n in names if n != me and n in win._users]
        later = [n for n in names if n != me and n not in win._users]
        parts = []
        if now:
            parts.append("notified " + ", ".join(now))
        if later:
            parts.append(", ".join(later) + " will be notified on their next connection")
        if me in names:
            parts.append(f"@{me} is the user, so nobody is notified of that")
        if unknown:
            parts.append("nobody here is called " + ", ".join(f"@{n}" for n in unknown)
                         + " (`memil status` lists the people)")
        return ({"notified": now, "later": later,
                 "not_notified": [n for n in names if n == me] + unknown},
                "mentions: " + "; ".join(parts))

    def _missed_mentions(self, note: dict) -> tuple[dict, str]:
        """나만 보던 메모가 모두에게 보이게 됐다. 그동안 적은 '@이름' 은 알리지 않으므로
        그렇다고 적는다."""
        names = [n for n in self._mentions_in(None, note.get("content") or "")[0]
                 if n != self._me()]
        if not names:
            return {}, ""
        return ({"notified": [], "later": [], "not_notified": names,
                 "why": "written while only the user saw the note"},
                "mentions: nobody was notified of " + ", ".join(f"@{n}" for n in names)
                + ", because it was written while only the user saw the note; add a line with "
                "the name to notify them")

    # ── 공지를 읽은 사람 ─────────────────────────────────────────────────

    def _readers(self, note_id: str) -> dict | None:
        """사용자가 올린 공지를 누가 읽었는가. 남의 공지이면 None(이 PC 는 모른다)."""
        if self._win._notices.get(note_id) != self._me():
            return None
        read, unread = self._win._read_counts(note_id)
        return {"read": [name for name, _at in read], "not_yet": list(unread)}
