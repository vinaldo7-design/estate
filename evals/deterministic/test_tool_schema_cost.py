"""DETERMINISTIC EVAL: what each tool costs in the prompt, and a cap on descriptions (decision 0015).

Every tool's name, description and schema is sent on every model call of a
turn. The Tools page shows each tool's schema size in tokens and its
description length (`Tool.cost()`), and no built-in tool's description may
pass `registry.DESCRIPTION_MAX` characters.
"""

import json
from pathlib import Path

from estate.ops.manifest import estimate
from estate.tools import registry
from evals.helpers import ScriptedClient, make_alfred

ROOT = Path(__file__).resolve().parents[2]


def _every_tool(tmp_path):
    home = tmp_path / "home"
    home.mkdir(parents=True)
    (home / "gmail-token.json").write_text("{}", encoding="utf-8")   # registers the Gmail tools
    agent = make_alfred(home, client=ScriptedClient([]), experimental=True, gh_tool=True)
    tools = list(agent.tools._tools.values())
    agent.close()
    return tools


def test_no_description_passes_the_cap(tmp_path):
    tools = _every_tool(tmp_path)
    assert len(tools) >= 12
    long = {t.name: len(t.description) for t in tools if len(t.description) > registry.DESCRIPTION_MAX}
    longest = max(tools, key=lambda t: len(t.description))
    assert not long, (f"descriptions over {registry.DESCRIPTION_MAX} characters: {long}; "
                      f"longest {longest.name} at {len(longest.description)}")


def test_cost_is_the_schema_in_tokens_and_the_description_length(tmp_path):
    for tool in _every_tool(tmp_path):
        cost = tool.cost()
        assert cost == {"schema_tokens": estimate(json.dumps(tool.to_api(), sort_keys=True)),
                        "description_chars": len(tool.description)}


def test_the_tools_page_shows_the_cost():
    dash = (ROOT / "estate/ops/dashboard.py").read_text(encoding="utf-8")
    views = (ROOT / "estate/ops/static/js/views.js").read_text(encoding="utf-8")
    assert "**t.cost()" in dash
    assert "c.schema_tokens" in views and "c.description_chars" in views
