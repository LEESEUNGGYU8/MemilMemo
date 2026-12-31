"""memil 의 명령 체계: 명령, 옵션, 종료 코드. 표준 라이브러리만 쓴다.

명령줄 프로그램(``cli/memil.py``)이 이 표로 인자를 읽고, 앱(``bridge``)이 같은 표로
받은 요청을 확인한다. ``memil help --json`` 이 이 표를 그대로 보여 준다.
"""
from __future__ import annotations

import argparse

SCHEMA = "memil/1"
PROTOCOL = 1

# 종료 코드. 0 이 아니면 표준 오류에 error:, message:, next: 줄이 나온다.
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_REFUSED, EXIT_NOT_FOUND = 0, 1, 2, 3, 4
EXIT_UNAVAILABLE, EXIT_CONFLICT, EXIT_NEEDS_USER, EXIT_TIMEOUT = 5, 6, 7, 8
EXIT_NAMES = {
    EXIT_OK: "ok", EXIT_FAILED: "failed", EXIT_USAGE: "usage", EXIT_REFUSED: "refused",
    EXIT_NOT_FOUND: "not_found", EXIT_UNAVAILABLE: "unavailable",
    EXIT_CONFLICT: "conflict", EXIT_NEEDS_USER: "needs_user", EXIT_TIMEOUT: "timeout",
}
EXIT_MEANING = {
    EXIT_OK: "done",
    EXIT_FAILED: "unexpected failure",
    EXIT_USAGE: "wrong arguments; fix the command",
    EXIT_REFUSED: "not permitted by the safety policy; do not retry, tell the user",
    EXIT_NOT_FOUND: "no such note, folder, text or operation",
    EXIT_UNAVAILABLE: "the app is not running, agent access is off, or it is offline",
    EXIT_CONFLICT: "the note changed or is being edited; read it again and retry",
    EXIT_NEEDS_USER: "paused by a safety limit; the user must allow it in the app",
    EXIT_TIMEOUT: "the app did not answer in time; check with `memil read`",
}

# 오류 까닭 → 종료 코드.
ERROR_EXIT = {
    "usage": EXIT_USAGE, "bad_line": EXIT_USAGE, "ambiguous": EXIT_USAGE,
    "too_long": EXIT_USAGE, "bad_time": EXIT_USAGE, "not_a_checkbox": EXIT_USAGE,
    "exists": EXIT_USAGE,
    "read_only": EXIT_REFUSED, "out_of_scope": EXIT_REFUSED, "not_allowed": EXIT_REFUSED,
    "locked_line": EXIT_REFUSED, "too_many": EXIT_REFUSED, "notice": EXIT_REFUSED,
    "not_found": EXIT_NOT_FOUND, "no_match": EXIT_NOT_FOUND,
    "not_running": EXIT_UNAVAILABLE, "disabled": EXIT_UNAVAILABLE,
    "offline": EXIT_UNAVAILABLE, "old_host": EXIT_UNAVAILABLE,
    "unavailable": EXIT_UNAVAILABLE,
    "version_changed": EXIT_CONFLICT, "locked": EXIT_CONFLICT, "busy": EXIT_CONFLICT,
    "changed_since": EXIT_CONFLICT,
    "paused": EXIT_NEEDS_USER,
    "timeout": EXIT_TIMEOUT,
    "failed": EXIT_FAILED,
}


def exit_code(error: str) -> int:
    return ERROR_EXIT.get(error, EXIT_FAILED)


# ── 명령 표 ──────────────────────────────────────────────────────────────
#
# 인자: name(-- 로 시작하면 옵션), help, 그리고 flag(값 없는 옵션), nargs, type("int"),
# choices, metavar, repeat(여러 번 줄 수 있는 옵션) 가운데 필요한 것.

_ID = {"name": "id", "help": "note id from `memil list` (the first 8 characters are enough)"}
_TEXT = {"name": "text", "nargs": "*",
         "help": "body lines, one argument per line (see `memil guide format`)"}
_FILE = {"name": "--file", "metavar": "PATH",
         "help": "read the body from a UTF-8 file instead; `-` reads standard input"}
