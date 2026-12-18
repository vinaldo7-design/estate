"""DETERMINISTIC EVAL: a traced tool call's `ok` tells the truth for Claude Code's own tools.

On 2026-12-10 and 11 about 190 calls by Fox and his workers failed in Claude
Code's own words ("Exit code 2", "File does not exist", "Bash refused: ...")
and were traced as ok, so the dashboard and the router's failed-tools signal
never saw them. Five Read and Grep calls that returned a line of code holding
the word "failed" were traced as failures.
"""
from __future__ import annotations

import pytest

from estate.ops.observability import describe, outcome


@pytest.mark.parametrize("output", [
    "Exit code 2\n.venv/bin/python scripts/eval_changed.py\n1 failed, 80 passed",
    "Exit code 127\n(eval):1: command not found: pytest",
    "<tool_use_error>No changes to make: old_string and new_string are exactly the same.</tool_use_error>",
    "File does not exist. Note: your current working directory is /tmp/slice.",
    "Path does not exist: /tmp/slice/alfred/chat",
    "Bash refused: run one command at a time, with no pipes, chaining or redirects.",
    "Edit refused: AGENTS.md is protected in workshop mode.",
])
def test_claude_codes_own_failure_lines_fail(output):
    ok, error = outcome(output, "Bash")
    assert ok is False and error


@pytest.mark.parametrize("tool,output", [
    ("Read", "155\t    found = dict.fromkeys(('passed', 'failed', 'skipped'), 0)"),
    ("Grep", "80:def settled_line(verb: str, count: int, failed: int = 0) -> str:"),
    ("Grep", "docs/commands.md:79:| `make gate` | no case that passed may fail now, failed ones"),
    ("WebSearch", "Web search results for query: \"why the deploy failed\""),
])
def test_content_that_says_failed_is_not_a_failure(tool, output):
    assert outcome(output, tool) == (True, None)


def test_a_content_tool_that_failed_still_fails():
    out = "Search failed — ripgrep rejected the pattern: rg: the literal \"\\n\" is not allowed"
    assert outcome(out, "Grep")[0] is False
    assert outcome("File does not exist.", "Read")[0] is False


def test_ordinary_outputs_keep_their_old_reading():
    assert outcome("Exit code 0\nall good", "Bash") == (True, None)
    assert outcome("All checks passed!", "Bash") == (True, None)
    assert outcome("the request failed: 502", "search_web")[0] is False
    assert outcome("Error: no such calendar", "calendar")[0] is False
    assert outcome("3 passed in 0.03s", "Bash") == (True, None)


def test_describe_reads_the_tool_name():
    line = "12:    if failed:"
    assert describe({"tool": "Grep", "args": {}, "output": line})["ok"] is True
    assert describe({"tool": "Bash", "args": {}, "output": "Exit code 1\nboom"})["ok"] is False
