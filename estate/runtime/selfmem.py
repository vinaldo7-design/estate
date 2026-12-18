"""Alfred's memory of himself, kept apart from his memory of the owner.

`~/.estate/self/self.db` holds what Alfred learns about his own code:

  eval_runs   one row per whole `make eval` run (the scoreboard)
  journal     one entry per workshop session
  lessons     one sentence each, with evidence, a source, a status and the
              jobs it came from (decision 0087)
  skills      step-by-step procedures that worked, with their jobs

Decisions are Markdown files in docs/decisions/, read by `decisions()`.
docs/decisions/0001-self-memory.md says why the design is this one.

Nothing about the owner may enter self.db. Every text passes `find_private`
before it is stored, and a text that fails is refused, never trimmed. The check
knows emails, phone numbers, home-folder paths, the names in
`git config user.name`, and the subjects and facts of personal memory. It
cannot know a name that personal memory has never held. The same gate refuses
a text that repeats the owner's words from a build brief, or anything Fox read
in the logs (estate/runtime/quotes.py, decision 0078).

A workshop session cannot run Python, so it writes its journal entry as a JSON
file in docs/journal/ and the store imports each file once when it opens.
Open the database yourself anytime:  sqlite3 ~/.estate/self/self.db '.tables'
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import subprocess
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from estate.runtime import quotes

log = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[2]
JOURNAL_DIR = REPO / "docs" / "journal"
DECISIONS_DIR = REPO / "docs" / "decisions"

# Where a lesson may come from. A closed set: text from a web page, an email or
# a tool result has no source here, so it can never become a lesson.
LESSON_SOURCES = ("test_result", "commit", "merge", "decline", "owner_words",
                  # decision 0079: a job retrospective's own evidence
                  "review", "rollback", "rework")
# The moves a lesson's status may make. Only these; a retired lesson stays retired.
LESSON_MOVES = {
    "candidate": ("confirmed", "retired"),
    "confirmed": ("promoted", "retired"),
    "promoted": ("retired",),
    "retired": (),
}
LESSON_MAX_CHARS = 240
# A new lesson that shares this share of its content words with one already
# stored is the same lesson in other words: it gets that lesson's id, so its
# evidence piles up there instead of in a near-copy (decision 0041). On the
# 42 lessons of 2026-12-08 the four rewordings of one rule overlap 0.70 to
# 0.80, and the closest two different lessons 0.58.
LESSON_SAME = 0.7
LESSON_STOP = frozenset((
    "a", "an", "the", "of", "to", "in", "for", "and", "or", "is", "be", "it", "its", "by", "on",
    "with", "as", "at", "from", "that", "this", "any", "every", "before", "after", "when", "must",
    "needs", "need", "never", "only"))
# The scoreboard's two suites (decision 0012), and how many capability runs
# in a row a test must pass before it is listed as ready to graduate.
SUITES = ("regression", "capability")
GRADUATE_AFTER = 5
FLAKY_WINDOW = 200     # runs the flaky list looks back over
WORST = {"pass": 0, "skip": 1, "fail": 2}   # decision 0014: which result wins a merge

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HOME_PATH = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)[^\s/\\]+")
# A date or a timestamp is digits and dashes, like a phone number, so it is
# blanked before the phone check.
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?")
PHONE = re.compile(r"(?<!\w)\+?\(?\d[\d ().-]{5,}\d(?!\w)")
PHONE_MIN_DIGITS = 8
SENTENCE_BREAK = re.compile(r"[.!?]\s+\S")
SHA = re.compile(r"[0-9a-f]{0,40}")
# Decision 0087: an evidence line that begins "Job N" names the job it came from.
JOB_EVIDENCE = re.compile(r"^Job (\d+)\b")
# Fact subjects that are Alfred's own vocabulary, not a person or a project.
OWN_WORDS = frozenset({"alfred", "user", "owner", "self", "assistant"})
# Fact subjects that name a topic, not a person or a project. Personal memory
# files facts under subjects like "work", "home" and "kit", and as names they
# refused build journals that used the plain word: on 2026-12-10 and 11,
# 9 journal files in docs/journal/ were turned away at every start, and so
# was a lesson whose evidence said "kit". The facts filed under these subjects
# are still checked, word for word, by `find_private`.
TOPIC_WORDS = frozenset({
    "work", "home", "kit", "reading", "writing", "study", "career", "food", "music",
    "money", "training", "interests", "routines", "identity", "health", "family",
    "travel", "hobbies", "preferences", "schedule", "sport", "fitness", "goals",
    "projects", "learning", "finance", "habits", "tools", "education", "sleep", "news",
})

SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY,
    ran_at TEXT NOT NULL,              -- ISO 8601, UTC
    commit_sha TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT '',
    dirty INTEGER NOT NULL DEFAULT 0,  -- 1 when the tree had uncommitted changes
    passed INTEGER NOT NULL,
    failed INTEGER NOT NULL,           -- failures plus errors
    skipped INTEGER NOT NULL DEFAULT 0,
    failing TEXT NOT NULL DEFAULT '[]',  -- JSON list of test ids
    duration_s REAL NOT NULL DEFAULT 0,
    suite TEXT NOT NULL DEFAULT 'regression',  -- or 'capability' (decision 0012)
    passing TEXT NOT NULL DEFAULT '[]',        -- JSON test ids, kept for capability runs only
    hashes TEXT NOT NULL DEFAULT '{}'          -- JSON {test file: short hash}, for the flaky list
);
CREATE TABLE IF NOT EXISTS test_results (  -- decision 0014: each test's last result
    test TEXT NOT NULL,
    suite TEXT NOT NULL DEFAULT 'regression',
    result TEXT NOT NULL,              -- pass, fail or skip
    commit_sha TEXT NOT NULL DEFAULT '',
    ran_at TEXT NOT NULL,
    PRIMARY KEY (test, suite)
);
CREATE TABLE IF NOT EXISTS retros (        -- decision 0014: how each workshop turn went
    turn_id TEXT PRIMARY KEY,
    started TEXT NOT NULL,             -- the turn's start, from the trace
    steps INTEGER NOT NULL,
    minutes REAL,
    full_evals INTEGER NOT NULL DEFAULT 0,
    quick_evals INTEGER NOT NULL DEFAULT 0,
    commits INTEGER NOT NULL DEFAULT 0,
    eval_runs INTEGER NOT NULL DEFAULT 0,   -- whole make eval runs recorded during the turn
    eval_passed INTEGER, eval_failed INTEGER,  -- the last of them
    journal_key TEXT NOT NULL DEFAULT ''    -- the journal entry it is attached to
);
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,          -- the file name in docs/journal/, without .json
    happened_on TEXT NOT NULL DEFAULT '',
    asked TEXT NOT NULL,
    changed TEXT NOT NULL,
    outcome TEXT NOT NULL,
    hard TEXT NOT NULL DEFAULT '',     -- what was difficult
    before_passed INTEGER, before_failed INTEGER,
    after_passed INTEGER, after_failed INTEGER,
    branch TEXT NOT NULL DEFAULT '',
    commit_sha TEXT NOT NULL DEFAULT '',
    relates_to TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL UNIQUE,
    evidence TEXT NOT NULL,
    source TEXT NOT NULL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate',
    reason TEXT NOT NULL DEFAULT '',   -- why it last moved, e.g. why it was retired
    relates_to TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    jobs TEXT NOT NULL DEFAULT '[]'    -- decision 0087: JSON job ids, ascending
);
CREATE TABLE IF NOT EXISTS skills (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    when_to_use TEXT NOT NULL,
    steps TEXT NOT NULL,               -- JSON list, in order
    evidence TEXT NOT NULL,
    relates_to TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    pitfalls TEXT NOT NULL DEFAULT '[]',   -- decision 0084, a recipe: what went wrong on the way
    status TEXT NOT NULL DEFAULT '',       -- '' a self-skill; a recipe is trial, proven or retired
    stale TEXT NOT NULL DEFAULT '',        -- the repo path a step names that is gone, or ''
    reason TEXT NOT NULL DEFAULT '',       -- why the status last moved
    updated_at TEXT NOT NULL DEFAULT '',
    jobs TEXT NOT NULL DEFAULT '[]'        -- decision 0087: JSON job ids, ascending
);
"""
# Decision 0084: a recipe is a skills row with a status. The moves its status
# may make; a retired recipe stays retired.
RECIPE_MOVES = {"trial": ("proven", "retired"), "proven": ("retired",), "retired": ()}
RECIPE_COLUMNS = (("pitfalls", "'[]'"), ("status", "''"), ("stale", "''"), ("reason", "''"),
                  ("updated_at", "''"))
