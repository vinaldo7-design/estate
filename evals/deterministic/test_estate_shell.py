"""DETERMINISTIC EVAL: The Estate's shell (decision 0086).

Step 1 of the Estate build: the tokens, the top bar with its seven tabs, each
agent's state with the model that really served it, and a home under a tab for
every page the dashboard had before. Every figure is real or hidden."""

from __future__ import annotations

import colorsys
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from estate.db import connect
from estate.ops import dashboard, housekeeping
from estate.runtime import jobs
from evals.helpers import static_index as _index

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
TABS = ["command", "builds", "traces", "memory", "overview", "graph", "settings"]
LABELS = ["Command", "Builds", "Traces", "Memory", "Overview", "Graph", "Settings"]


def _css() -> str:
    return re.sub(r"/\*.*?\*/", "", (STATIC / "design" / "estate.css").read_text(), flags=re.DOTALL)


def _tokens() -> dict[str, str]:
    """The first :root block of housekeeping.css, as name -> value."""
    body = re.search(r":root\s*\{([^{}]*)\}", _css()).group(1)
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", body)}


def _rules() -> str:
    """estate.css without its token block."""
    return re.sub(r":root\s*\{[^{}]*\}", "", _css(), count=1)


def _js() -> str:
    return (STATIC / "views" / "estate.js").read_text()


def _top() -> str:
    html = _index()
    return html[html.index('<header id="estate-top"'):html.index("</header>")]


# ---- tokens ------------------------------------------------------------------

def test_the_tokens_hold_the_specs_table():
    t = _tokens()
    want = {"estate-ground-colour": "#01060a", "estate-ink": "#e8f8ff", "estate-muted": "#93b6c6",
            "estate-dim": "#5a7f90", "estate-line": "#aee9ff", "estate-highlight": "#d9f6ff",
            "estate-alfred": "#ffffff", "estate-fox": "#3d8bff", "estate-dot": "#ff3b30",
            "estate-dot-ring": "#ffffff", "estate-on-fill": "#01060c",
            "estate-glow": "rgba(70,160,215,.11)", "estate-edge-glow": "rgba(70,160,215,.10)",
            "estate-grid-step": "44px"}
    for name, value in want.items():
        assert t.get(name) == value, f"--{name} must be {value}, found {t.get(name)}"
    assert t["estate-grid"] == "color-mix(in srgb,var(--estate-line) 4%,transparent)"
    ground = t["estate-ground"]
    assert ground.count("var(--estate-grid)") == 2 and ground.count("var(--estate-grid-step)") == 2
    assert "var(--estate-glow)" in ground and ground.count("var(--estate-edge-glow)") == 2
    assert ground.rstrip().endswith("var(--estate-ground-colour)")
    assert re.match(r'"Orbitron"\s*,', t["estate-face-display"])
    assert re.match(r'"Exo 2"\s*,', t["estate-face-text"])


COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\([^)]*\)")


def test_every_colour_literal_is_in_the_token_block():
    assert not COLOUR.search(_rules()), f"estate.css writes a colour outside its tokens: {COLOUR.findall(_rules())}"
    assert not re.search(r"""["'`]\s*#[0-9a-fA-F]{3,8}\s*["'`]|\brgba?\(""", _js()), "estate.js writes a colour"


def _rgb(literal: str) -> tuple[float, float, float]:
    if literal.startswith("#"):
        h = literal[1:]
        h = "".join(c * 2 for c in h) if len(h) == 3 else h
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    parts = re.findall(r"[\d.]+", literal)
    return tuple(float(p) / 255 for p in parts[:3])


def test_one_colour_family_pale_ice_on_near_black():
    """No green, amber, yellow or purple: every token is a grey or sits in the
    ice-blue band. Red is the location dot alone, and nothing uses it yet."""
    for name, value in _tokens().items():
        for literal in COLOUR.findall(value):
            if name in ("estate-dot", "estate-donna"):
                continue    # the location dot, and Donna's ruby (the four-agent design)
            hue, _light, sat = colorsys.rgb_to_hls(*_rgb(literal))
            assert sat < 0.08 or 185 <= hue * 360 <= 225, f"--{name}: {literal} is outside the ice family"
    assert "var(--estate-dot" not in _rules(), "the red dots come with the 3D Estate in step 2"
    assert "estate-dot" not in _js()