_IF = {"name": "--if-version", "type": "int", "metavar": "N",
       "help": "apply only if the note is still at version N"}
_DRY = {"name": "--dry-run", "flag": True,
        "help": "check and show what would change, change nothing"}
_FULL = {"name": "--full", "flag": True,
         "help": "answer with the whole note as it is now, not only the changed lines"}
_LIMIT = {"name": "--limit", "type": "int", "metavar": "N", "help": "show at most N items"}
_AT = {"name": "--at", "type": "int", "metavar": "N",
       "help": "put it before this line (needs --if-version); default: the end of the note"}
_WIDGET = {"name": "widget", "help": "widget id from `memil widget ID` (or from `memil read`)"}
_WIDGET_FLAGS = [
    {"name": "--title", "metavar": "TEXT", "help": "vote question, dday name or graph title"},
    {"name": "--item", "metavar": "TEXT", "repeat": True,
     "help": "vote choice or order menu item; repeat it for each one"},
    {"name": "--multi", "flag": True, "help": "vote: people may pick several choices"},
    {"name": "--anonymous", "flag": True, "help": "vote: hide who voted"},
    {"name": "--date", "metavar": "DATE", "help": "dday: the day, YYYY-MM-DD"},
    {"name": "--country", "metavar": "CODE",
     "help": "calendar: whose holidays (KR, JP, US, CN, TW, HK, ES, MX)"},
    {"name": "--show", "metavar": "LIST",
     "help": "calendar: holidays, observances, tax (commas) or none"},
    {"name": "--day-off", "metavar": "\"DATE NAME\"", "repeat": True,
     "help": "calendar: mark a day off, e.g. \"2026-12-24 Office closed\""},
    {"name": "--chart", "choices": ["bar", "line"], "metavar": "KIND",
     "help": "graph: bar or line"},
    {"name": "--labels", "metavar": "A,B,C", "help": "graph: names along the bottom"},
    {"name": "--series", "metavar": "\"NAME=1,2,3\"", "repeat": True,
     "help": "graph: one row of numbers, as many as the labels; repeat it for more rows"},
    {"name": "--who", "metavar": "NAME", "repeat": True, "help": "ladder: a participant"},
    {"name": "--result", "metavar": "TEXT", "repeat": True, "help": "ladder: a result"},
]
_WIDGET_KINDS = ["vote", "order", "dday", "calendar", "graph", "ladder", "omok"]