RECIPE_MIN_STEPS, RECIPE_MAX_STEPS = 3, 10
RECIPE_MAX_PITFALLS, RECIPE_MAX_FILES = 6, 12


class Refused(ValueError):
    """A write that self.db does not accept; the message says why."""


@dataclass(frozen=True)
class Private:
    """What the check refuses beyond its patterns, all lower case."""
    names: frozenset[str] = frozenset()
    facts: tuple[str, ...] = ()


@lru_cache(maxsize=1)
def _git_owner() -> tuple[str, ...]:
    """The words of `git config user.name`, the one place the owner's name is
    written on this machine without Alfred storing it."""
    try:
        out = subprocess.run(["git", "config", "user.name"], capture_output=True,
                             text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    return tuple(out.split())


def private_terms(home: Path, owner: Iterable[str] | None = None) -> Private:
    """The names and facts to refuse: the owner's names (`owner`, or git's
    user.name) and every subject (but the TOPIC_WORDS) and fact in the
    personal memory at `home`.
    state.db is opened read-only. Without one, only the owner's names count."""
    names = {w.lower() for w in (_git_owner() if owner is None else owner)}
    facts: list[str] = []
    db = home / "state.db"
    if db.is_file():
        try:
            conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
            try:
                rows = conn.execute("SELECT subject, content FROM facts").fetchall()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            log.warning("personal memory could not be read for the privacy check: %s", exc)
            rows = []
        for subject, content in rows:
            names.add((subject or "").strip().lower())
            facts.append((content or "").strip().lower())
    return Private(frozenset(n for n in names
                             if len(n) >= 3 and n not in OWN_WORDS and n not in TOPIC_WORDS),
                   tuple(f for f in facts if len(f) >= 12))


def find_private(text: str, private: Private | None = None) -> str | None:
    """What in `text` is about a person, in a few words, or None. Without
    `private`, only the patterns are checked."""
    private = private or Private()
    if EMAIL.search(text):
        return "an email address"
    if HOME_PATH.search(text):
        return "a path inside a home folder"
    for match in PHONE.finditer(ISO_DATE.sub(" ", text)):
        if sum(c.isdigit() for c in match.group()) >= PHONE_MIN_DIGITS:
            return "a phone number"
    low = text.lower()
    for name in sorted(private.names):
        if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", low):
            return f"the name '{name}', which belongs to the owner or to personal memory"
    if any(fact in low for fact in private.facts):
        return "a fact from personal memory"
    return None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _parse(value: str) -> datetime | None:
    """An ISO time or date as an aware datetime (UTC when it names no zone)."""
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _count(value, label: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Refused(f"{label} must be a whole number, zero or more.")
    return value



def jobs_of(evidence: str) -> list[int]:
    """The job ids the evidence lines name, ascending, no repeats (decision 0087)."""
    return sorted({int(m.group(1)) for line in evidence.splitlines()
                   if (m := JOB_EVIDENCE.match(line))})


def _merged_jobs(stored: str, more: Iterable[int]) -> str:
    """A row's `jobs` JSON with `more` added (decision 0087)."""
    return json.dumps(sorted({*json.loads(stored), *more}))


def lesson_words(text: str) -> set[str]:
    """A lesson's content words: lower case, without the common small words."""
    return {w for w in re.findall(r"[a-z0-9_]+", text.lower()) if w not in LESSON_STOP}


def same_lesson(text: str, rows) -> int | None:
    """The id of the first stored lesson (rows of id and text) that says
    `text` again: the same words, or LESSON_SAME of the shorter one's
    content words in common. None when it is new."""
    words = lesson_words(text)
    for row in rows:
        if row["text"] == text:
            return row["id"]
        other = lesson_words(row["text"])
        if words and other and len(words & other) / min(len(words), len(other)) >= LESSON_SAME:
            return row["id"]
    return None

class SelfMemory:
    """The four stores in <home>/self/self.db. Each call opens and closes its
    own connection, so the dashboard's threads can share one instance."""

    def __init__(self, home: Path, journal_dir: Path | None = JOURNAL_DIR,
                 owner: Iterable[str] | None = None):
        self.path = home / "self" / "self.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.private = private_terms(home, owner)
        with self._db() as conn:
            conn.executescript(SCHEMA)
            # A self.db made before decision 0004 has no `reason` column.
            if "reason" not in {r["name"] for r in conn.execute("PRAGMA table_info(lessons)")}:
                conn.execute("ALTER TABLE lessons ADD COLUMN reason TEXT NOT NULL DEFAULT ''")
            # A self.db made before decision 0012 has one suite and no passing ids.
            have = {r["name"] for r in conn.execute("PRAGMA table_info(eval_runs)")}
            for column, default in (("suite", "'regression'"), ("passing", "'[]'"), ("hashes", "'{}'")):
                if column not in have:
                    conn.execute(f"ALTER TABLE eval_runs ADD COLUMN {column} TEXT NOT NULL DEFAULT {default}")
            # A self.db made before decision 0084 has skills but no recipes.
            have = {r["name"] for r in conn.execute("PRAGMA table_info(skills)")}
            for column, default in RECIPE_COLUMNS:
                if column not in have:
                    conn.execute(f"ALTER TABLE skills ADD COLUMN {column} TEXT NOT NULL DEFAULT {default}")
            # A self.db made before decision 0087 has no `jobs`. The backfill
            # fills only that column, and only where the evidence names a job.
            for table in ("lessons", "skills"):
                if "jobs" not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN jobs TEXT NOT NULL DEFAULT '[]'")
                rows = conn.execute(f"SELECT id, evidence FROM {table} "
                                    "WHERE jobs = '[]' AND evidence LIKE '%Job %'").fetchall()
                conn.executemany(f"UPDATE {table} SET jobs = ? WHERE id = ?",
                                 [(json.dumps(found), r["id"]) for r in rows
                                  if (found := jobs_of(r["evidence"]))])
        self._import_journal(journal_dir)

    @contextmanager
    def _db(self):
        conn = sqlite3.connect(self.path, timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # ---- the one gate every write passes

    def _text(self, value, label: str, required: bool = True) -> str:
        if not isinstance(value, str):
            raise Refused(f"{label} must be text.")
        value = value.strip()
        if required and not value:
            raise Refused(f"{label} is empty.")
        if (found := find_private(value, self.private)) is not None:
            raise Refused(f"{label} holds {found}. Nothing about a person enters self.db.")
        # Decision 0078: nor the owner's message text, nor anything Fox read in the logs
        if quotes.found(value, self._quoted()):
            raise Refused(f"{label} repeats the owner's message text or text read from the logs. "
                          "Say it in your own words.")
        return value

    def _quoted(self) -> frozenset[str]:
        """The runs of words no text may repeat (estate/runtime/quotes.py),
        fresh on every write. When state.db cannot be read the write is
        refused: a check that could not run has not passed."""
        try:
            return quotes.sources(self.path.parent.parent)
        except (sqlite3.Error, ValueError) as exc:
            raise Refused(f"the owner's messages and the logs could not be read for the "
                          f"check ({type(exc).__name__}), so nothing is stored.") from exc

    def _relates(self, items) -> str:
        """Repo-relative paths and names this row is about, as JSON."""
        if isinstance(items, str) or not isinstance(items, (list, tuple)):
            raise Refused("relates_to must be a list.")
        clean = [self._text(item, "relates_to") for item in items]
        for item in clean:
            if item.startswith(("/", "~")) or ".." in Path(item).parts:
                raise Refused(f"relates_to holds {item}, which is not a path inside the repo.")
        return json.dumps(clean)

    @staticmethod
    def _sha(value: str) -> str:
        if not isinstance(value, str) or not SHA.fullmatch(value):
            raise Refused("commit must be a git hash in lower-case hex.")
        return value

    # ---- 1. scoreboard

    def record_eval_run(self, passed: int, failed: int, skipped: int = 0,
                        failing: Iterable[str] = (), duration_s: float = 0.0,
                        commit: str = "", branch: str = "", dirty: bool = False,
                        ran_at: str | None = None, suite: str = "regression",
                        passing: Iterable[str] = (), hashes: dict | None = None) -> int:
        """One whole run of a suite: `make eval` (regression) or `make
        eval-capability`. A test id that the gate refuses is stored without
        its parameters, which is where a value can hide. Passing ids are kept
        for a capability run only, for the graduation list. `hashes` maps a
        test file to a short hash of its text, for the flaky list; a file
        name the privacy gate refuses is left out."""
        if suite not in SUITES:
            raise Refused(f"suite must be one of {', '.join(SUITES)}.")
        names = self._test_ids(failing)
        kept = self._test_ids(passing) if suite == "capability" else []
        files = {}
        for path, digest in (hashes or {}).items():
            if isinstance(path, str) and isinstance(digest, str) and SHA.fullmatch(digest) \
                    and find_private(path, self.private) is None:
                files[path] = digest
        row = (ran_at or _now(), self._sha(commit), self._text(branch, "branch", required=False),
               int(bool(dirty)), _count(passed, "passed"), _count(failed, "failed"),
               _count(skipped, "skipped"), json.dumps(names), round(float(duration_s), 2),
               suite, json.dumps(kept), json.dumps(files, sort_keys=True))
        if row[4] is None or row[5] is None:
            raise Refused("passed and failed are both needed.")
        with self._db() as conn:
            return conn.execute(
                "INSERT INTO eval_runs (ran_at, commit_sha, branch, dirty, passed, failed, "
                "skipped, failing, duration_s, suite, passing, hashes) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row).lastrowid

    def record_test_results(self, results: dict, commit: str = "", ran_at: str | None = None,
                            suite: str = "regression", replace: bool = False) -> int:
        """Decision 0014: each test's last result, one row per test and suite.
        `results` maps a test id to pass, fail or skip. Two ids that become
        one when the privacy gate cuts their parameters keep the worst result
        (fail, then skip, then pass). `replace` (a whole run) also deletes the
        rows of tests the run no longer has. Returns how many rows were written."""
        if suite not in SUITES:
            raise Refused(f"suite must be one of {', '.join(SUITES)}.")
        if any(r not in WORST for r in results.values()):
            raise Refused("a test result is pass, fail or skip.")
        sha, when = self._sha(commit), ran_at or _now()
        merged: dict[str, str] = {}
        for test, raw in zip(self._test_ids(results), results, strict=True):
            if test not in merged or WORST[results[raw]] > WORST[merged[test]]:
                merged[test] = results[raw]
        with self._db() as conn:
            if replace:
                conn.execute("CREATE TEMP TABLE keep (test TEXT PRIMARY KEY)")
                conn.executemany("INSERT INTO keep VALUES (?)", [(t,) for t in merged])
                conn.execute("DELETE FROM test_results WHERE suite = ? AND test NOT IN (SELECT test FROM keep)",
                             (suite,))
            conn.executemany("INSERT OR REPLACE INTO test_results (test, suite, result, commit_sha, "
                             "ran_at) VALUES (?,?,?,?,?)",
                             [(t, suite, r, sha, when) for t, r in merged.items()])
        return len(merged)

    def test_results(self, suite: str = "regression") -> list[dict]:
        """Every test's last result in `suite`, by test id."""
        with self._db() as conn:
            rows = conn.execute("SELECT test, result, commit_sha, ran_at FROM test_results "
                                "WHERE suite = ? ORDER BY test", (suite,)).fetchall()
        return [{"test": r["test"], "result": r["result"], "commit": r["commit_sha"],
                 "date": r["ran_at"][:10]} for r in rows]

    def export_scoreboard(self, path: Path | None = None) -> Path:
        """Write <home>/self/scoreboard.json: the latest regression run and
        each test's last result, commit and date, for anything that reads
        JSON rather than SQLite."""
        path = path or self.path.parent / "scoreboard.json"
        latest = (self.eval_runs(1) or [None])[0]
        run = None if latest is None else {k: latest[k] for k in (
            "id", "ran_at", "commit_sha", "branch", "passed", "failed", "skipped", "failing")}
        path.write_text(json.dumps({"run": run, "tests": self.test_results()}, indent=1) + "\n",
                        encoding="utf-8")
        return path

    def _test_ids(self, tests: Iterable[str]) -> list[str]:
        names = []
        for test in tests:
            try:
                names.append(self._text(test, "a test id"))
            except Refused:
                names.append(self._text(str(test).split("[", 1)[0], "a test id"))
        return names

    def eval_runs(self, limit: int = 50, suite: str = "regression") -> list[dict]:
        """The latest runs of one suite, newest first."""
        with self._db() as conn:
            rows = conn.execute("SELECT * FROM eval_runs WHERE suite = ? ORDER BY id DESC LIMIT ?",
                                (suite, limit)).fetchall()
        return [{**dict(r), "dirty": bool(r["dirty"]), "failing": json.loads(r["failing"]),
                 "passing": json.loads(r["passing"]), "hashes": json.loads(r["hashes"])}
                for r in rows]

    def flaky(self, suite: str = "regression", window: int = FLAKY_WINDOW) -> list[dict]:
        """Tests that failed in one run of `suite` and were not failing in the
        next, while their file's hash stayed the same: red then green with no
        change to the test. Newest first, one entry per test, with how many
        times it happened in the last `window` runs."""
        runs = list(reversed(self.eval_runs(window, suite=suite)))   # oldest first
        found: dict[str, dict] = {}
        for red, green in pairwise(runs):
            for test in red["failing"]:
                path = test.split("::", 1)[0]
                if test in green["failing"] or path not in red["hashes"]:
                    continue
                if red["hashes"][path] == green["hashes"].get(path):
                    times = found.get(test, {}).get("times", 0) + 1
                    found[test] = {"test": test, "red_run": red["id"], "green_run": green["id"],
                                   "times": times}
        return sorted(found.values(), key=lambda f: (-f["green_run"], f["test"]))

    def ready_to_graduate(self, streak: int = GRADUATE_AFTER) -> list[str]:
        """Capability tests that passed in each of the last `streak` capability
        runs, sorted. Fewer runs than that, and nothing is ready."""
        runs = self.eval_runs(streak, suite="capability")
        if len(runs) < streak:
            return []
        return sorted(set.intersection(*(set(r["passing"]) for r in runs)))

    # ---- 2. build journal

    def add_journal(self, key: str, asked: str, changed: str, outcome: str, hard: str = "",
                    before: dict | None = None, after: dict | None = None,
                    branch: str = "", commit: str = "", happened_on: str = "",
                    relates_to: Iterable[str] = ()) -> int:
        """One workshop session. `before` and `after` are eval scores, each
        {"passed": n, "failed": n}. A second entry with the same key is refused."""
        before, after = before or {}, after or {}
        row = (self._text(key, "key"), self._text(happened_on, "happened_on", required=False),
               self._text(asked, "asked"), self._text(changed, "changed"),
               self._text(outcome, "outcome"), self._text(hard, "hard", required=False),
               _count(before.get("passed"), "before.passed"),
               _count(before.get("failed"), "before.failed"),
               _count(after.get("passed"), "after.passed"),
               _count(after.get("failed"), "after.failed"),
               self._text(branch, "branch", required=False), self._sha(commit),
               self._relates(list(relates_to)), _now())
        try:
            with self._db() as conn:
                return conn.execute(
                    "INSERT INTO journal (key, happened_on, asked, changed, outcome, hard, "
                    "before_passed, before_failed, after_passed, after_failed, branch, "
                    "commit_sha, relates_to, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    row).lastrowid
        except sqlite3.IntegrityError:
            raise Refused(f"the journal already has an entry named {key}.") from None

    def journal(self, limit: int = 50) -> list[dict]:
        """The latest entries, newest first, each with its workshop retro
        (decision 0014) under "retro", or None when it has none."""
        with self._db() as conn:
            rows = conn.execute("SELECT * FROM journal ORDER BY id DESC LIMIT ?",
                                (limit,)).fetchall()
            retros = {r["journal_key"]: dict(r) for r in
                      conn.execute("SELECT * FROM retros WHERE journal_key != ''")}
        return [{**dict(r), "relates_to": json.loads(r["relates_to"]), "retro": retros.get(r["key"])}
                for r in rows]

    # ---- workshop retros (decision 0014)

    def add_retro(self, turn: dict, runs: Iterable[dict] = ()) -> None:
        """Keep how a workshop turn went: `turn` is a workshop_stats.summarize
        row, `runs` the whole eval runs recorded during it, oldest first. The
        same turn again replaces its numbers. Then attach what can be."""
        runs = list(runs)
        last = runs[-1] if runs else {}
        if not isinstance(turn.get("turn_id"), str) or _parse(turn.get("start")) is None:
            raise Refused("a retro needs the turn's id and an ISO start time.")
        minutes = turn.get("minutes")
        if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, (int, float))):
            raise Refused("a retro's minutes are a number.")
        row = (self._text(turn["turn_id"], "turn_id"), _parse(turn["start"]).isoformat(),
               _count(turn.get("steps", 0), "steps"), minutes, _count(turn.get("full_evals", 0), "full_evals"),
               _count(turn.get("quick_evals", 0), "quick_evals"), _count(turn.get("commits", 0), "commits"),
               len(runs), last.get("passed"), last.get("failed"))
        with self._db() as conn:
            conn.execute("INSERT INTO retros (turn_id, started, steps, minutes, full_evals, quick_evals, "
                         "commits, eval_runs, eval_passed, eval_failed) VALUES (?,?,?,?,?,?,?,?,?,?) "
                         "ON CONFLICT(turn_id) DO UPDATE SET steps=excluded.steps, minutes=excluded.minutes, "
                         "full_evals=excluded.full_evals, quick_evals=excluded.quick_evals, "
                         "commits=excluded.commits, eval_runs=excluded.eval_runs, "
                         "eval_passed=excluded.eval_passed, eval_failed=excluded.eval_failed", row)
        self._attach_retros()

    def _attach_retros(self) -> None:
        """Join retros to journal entries by time. The journal file is written
        in the workshop copy and imported only once merged, so either side can
        arrive second. Oldest retro first, each takes the earliest entry with
        no retro that was imported after the turn started and is dated within
        a day of it (the file's date is the owner's, the trace's is UTC)."""
        with self._db() as conn:
            retros = conn.execute("SELECT turn_id, started FROM retros WHERE journal_key = '' "
                                  "ORDER BY started").fetchall()
            if not retros:
                return
            taken = {r["journal_key"] for r in conn.execute("SELECT journal_key FROM retros")}
            entries = [e for e in conn.execute("SELECT key, happened_on, created_at FROM journal ORDER BY id")
                       if e["key"] not in taken]
            for retro in retros:
                started = _parse(retro["started"])
                if started is None:
                    continue
                for entry in entries:
                    created, day = _parse(entry["created_at"]), _parse(entry["happened_on"] or "")
                    if created is None or created < started.replace(microsecond=0):
                        continue
                    if day is not None and abs((day.date() - started.date()).days) > 1:
                        continue
                    conn.execute("UPDATE retros SET journal_key = ? WHERE turn_id = ?",
                                 (entry["key"], retro["turn_id"]))
                    entries.remove(entry)
                    break

    # ---- 3. lessons

    def add_lesson(self, text: str, evidence: str, source: str, confidence: float,
                   relates_to: Iterable[str] = (), jobs: Iterable[int] = ()) -> int:
        """A new lesson, as a candidate. Returns the id, or the id of the lesson
        that already says the same thing, word for word or reworded
        (`same_lesson`, decision 0041). `jobs` and the jobs the evidence names
        are kept with it, or added to the one that exists (decision 0087)."""
        text = self._text(text, "a lesson")
        if "\n" in text or SENTENCE_BREAK.search(text) or len(text) > LESSON_MAX_CHARS:
            raise Refused(f"a lesson is one sentence of at most {LESSON_MAX_CHARS} characters.")
        if source not in LESSON_SOURCES:
            raise Refused(f"a lesson's source must be one of {', '.join(LESSON_SOURCES)}; "
                          f"'{source}' is not.")
        if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                or not 0 <= confidence <= 1):
            raise Refused("a lesson's confidence is a number from 0 to 1.")
        evidence = self._text(evidence, "a lesson's evidence")
        if not isinstance(jobs, (list, tuple, set)):
            raise Refused("a lesson's jobs must be a list.")
        if any(_count(j, "a job id") is None for j in jobs):
            raise Refused("a job id must be a whole number, zero or more.")
        cited = {*jobs, *jobs_of(evidence)}
        related, now = self._relates(list(relates_to)), _now()
        with self._db() as conn:
            rows = conn.execute("SELECT id, text, jobs FROM lessons ORDER BY id").fetchall()
            if (same := same_lesson(text, rows)) is not None:
                old = next(r["jobs"] for r in rows if r["id"] == same)
                conn.execute("UPDATE lessons SET jobs = ? WHERE id = ?",
                             (_merged_jobs(old, cited), same))
                return same
            conn.execute(
                "INSERT OR IGNORE INTO lessons (text, evidence, source, confidence, relates_to, "
                "created_at, updated_at, jobs) VALUES (?,?,?,?,?,?,?,?)",
                (text, evidence, source, float(confidence), related, now, now,
                 json.dumps(sorted(cited))))
            return conn.execute("SELECT id FROM lessons WHERE text = ?", (text,)).fetchone()["id"]

    def add_evidence(self, lesson_id: int, evidence: str) -> dict:
        """One more piece of evidence for a lesson, on its own line (decision
        0004). Evidence the lesson already holds is not added twice."""
        evidence = self._text(evidence, "a lesson's evidence")
        if "\n" in evidence:
            raise Refused("one piece of evidence is one line.")
        with self._db() as conn:
            row = conn.execute("SELECT evidence, jobs FROM lessons WHERE id = ?",
                               (lesson_id,)).fetchone()
            if row is None:
                raise Refused(f"there is no lesson {lesson_id}.")
            lines = row["evidence"].splitlines()
            if evidence not in lines:
                conn.execute("UPDATE lessons SET evidence = ?, jobs = ?, updated_at = ? WHERE id = ?",
                             ("\n".join([*lines, evidence]),
                              _merged_jobs(row["jobs"], jobs_of(evidence)),  # decision 0087
                              _now(), lesson_id))
        return next(item for item in self.lessons() if item["id"] == lesson_id)

    def set_lesson_status(self, lesson_id: int, status: str, reason: str = "") -> dict:
        """Move a lesson to `status`, if LESSON_MOVES allows it from where it is,
        with the reason for the move when one is given."""
        reason = self._text(reason, "a reason", required=False)
        with self._db() as conn:
            row = conn.execute("SELECT status FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
            if row is None:
                raise Refused(f"there is no lesson {lesson_id}.")
            if status not in LESSON_MOVES[row["status"]]:
                raise Refused(f"a {row['status']} lesson cannot become {status}.")
            conn.execute("UPDATE lessons SET status = ?, reason = ?, updated_at = ? WHERE id = ?",
                         (status, reason, _now(), lesson_id))
        return next(item for item in self.lessons() if item["id"] == lesson_id)

    def lessons(self, status: str | None = None) -> list[dict]:
        """Lessons, the most confident first; one status only when named.

        Each says where it came from (decision 0087): `jobs` lists the job ids,
        and `said_by` is 'owner' when the source is owner_words, else
        'inferred' (worked out here, not stored). The evidence is the sentence
        the lesson came from, created_at its date and source its place. The
        owner's message text still never enters self.db (decision 0078)."""
        query, args = "SELECT * FROM lessons", ()
        if status is not None:
            query, args = query + " WHERE status = ?", (status,)
        with self._db() as conn:
            rows = conn.execute(query + " ORDER BY confidence DESC, id", args).fetchall()
        return [{**dict(r), "relates_to": json.loads(r["relates_to"]), "jobs": json.loads(r["jobs"]),
                 "said_by": "owner" if r["source"] == "owner_words" else "inferred"} for r in rows]

    # ---- 4. self-skills

    def add_skill(self, name: str, when_to_use: str, steps: Iterable[str], evidence: str,
                  relates_to: Iterable[str] = ()) -> int:
        """A procedure that worked. Returns the id, or the id of the skill that
        already has this name."""
        if isinstance(steps, str):
            raise Refused("a self-skill's steps must be a list.")
        clean = [self._text(step, "a step") for step in steps]
        if not clean:
            raise Refused("a self-skill needs at least one step.")
        row = (self._text(name, "a self-skill's name"), self._text(when_to_use, "when_to_use"),
               json.dumps(clean), self._text(evidence, "a self-skill's evidence"),
               self._relates(list(relates_to)), _now())
        with self._db() as conn:
            conn.execute("INSERT OR IGNORE INTO skills (name, when_to_use, steps, evidence, "
                         "relates_to, created_at) VALUES (?,?,?,?,?,?)", row)
            return conn.execute("SELECT id FROM skills WHERE name = ?", (row[0],)).fetchone()["id"]

    def skills(self) -> list[dict]:
        with self._db() as conn:
            rows = conn.execute("SELECT * FROM skills ORDER BY name").fetchall()
        return [{**dict(r), "steps": json.loads(r["steps"]), "pitfalls": json.loads(r["pitfalls"]),
                 "relates_to": json.loads(r["relates_to"]), "jobs": json.loads(r["jobs"])}
                for r in rows]

    # ---- 4b. recipes: skills on the trust ladder (decision 0084)

    def _lines(self, items, label: str) -> list[str]:
        if isinstance(items, str):
            raise Refused(f"{label}s must be a list.")
        return [self._text(item, label) for item in items]

    def add_recipe(self, name: str, when_to_use: str, steps: Iterable[str], evidence: str,
                   pitfalls: Iterable[str] = (), relates_to: Iterable[str] = ()) -> int:
        """A new recipe, on trial. Every text passes the gate, so none can hold
        the owner's words. Refused unless it has RECIPE_MIN_STEPS to
        RECIPE_MAX_STEPS steps, or when the name is taken."""
        clean = self._lines(steps, "a step")
        if not RECIPE_MIN_STEPS <= len(clean) <= RECIPE_MAX_STEPS:
            raise Refused(f"a recipe has {RECIPE_MIN_STEPS} to {RECIPE_MAX_STEPS} steps.")
        now = _now()
        row = (self._text(name, "a recipe's name"), self._text(when_to_use, "when_to_use"),
               json.dumps(clean), self._text(evidence, "a recipe's evidence"),
               self._relates(list(relates_to)[:RECIPE_MAX_FILES]), now,
               json.dumps(self._lines(pitfalls, "a pitfall")[:RECIPE_MAX_PITFALLS]), "trial", now)
        cited = json.dumps(jobs_of(row[3]))   # decision 0087
        try:
            with self._db() as conn:
                return conn.execute(
                    "INSERT INTO skills (name, when_to_use, steps, evidence, relates_to, created_at, "
                    "pitfalls, status, updated_at, jobs) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (*row, cited)).lastrowid
        except sqlite3.IntegrityError:
            raise Refused(f"there is already a skill or a recipe named {name}.") from None

    def revise_recipe(self, recipe_id: int, steps: Iterable[str] = (), pitfalls: Iterable[str] = (),
                      evidence: str = "", relates_to: Iterable[str] = ()) -> dict:
        """Add to a recipe what it does not have yet: steps (while there is
        room), pitfalls, one line of evidence and files. Nothing is removed."""
        steps, pitfalls = self._lines(steps, "a step"), self._lines(pitfalls, "a pitfall")
        evidence = self._text(evidence, "a recipe's evidence", required=False)
        files = json.loads(self._relates(list(relates_to)))
        old = self.recipe(recipe_id)
        if old is None:
            raise Refused(f"there is no recipe {recipe_id}.")

        def joined(have: list, more: list, cap: int) -> list:
            return (have + [m for m in dict.fromkeys(more) if m not in have])[:max(cap, len(have))]
        lines = old["evidence"].splitlines()
        with self._db() as conn:
            conn.execute(
                "UPDATE skills SET steps = ?, pitfalls = ?, evidence = ?, relates_to = ?, updated_at = ?, "
                "jobs = ? WHERE id = ?",
                (json.dumps(joined(old["steps"], steps, RECIPE_MAX_STEPS)),
                 json.dumps(joined(old["pitfalls"], pitfalls, RECIPE_MAX_PITFALLS)),
                 "\n".join(lines + ([evidence] if evidence and evidence not in lines else [])),
                 json.dumps(joined(old["relates_to"], files, RECIPE_MAX_FILES)), _now(),
                 json.dumps(sorted({*old["jobs"], *jobs_of(evidence)})),   # decision 0087
                 recipe_id))
        return self.recipe(recipe_id)

    def set_recipe_status(self, recipe_id: int, status: str, reason: str = "") -> dict:
        """Move a recipe along RECIPE_MOVES, with the reason for the move."""
        reason = self._text(reason, "a reason", required=False)
        old = self.recipe(recipe_id)
        if old is None:
            raise Refused(f"there is no recipe {recipe_id}.")
        if status not in RECIPE_MOVES[old["status"]]:
            raise Refused(f"a {old['status']} recipe cannot become {status}.")
        with self._db() as conn:
            conn.execute("UPDATE skills SET status = ?, reason = ?, updated_at = ? WHERE id = ?",
                         (status, reason, _now(), recipe_id))
        return self.recipe(recipe_id)

    def set_recipe_stale(self, recipe_id: int, gone: str) -> None:
        """Flag a recipe whose step names the repo path `gone`; '' clears it."""
        gone = self._text(gone, "a path", required=False)
        with self._db() as conn:
            conn.execute("UPDATE skills SET stale = ? WHERE id = ? AND status != ''", (gone, recipe_id))

    def recipes(self, status: str | None = None) -> list[dict]:
        """Every recipe, by name: the skills rows that sit on the ladder."""
        return [s for s in self.skills() if s["status"] and status in (None, s["status"])]

    def recipe(self, key: int | str) -> dict | None:
        """One recipe, by id or by name."""
        return next((r for r in self.recipes() if key in (r["id"], r["name"])), None)

    # ---- journal files written in the workshop

    def _import_journal(self, folder: Path | None) -> None:
        """Import each docs/journal/*.json once: its journal entry, and the
        lessons and self-skills it proposes. A file the gate refuses, or one
        that cannot be read, is logged and skipped so the store still opens."""
        if folder is None or not folder.is_dir():
            return
        with self._db() as conn:
            known = {r["key"] for r in conn.execute("SELECT key FROM journal")}
        for path in sorted(folder.glob("*.json")):
            if path.stem in known:
                continue
            try:
                entry = json.loads(path.read_text(encoding="utf-8"))
                self.add_journal(
                    key=path.stem, asked=entry["asked"], changed=entry["changed"],
                    outcome=entry["outcome"], hard=entry.get("hard", ""),
                    before=entry.get("before"), after=entry.get("after"),
                    branch=entry.get("branch", ""), commit=entry.get("commit", ""),
                    happened_on=entry.get("date", ""), relates_to=entry.get("relates_to", []))
            except (Refused, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                log.warning("journal file %s was not imported: %s", path.name, exc)
                continue
            for kind, add in (("lessons", self.add_lesson), ("skills", self.add_skill)):
                for item in entry.get(kind) or []:
                    try:
                        add(**item)
                    except (Refused, TypeError) as exc:
                        log.warning("%s in journal file %s: one was not imported: %s",
                                    kind, path.name, exc)
        self._attach_retros()


# ---- 5. decision records

def decisions(folder: Path = DECISIONS_DIR) -> list[dict]:
    """Every decision in docs/decisions/, oldest first. A record is one Markdown
    file named NNNN-slug.md with a `# title` line and three sections: Chosen,
    Why and Second choice."""
    records = []
    for path in sorted(folder.glob("[0-9]*.md")) if folder.is_dir() else []:
        title, sections, current = "", {}, None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# ") and not title:
                title = line[2:].strip()
            elif line.startswith("## "):
                current = line[3:].strip().lower()
                sections[current] = []
            elif current is not None:
                sections[current].append(line)
        text = {name: "\n".join(lines).strip() for name, lines in sections.items()}
        records.append({"file": f"docs/decisions/{path.name}", "number": path.name.split("-", 1)[0],
                        "title": title, "chosen": text.get("chosen", ""),
                        "why": text.get("why", ""), "second": text.get("second choice", "")})
    return records
