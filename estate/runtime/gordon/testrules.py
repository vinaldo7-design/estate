"""The rules for Gordon's tests flag, in one place (decisions 0225 and 0233).

`check(diff)` reads a unified diff whole and returns `(flags, notes)`. It reads
test files only (`is_test_file`). In order:

    moved     a test removed from one file and added under the same name in
              another is a note: "moved X from A to B"
    renamed   within a file, a test gone and a test new whose bodies are at
              least RENAME_SIMILARITY alike are a note: "renamed X to Y"
    covered   a test still gone is covered, one for one, by a new test left
              over in another file of the diff (a net gain): a note
    deleted   anything left is a flag: "X deleted"

A skip, skipif or xfail added in code (not in a string or a comment) flags,
unless it is a `pytest.mark.skipif` whose whole condition is on ALLOWED_SKIPS
for that path and it is the statement's only skip. A statement is read across
lines until its parentheses balance.
"""
from __future__ import annotations

import re
from collections import Counter

TEST_DEF = re.compile(r"^\s*(?:async\s+)?def (test_\w+)")
SKIP = re.compile(r"pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.(?:skip|xfail)\(|@unittest\.skip")
_STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
TEST_DIRS = ("evals/", "tests/")
RENAME_SIMILARITY = 0.5
_HEADER = ("index ", "new file", "deleted file", "--- ", "+++ ", "similarity", "rename ",
           "old mode", "new mode", "Binary files")

# (name, the whole condition, why it is not a switched-off test, where it may stand)
ALLOWED_SKIPS = (
    ("node", r'NODE\s+is\s+None|(?:shutil\.)?which\(\s*"node"\s*\)\s+is\s+None|not\s+(?:shutil\.)?which\(\s*"node"\s*\)',
     "CI installs node (validate-skills.yml), so the test runs there", ""),
    ("key", r"not\s+HAS_KEY",
     "a judge eval needs a model key; it never mixes with the deterministic evals", "evals/judge/"),
)


def is_test_file(path: str) -> bool:
    """A Python file under evals/ or tests/, or named test_*.py or *_test.py."""
    if not path.endswith(".py"):
        return False
    name = path.rsplit("/", 1)[-1]
    return (name.startswith("test_") or name.endswith("_test.py") or path.startswith(TEST_DIRS)
            or any(f"/{d}" in path for d in TEST_DIRS))


def code_of(line: str) -> str:
    """The line with its string literals and its comment taken out."""
    return _STRING.sub("", line).split("#", 1)[0]


def is_skip(line: str) -> bool:
    return bool(SKIP.search(code_of(line)))


def test_names(lines) -> list[str]:
    return list(dict.fromkeys(m[1] for line in lines if (m := TEST_DEF.match(line))))


def _keep_node(m: re.Match) -> str:
    return '"node"' if m.group(0)[1:-1] == "node" else '""'


def allowed_skip(stmt: str, path: str = "") -> str:
    """The ALLOWED_SKIPS name `stmt` matches as its whole condition, or ""."""
    code = "\n".join(_STRING.sub(_keep_node, ln).split("#", 1)[0] for ln in stmt.splitlines())
    found = list(SKIP.finditer(code))
    if len(found) != 1 or found[0].group(0) != "pytest.mark.skipif":
        return ""
    rest = code[found[0].end():].lstrip()
    if not rest.startswith("("):
        return ""
    depth, arg = 0, None
    for i, ch in enumerate(rest[1:], 1):
        if ch in "([{":
            depth += 1
        elif ch in ")]}" and depth:
            depth -= 1
        elif ch in ",)" and depth == 0:
            arg = rest[1:i]
            break
    if arg is None:
        return ""
    cond = " ".join(arg.split())
    for name, pattern, _why, prefix in ALLOWED_SKIPS:
        if path.startswith(prefix) and re.fullmatch(pattern, cond):
            return name
    return ""