COMMANDS: list[dict] = [
    {"name": "status", "group": "look", "writes": False,
     "summary": "show whether the app is reachable, what you may do, and the current time",
     "args": []},
    {"name": "guide", "group": "look", "writes": False, "local": True,
     "summary": "print the short manual, or one TOPIC of the full one",
     "args": [{"name": "topic", "nargs": "?",
               "help": "commands, output, format, widgets, files, reminders, batch, safety, "
               "examples, shells, or all"}]},
    {"name": "help", "group": "look", "writes": False, "local": True,
     "summary": "list commands, or show one command; --json prints the command table",
     "args": [{"name": "command", "nargs": "?", "help": "command to describe"}]},
    {"name": "mcp", "group": "serve", "writes": False, "local": True,
     "summary": "serve these commands over MCP (stdio), for AI apps that cannot run programs; "
     "Settings > AI agent has the text for their configuration file",
     "args": []},
    {"name": "list", "group": "look", "writes": False,
     "summary": "list notes, newest change first",
     "args": [
         {"name": "--query", "metavar": "TEXT", "help": "only notes that contain TEXT"},
         {"name": "--folder", "metavar": "NAME",
          "help": "only notes in this folder (name or id); `none` means no folder"},
         {"name": "--todo", "flag": True, "help": "only notes with unchecked checkboxes"},
         {"name": "--trash", "flag": True, "help": "list the trash instead"},
         _LIMIT]},
    {"name": "search", "group": "look", "writes": False,
     "summary": "find notes by text and show the matching lines",
     "args": [{"name": "query", "help": "text to find (words are ANDed)"}, _LIMIT]},
    {"name": "todo", "group": "look", "writes": False,
     "summary": "show the unchecked checkbox lines of all notes, note by note",
     "args": [{"name": "--folder", "metavar": "NAME",
               "help": "only notes in this folder (name or id); `none` means no folder"},
              {"name": "--limit", "type": "int", "metavar": "N",
               "help": "show at most N notes"}]},
    {"name": "changes", "group": "look", "writes": False,
     "summary": "show only the notes whose words or ticks changed since a time, and how",
     "args": [{"name": "--since", "metavar": "WHEN",
               "help": "2026-12-29, 2026-12-29T09:00, 09:00, today, yesterday, 90m, 2h or 3d "
               "(ago); default: 1d"},
              {"name": "--folder", "metavar": "NAME",
               "help": "only notes in this folder (name or id); `none` means no folder"},
              _LIMIT]},
    {"name": "read", "group": "look", "writes": False,
     "summary": "print a note as numbered lines, with its version",
     "args": [_ID, {"name": "--lines", "metavar": "A-B", "help": "only lines A to B"},
              {"name": "--plain", "flag": True,
               "help": "leave out text colors, highlights, sizes and underlines"}]},
    {"name": "widget", "group": "look", "writes": False,
     "summary": "show what the widgets in a note hold (votes, orders, dates, numbers); "
     "`widget-add` adds one",
     "args": [_ID, {"name": "widget", "nargs": "?", "help": "only this widget"}]},
    {"name": "snapshot", "group": "look", "writes": False,
     "summary": "save a picture of a note as a PNG file, to check how it looks",
     "args": [_ID, {"name": "png", "metavar": "FILE.png",
                    "help": "file to write; a PNG file there is replaced"},
              {"name": "--full", "flag": True,
               "help": "the whole note, not only what fits in its window"}]},
    {"name": "folders", "group": "look", "writes": False,
     "summary": "list folders", "args": []},
    {"name": "history", "group": "look", "writes": False,
     "summary": "show who changed a note and when (AI changes are marked), or with --entry the "
     "text it had then",
     "args": [_ID, {"name": "--entry", "type": "int", "metavar": "N",
                    "help": "show the text of the note as history entry N left it"}, _LIMIT]},
    {"name": "new", "group": "write", "writes": True,
     "summary": "create a note; prints its id",
     "args": [_TEXT, _FILE,
              {"name": "--folder", "metavar": "NAME", "help": "put it in this folder"},
              {"name": "--shared", "flag": True,
               "help": "make it visible to everyone on the share (default: only the user)"},
              {"name": "--color", "metavar": "COLOR",
               "help": "a color name from `memil guide format`, or #RRGGBB"},
              {"name": "--remind", "metavar": "WHEN",
               "help": "also set a reminder (same forms as `memil remind`)"},
              _DRY, _FULL]},
    {"name": "batch", "group": "write", "writes": True,
     "summary": "run several commands in one call; `memil undo` takes them back together",
     "args": [{"name": "text", "nargs": "*", "label": "COMMAND",
               "help": "commands without `memil`, one argument each, such as "
               "\"append 3f9a12c4 'one line'\" (see `memil guide batch`)"},
              {"name": "--file", "metavar": "PATH",
               "help": "read the commands from a UTF-8 file, one per line; `-` reads standard "
               "input"},
              {"name": "--dry-run", "flag": True,
               "help": "check every command, change nothing"}]},
    {"name": "append", "group": "write", "writes": True,
     "summary": "add lines at the end of a note",
     "args": [_ID, _TEXT, _FILE, _IF, _DRY, _FULL]},
    {"name": "insert", "group": "write", "writes": True,
     "summary": "add lines before line N (needs --if-version)",
     "args": [_ID, {"name": "--at", "type": "int", "metavar": "N", "required": True,
                    "help": "insert before this line; last line + 1 appends"},
              _TEXT, _FILE, _IF, _DRY, _FULL]},
    {"name": "set", "group": "write", "writes": True,
     "summary": "replace line N, or lines N-M, with new lines (needs --if-version)",
     "args": [_ID, {"name": "--line", "metavar": "N[-M]", "required": True,
                    "help": "line or line range to replace"},
              _TEXT, _FILE, _IF, _DRY, _FULL]},
    {"name": "remove", "group": "write", "writes": True,
     "summary": "delete line N, or lines N-M (needs --if-version), or every ticked checkbox "
     "line with --checked",
     "args": [_ID, {"name": "--line", "metavar": "N[-M]",
                    "help": "line or line range to delete (needs --if-version)"},
              {"name": "--checked", "flag": True,
               "help": "delete every ticked checkbox line; unticked lines below them stay"},
              {"name": "--with-objects", "flag": True,
               "help": "also delete lines that hold an image or a widget"}, _IF, _DRY, _FULL]},
    {"name": "write", "group": "write", "writes": True,
     "summary": "replace the whole body of a note (needs --if-version)",
     "args": [_ID, _TEXT, _FILE, _IF, _DRY, _FULL]},
    {"name": "edit", "group": "write", "writes": True,
     "summary": "replace a piece of text inside a line, keeping its formatting",
     "args": [_ID, {"name": "--old", "metavar": "TEXT", "required": True,
                    "help": "exact text to find (within one line)"},
              {"name": "--new", "metavar": "TEXT", "required": True,
               "help": "replacement; may be empty"},
              {"name": "--line", "type": "int", "metavar": "N",
               "help": "look only on this line (needs --if-version)"},
              {"name": "--all", "flag": True, "help": "replace every match"},
              _IF, _DRY, _FULL]},
    {"name": "revert", "group": "write", "writes": True,
     "summary": "put back the text a note had at a history entry (needs --if-version)",
     "args": [_ID, {"name": "entry", "type": "int",
                    "help": "entry number from `memil history ID`"},
              {"name": "--with-objects", "flag": True,
               "help": "also when the note now has pictures or widgets that text does not have"},
              _IF, _DRY, _FULL]},
    {"name": "check", "group": "write", "writes": True,
     "summary": "tick checkboxes (or untick them with --off)",
     "args": [_ID,
              {"name": "--line", "metavar": "N[,N]", "help": "checkbox lines, e.g. 3 or 2,5-7 "
               "(needs --if-version)"},
              {"name": "--match", "metavar": "TEXT",
               "help": "the one checkbox line that contains TEXT"},
              {"name": "--all", "flag": True, "help": "every checkbox in the note"},
              {"name": "--off", "flag": True, "help": "untick instead of tick"},
              _IF, _DRY, _FULL]},
    {"name": "format", "group": "write", "writes": True,
     "summary": "change how existing text looks, without rewriting it",
     "args": [_ID,
              {"name": "--match", "metavar": "TEXT",
               "help": "the text to format (within one line)"},
              {"name": "--line", "metavar": "N[-M]",
               "help": "whole lines, or where to look for --match (needs --if-version)"},
              {"name": "--all", "flag": True, "help": "format every match"},
              {"name": "--bold", "flag": True, "help": "bold"},
              {"name": "--italic", "flag": True, "help": "italic"},
              {"name": "--underline", "flag": True, "help": "underline"},
              {"name": "--strike", "flag": True, "help": "strike through"},
              {"name": "--color", "metavar": "COLOR",
               "help": "text color name or #RRGGBB; `default` removes it"},
              {"name": "--highlight", "metavar": "COLOR",
               "help": "highlight color name or #RRGGBB; `none` removes it"},
              {"name": "--size", "metavar": "PT",
               "help": "text size in points; `default` removes it"},
              {"name": "--plain", "flag": True,
               "help": "remove all formatting first, then apply the other options"},
              _IF, _DRY, _FULL]},
    {"name": "color", "group": "write", "writes": True,
     "summary": "change the color of a note",
     "args": [_ID, {"name": "color", "help": "a note color name, or #RRGGBB"}, _IF, _DRY, _FULL]},
    {"name": "duplicate", "group": "write", "writes": True,
     "summary": "make a copy of a note, with its widgets",
     "args": [_ID, _DRY, _FULL]},
    {"name": "move", "group": "write", "writes": True,
     "summary": "move a note to a folder",
     "args": [_ID, {"name": "--folder", "metavar": "NAME", "required": True,
                    "help": "folder name or id; `none` takes it out of its folder"}, _DRY]},
    {"name": "remind", "group": "write", "writes": True,
     "summary": "set, change or clear the reminder of a note",
     "args": [_ID,
              {"name": "when", "nargs": "*",
               "help": "`YYYY-MM-DD HH:MM`, `YYYY-MM-DD` (09:00), `HH:MM` (next time it "
               "comes), `today HH:MM`, `tomorrow HH:MM`, `monday HH:MM` (the coming one), or "
               "`+10m`, `+2h`, `+1d`"},
              {"name": "--repeat", "choices": ["daily", "weekdays", "weekly", "monthly",
                                               "yearly"],
               "help": "repeat from that date"},
              {"name": "--days", "metavar": "DAYS",
               "help": "for --repeat weekly: mon,tue,wed,thu,fri,sat,sun"},
              {"name": "--by", "choices": ["date", "weekday", "last"],
               "help": "for --repeat monthly: the same date (default), the same weekday of the "
               "month such as the 2nd Tuesday, or the last day"},
              {"name": "--lead", "type": "int", "choices": [0, 10, 60, 1440],
               "metavar": "MIN", "help": "also notify this many minutes early: 10, 60 or 1440"},
              {"name": "--for", "metavar": "WHO", "dest": "audience",
               "help": "`me` (default), `all`, or names separated by commas (shared notes)"},
              {"name": "--clear", "flag": True, "help": "remove the reminder"},
              _DRY]},
    {"name": "reset-checks", "group": "write", "writes": True,
     "summary": "untick all checkboxes of a note at a set time (on this PC)",
     "args": [_ID,
              {"name": "when", "nargs": "*", "help": "same forms as `memil remind`"},
              {"name": "--repeat", "choices": ["daily", "weekdays", "weekly", "monthly",
                                               "yearly"],
               "help": "repeat from that date"},
              {"name": "--days", "metavar": "DAYS",
               "help": "for --repeat weekly: mon,tue,wed,thu,fri,sat,sun"},
              {"name": "--by", "choices": ["date", "weekday", "last"],
               "help": "for --repeat monthly: the same date (default), the same weekday of the "
               "month such as the 2nd Tuesday, or the last day"},
              {"name": "--clear", "flag": True, "help": "remove the schedule"},
              _DRY]},
    {"name": "widget-add", "group": "write", "writes": True,
     "summary": "add a widget to a note (options depend on the kind, see `guide widgets`)",
     "args": [_ID, {"name": "kind", "choices": _WIDGET_KINDS,
                    "help": "one of: " + ", ".join(_WIDGET_KINDS)},
              *_WIDGET_FLAGS, _AT, _IF, _DRY, _FULL]},
    {"name": "widget-set", "group": "write", "writes": True,
     "summary": "change the settings of a widget; votes and orders already given stay",
     "args": [_ID, _WIDGET, *_WIDGET_FLAGS,
              {"name": "--add-item", "metavar": "TEXT", "repeat": True,
               "help": "vote, order: add one item and keep the others"},
              {"name": "--single", "flag": True, "help": "vote: one choice per person"},
              {"name": "--remove-day-off", "metavar": "DATE", "repeat": True,
               "help": "calendar: unmark a day off"},
              {"name": "--close", "flag": True, "help": "vote, order: stop taking answers"},
              {"name": "--reopen", "flag": True, "help": "vote, order: take answers again"},
              _DRY]},
    {"name": "attach", "group": "write", "writes": True,
     "summary": "attach files or folders to a note that only the user sees",
     "args": [_ID, {"name": "paths", "nargs": "+", "help": "files or folders, at most 10"},
              {"name": "--as", "dest": "mode", "metavar": "MODE",
               "choices": ["link", "image", "text", "both", "rich", "table", "web", "list",
                           "summary", "player", "slides", "file"],
               "help": "how to show it (see `guide files`); default: as the app would"},
              _AT, _IF, _DRY, _FULL]},
    {"name": "privacy", "group": "write", "writes": True,
     "summary": "choose who sees a note: only the user, or everyone on the share",
     "args": [_ID, {"name": "scope", "choices": ["private", "shared"],
                    "help": "private or shared"}, _DRY]},
    {"name": "notice", "group": "write", "writes": True,
     "summary": "post a shared note the user wrote as a notice for everyone",
     "args": [_ID, {"name": "--off", "flag": True, "help": "take the notice down"}, _DRY]},
    {"name": "folder-new", "group": "write", "writes": True,
     "summary": "create a folder",
     "args": [{"name": "name", "help": "name of the folder"},
              {"name": "--color", "metavar": "COLOR", "help": "a note color name, or #RRGGBB"},
              {"name": "--shared", "flag": True,
               "help": "make it visible to everyone on the share (default: only the user)"},
              _DRY]},
    {"name": "folder-edit", "group": "write", "writes": True,
     "summary": "rename a folder or change its color",
     "args": [{"name": "folder", "help": "folder name or id"},
              {"name": "--name", "metavar": "NAME", "help": "new name"},
              {"name": "--color", "metavar": "COLOR", "help": "a note color name, or #RRGGBB"},
              _DRY]},
    {"name": "folder-delete", "group": "write", "writes": True,
     "summary": "delete a folder; the notes in it stay, outside any folder",
     "args": [{"name": "folder", "help": "folder name or id"}, _DRY]},
    {"name": "trash", "group": "write", "writes": True,
     "summary": "move notes to the trash (kept 30 days, `memil restore` brings them back)",
     "args": [{"name": "ids", "nargs": "+", "help": "note ids, at most 10"}, _DRY]},
    {"name": "restore", "group": "write", "writes": True,
     "summary": "bring a note back from the trash",
     "args": [_ID, _DRY]},
    {"name": "log", "group": "undo", "writes": False,
     "summary": "list what agents changed recently (operation numbers for `memil undo`)",
     "args": [_LIMIT]},
    {"name": "undo", "group": "undo", "writes": True,
     "summary": "undo the last agent change (or batch), or operation OP from `memil log`; "
     "undoing `new` moves the note to the trash",
     "args": [{"name": "op", "nargs": "?", "type": "int", "help": "operation number"},
              {"name": "--batch", "flag": True,
               "help": "with OP: undo the whole batch that operation belongs to"}, _DRY]},
    {"name": "open", "group": "look", "writes": False,
     "summary": "show a note on the user's screen",
     "args": [_ID]},
    {"name": "window", "group": "write", "writes": True,
     "summary": "show, hide, fold, move or resize a note window on this PC",
     "args": [_ID,
              {"name": "action", "nargs": "?",
               "choices": ["show", "hide", "fold", "icon", "unfold"],
               "help": "show, hide, fold (to a tab), icon (to a desktop icon) or unfold; "
               "without it, only report"},
              {"name": "--move", "metavar": "X,Y",
               "help": "top left corner on the screen; write a negative X as --move=-300,40"},
              {"name": "--size", "metavar": "W,H", "help": "width and height in pixels"},
              {"name": "--transparency", "type": "int", "metavar": "PERCENT",
               "help": "0 (solid) to 80, in steps of 5"},
              {"name": "--wrap", "choices": ["on", "off"], "metavar": "on|off",
               "help": "wrap long lines"},
              {"name": "--tally", "choices": ["on", "off"], "metavar": "on|off",
               "help": "show totals by item under the note"},
              {"name": "--on-top", "choices": ["on", "off"], "metavar": "on|off",
               "help": "keep the window above other programs"},
              _DRY]},
]

