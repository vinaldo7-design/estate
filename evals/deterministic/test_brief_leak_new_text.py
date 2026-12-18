"""DETERMINISTIC EVAL: the leak check counts only a branch's new text (decision 0274).

Offline: no model, no network, no git. The branch's `git log -p` is passed in
as a plain string and the quoted runs are patched in.

Pinned here:
  - a quoted run on a removed line or a context line passes: it is the trunk's text
  - a quoted run on an added line, or in a commit message, is refused
  - a quoted run both added and removed in the diff passes
  - a PR's title and summary are still checked whole
"""
from __future__ import annotations

import pytest

from estate.runtime import brief, quotes

QUOTE = "please make the morning greeting say good evening after six tonight"
OWN = "the greeting follows the hour"


@pytest.fixture
def gate(tmp_path, monkeypatch):
    monkeypatch.setattr(brief.quotes, "sources", lambda home: frozenset(quotes.runs(QUOTE)))

    def run(log, extra=""):
        return brief.leak(tmp_path, tmp_path, extra=extra, changes=lambda repo: log)
    return run


def _log(message, *hunk):
    return "\n".join([
        "commit 1a2b3c", "Author: Fox <fox@example.invalid>", "Date:   today", "",
        f"    {message}", "",
        "diff --git a/docs/x.md b/docs/x.md", "index 111..222 100644",
        "--- a/docs/x.md", "+++ b/docs/x.md", "@@ -1,3 +1,3 @@", *hunk, ""])


def test_a_quoted_run_on_a_removed_line_passes(gate):
    assert gate(_log(OWN, f"-{QUOTE}", f"+{OWN}")) is None


def test_a_quoted_run_on_a_context_line_passes(gate):
    assert gate(_log(OWN, f" {QUOTE}", f"+{OWN}")) is None


def test_a_quoted_run_on_an_added_line_is_refused(gate):
    assert gate(_log(OWN, f" {OWN}", f"+{QUOTE}")) == brief.LEAK


def test_a_quoted_run_in_a_commit_message_is_refused(gate):
    assert gate(_log(f"He wrote: {QUOTE}", f"+{OWN}")) == brief.LEAK


def test_a_quoted_run_both_added_and_removed_passes(gate):
    assert gate(_log(OWN, f"-  {QUOTE}", f"+    {QUOTE}")) is None


def test_a_removed_line_that_starts_with_dashes_is_old(gate):
    """A removed "-- comment" or "--- rule" shows as "---" in the diff."""
    assert gate(_log(OWN, f"--- {QUOTE}", f"+{OWN}")) is None


def test_a_second_commit_resets_the_hunk(gate):
    """A commit message after a diff is new text again, not context."""
    log = _log(OWN, f" {OWN}") + "commit 4d5e6f\n\n    " + QUOTE + "\n"
    assert gate(log) == brief.LEAK


def test_the_pr_title_and_summary_are_still_checked_whole(gate):
    assert gate(_log(OWN, f"-{QUOTE}"), extra=f"Summary: {QUOTE}") == brief.LEAK


def test_split_log_strips_the_marker():
    new, old = brief.split_log(_log("msg", " kept", "-gone", "+added"))
    assert new.splitlines() == ["    msg", "added"]
    assert old.splitlines() == ["kept", "gone"]


def test_split_log_keeps_header_lines_out_of_both():
    """new is the commit messages and added lines only: no commit, Author,
    Date, diff, index, ---, +++ or "\\ No newline" line."""
    new, old = brief.split_log(_log("msg", "+added", "\\ No newline at end of file"))
    for header in ("commit ", "Author:", "Date:", "diff --git", "index ",
                   "--- a/", "+++ b/", "\\ No newline"):
        assert header not in new and header not in old
