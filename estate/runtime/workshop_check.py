"""The workshop checker: did a workshop turn follow the playbook?

Decision 0011. docs/workshop-playbook.md says how Alfred codes in a
`/workshop` turn. After the turn, the reflector hands this module the trace,
and it reads that one turn's tool calls back and flags four breaks:

  code before test       an Edit or Write to a code file (estate/ or scripts/)
                         before any file under evals/ changed in the turn
  read twice             the same file read twice with the same range
  many full evals        the whole suite run more than once
  untested commit        a commit whose files edited since the last commit
                         hold code and no test

Docs are never "code": the playbook asks for the decision record first. Two
reads of different ranges of one file are what the playbook asks for, so only
a repeated range counts. Each rule gives at most one flag a turn, naming the
files. No model is called and nothing is written: the reflector turns each
flag into a candidate lesson, and a flag never fails anything.
"""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

from estate.ops.workshop_stats import command_of, eval_kind

CODE_BEFORE_TEST = "code before test"
READ_TWICE = "read twice"
MANY_FULL = "many full evals"
UNTESTED_COMMIT = "untested commit"

# The lesson each rule proposes. MANY_FULL is the reflector's own sentence for
# the same habit, so the two rules add evidence to one lesson, not two.
LESSONS = {
    CODE_BEFORE_TEST: "In a workshop turn, write the failing test for a slice before editing its code.",
    READ_TWICE: "Read each file range once in a workshop turn.",
    MANY_FULL: "Run make eval-changed while iterating and the full make eval once, before the commit.",
    UNTESTED_COMMIT: "Commit each slice of code together with the test that proves it.",
}
SOURCES = {CODE_BEFORE_TEST: "test_result", READ_TWICE: "test_result",
           MANY_FULL: "test_result", UNTESTED_COMMIT: "commit"}

TOPS = ("estate", "evals", "docs", "scripts", "skills")   # the repo's own top folders
CODE_TOPS = ("estate", "scripts")
CODE_SUFFIXES = (".py", ".js", ".css", ".html")
SHOWN = 3   # files named in one flag's detail

FILE_PATH = re.compile(r'"file_path":\s*"((?:[^"\\]|\\.)*)"')
COMMIT = re.compile(r"(?:^|&&|;|\|\|)\s*git commit\b")   # chained after a git add too
CUT = "_cut"   # set on arguments read from a cut-off string


def _args(raw) -> dict:
    """A tool call's arguments. The trace keeps long ones as a cut-off JSON
    string, so a string that does not parse still gives its file_path."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        found = FILE_PATH.search(raw)
        return {"file_path": found.group(1), CUT: True} if found else {}


def repo_path(path: str) -> str:
    """A path as the repo names it: a workshop copy's absolute path is cut at
    the repo's top folder, and any other absolute path keeps only its name,
    so no home folder reaches a lesson. A top folder followed by another (a
    checkout in a folder named `alfred`) is the checkout, not the repo's."""
    parts = PurePosixPath(path).parts
    for i, part in enumerate(parts):
        if part in TOPS and not (i + 1 < len(parts) - 1 and parts[i + 1] in TOPS):
            return "/".join(parts[i:])
    return parts[-1] if path.startswith("/") and parts else path


def is_test(path: str) -> bool:
    return path.startswith("evals/")


def is_code(path: str) -> bool:
    return path.split("/", 1)[0] in CODE_TOPS and path.endswith(CODE_SUFFIXES)


def calls(events: list[dict], turn_id: str) -> list[dict]:
    """The tool calls of turn `turn_id`, in order. An event without a turn id
    belongs to the turn that started last and has not ended."""
    found, current = [], None
    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            current = ev.get("turn_id")
            continue
        if (ev.get("turn_id") or current) != turn_id:
            continue
        if kind == "turn_end":
            current = None
        elif kind == "tool":
            found.append(ev)
    return found


def _names(paths: list[str]) -> str:
    more = len(paths) - SHOWN
    return ", ".join(paths[:SHOWN]) + (f" and {more} more" if more > 0 else "")


def check(events: list[dict], turn_id: str) -> list[dict]:
    """The playbook's breaks in one workshop turn, each as {rule, detail}, in
    the order of RULES. A clean turn gives []."""
    early: list[str] = []
    reads: dict[tuple, int] = {}
    untested: list[str] = []
    edited: list[str] = []
    tested = False
    full = 0
    for ev in calls(events, turn_id):
        name, args = ev.get("tool"), _args(ev.get("args"))
        if name in ("Edit", "Write"):
            path = repo_path(str(args.get("file_path") or ""))
            if not path:
                continue
            tested = tested or is_test(path)
            if is_code(path) and not tested and path not in early:
                early.append(path)
            edited.append(path)
        elif name == "Read" and not args.get(CUT) and (
                path := repo_path(str(args.get("file_path") or ""))):
            # a cut-off read has lost its range, so it is never called a repeat
            key = (path, args.get("offset"), args.get("limit"))
            reads[key] = reads.get(key, 0) + 1
        elif name == "Bash":
            command = command_of(ev.get("args"))
            if eval_kind(command) == "full":
                full += 1
            if COMMIT.search(command):
                code = [p for p in edited if is_code(p)]
                if code and not any(is_test(p) for p in edited):
                    untested += [p for p in code if p not in untested]
                edited = []
    flags = []
    if early:
        flags.append({"rule": CODE_BEFORE_TEST,
                      "detail": f"edited {_names(early)} before any test file changed"})
    if twice := sorted({key[0] for key, n in reads.items() if n > 1}):
        flags.append({"rule": READ_TWICE,
                      "detail": f"read {_names(twice)} twice with the same range"})
    if full > 1:
        flags.append({"rule": MANY_FULL, "detail": f"ran the full make eval {full} times"})
    if untested:
        flags.append({"rule": UNTESTED_COMMIT,
                      "detail": f"committed {_names(untested)} with no test file"})
    return flags


def lessons(flags: list[dict], turn_id: str) -> list[dict]:
    """Each flag as the reflector's candidate lesson (add_lesson's arguments)."""
    return [{"text": LESSONS[flag["rule"]], "source": SOURCES[flag["rule"]], "confidence": 0.4,
             "evidence": f"Workshop turn {turn_id} {flag['detail']}.",
             "relates_to": ["docs/workshop-playbook.md"]} for flag in flags]