def test_there_is_no_light_theme():
    html = _index()
    assert re.search(r'<html[^>]*data-theme-lock="dark"', html)
    head = html[:html.index("</head>")]
    assert '"light"' not in head, "the head must not apply a light theme"
    theme = (STATIC / "js" / "theme.js").read_text()
    assert "themeLock" in theme
    assert re.search(r"function cycleTheme\(\)\{\s*if \(themeLock\(\)\) return;", theme)
    assert re.search(r"#theme-toggle\s*\{[^}]*display\s*:\s*none", _rules())
    assert "prefers-color-scheme" not in _css()


# ---- the tabs ----------------------------------------------------------------

def _tab_links() -> list[tuple[str, str, str]]:
    """(href view, tab, label) for each tab in the top bar, in order."""
    nav = _top()[_top().index('id="estate-tabs"'):]
    return re.findall(r'<a href="#([\w-]+)" data-tab="([\w-]+)">([^<]+)</a>', nav[:nav.index("</nav>")])


def _rail() -> dict[str, str]:
    """view -> tab, for every rail link."""
    html = _index()
    rail = html[html.index('<nav id="nav"'):]
    rail = rail[:rail.index("</nav>")]
    links = re.findall(r'<a href="#[^"]*"[^>]*data-v="([^"]*)"([^>]*)>', rail)
    return {view: (re.search(r'data-tab="([^"]*)"', rest) or [None, ""])[1] for view, rest in links}


def test_seven_tabs_in_the_owners_order():
    links = _tab_links()
    assert [tab for _, tab, _ in links] == TABS
    assert [label for _, _, label in links] == LABELS
    assert list(housekeeping.TABS) == TABS


def test_the_name_is_the_estate():
    top = _top()
    assert ">THE ESTATE<" in top
    assert "The House" not in _index() and "The House" not in _js()


def test_every_old_page_has_a_home_under_one_tab():
    rail = _rail()
    # 32 with Command (0088), Traces (0089) and the Job table (0090); 34 with Harness and
    # Workflows (0091); 35 with the Estate's Memory page beside Memory pillars (0092);
    # 36 with the Estate's Settings page (0093); 37 with the Estate log (0215)
    assert len(rail) == 37, "every rail link is read"
    homeless = sorted(view for view, tab in rail.items() if tab not in TABS)
    assert not homeless, f"rail links with no tab: {homeless}"
    for tab in TABS:
        assert tab in rail.values(), f"the {tab} tab shows no page"


def test_an_unbuilt_tab_opens_a_page_of_its_own():
    rail = _rail()
    for view, tab, label in _tab_links():
        assert rail.get(view) == tab, f"{label} opens #{view}, which sits under {rail.get(view)!r}"


def test_the_rail_shows_only_the_current_tabs_pages():
    rules = _rules().replace(" ", "")
    for tab in TABS:
        assert f'body[data-tab="{tab}"].rail>a:not([data-tab="{tab}"])' in rules, tab
    js = _js()
    assert "document.body.dataset.tab" in js and 'setAttribute("aria-current", "page")' in js
    assert 'addEventListener("hashchange"' in js


def test_the_shell_is_loaded_by_the_page():
    html = _index()
    assert html.index('href="/static/style.css"') < html.index('href="/static/design/estate.css"')
    assert html.index("/static/js/ui.js") < html.index("/static/views/estate.js") < html.index("/static/js/main.js")
    assert html.index('<header id="estate-top"') < html.index('<nav id="nav"')


# ---- the board, focus and motion --------------------------------------------

def test_the_board_is_1440_by_900_and_scales_down():
    t = _tokens()
    assert t["estate-board-w"] == "1440" and t["estate-board-h"] == "900"
    px = t["estate-px"].replace(" ", "")
    assert "100vw/var(--estate-board-w)" in px and px.startswith("max(") and "min(1px," in px
    assert t["estate-top-h"].replace(" ", "") == "calc(52*var(--estate-px))"


