"""The owner reads Fox's merge cards in plain words (2026-12-12).

He does not read PR or job numbers. A card says what the change does for him,
what approving does, and how its checks went; the PR number is a small link
beside it. Cards for changes he already merged on GitHub close themselves.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from estate.ops import command
from estate.runtime import approvals, ship

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"


def test_a_merge_card_says_what_it_does_without_numbers_or_json():
    args = {"pr": 121, "job": 25, "title": "Fix reference clip playback",
            "plain": "Donna and Gordon answer calls in their own voices.",
            "tests": {"passed": 4592, "failed": 0, "skipped": 238}, "review": "pending",
            "head": "7805d5be", "url": "https://github.com/o/r/pull/121"}
    line = approvals.merge_sentence(args)
    assert line == ("Fox wants to put this live: Donna and Gordon answer calls in their own "
                    "voices. If you approve, it goes into the Estate and the dashboard restarts. "
                    "All checks pass. Not reviewed yet.")
    assert "121" not in line and "25" not in line and "{" not in line
    assert approvals.summary("merge_pr", args).startswith("Fox wants to put this live: Donna")


def test_failing_checks_and_a_block_are_said_plainly():
    line = approvals.merge_sentence({"title": "Fix it", "tests": {"passed": 9, "failed": 1},
                                     "gate": "block", "notes": "Done means line 2 failed"})
    assert "1 check failing." in line and "Gordon stopped it: Done means line 2 failed." in line
    assert approvals.merge_sentence({}) == ("Fox wants to put a change live. If you approve, it goes "
                                            "into the Estate and the dashboard restarts. Not reviewed yet.")


def test_an_old_card_is_read_back_in_plain_words(tmp_path):
    store = approvals.Store(tmp_path)
    rid = store.queue("merge_pr", {"pr": 9, "title": "Fix it"})
    with store._connect() as conn:
        conn.execute("UPDATE requests SET summary = ? WHERE id = ?", ('merge_pr {"head": "ab', rid))
    assert store.get(rid)["summary"].startswith("Fox wants to put this live: Fix it.")
    assert approvals.listing(tmp_path)["requests"][0]["summary"].startswith("Fox wants")
    assert command.waiting_list(tmp_path, {})[0]["summary"].startswith("Fox wants")


def _git(repo, *argv):
    subprocess.run(["git", *argv], cwd=repo, check=True, capture_output=True)


def test_cards_for_changes_already_merged_close_themselves(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    _git(live, "init", "-q")
    _git(live, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
         "-m", "Merge pull request #121 from o/branch")
    store = approvals.Store(tmp_path)
    merged = store.queue(ship.MERGE_TOOL, {"pr": 121, "title": "Done"})
    waiting = store.queue(ship.MERGE_TOOL, {"pr": 999, "title": "Still waiting"})
    assert ship.close_merged_cards(tmp_path, live) == [merged]
    assert store.get(merged)["status"] == "declined"
    assert store.get(waiting)["status"] == approvals.PENDING
    assert ship.close_merged_cards(tmp_path / "nowhere", live) == []


def test_fox_must_write_the_plain_sentence():
    reg = ship.tools(ROOT, ROOT)
    schema = reg.get("ship_open_pr").input_schema
    assert "plain" in schema["required"]


def test_the_pr_number_is_a_small_link_on_desktop_and_phone():
    assert "apPrLink(r)" in (STATIC / "views" / "approvals.js").read_text()
    phone = (STATIC / "phone" / "phone.js").read_text()
    assert phone.count("${phPrLink(r)}") == 2
