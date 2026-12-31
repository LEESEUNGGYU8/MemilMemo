"""에이전트가 한 일의 기록. ``memil log`` 가 보여 주고 ``memil undo`` 가 되돌린다.

한 줄에 한 건(JSON)이다. 고치기 전의 본문을 함께 적어 두어야 되돌릴 수 있으므로, 본문이
든 파일이다(메모 사본을 두는 곳과 같은 폴더). 오래된 것부터 본문을 덜어 크기를 묶는다.
이 기록은 이 PC 의 것이다. 누가 무엇을 고쳤는지는 공유 PC 의 수정 이력이 따로 남긴다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

UNFINISHED = "agent_unfinished.json"
KEEP = 200                      # 남기는 건수
BODY_LIMIT = 512 * 1024         # 이보다 긴 본문은 적지 않는다(되돌리기는 이력 창에서)
BODY_BUDGET = 8 * 1024 * 1024   # 적어 둔 본문의 합


class Unfinished:
    """만들기 시작한 메모. 앱이 도중에 꺼지면 빈 메모가 남으므로, 다시 켰을 때 이어서 채울 수
    있게 넣을 글을 적어 두고 다 채우면 지운다."""

    def __init__(self, path: Path | None) -> None:
        self._path = path
        self._now: dict[str, dict] = {}
        self._left = self._read()

    def _read(self) -> dict[str, dict]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8")) if self._path else {}
        except (OSError, ValueError):
            return {}
        return ({k: v for k, v in raw.items() if isinstance(v, dict)}
                if isinstance(raw, dict) else {})

    def _write(self) -> None:
        if self._path is None:
            return
        rows = {**self._left, **self._now}
        try:
            if not rows:
                self._path.unlink(missing_ok=True)
                return
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            pass

    def begin(self, note_id: str, entry: dict) -> None:
        self._now[note_id] = entry
        self._write()

    def end(self, note_id: str) -> None:
        if self._now.pop(note_id, None) is not None:
            self._write()

    def take_left(self) -> dict[str, dict]:
        """지난번에 끝내지 못한 것들. 한 번만 준다. 하나씩 끝낼 때 ``end`` 로 지운다."""
        left, self._left = self._left, {}
        self._now.update(left)
        return left


class Journal:
    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path else None
        self._entries: list[dict] = []
        self._next = 1
        self._load()

    def beside(self, name: str) -> Path | None:
        """이 기록과 같은 폴더의 파일(파일에 적지 않는 기록이면 None)."""
        return self._path.with_name(name) if self._path is not None else None

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            with open(self._path, encoding="utf-8") as f:
                for raw in f:
                    raw = raw.strip()
                    if not raw:
                        continue
                    try:
                        entry = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(entry, dict) and isinstance(entry.get("op"), int):
                        self._entries.append(entry)
        except OSError:
            return
        self._entries = self._entries[-KEEP:]
        if self._entries:
            self._next = max(e["op"] for e in self._entries) + 1

    def _save(self) -> None:
        if self._path is None:
            return
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                for entry in self._entries:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            os.replace(tmp, self._path)
        except OSError:
            pass

    def _shrink(self) -> None:
        self._entries = self._entries[-KEEP:]
        total = 0
        for entry in reversed(self._entries):
            for key in ("before", "after"):
                body = entry.get(key)
                if not isinstance(body, str):
                    continue
                total += len(body)
                if total > BODY_BUDGET:
                    entry.pop(key, None)
                    entry["trimmed"] = True

    def add(self, entry: dict) -> int:
        """한 건을 적고 그 번호를 돌려준다. 너무 긴 본문은 빼고 적는다."""
        entry = dict(entry)
        for key in ("before", "after"):
            body = entry.get(key)
            if isinstance(body, str) and len(body) > BODY_LIMIT:
                entry.pop(key)
                entry["trimmed"] = True
        entry["op"] = self._next
        self._next += 1
        self._entries.append(entry)
        self._shrink()
        self._save()
        return entry["op"]

    def update(self, op: int, **values) -> None:
        entry = self.get(op)
        if entry is not None:
            entry.update(values)
            self._save()

    def next_op(self) -> int:
        """다음에 적는 일의 번호."""
        return self._next

    def batch(self, number: int) -> list[dict]:
        """묶음 하나로 한 일들(뒤에 한 것부터). 되돌린 것과 되돌리기 자체는 뺀다."""
        return [e for e in reversed(self._entries) if e.get("batch") == number
                and not e.get("undone") and e.get("kind") != "undo"]

    def get(self, op: int) -> dict | None:
        for entry in reversed(self._entries):
            if entry["op"] == op:
                return entry
        return None

    def last_undoable(self) -> dict | None:
        for entry in reversed(self._entries):
            if not entry.get("undone") and entry.get("kind") != "undo":
                return entry
        return None

    def __len__(self) -> int:
        return len(self._entries)

    def recent(self, limit: int = 20) -> list[dict]:
        return list(reversed(self._entries[-max(1, limit):]))

    def clear(self) -> None:
        self._entries.clear()
        self._save()