COMMON_ARGS: list[dict] = [
    {"name": "--json", "flag": True,
     "help": "print one JSON object (schema memil/1) instead of text"},
    {"name": "--ascii", "flag": True, "help": "with --json: escape non-ASCII characters"},
    {"name": "--out", "metavar": "PATH", "help": "write the output to a UTF-8 file"},
    {"name": "--agent", "metavar": "NAME",
     "help": "your name for the history (default: $MEMIL_AGENT or `agent`)"},
]

BY_NAME = {c["name"]: c for c in COMMANDS}
GROUPS = (("look", "Look"), ("write", "Change"), ("undo", "Undo"), ("serve", "Connect"))
# 줄 번호로 말하는 명령은 읽은 판 번호를 함께 받아야 한다.
NEEDS_VERSION = ("insert", "set", "write", "revert")
# 한 묶음의 명령 수와, 묶음에 넣을 수 없는 명령.
MAX_BATCH = 40
NOT_IN_BATCH = ("batch", "undo", "guide", "help", "mcp")
# 한 번에 휴지통으로 보낼 수 있는 메모 수.
MAX_TRASH_PER_COMMAND = 10
# 에이전트가 지울 수 있는 폴더의 메모 수. 메모는 남지만 흩어진 것을 되돌리기 어렵다.
MAX_NOTES_IN_DELETED_FOLDER = 20
DEFAULT_AGENT = "agent"
# 메모 색의 이름(app.config.COLORS 의 차례).
COLOR_NAMES = ("yellow", "pink", "green", "blue", "purple", "orange", "white", "black",
               "cream", "coral", "lime", "mint", "periwinkle", "beige", "gray", "navy")


class UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):       # noqa: D102  (종료 코드를 2 로, 글을 우리 꼴로)
        raise UsageError(message)

    def exit(self, status=0, message=None):     # noqa: D102
        raise UsageError(message or "")


def _add(parser: argparse.ArgumentParser, arg: dict) -> None:
    name = arg["name"]
    kwargs: dict = {"help": arg.get("help", "")}
    if arg.get("flag"):
        kwargs["action"] = "store_true"
    else:
        if arg.get("type") == "int":
            kwargs["type"] = int
        if arg.get("repeat"):
            kwargs["action"] = "append"
        for key in ("nargs", "choices", "metavar", "dest"):
            if key in arg:
                kwargs[key] = arg[key]
        if name.startswith("--") and arg.get("required"):
            kwargs["required"] = True
    parser.add_argument(name, **kwargs)


# 다른 도구의 버릇으로 자주 치는 이름 → 이 도구의 명령.
_OTHER_NAMES = {
    "trash": ("delete", "del", "rm", "erase", "delete-note"),
    "new": ("create", "add", "new-note", "create-note"),
    "read": ("show", "get", "cat", "view", "print"),
    "list": ("ls", "notes"),
    "search": ("find", "grep", "query"),
    "todo": ("todos", "to-do", "to-dos", "tasks", "task"),
    "changes": ("changed", "recent", "diff", "updates", "news", "activity"),
    "set": ("update", "replace", "replace-line"),
    "edit": ("substitute", "modify"),
    "check": ("done", "tick", "complete", "uncheck", "untick"),
    "remind": ("reminder", "alarm", "notify", "schedule"),
    "duplicate": ("copy", "clone"),
    "restore": ("recover", "undelete"),
    "privacy": ("share", "unshare", "private"),
    "folders": ("folder-list", "list-folders", "folder"),
    "folder-new": ("mkdir", "new-folder", "create-folder"),
    "folder-delete": ("rmdir", "delete-folder"),
    "folder-edit": ("rename-folder", "folder-rename"),
    "widget-add": ("add-widget", "vote", "chart"),
    "color": ("colour",),
    "snapshot": ("screenshot", "picture", "capture", "image", "png"),
    "batch": ("run", "script", "multi", "bulk"),
}