def parse(diff: str) -> dict[str, list[list[tuple[str, str]]]]:
    """{path: [hunk, ...]}, each hunk a list of (sign, text) with sign in "+- "."""
    files: dict[str, list[list[tuple[str, str]]]] = {}
    path, header = None, False
    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            path = raw.rsplit(" b/", 1)[-1]
            files.setdefault(path, []).append([])
            header = True
            continue
        if path is None:
            continue
        if raw.startswith("@@"):
            files[path].append([])
            header = False
            continue
        if (header and raw.startswith(_HEADER)) or raw.startswith("\\"):
            continue
        sign, text = (raw[0], raw[1:]) if raw[:1] in ("+", "-", " ") else (" ", raw)
        files[path][-1].append((sign, text))
    return files


def _bodies(hunks, side: str) -> dict[str, list[str]]:
    """Each test's body on one side ("-" old, "+" new): stripped, blanks dropped."""
    out: dict[str, list[str]] = {}
    for hunk in hunks:
        name = None
        for sign, text in hunk:
            if sign not in (" ", side):
                continue
            if (m := TEST_DEF.match(text)):
                name = m[1] if m[1] not in out else None
                if name:
                    out[name] = []
            elif text.strip() and not text[:1].isspace():
                name = None
            elif name and text.strip():
                out[name].append(text.strip())
    return out


def similarity(a: list[str], b: list[str]) -> float:
    """Common lines over the longer body; 1.0 when both are empty."""
    if not a and not b:
        return 1.0
    return sum((Counter(a) & Counter(b)).values()) / max(len(a), len(b))


def _depth(line: str) -> int:
    code = code_of(line)
    return code.count("(") - code.count(")")


def check(diff: str) -> tuple[list[str], list[str]]:
    """(flags, notes) for the test files in `diff`."""
    files = {p: h for p, h in parse(diff).items() if is_test_file(p)}
    flags: list[str] = []
    notes: list[str] = []
    gone: dict[str, list[str]] = {}
    new: dict[str, list[str]] = {}
    for path, hunks in files.items():
        removed = test_names(t for h in hunks for s, t in h if s == "-")
        added = test_names(t for h in hunks for s, t in h if s == "+")
        gone[path] = [n for n in removed if n not in added]
        new[path] = [n for n in added if n not in removed]
    for path, lost in gone.items():   # moved: the same name in another file
        for name in list(lost):
            dest = next((p for p in new if p != path and name in new[p]), None)
            if dest:
                notes.append(f"moved {name} from {path} to {dest}")
                lost.remove(name)
                new[dest].remove(name)
    for path, hunks in files.items():   # renamed: alike bodies in one file
        old, now = _bodies(hunks, "-"), _bodies(hunks, "+")
        pairs = sorted((-similarity(old.get(g, []), now.get(n, [])), i, j, g, n)
                       for i, g in enumerate(gone[path]) for j, n in enumerate(new[path]))
        used: set[str] = set()
        for neg, _i, _j, g, n in pairs:
            if -neg < RENAME_SIMILARITY:
                break
            if g in used or n in used:
                continue
            used |= {g, n}
            notes.append(f"{path}: renamed {g} to {n}")
        gone[path] = [g for g in gone[path] if g not in used]
        new[path] = [n for n in new[path] if n not in used]
    for path, lost in gone.items():   # covered by a net gain elsewhere, else deleted
        for name in lost:
            spare = next((p for p in new if p != path and new[p]), None)
            if spare:
                new[spare].pop(0)
                notes.append(f"{path}: {name} deleted, covered by a new test elsewhere in the diff (net gain)")
            else:
                flags.append(f"{path}: {name} deleted")
    for path, hunks in files.items():   # skips, read statement by statement
        for hunk in hunks:
            added = [t for s, t in hunk if s == "+"]
            i = 0
            while i < len(added):
                if not is_skip(added[i]):
                    i += 1
                    continue
                stmt, depth, j = [added[i]], _depth(added[i]), i + 1
                while depth > 0 and j < len(added):
                    stmt.append(added[j])
                    depth += _depth(added[j])
                    j += 1
                if not allowed_skip("\n".join(stmt), path):
                    flags.append(f"{path}: adds {added[i].strip()[:80]}")
                i = j
    return flags, notes