def test_keyboard_focus_is_visible():
    focus = re.search(r"\.est-top a:focus-visible\s*\{([^}]*)\}", _rules())
    assert focus and re.search(r"outline\s*:\s*2px solid var\(--estate-alfred\)", focus.group(1))
    assert not re.search(r"\.est-[\w-]+[^{}]*\{[^}]*outline\s*:\s*(0|none)", _rules())


def test_reduced_motion_is_respected():
    css = _css()
    reduced = css[css.index("prefers-reduced-motion"):].replace(" ", "")
    assert "transition:none" in reduced and "animation:none" in reduced and ".est-top" in reduced


# ---- no sample figures -------------------------------------------------------

SAMPLES = ("Sonnet 5.5", "Fable 5.2", "21:52", "step 3 of 5", "ready <", "building,")


def test_the_top_bar_holds_no_sample_figure():
    top = _top()
    text = re.sub(r"<[^>]+>", " ", top)
    assert not re.search(r"\d", text), f"a figure is written into the page: {text.split()}"
    assert re.search(r'id="estate-agents"[^>]*hidden[^>]*></div>', top), "the agents box starts empty and hidden"
    assert re.search(r'id="estate-clock"[^>]*></time>', top), "the clock starts empty"
    for sample in SAMPLES:
        assert sample not in top and sample not in _js(), f"the mockup's sample {sample!r} was copied"


def test_a_missing_model_or_a_failed_read_shows_nothing():
    js = _js()
    assert re.search(r"a\.model_tag \? .*est-model.* : \"\"", js), "no model tag without a recorded model"
    assert "estDrawAgents(null)" in js, "a failed read empties the box"
    assert "box.hidden = !list.length" in js
    assert '"X-Alfred-Background"' in js, "the timer's read is marked as background"


# ---- the data ---------------------------------------------------------------

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _ts(seconds_ago: int) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


