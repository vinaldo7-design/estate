"""Shared eval plumbing: a scripted fake LLM client for offline tests, a
dashboard server on a free port, and a real-Alfred factory for live ones."""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest


def _has_key() -> bool:
    """True when the ACTIVE provider (ESTATE_PROVIDER) has its key set, so live
    evals run on whatever the user actually configured (anthropic, openrouter,
    gemini, ...), not only on ANTHROPIC_API_KEY."""
    from estate.config import load_settings
    from estate.loop.models import PROVIDERS

    settings = load_settings()
    provider = PROVIDERS.get(settings.provider)
    return bool(settings.api_key or (provider and os.getenv(provider.key_env)))


HAS_KEY = _has_key()


def serve(handler) -> ThreadingHTTPServer:
    """Start `handler` (usually dashboard.Handler) on a free local port in a
    background thread, and return the server; call `shutdown()` when done.

    The short poll interval is the point: `shutdown()` waits for the serving
    loop to notice, and at the default of half a second the dashboard tests
    spent about 30 seconds of every run doing nothing but that.
    """
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01},
                     daemon=True).start()
    return httpd


def text_block(text: str):
    return SimpleNamespace(type="text", text=text)


def tool_block(name: str, args: dict, call_id: str = "tu_1"):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=args)


def response(blocks, stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=0, output_tokens=0),
        content=blocks,
    )


class ScriptedClient:
    """Plays back a fixed list of responses — the 'model' for offline tests."""

    def __init__(self, script: list):
        self._script = list(script)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        return self._script.pop(0)


# ---- outcome graders (decision 0012) -------------------------------------------
# Grade what a turn left behind, not what its transcript says. A tool can
# answer "Booked" and write nothing; these read the home's own stores, so an
# assertion on them holds however the reply or the tool's output is worded.

def _state_rows(home: Path, sql: str) -> list[dict]:
    from contextlib import closing

    from estate.db import connect

    with closing(connect(home)) as conn:
        return [dict(row) for row in conn.execute(sql).fetchall()]


def calendar_rows(home: Path) -> list[dict]:
    """Every event in the local calendar (state.db, calendar_events), oldest first."""
    return _state_rows(home, "SELECT * FROM calendar_events ORDER BY id")


def facts(home: Path) -> list[dict]:
    """Every fact in personal memory (state.db, facts), oldest first."""
    return _state_rows(home, "SELECT * FROM facts ORDER BY id")


def approval_rows(home: Path) -> list[dict]:
    """Every request in the approval queue (approvals.db), oldest first."""
    from estate.runtime import approvals

    return approvals.Store(home).all()


# ---- stores for the memory tests ----------------------------------------------

def fact_store(tmp_path):
    from estate.db import connect
    from estate.memory.semantic.store import SqliteFactStore

    conn = connect(tmp_path)
    return conn, SqliteFactStore(conn)


SELF_OWNER = ("Morgan", "Vale")


def self_store(home: Path):
    from estate.runtime.selfmem import SelfMemory

    return SelfMemory(home, journal_dir=None, owner=SELF_OWNER)


def ownerless_self_store(home):
    from estate.runtime.selfmem import SelfMemory

    return SelfMemory(home, journal_dir=None, owner=[])


# ---- reading the dashboard and phone sources -------------------------------------

STATIC = Path(__file__).resolve().parents[1] / "estate" / "ops" / "static"


def static_index() -> str:
    return (STATIC / "index.html").read_text()


def view_source(name: str) -> str:
    return (STATIC / "views" / name).read_text(encoding="utf-8")


def js_function(js: str, name: str) -> str:
    body = js[js.index(f"function {name}("):]
    return body[:body.index("\n}\n") + 3]


def js_block(code: str, head: str) -> str:
    """One top-level function or constant, from its head to its closing brace."""
    part = code[code.index(head):]
    return part[: min(part.find(end) % (len(part) + 1) for end in ("\n}\n", "\n};\n"))]


def css_rules(css: str) -> list[tuple[str, str]]:
    """(selector, body) for every innermost rule, comments removed.

    Works through @media: the regex only matches a brace pair with no brace
    inside it, so the rules inside a media block are found one by one."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css)]


NODE = shutil.which("node")


def run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout.strip().splitlines()[-1])


def make_alfred(home: Path, client=None, conn=None, **settings_overrides):
    """Build an Alfred with an isolated home dir; optionally swap in a fake
    client, and a connection (the e2e suite's server shares one across
    threads)."""
    from estate.app import Alfred
    from estate.config import Settings

    # A test must describe its own world. `estate/config.py` calls load_dotenv()
    # at import, so every Settings() default is quietly seeded from whatever is
    # in the maintainer's .env — and a test that reads the developer's machine
    # is not deterministic. Each entry below is a switch that changes what a
    # turn DOES, pinned off unless a test asks for it:
    #   apple/google_calendar  reach the real calendar (network + a Mac)
    #   apple_tools            register four more tools and shell out to macOS
    #   graph_workflows        route every message through the triage graph,
    #                          which spends one extra model call — on 2026-07-31
    #                          a stale ESTATE_GRAPH_WORKFLOWS=1 ate a scripted
    #                          response and failed 8 tests that pass in CI
    # NOT pinned here: `experimental`. test_delegate.py drives it with
    # monkeypatch.setenv to prove the env var really gates registration, and a
    # hardcoded False here would make that wiring untestable. Pin a switch only
    # when no test needs to observe the env reaching Settings.
    #
    # Only switches Settings actually HAS are pinned. Passing an unknown name
    # is a TypeError, so a hardcoded list would break the moment a flag is
    # renamed or lives only on a feature branch — which is exactly what
    # happened to `graph_workflows` here. Filtering keeps this list a superset
    # that costs nothing when an entry is absent.
    known = {f.name for f in dataclasses.fields(Settings)}
    for switch in ("apple_calendar", "google_calendar", "apple_tools", "graph_workflows"):
        if switch in known:
            settings_overrides.setdefault(switch, False)
    # The training record is pinned on, so a maintainer's ESTATE_RECORD=0 does
    # not empty every corpus eval. test_corpus_switch.py reads the env itself.
    if "record" in known:
        settings_overrides.setdefault("record", True)
    # Write approvals (decision 0005) are pinned off, so the evals that check a
    # write tool's own effect still see it run. test_approvals.py turns it on.
    if "approvals" in known:
        settings_overrides.setdefault("approvals", False)
    settings = Settings(home=home, **settings_overrides)
    if client is not None and not settings.api_key:
        settings.api_key = "offline"  # never read the real key for scripted runs
    return Alfred(settings=settings, client=client, conn=conn)
