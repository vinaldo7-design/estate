"""DETERMINISTIC EVAL: every tool error tells the model what to do next (decision 0015).

Each case drives one tool into one of its error paths, through the registry
the loop uses, and holds the answer to `estate.tools.errors.says_next`. The
guards' refusal texts are held to it too. A failure names the case and the
text, so the fix is to reword that string.
"""

import pytest

from estate.memory.reports import REFUSAL as REPORT_REFUSAL
from estate.runtime import approvals, ladder, loop_guard, secrets_guard
from estate.runtime.charter_guard import REFUSAL as CHARTER_REFUSAL
from estate.tools import gmail, imessage, results, whatsapp
from estate.tools.errors import says_next
from estate.tools.registry import Tool, ToolRegistry
from evals.helpers import ScriptedClient, make_alfred


class _Broken:
    """A Gmail service whose every call raises."""

    def users(self):
        raise RuntimeError("boom")


def _registry_cases():
    reg = ToolRegistry()

    def explode(**_):
        raise ValueError("bad value")
    reg.register(Tool("explode", "d", {"type": "object", "properties": {}}, explode))
    return {
        "unknown tool": reg.execute("no_such_tool", {}),
        "tool raised": reg.execute("explode", {}),
    }


@pytest.fixture
def outputs(tmp_path, monkeypatch):
    home = tmp_path / "home"
    agent = make_alfred(home, client=ScriptedClient([]))
    run = agent.tools.execute
    (home / "SOUL.md").write_text("x" * 9000, encoding="utf-8")
    run("create_skill", {"name": "weekly-review", "description": "Weekly review of the week's plans",
                         "body": "1. Read the calendar."})
    from estate.tools import search

    monkeypatch.setattr(search, "route", lambda *a, **k: (None, [], [
        {"backend": "tavily", "status": "error", "reason": "HTTPError: 500"},
        {"backend": "duckduckgo", "status": "empty", "reason": "no results"}]))
    out = {
        **_registry_cases(),
        "create_event without title": run("create_event", {"start": "2026-12-09T09:00"}),
        "update an episode": run("manage_memory", {"action": "update", "kind": "episode", "id": 1}),
        "update a missing fact": run("manage_memory", {"action": "update", "id": 999, "content": "x"}),
        "delete a missing fact": run("manage_memory", {"action": "delete", "id": 999}),
        "delete a missing episode": run("manage_memory", {"action": "delete", "kind": "episode", "id": 999}),
        "unknown memory action": run("manage_memory", {"action": "rename"}),
        "empty soul rule": run("update_soul", {"rule": "  "}),
        "soul at its limit": run("update_soul", {"rule": "be brief"}),
        "bad skill name": run("create_skill", {"name": "Bad Name!", "description": "d", "body": "b"}),
        "skill exists": run("create_skill", {"name": "weekly-review", "description": "Weekly review again",
                                             "body": "b"}),
        "skill invalid": run("create_skill", {"name": "tiny", "description": "", "body": "b"}),
        "web search failed": run("search_web", {"query": "x", "kind": "general"}),
        "bad result id": results.read(home, "../etc"),
        "missing result": results.read(home, "r-1"),
        "read_mail without id": gmail.read_mail(home, ""),
        "list_mail service error": gmail.list_mail(home, service=_Broken()),
        "read_mail service error": gmail.read_mail(home, "m1", service=_Broken()),
        "gmail not connected": gmail.list_mail(home),
        # decision 0059: conftest points imessage.DB at a missing file
        "messages not readable": imessage.list_imessages(),
        "read_imessages without id": imessage.read_imessages(""),
        "draft_imessage bad handle": imessage.draft_imessage("mum", "hi", opener=print),
        "draft_imessage no body": imessage.draft_imessage("+447700900123", " ", opener=print),
        # decision 0060: conftest points whatsapp.DB at a missing file
        "whatsapp not readable": whatsapp.list_whatsapp(),
        "read_whatsapp without id": whatsapp.read_whatsapp(""),
        "draft_whatsapp bad number": whatsapp.draft_whatsapp("mum", "hi", opener=print),
        "draft_whatsapp no body": whatsapp.draft_whatsapp("+447700900123", " ", opener=print),
    }
    agent.close()
    return out


CONSTANTS = {
    "approval queued": approvals.QUEUED,
    "rule denied": approvals.DENIED,
    "ladder off": ladder.OFF_TEXT,
    "ladder read": ladder.READ_TEXT,
    "ladder draft": ladder.DRAFT_TEXT,
    "loop guard refusal": loop_guard.REFUSAL,
    "loop guard repeat": loop_guard.REPEAT_NOTE,
    "secrets guard": secrets_guard.REFUSAL,
    "charter guard": CHARTER_REFUSAL,
    "report refusal": REPORT_REFUSAL,
}


def test_every_tool_error_says_what_to_do_next(outputs):
    failing = {name: text for name, text in outputs.items() if not says_next(text)}
    assert not failing, (f"{len(failing)} of {len(outputs)} errors do not say what to do next: "
                         + "; ".join(f"{k}: {v!r}" for k, v in failing.items()))


def test_every_guard_refusal_says_what_to_do_next():
    failing = {k: v for k, v in CONSTANTS.items() if not says_next(v)}
    assert not failing, f"refusals without a next step: {failing}"


def test_the_lint_rejects_a_bare_error():
    assert not says_next("No fact with id 7.")
    assert not says_next("Error: unknown tool 'x'")
    assert says_next("No fact with id 7. Search first (action search) for the id, then call it again.")