def _write(home: Path, events: list[dict]) -> None:
    (home / "traces").mkdir(parents=True, exist_ok=True)
    (home / "traces" / "2026-12-10.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))


def _agents(home: Path, **kw) -> dict[str, dict]:
    return {a["agent"]: a for a in housekeeping.agents_state(home, now=NOW, **kw)["agents"]}


def test_model_tag_reads_the_id_and_invents_nothing():
    assert housekeeping.model_tag("claude-fable-5-2") == "Fable 5.2"
    assert housekeeping.model_tag("claude-sonnet-5-5-20261101") == "Sonnet 5.5"
    assert housekeeping.model_tag("claude-opus-5") == "Opus 5"
    assert housekeeping.model_tag("gpt-5.6") == "gpt-5.6"
    assert housekeeping.model_tag("qwen3:8b") == "qwen3:8b"
    assert housekeeping.model_tag("") == ""


def test_an_empty_home_shows_two_ready_agents_and_no_figure(tmp_path):
    found = housekeeping.agents_state(tmp_path, now=NOW)
    assert [(a["agent"], a["name"], a["state"]) for a in found["agents"]] == [
        ("alfred", "Alfred", "ready"), ("fox", "Fox", "ready"),
        ("oracle", "Donna", "ready"), ("gordon", "Gordon", "ready")]
    for a in found["agents"]:
        assert a["model"] is None and a["model_tag"] is None and a["job"] is None and a["step"] is None


def test_the_model_is_the_one_that_answered_not_the_one_configured(tmp_path):
    _write(tmp_path, [
        {"type": "turn_start", "turn_id": "a1", "ts": _ts(900), "model": "claude-opus-5-5"},
        # a side call on a small model is not the agent's model
        {"type": "llm", "turn_id": "a1", "ts": _ts(899), "kind": "gate", "model": "claude-haiku-5"},
        # the call was sent one size down: the llm line still names the configured model
        {"type": "fallback", "turn_id": "a1", "ts": _ts(898), "from": "claude-opus-5-5", "to": "claude-sonnet-5-5"},
        {"type": "llm", "turn_id": "a1", "ts": _ts(897), "model": "claude-opus-5-5"},
        {"type": "turn_end", "turn_id": "a1", "ts": _ts(890)},
        {"type": "turn_start", "turn_id": "f1", "ts": _ts(800), "agent": "fox", "model": "claude-opus-5-5"},
        {"type": "llm", "turn_id": "f1", "ts": _ts(790), "agent": "fox", "model": "claude-fable-5-2"},
        {"type": "turn_end", "turn_id": "f1", "ts": _ts(700)},
    ])
    agents = _agents(tmp_path)
    assert (agents["alfred"]["model"], agents["alfred"]["model_tag"]) == ("claude-sonnet-5-5", "Sonnet 5.5")
    assert (agents["fox"]["model"], agents["fox"]["model_tag"]) == ("claude-fable-5-2", "Fable 5.2")
    assert agents["alfred"]["state"] == "ready" and agents["fox"]["state"] == "ready"


def test_a_turn_that_has_not_answered_yet_claims_no_model(tmp_path):
    _write(tmp_path, [{"type": "turn_start", "turn_id": "a1", "ts": _ts(5), "model": "claude-opus-5-5"}])
    alfred = _agents(tmp_path)["alfred"]
    assert alfred["state"] == "working" and alfred["model"] is None


def test_alfred_works_while_his_turn_is_open_and_fresh(tmp_path):
    _write(tmp_path, [
        {"type": "turn_start", "turn_id": "f1", "ts": _ts(30), "agent": "fox"},
        {"type": "turn_start", "turn_id": "a1", "ts": _ts(20)},
        {"type": "llm", "turn_id": "a1", "ts": _ts(10), "model": "claude-sonnet-5-5"},
        {"type": "turn_end", "turn_id": "f1", "ts": _ts(5)},
    ])
    assert _agents(tmp_path)["alfred"]["state"] == "working", "Fox's turn ending does not close Alfred's"
    _write(tmp_path, [{"type": "turn_start", "turn_id": "a1", "ts": _ts(housekeeping.OPEN_STALE_S + 60)}])
    assert _agents(tmp_path)["alfred"]["state"] == "ready", "a turn that crashed is not a turn in progress"


def test_fox_shows_his_job_and_the_steps_it_has_taken(tmp_path):
    conn = connect(tmp_path)
    done = jobs.create(conn, "An older job")
    jobs.move(conn, done, jobs.BUILDING)
    job = jobs.create(conn, "Build the shell")
    jobs.move(conn, job, jobs.BUILDING)
    conn.execute("UPDATE jobs SET steps = 3 WHERE id = ?", (job,))
    conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (jobs.LIVE, done))
    conn.commit()
    fox = _agents(tmp_path)["fox"]
    assert (fox["state"], fox["job"], fox["step"]) == ("building", job, 3)
    conn.execute("UPDATE jobs SET status = ?, steps = 0 WHERE id = ?", (jobs.IN_REVIEW, job))
    conn.commit()
    fox = _agents(tmp_path)["fox"]
    assert (fox["state"], fox["job"], fox["step"]) == ("in review", job, None)
    conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (jobs.LIVE, job))
    conn.commit()
    conn.close()
    assert _agents(tmp_path)["fox"]["state"] == "ready"
    assert _agents(tmp_path, fox_busy=True)["fox"]["state"] == "working"


def test_a_job_board_that_cannot_be_read_does_not_fail_the_bar(tmp_path):
    (tmp_path / "state.db").write_text("this is not a database")
    assert _agents(tmp_path)["fox"]["state"] == "ready"


def test_the_tab_follows_the_page_that_is_shown():
    """main.js opens Evals for the old #observability/evals link and one
    turn's page lights Turns; the tab must agree with both, and with a page
    that changed the address without a hashchange."""
    js = _js()
    assert 'if (view === "observability" && sub === "evals") return "evals";' in js
    assert re.search(r'EST_PARENT = \{turn: "turns", ops: "observability"\}', js)
    assert "function estTick(){ estClock(); estMark(); }" in js and "setInterval(estTick, 1000)" in js
    tabs = re.search(r"\.est-tabs\s*\{([^}]*)\}", _rules()).group(1).replace(" ", "")
    assert "overflow-x:auto" in tabs and "min-width:0" in tabs, "a narrow window can still reach the last tab"


def test_the_route_answers_from_the_home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    found = dashboard.estate_data()
    assert [a["agent"] for a in found["agents"]] == ["alfred", "fox", "oracle", "gordon"]
    src = (ROOT / "estate" / "ops" / "dashboard.py").read_text()
    assert 'self.path == "/api/estate"' in src
    assert 'fetch("/api/estate"' in _js()
