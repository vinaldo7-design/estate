"""The Precinct's command centre (decision 0207): Gordon's workbench, read
from his record. Offline and 0/1.

1. with no record every tab is not recorded, and nothing is created
2. a review's case carries its Done-means lines, how each was decided, the flags and receipts
3. the charge sheet holds only fails and can't tells, worst first; can't tell is never a pass
4. a shipped merge card the gate blocked is an overrule, and the verdict is kept
5. a case is picked by ?case=<check>:<subject>
6. the bench's files: no colour literal, no blue, no em-dash, text escaped, verdicts by shape
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from estate.ops import centre_precinct as cp
from estate.runtime import approvals
from estate.runtime.gordon import store

VIEWS = Path(cp.__file__).parent / "static" / "views"
JS = (VIEWS / "centre-precinct.js").read_text(encoding="utf-8")
CSS = (VIEWS / "centre-precinct.css").read_text(encoding="utf-8")


def _rec(home, check, subject, verdict, item, reason="Why.", by_code=True, evidence=()):
    store.record(home, check, subject, verdict, item=item, reason=reason, deterministic=by_code,
                 evidence=list(evidence))


def _review(home, pr=32, overall="fail"):
    _rec(home, "review", f"PR {pr}", "pass", "done 1", "test_brief_retry passed.")
    _rec(home, "review", f"PR {pr}", "pass", "done 2", "fetch.py:41 untouched.", by_code=False)
    _rec(home, "review", f"PR {pr}", "fail", "flag tests", "1 item(s)", evidence=["tests/t.py:30 skip added"])
    _rec(home, "review", f"PR {pr}", overall, "overall", "flags raised: tests.")


def test_with_no_record_every_tab_is_not_recorded_and_nothing_is_created(tmp_path):
    d = cp.build(tmp_path)
    assert d["recorded"] is False and d["line"] is None
    assert all(d[k] is None for k in ("case", "charges", "drills", "ladder"))
    assert [t["count"] for t in d["tabs"]] == [None] * 4
    assert list(tmp_path.iterdir()) == []


def test_a_review_case_carries_its_lines_flags_and_receipts(tmp_path):
    _review(tmp_path)
    c = cp.build(tmp_path, {"case": "review:PR 32"})["case"]
    assert c["verdict"] == "fail" and c["label"] == "Review" and c["subject"] == "PR 32"
    assert [(x["item"], x["by"]) for x in c["lines"]] == [("done 1", "code"), ("done 2", "judge")]
    assert c["flags"][0]["evidence"] == ["tests/t.py:30 skip added"]
    assert [r["item"] for r in c["receipts"]] == ["done 1", "done 2", "flag tests", "overall"]
    assert c["overrule"] is None


def test_a_newer_review_replaces_the_older_lines(tmp_path):
    _review(tmp_path)
    _rec(tmp_path, "review", "PR 32", "pass", "done 1")
    _rec(tmp_path, "review", "PR 32", "pass", "overall")
    c = cp.build(tmp_path, {"case": "review:PR 32"})["case"]
    assert c["verdict"] == "pass" and c["flags"] == [] and len(c["receipts"]) == 2


def test_the_charge_sheet_is_fails_then_cant_tells_and_never_a_pass(tmp_path):
    _rec(tmp_path, "estate", "code", "cannot_tell", "big files")
    _review(tmp_path)
    _rec(tmp_path, "claim", "t-7731", "pass", "saved")
    d = cp.build(tmp_path)
    assert [(c["subject"], c["verdict"]) for c in d["charges"]] == [("PR 32", "fail"), ("code", "cannot_tell")]
    assert d["case"]["subject"] == "PR 32"            # the worst open charge opens first
    assert d["line"].endswith("2 open on the sheet.")


def test_a_shipped_card_the_gate_blocked_is_an_overrule_and_the_verdict_stays(tmp_path):
    _review(tmp_path)
    s = approvals.Store(tmp_path)
    rid = s.queue("merge_pr", {"pr": 32, "gate": "block", "title": "t"}, said="Merge PR 32")
    import sqlite3  # noqa: PLC0415
    with sqlite3.connect(tmp_path / "approvals.db") as conn:
        conn.execute("UPDATE requests SET status = 'done' WHERE id = ?", (rid,))
    d = cp.build(tmp_path)
    assert d["case"]["verdict"] == "fail"
    assert d["case"]["overrule"]["card"] == rid and d["case"]["overrule"]["words"] is None
    with sqlite3.connect(tmp_path / "approvals.db") as conn:
        conn.execute("UPDATE requests SET reason = 'flaky all week' WHERE id = ?", (rid,))
    assert cp.build(tmp_path)["case"]["overrule"]["words"] == "flaky all week"
    assert d["charges"][0]["overruled"] is True


def test_a_case_is_picked_by_its_key(tmp_path):
    _review(tmp_path)
    _rec(tmp_path, "claim", "t-7731", "fail", "saved", "No memory write.")
    d = cp.build(tmp_path, {"case": "claim:t-7731"})
    assert d["case"]["key"] == "claim:t-7731" and d["case"]["lines"][0]["reason"] == "No memory write."
    assert {c["key"] for c in d["cases"]} == {"claim:t-7731", "review:PR 32"}
    json.dumps(d)


def test_the_files_hold_no_colour_literal_no_blue_and_no_em_dash():
    for text in (JS, CSS):
        assert "—" not in text
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", CSS)
    assert "blue" not in re.sub(r"/\*.*?\*/", "", CSS, flags=re.DOTALL) and "--room-precinct-" in CSS
    assert all(name.startswith(("cpr", "CPR")) for name in re.findall(r"^(?:function|const|let) (\w+)", JS, re.MULTILINE))


def test_the_bench_escapes_what_it_shows_and_tells_verdicts_by_shape():
    assert "idpGlyph(v)" in JS
    for field in ("c.subject", "r.reason", "l.item", "x.subject", "r.name", "c.case"):
        assert field not in re.sub(r"(?:esc|cprText)\(" + re.escape(field) + r"\)", "", JS) or field == "r.reason"
    assert "set(\"bench\", cprBench(d))" in JS and "ctrRoom(\"precinct\"" in JS and 'callCover: "chat"' in JS
