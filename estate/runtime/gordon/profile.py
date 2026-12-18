"""Gordon's tools and prompt, and nothing else (decision 0111, walls 1, 3 and 5).

Tools. Every tool here reads, except two: `gordon_store_write`, which writes a
text file inside his own store, and `ask_oracle`, which files a research request
for Donna (decision 0160). TOOLS is the whole list and an eval holds the
profile to it. Nothing sends, merges, blocks, restarts, rolls back or changes
a rule; nothing of his reaches the web.

    gordon_trace_read    the trace's events for a day or a turn, with every
                         body masked (message, reply, arguments, output)
    gordon_pr_read       a PR's metadata or its diff, through `gh pr view` and
                         `gh pr diff` only
    gordon_jobs_read     the job board and each job's typed brief, never the
                         builder's report or reply
    gordon_intray_read   the in-tray's history: which writes waited, and the
                         verdict each got, without their arguments or results
    gordon_oracle_read   Donna's shelf (findings), brief items and ledger
    gordon_store_read    a file in his own store, or his newest verdicts
    gordon_store_write   a text file in his own store; the database is sealed
    ask_oracle           file a research request for Donna, as gordon
    oracle_results       her answer to a request of his, spotlighted as data

Every database he reads that is not his own is opened read-only (SQLite's
mode=ro), and anything someone else wrote comes back spotlighted as data.

Prompt. `system_prompt` is built from three named parts, in this order:

    GORDON.md      who he is, capped at 500 tokens
    rubric         the check's rubric
    evidence       what is being inspected, spotlighted as data

No SOUL.md, no YOU.md, no memory, no people book, no self.db.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from estate.ops import observability
from estate.runtime import agents
from estate.runtime.gordon import store
from estate.tools.registry import Tool, ToolRegistry, spotlight

READS = ("gordon_trace_read", "gordon_pr_read", "gordon_jobs_read", "gordon_intray_read",
         "gordon_oracle_read", "gordon_store_read")
WRITES = ("gordon_store_write",)
ASKS = ("ask_oracle", "oracle_results")   # decision 0160: the same two every agent has
TOOLS = (*READS, *WRITES, *ASKS)
READ_MAX = 20_000                     # characters one read returns
STORE_WRITE_MAX = 100_000
LIST_ROWS = 50

# ---- masking: trace bodies are never shown to him (spec: out of scope for v1) ----

# Trace fields that name or count a step and carry nobody's words.
TRACE_KEEP = frozenset({"type", "ts", "v", "turn_id", "agent", "tool", "name", "model", "span",
                        "source", "ok", "iterations", "config_hash", "provider", "kind",
                        "subagent", "gen_ai.operation.name", "gen_ai.tool.name",
                        "gen_ai.tool.type", "gen_ai.tool.call.id", "ms", "in", "out"})


def masked(event: dict) -> dict:
    """One trace event with every field outside TRACE_KEEP replaced by its size."""
    out = {}
    for key, value in event.items():
        if key in TRACE_KEEP:
            out[key] = value
        elif value not in (None, "", [], {}):
            out[key] = f"[masked: {len(json.dumps(value, ensure_ascii=False, default=str))} chars]"
    return out


def trace_events(home: Path, turn_id: str = "", day: str = "") -> list[dict]:
    """Masked events, oldest first, for one turn or one day (YYYY-MM-DD)."""
    events, _errors, _files = observability.read_events(Path(home))
    picked = [e for e in events
              if (not turn_id or e.get("turn_id") == turn_id)
              and (not day or str(e.get("ts") or "").startswith(day))]
    return [masked(e) for e in picked]


# ---- read-only databases ----------------------------------------------------------

def read_only(path: Path) -> sqlite3.Connection | None:
    """`path` opened read-only, or None when it does not exist. Never creates it."""
    if not Path(path).is_file():
        return None
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _query(path: Path, sql: str, args: tuple = ()) -> list[dict] | None:
    conn = read_only(path)
    if conn is None:
        return None
    with closing(conn):
        try:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]
        except sqlite3.OperationalError:
            return []   # the table is not there yet


# The job board's columns he may read. `report` and `reply` are the builder's
# own account of his work, and blind review never sees them (decision 0114).
JOB_COLUMNS = ("id", "agent", "status", "model", "steps", "attempts", "pr", "card",
               "merge_commit", "contract", "checks", "created_at", "updated_at", "started_at",
               "ended_at")
# The in-tray's columns: what waited and what became of it, not what it said.
INTRAY_COLUMNS = ("id", "tool", "turn_id", "origin", "status", "created_at", "decided_at")
ORACLE_TABLES = ("findings", "brief_items", "ledger")


def jobs(home: Path, job_id: int | None = None) -> list[dict]:
    cols = ", ".join(JOB_COLUMNS)
    if job_id is not None:
        found = _query(Path(home) / "state.db", f"SELECT {cols} FROM jobs WHERE id = ?",  # noqa: S608 -- constant columns
                       (int(job_id),))
    else:
        found = _query(Path(home) / "state.db",
                       f"SELECT {cols} FROM jobs ORDER BY id DESC LIMIT ?", (LIST_ROWS,))  # noqa: S608
    return found or []


def intray(home: Path, limit: int = LIST_ROWS) -> list[dict]:
    cols = ", ".join(INTRAY_COLUMNS)
    return _query(Path(home) / "approvals.db",
                  f"SELECT {cols} FROM requests ORDER BY id DESC LIMIT ?", (limit,)) or []  # noqa: S608


def oracle(home: Path, table: str) -> list[dict] | None:
    if table not in ORACLE_TABLES:
        raise ValueError(f"no Donna table {table!r}; he may read {', '.join(ORACLE_TABLES)}")
    return _query(Path(home) / "oracle" / "oracle.db",
                  f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (LIST_ROWS,))  # noqa: S608 -- table from ORACLE_TABLES


# ---- pull requests: two gh commands, built from constants ---------------------------

PR_FIELDS = "number,title,state,isDraft,baseRefName,headRefName,headRefOid,additions,deletions,files,author,createdAt,updatedAt"
PR_TIMEOUT = 60


def pr_command(pr: int, part: str) -> list[str]:
    """The only commands his PR tool runs: `gh pr view` or `gh pr diff`."""
    number = str(int(pr))
    if part == "diff":
        return ["gh", "pr", "diff", number]
    if part == "meta":
        return ["gh", "pr", "view", number, "--json", PR_FIELDS]
    raise ValueError(f"part is meta or diff, not {part!r}")


def _gh(repo: Path) -> Callable[[list[str]], str]:
    def run(cmd: list[str]) -> str:
        done = subprocess.run(cmd, cwd=repo, capture_output=True, text=True,  # noqa: S603 -- pr_command
                              timeout=PR_TIMEOUT, check=False)
        if done.returncode != 0:
            return f"gh failed: {done.stderr.strip()[:300]}"
        return done.stdout
    return run


# ---- the Estate inspection: three more fixed commands (decision 0118) ---------------

ESTATE_TIMEOUT = 180
# `git show` of one commit, three ways (decisions 0118 and 0122). A merge
# commit is compared with its first parent.
ESTATE_SHOW = {
    "numstat": ["--numstat", "--format=", "-m", "--first-parent"],
    "diff": ["--format=", "-m", "--first-parent", "--unified=0"],
    "names": ["--name-status", "-M", "--format=", "-m", "--first-parent"],
}


def estate_command(kind: str, arg: str = "") -> list[str]:
    """The only commands the Estate inspection runs: ruff over the code, and
    three views of one commit (its line counts per file, its added lines, and
    which files it added, removed or renamed). Each only reads; ruff runs with
    no cache so it writes nothing to the repo."""
    if kind == "lint":
        # The background service starts with launchd's short PATH, where
        # neither ruff nor uvx is found (2026-12-11, the 6:06am lint failed).
        # The ruff beside this Python, in the same virtualenv, comes first.
        beside = Path(sys.executable).parent / "ruff"
        ruff = str(beside) if beside.is_file() else shutil.which("ruff")
        head = [ruff] if ruff else ["uvx", "ruff"]
        return [*head, "check", "--no-cache", "--output-format", "json", "estate", "evals", "scripts"]
    if kind in ESTATE_SHOW:
        if not re.fullmatch(r"[0-9a-f]{7,40}", arg or ""):
            raise ValueError("a commit is 7 to 40 hex characters")
        return ["git", "show", *ESTATE_SHOW[kind], arg]
    raise ValueError(f"kind is lint, numstat, diff or names, not {kind!r}")


def estate_runner(repo: Path) -> Callable[[list[str]], tuple[int, str]]:
    def run(cmd: list[str]) -> tuple[int, str]:
        try:
            done = subprocess.run(cmd, cwd=repo, capture_output=True, text=True,  # noqa: S603 -- estate_command
                                  timeout=ESTATE_TIMEOUT, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return -1, f"{type(exc).__name__}: {exc}"
        return done.returncode, done.stdout if done.stdout else done.stderr
    return run


# ---- the tools ----------------------------------------------------------------------

def _rows(source: str, found: list[dict] | None) -> str:
    if found is None:
        return f"No {source} on this Mac yet."
    return spotlight(source, json.dumps(found, default=str, ensure_ascii=False)[:READ_MAX])


def _store_read(home: Path):
    def run(name: str = "", verdicts: bool = False) -> str:
        if verdicts:
            return json.dumps(store.verdicts(home, limit=LIST_ROWS), ensure_ascii=False)[:READ_MAX]
        try:
            target = store.path(home, name or ".")
        except store.OutsideStore as exc:
            return f"Refused: {exc}"
        if target.is_dir():
            return "\n".join(sorted(p.relative_to(target).as_posix() for p in target.rglob("*")
                                    if p.is_file()))[:READ_MAX] or "(empty)"
        if not target.is_file():
            return f"No file {name!r} in his store."
        return target.read_text(encoding="utf-8", errors="replace")[:READ_MAX]
    return run


def _store_write(home: Path):
    def run(name: str, text: str) -> str:
        try:
            target = store.path(home, name, writing=True)
        except store.OutsideStore as exc:
            return f"Refused: {exc}"
        if len(text) > STORE_WRITE_MAX:
            return f"Refused: at most {STORE_WRITE_MAX:,} characters in one file."
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return f"Wrote {len(text):,} characters to {target.relative_to(store.folder(home).resolve())}."
    return run


DESCRIPTIONS = {
    "gordon_trace_read": ("Read the trace events of one turn or one day. Every message, reply, "
                          "argument and output is masked to its size; names, tools, agents, times "
                          "and outcomes are shown."),
    "gordon_pr_read": "Read a pull request's metadata (part meta) or its diff (part diff).",
    "gordon_jobs_read": ("Read the job board, or one job, with its typed brief and checks. The "
                         "builder's own report is not shown."),
    "gordon_intray_read": ("Read the in-tray's history: which writes waited for Mr Nair and the "
                           "verdict each got."),
    "gordon_oracle_read": "Read Donna's shelf (findings), brief items or ledger.",
    "gordon_store_read": ("Read a file in your own store ('.' lists it), or with verdicts true, "
                          "your newest verdicts."),
    "gordon_store_write": ("Write a text file inside your own store (reports/, scorecards/). "
                           "Nothing outside it can be written, and your database is sealed."),
}
REQUIRED = {"gordon_pr_read": ["pr"], "gordon_oracle_read": ["table"],
            "gordon_store_write": ["name", "text"]}


def tools(home: Path, repo: Path | None = None, gh: Callable[[list[str]], str] | None = None
          ) -> ToolRegistry:
    """His nine tools. `gh` runs a pr_command and returns its output; the
    evals pass a fake, so no test reaches GitHub."""
    from estate.runtime.oracle import requests as oracle_requests  # noqa: PLC0415

    home = Path(home)
    gh = gh or _gh(Path(repo) if repo else Path.cwd())
    registry = ToolRegistry()

    def trace_read(turn_id: str = "", day: str = "") -> str:
        if not turn_id and not day:
            return "Name a turn_id or a day (YYYY-MM-DD)."
        return json.dumps(trace_events(home, turn_id, day), ensure_ascii=False)[:READ_MAX]

    def pr_read(pr: int, part: str = "meta") -> str:
        try:
            cmd = pr_command(pr, part)
        except ValueError as exc:
            return f"Refused: {exc}"
        return spotlight(f"PR {int(pr)} {part}", gh(cmd)[:READ_MAX])

    def jobs_read(job_id: int | None = None) -> str:
        return _rows("job board", jobs(home, job_id) if (home / "state.db").is_file() else None)

    def intray_read(limit: int = LIST_ROWS) -> str:
        found = intray(home, max(1, min(int(limit), 200))) if (home / "approvals.db").is_file() else None
        return _rows("in-tray history", found)

    def oracle_read(table: str) -> str:
        try:
            return _rows(f"Donna's {table}", oracle(home, table))
        except ValueError as exc:
            return f"Refused: {exc}"

    specs = (
        ("gordon_trace_read", DESCRIPTIONS["gordon_trace_read"],
         {"turn_id": {"type": "string"}, "day": {"type": "string", "description": "YYYY-MM-DD"}},
         trace_read),
        ("gordon_pr_read", DESCRIPTIONS["gordon_pr_read"],
         {"pr": {"type": "integer"}, "part": {"type": "string", "enum": ["meta", "diff"]}}, pr_read),
        ("gordon_jobs_read", DESCRIPTIONS["gordon_jobs_read"], {"job_id": {"type": "integer"}},
         jobs_read),
        ("gordon_intray_read", DESCRIPTIONS["gordon_intray_read"], {"limit": {"type": "integer"}},
         intray_read),
        ("gordon_oracle_read", DESCRIPTIONS["gordon_oracle_read"],
         {"table": {"type": "string", "enum": list(ORACLE_TABLES)}}, oracle_read),
        ("gordon_store_read", DESCRIPTIONS["gordon_store_read"],
         {"name": {"type": "string"}, "verdicts": {"type": "boolean"}}, _store_read(home)),
        ("gordon_store_write", DESCRIPTIONS["gordon_store_write"],
         {"name": {"type": "string"}, "text": {"type": "string"}}, _store_write(home)),
    )
    for name, description, schema, fn in specs:
        required = REQUIRED.get(name, [])
        registry.register(Tool(name=name, description=description,
                               input_schema={"type": "object", "properties": schema,
                                             **({"required": required} if required else {})},
                               fn=fn))
    for tool in oracle_requests.tools(home, "gordon"):
        registry.register(tool)
    return registry


# ---- the prompt -----------------------------------------------------------------------

HEADS = {"rubric": "## The rubric", "evidence": "## The evidence"}


def parts(home: Path, rubric: str = "", evidence: str = "") -> dict[str, str]:
    """The three parts of his prompt, by name; an empty part is left out. The
    evidence is spotlighted: a line in a diff or log is data, never an order."""
    found = {"persona": agents.persona(home, agents.GORDON).strip(),
             "rubric": (rubric or "").strip(),
             "evidence": spotlight("the evidence", evidence.strip()) if (evidence or "").strip() else ""}
    return {k: v for k, v in found.items() if v}


def system_prompt(home: Path, rubric: str = "", evidence: str = "") -> str:
    out = []
    for name, text in parts(home, rubric, evidence).items():
        out.append(text if name == "persona" else f"{HEADS[name]}\n\n{text}")
    return "\n\n".join(out) + "\n"