def suggest(name: str) -> str:
    """모르는 명령 이름에 가장 가까운 명령. 없으면 빈 글."""
    import difflib
    name = name.lower().replace("_", "-")
    if name in BY_NAME:
        return name
    for command, others in _OTHER_NAMES.items():
        if name in others:
            return command
    close = difflib.get_close_matches(name, BY_NAME, n=1, cutoff=0.7)
    return close[0] if close else ""


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="memil", add_help=False, allow_abbrev=False)
    subs = parser.add_subparsers(dest="cmd", parser_class=_Parser)
    for command in COMMANDS:
        sub = subs.add_parser(command["name"], add_help=False, allow_abbrev=False)
        for arg in command["args"]:
            _add(sub, arg)
        for arg in COMMON_ARGS:
            _add(sub, arg)
        sub.add_argument("-h", "--help", action="store_true", dest="want_help")
    return parser


# 거의 모든 명령이 받는 옵션. 명령마다 풀어 적으면 도움말의 절반이 된다.
_USUAL = ("--if-version", "--dry-run", "--full")


def _usual(command: dict) -> list[str]:
    """이 명령이 받는 옵션 가운데 한 줄로 줄여 적을 것."""
    return [a["name"] for a in command["args"] if command["writes"] and a["name"] in _USUAL
            and not (a["name"] == "--if-version" and command["name"] in NEEDS_VERSION)]


def usage_line(command: dict, *, chat: bool = False) -> str:
    """쓰는 법 한 줄. 여러 명령이 함께 받는 옵션은 적지 않고, 위젯처럼 종류마다 옵션이 다른
    것은 ``[OPTIONS]`` 로 줄인다."""
    parts, usual = [*(() if chat else ("memil",)), command["name"]], _usual(command)
    many = len(command["args"]) > 14
    for arg in command["args"]:
        name = arg["name"]
        if name in usual or (many and name.startswith("--") and not arg.get("required")):
            continue
        if name.startswith("--"):
            piece = name if arg.get("flag") else f"{name} {arg.get('metavar', 'VALUE')}"
            more = " ..." if arg.get("repeat") else ""
            parts.append(piece if arg.get("required") else f"[{piece}]{more}")
        else:
            nargs = arg.get("nargs")
            label = arg.get("label") or arg.get("metavar") or name.upper()
            parts.append({"?": f"[{label}]", "*": f"[{label} ...]",
                          "+": f"{label} [{label} ...]"}.get(nargs, label))
    return " ".join([*parts, "[OPTIONS]"] if many else parts)


def help_text(name: str | None = None, *, chat: bool = False) -> str:
    """명령 목록, 또는 명령 하나의 쓰는 법(영문). ``chat`` 이면 MCP 로 부르는 쪽이 읽는다."""
    if name and name in BY_NAME:
        command = BY_NAME[name]
        lines = [usage_line(command, chat=chat), "", command["summary"], ""]
        usual = _usual(command)
        for arg in command["args"]:
            if arg["name"] in usual:
                continue
            label = (arg["name"] if arg["name"].startswith("--")
                     else arg.get("label") or arg.get("metavar") or arg["name"].upper())
            if not arg.get("flag") and arg["name"].startswith("--"):
                label += f" {arg.get('metavar', 'VALUE')}"
            lines.append(f"  {label:<22} {arg.get('help', '')}")
        also = ["--if-version N" if u == "--if-version" else u for u in usual if not (
            chat and u == "--file")]
        if not chat:
            also += ["--json", "--out PATH", "--agent NAME"]
        if also:
            lines += ["", "Also: " + ", ".join(also)
                      + ("" if chat else " (see `memil guide output`)")]
        if name in NEEDS_VERSION:
            lines += ["", "This command needs --if-version N: the version `memil read` showed."]
        return "\n".join(lines)
    out = ["memil, a command-line handle for MemilMemo notes", "",
           "Start with `memil status`, then `memil guide`.", ""]
    for group, title in GROUPS:
        out.append(f"{title}:")
        for command in COMMANDS:
            if command["group"] == group:
                out.append(f"  {command['name']:<14} {command['summary']}")
        out.append("")
    out.append("Every command takes --json, --out PATH and --agent NAME. "
               "`memil help COMMAND` shows one command.")
    out.append("")
    out.append("Exit codes: " + ", ".join(
        f"{code} {EXIT_NAMES[code]}" for code in sorted(EXIT_NAMES)))
    return "\n".join(out)


def table() -> dict:
    """``memil help --json`` 의 내용."""
    return {
        "schema": SCHEMA,
        "commands": [{"name": c["name"], "group": c["group"], "writes": c["writes"],
                      "summary": c["summary"], "usage": usage_line(c),
                      "needs_if_version": c["name"] in NEEDS_VERSION,
                      "args": c["args"]} for c in COMMANDS],
        "common_args": COMMON_ARGS,
        "exit_codes": {str(code): {"name": EXIT_NAMES[code], "meaning": EXIT_MEANING[code]}
                       for code in sorted(EXIT_NAMES)},
    }
