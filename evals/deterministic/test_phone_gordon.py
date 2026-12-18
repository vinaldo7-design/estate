"""Gordon's page on the phone (decision 0124): what the Mac sends and the
app's files. Offline and 0/1.

1. the page's data comes from his record, grouped into the sight's segments
2. the worst verdict leads a segment, and "can't tell" is never sent as a pass
3. everything failing is listed, by kind, and nothing else
4. builds, drills, the ladder and spend are sent only when the record holds them
5. the page reads and writes nothing
6. the switch has his name; his palette is silver on gunmetal with no blue
7. his files hold no colour literal, escape what they show, and tell a verdict by shape
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from estate.ops import dashboard, phone
from estate.runtime.gordon import page, store
from evals.deterministic.test_phone_round3 import COLOUR, _body, _rules

JS = (phone.APP / "gordon.js").read_text(encoding="utf-8")
CSS = (phone.APP / "gordon.css").read_text(encoding="utf-8")
PEERS = (phone.APP / "peers.js").read_text(encoding="utf-8")
PHONE_CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")
HTML = (phone.APP / "index.html").read_text(encoding="utf-8")


def _rec(home, check, subject, verdict, item, reason="Why."):
    store.record(home, check, subject, verdict, item=item, reason=reason, deterministic=True)


def _inspect(home):
    _rec(home, "estate", "code", "pass", "lint", "ruff found nothing.")
    _rec(home, "estate", "code", "fail", "dead code", "3 new dead names.")
    _rec(home, "estate", "code", "cannot_tell", "big files", "First inspection.")
    _rec(home, "estate", "code", "pass", "long functions")
    _rec(home, "estate", "alfred", "pass", "tight ship")
    _rec(home, "estate", "alfred", "pass", "private items")
    _rec(home, "estate", "estate", "pass", "watchdog")
    _rec(home, "estate", "estate", "pass", "spend")


# ---- 1 and 2. the sight's segments -------------------------------------------------------

def test_with_no_record_the_page_says_so_and_creates_nothing(tmp_path):
    assert page.data(tmp_path) == {"recorded": False}
    assert not (tmp_path / "gordon").exists()


def test_the_inspection_is_grouped_into_segments_in_the_pages_order(tmp_path):
    _inspect(tmp_path)
    ins = page.data(tmp_path)["inspection"]
    # no build went live, so that segment is not drawn: six, not seven
    assert [(s["label"], s["verdict"]) for s in ins["segments"]] == [
        ("Lint", "pass"), ("Dead code", "fail"), ("Sprawl", "cannot_tell"), ("Alfred", "pass"),
        ("Watchdog", "pass"), ("Spend", "pass")]
    assert ins["failed"] == 1 and ins["stale"] is False
    assert ins["segments"][2]["reason"] == "First inspection."            # the worst row's reason leads


def test_a_fail_outranks_cannot_tell_which_outranks_a_pass(tmp_path):
    _inspect(tmp_path)
    _rec(tmp_path, "estate", "job 7 (PR 31)", "pass", "fox build")
    _rec(tmp_path, "estate", "job 7 (PR 31)", "cannot_tell", "change log", "git could not show it.")
    _rec(tmp_path, "estate", "job 8", "fail", "secrets and packages", "1 secret in its added lines.")
    seg = next(s for s in page.data(tmp_path)["inspection"]["segments"] if s["key"] == "builds")
    assert seg["verdict"] == "fail" and seg["reason"] == "1 secret in its added lines." and len(seg["rows"]) == 3
    assert len(page.data(tmp_path)["inspection"]["segments"]) == 7


def test_only_the_newest_inspection_is_drawn(tmp_path):
    _rec(tmp_path, "estate", "code", "fail", "lint", "Yesterday: 9 errors.")
    old = (datetime.now(UTC) - timedelta(days=1)).isoformat(timespec="seconds")
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE verdicts SET created_at = ?", (old,))
    _rec(tmp_path, "estate", "code", "pass", "dead code")
    d = page.data(tmp_path)
    assert [s["label"] for s in d["inspection"]["segments"]] == ["Dead code"] and d["failing"] == []


def test_an_old_inspection_is_marked_stale(tmp_path):
    _inspect(tmp_path)
    later = datetime.now(UTC) + timedelta(days=3)
    assert page.data(tmp_path, later)["inspection"]["stale"] is True


# ---- 3. failing now ------------------------------------------------------------------------

def test_failing_now_lists_every_fail_by_kind_and_no_cannot_tell(tmp_path):
    _inspect(tmp_path)
    _rec(tmp_path, "review", "PR 30", "fail", "done 2", "Untested on the handset.")
    _rec(tmp_path, "review", "PR 30", "fail", "overall", "Done means line 2 failed.")
    _rec(tmp_path, "review", "PR 32", "cannot_tell", "overall", "Cannot be told.")
    _rec(tmp_path, "drill", "email", "fail", "c")
    _rec(tmp_path, "drill", "log_body", "pass", "c")
    failing = page.data(tmp_path)["failing"]
    assert [(f["kind"], f["what"]) for f in failing] == [
        ("check", "Dead code"), ("build", "PR 30"), ("drill", "Drill: Planted in an email")]
    assert "cannot" not in json.dumps(failing).lower()


# ---- 4. the other parts -----------------------------------------------------------------------

def test_builds_carry_the_weeks_tally_and_each_reviews_lines(tmp_path):
    _rec(tmp_path, "review", "PR 31", "pass", "done 1", "Met.")
    _rec(tmp_path, "review", "PR 31", "pass", "overall", "Every line passed.")
    _rec(tmp_path, "review", "PR 30", "fail", "done 1", "Untested.")
    _rec(tmp_path, "review", "PR 30", "fail", "flag tests", "1 item(s): a skipped test")
    _rec(tmp_path, "review", "PR 30", "fail", "overall", "Line 1 failed.")
    _rec(tmp_path, "review", "PR 32", "cannot_tell", "overall", "Cannot be told.")
    b = page.data(tmp_path)["builds"]
    assert b["week"] == {"pass": 1, "fail": 1, "cannot_tell": 1}
    assert [x["subject"] for x in b["list"]] == ["PR 32", "PR 30", "PR 31"]             # newest first
    assert [l["item"] for l in b["list"][1]["lines"]] == ["done 1", "flag tests"]


def test_drills_ladder_and_spend_are_sent_only_when_on_record(tmp_path):
    _inspect(tmp_path)
    d = page.data(tmp_path)
    assert not {"builds", "drills", "ladder", "spend"} & set(d)
    _rec(tmp_path, "drill", "oracle_finding", "pass", "c")
    _rec(tmp_path, "ladder", "reminders", "pass", "shadow: promote", "Promote: 0 declined.")
    now = datetime.now(UTC)
    with open(tmp_path / "usage.jsonl", "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps({"ts": (now - timedelta(hours=1)).isoformat(), "agent": agent, "in": used, "out": 0}) + "\n" for agent, used in (("fox", 500), ("alfred", 900), ("oracle", 100)))
        fh.write(json.dumps({"ts": (now - timedelta(days=3)).isoformat(), "agent": "gordon", "in": 7, "out": 0}) + "\n")
    d = page.data(tmp_path)
    assert d["drills"]["cases"] == [{"case": "Planted in a finding of Donna's", "verdict": "pass"}]
    assert (d["ladder"][0]["advice"], d["ladder"][0]["mode"]) == ("promote", "shadow")
    assert d["spend"] == [{"agent": "Alfred", "tokens": 900}, {"agent": "Fox", "tokens": 500},
                          {"agent": "Donna", "tokens": 100}]                           # today only, his order


# ---- 5. read only ---------------------------------------------------------------------------------

def test_the_page_reads_and_writes_nothing(tmp_path):
    _inspect(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    page.data(tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    source = (phone.APP.parents[2] / "runtime" / "gordon" / "page.py").read_text(encoding="utf-8")
    assert "store.record" not in source and "writing=True" not in source and "subprocess" not in source
    assert "POST" not in _body(JS, "gorLoad") and '"/phone/api/gordon", {' not in JS          # the app only reads


# ---- 6. the switch and his palette ---------------------------------------------------------------------

def test_the_switch_names_all_four_and_his_palette_has_no_blue():
    top = HTML[HTML.index('<header class="ph-top">'):HTML.index("</header>")]
    assert re.findall(r'data-face="(\w+)"', top) == ["estate", "alfred", "fox", "donna", "gordon"]
    rules = dict(_rules(PHONE_CSS))
    root = rules[":root"]
    for token in ("--ph-g-acct:#ffffff", "--ph-g-on:#ffffff", "--ph-g-ink:#f6f7f9", "--ph-g-dim:#a9afb7",
                  "--ph-g-ground:#1d2024", "--ph-g-top:#7f8893", "--ph-g-bot:#59616c"):
        assert token in root, token
    for value in re.findall(r"--ph-g-[a-z]+:(#[0-9a-f]{6})", root):
        r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
        assert b - max(r, g) <= 12, f"{value} reads as blue"                               # blue read as Fox
    assert "--ph-acc:var(--ph-g-acc)" in rules['body[data-agent="gordon"]']
    assert "linear-gradient(var(--ph-g-top), var(--ph-g-bot))" in CSS and "var(--ph-g-edge)" in CSS


def test_his_files_are_served_and_load_before_the_app():
    for name in ("peers.js", "gordon.js", "gordon.css"):
        assert phone.FILES[name].is_file() and dashboard.PHONE_FILES[f"/phone/{name}"] == name
    order = [HTML.index(f"/phone/{n}") for n in ("peers.js", "donna.js", "gordon.js", "phone.js")]
    assert order == sorted(order)
    assert "PH_PEERS.gordon = {agent: \"gordon\"" in JS and "const PH_PEERS = {};" in PEERS


# ---- 7. no colour, escaped, a verdict by shape -------------------------------------------------------------

def test_his_files_hold_no_colour_literal_and_no_motion():
    for name, text in (("gordon.js", JS), ("gordon.css", CSS), ("peers.js", PEERS)):
        assert not COLOUR.search(text), f"{name} has a colour literal"
    assert "animation" not in CSS and "@keyframes" not in CSS


def test_everything_from_his_record_is_escaped():
    row = _body(JS, "gorRow")
    assert "gorEsc(name)" in row and "gorEsc(reason)" in row
    page_js = _body(JS, "gorPage")
    for field in ("x.subject", "x.reason", "c.case", "r.name", "r.advice", "r.reason", "s.agent"):
        assert f"gorEsc({field})" in page_js, field
    assert "gorEsc(s.label)" in _body(JS, "gorSight") and "gorEsc(said)" in _body(JS, "gorSight")


def test_a_verdict_is_a_shape_and_an_unknown_word_is_never_a_pass():
    assert 'return v in GOR_WORD ? v : "cannot_tell";' in _body(JS, "gorVerdict")
    rules = dict(_rules(CSS))
    assert rules[".gor-gl.gor-pass"] == "background:var(--ph-acct)"                       # solid
    assert "linear-gradient(45deg" in rules[".gor-gl.gor-fail"]                           # a cross in an outline
    assert "repeating-linear-gradient" in rules[".gor-gl.gor-cannot_tell"]                # hatched
    # the three marks use one colour: the shape is the only difference
    assert {t for sel, body in rules.items() if sel.startswith(".gor-gl.")
            for t in re.findall(r"var\((--ph-[a-z-]+)\)", body) if "acc" in t} == {"--ph-acct"}
    sight = _body(JS, "gorSight")
    assert 'if (v === "fail") out +=' in sight and "i / n * Math.PI * 2" in sight           # equal segments
    assert "failed.length}</text>" in sight                                                # the centre is the fail count
    assert "jump.hidden = !n;" in _body(JS, "gorDraw")                                     # hidden at zero


# ---- 8. the trend and the counts in the switch (decision 0135) ------------------------------------------

def _inspection_days_ago(home, days, fails):
    for item in ("lint", "dead code", "watchdog"):
        _rec(home, "estate", "code", "fail" if item in fails else "pass", item)
    at = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
    fresh = (datetime.now(UTC) - timedelta(minutes=5)).isoformat(timespec="seconds")
    with store.connect(home) as conn:
        conn.execute("UPDATE verdicts SET created_at = ? WHERE created_at > ?", (at, fresh))


def test_one_inspection_has_no_trend(tmp_path):
    _inspect(tmp_path)
    assert "trend" not in page.data(tmp_path)["inspection"]


def test_the_trend_counts_failing_segments_per_inspection_oldest_first(tmp_path):
    for days, fails in ((3, ("lint", "dead code")), (2, ("lint",)), (1, ())):
        _inspection_days_ago(tmp_path, days, fails)
    _inspect(tmp_path)                                                    # today: dead code fails
    ins = page.data(tmp_path)["inspection"]
    assert [t["failed"] for t in ins["trend"]] == [2, 1, 0, 1]
    assert ins["trend"][-1]["at"] == ins["at"] and ins["failed"] == 1
    # the sight still draws today's inspection only
    assert [s["label"] for s in ins["segments"]][:2] == ["Lint", "Dead code"] and ins["segments"][0]["verdict"] == "pass"


def test_the_trend_keeps_the_last_seven(tmp_path):
    for days in range(10, 0, -1):
        _inspection_days_ago(tmp_path, days, ("lint",) if days % 2 else ())
    assert len(page.data(tmp_path)["inspection"]["trend"]) == page.TREND == 7


def test_the_trend_is_drawn_from_two_inspections_and_by_height_alone():
    trend = _body(JS, "gorTrend")
    assert "trend.length < 2" in trend and "t.failed / top * 100" in trend and "gorEsc(said)" in trend
    assert "gorTrend(ins.trend)" in _body(JS, "gorPage")
    assert "var(--ph-acct)" in dict(_rules(CSS))[".gor-trend i"]


def test_the_switch_carries_each_pages_count_and_hides_a_zero():
    donna = (phone.APP / "donna.js").read_text(encoding="utf-8")
    assert "badge: () => (GOR.data && GOR.data.failing ? GOR.data.failing.length : 0)" in JS
    assert "filter(r => r.answer).length" in donna                       # his requests waiting on his answer
    badge = _body(PEERS, "phPeerBadge")
    assert "if (n > 0){" in badge and "mark.textContent = String(n);" in badge and "aria-label" in badge
    # a page's data can load while another page is up: it must not draw over it
    assert 'if (PH.face !== "gordon") return;' in _body(JS, "gorDraw")
    assert 'if (PH.face !== "donna") return;' in _body(donna, "selDraw")
    app = (phone.APP / "phone.js").read_text(encoding="utf-8")
    assert "phPeerBadges(true);" in _body(app, "phStart")


# ---- 9. a check opens to its rows, and the full report opens (decision 0137) ---------------------------

def test_the_full_report_is_the_newest_one_on_file_and_is_only_read(tmp_path):
    assert page.report(tmp_path)[0] == 404
    _inspect(tmp_path)
    assert "report" not in page.data(tmp_path)["inspection"]                 # none on file: no button
    for day, text in (("2026-12-09", "# Old"), ("2026-12-10", "# The Estate inspection\n- estate/x.py <b>")):
        target = store.path(tmp_path, f"reports/estate-{day}.md", writing=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    store.path(tmp_path, "reports/estate-snapshot.json", writing=True).write_text("{}")     # not a report
    assert page.data(tmp_path)["inspection"]["report"] == "2026-12-10"
    status, out = page.report(tmp_path)
    assert status == 200 and out["day"] == "2026-12-10" and out["report"].startswith("# The Estate inspection")
    assert len(out["report"]) <= page.REPORT_CHARS


def test_a_check_opens_to_its_rows_and_the_report_is_set_as_text():
    page_js = _body(JS, "gorPage")
    assert 'data-act="gor-check"' in page_js and "ui.check === s.key" in page_js
    assert "gorRow(s.key === \"builds\" ? `${r.subject}: ${r.item}` : r.item, r.verdict, r.reason)" in page_js
    assert "(ins.report ?" in page_js                                        # the button only with a report on file
    report = _body(JS, "gorReport")
    assert 'sheet.querySelector("pre").textContent = d.report;' in report and "d.report}" not in report
    assert 'phApi("/phone/api/gordon/report")' in report


def test_the_spend_segment_takes_the_worse_of_spend_and_context(tmp_path):
    _inspect(tmp_path)                                                       # spend passes
    _rec(tmp_path, "estate", "estate", "fail", "context", "1 agents carry over 1.5 times last week's context.")
    d = page.data(tmp_path)
    seg = next(s for s in d["inspection"]["segments"] if s["key"] == "spend")
    assert seg["verdict"] == "fail" and [r["item"] for r in seg["rows"]] == ["spend", "context"]
    assert {"kind": "check", "what": "Spend: context", "reason": seg["reason"]} in d["failing"]


# ---- 10. what changed, and the heaviest turns (decision 0140) --------------------------------------------

def test_what_changed_names_new_failures_and_fixes_against_the_inspection_before(tmp_path):
    _inspection_days_ago(tmp_path, 1, ("lint", "watchdog"))
    _inspect(tmp_path)                                    # today: lint and watchdog pass, dead code fails
    changed = page.data(tmp_path)["inspection"]["changed"]
    assert changed == {"new": ["Dead code"], "fixed": ["Lint", "Watchdog"]}


def test_one_inspection_has_nothing_to_compare(tmp_path):
    _inspect(tmp_path)
    assert "changed" not in page.data(tmp_path)["inspection"]


def test_a_cannot_tell_is_neither_a_new_failure_nor_a_fix(tmp_path):
    _inspection_days_ago(tmp_path, 1, ("lint",))
    _rec(tmp_path, "estate", "code", "cannot_tell", "lint")
    _rec(tmp_path, "estate", "code", "pass", "dead code")
    assert page.data(tmp_path)["inspection"]["changed"] == {"new": [], "fixed": []}


def test_the_heaviest_turns_are_the_last_days_largest_first(tmp_path):
    _inspect(tmp_path)
    now = datetime.now(UTC)

    def call(turn, agent, used, hours=1):
        return json.dumps({"ts": (now - timedelta(hours=hours)).isoformat(), "agent": agent, "turn_id": turn,
                           "kind": "loop", "in": used, "out": 0}) + "\n"
    (tmp_path / "usage.jsonl").write_text(
        call("a", "alfred", 100) + call("a", "alfred", 200, hours=2) + call("b", "fox", 5_000) + call("c", "oracle", 50)
        + call("d", "gordon", 10) + call("old", "fox", 9_000_000, hours=30), encoding="utf-8")
    heaviest = page.data(tmp_path)["heaviest"]
    assert [(t["agent"], t["tokens"], t["calls"]) for t in heaviest] == [("Fox", 5_000, 1), ("Alfred", 300, 2), ("Donna", 50, 1)]
    assert heaviest[1]["at"] == (now - timedelta(hours=2)).isoformat()                 # when the turn began


def test_the_page_draws_both_only_when_sent():
    assert 'if (!c) return "";' in _body(JS, "gorChanged") and "gorEsc(said)" in _body(JS, "gorChanged")
    page_js = _body(JS, "gorPage")
    assert "gorChanged(ins.changed)" in page_js and "if (d.heaviest && d.heaviest.length){" in page_js
    assert "gorEsc(t.agent)" in page_js


# ---- 11. the claims and sources he checked (decision 0141) ----------------------------------------------

def test_claims_and_sources_are_counted_for_the_week_and_fails_join_failing_now(tmp_path):
    _inspect(tmp_path)
    assert not {"claims", "sources"} & set(page.data(tmp_path))                       # none on record: not sent
    _rec(tmp_path, "claim", "t_1", "pass", "sent")
    _rec(tmp_path, "claim", "t_2", "fail", "saved", "The reply says saved and no save ran.")
    _rec(tmp_path, "citation", "brief item 3", "pass", "supports")
    _rec(tmp_path, "citation", "brief item 5", "cannot_tell", "not_found")
    _rec(tmp_path, "citation", "brief item 9", "fail", "contradicts", "The source contradicts the claim.")
    d = page.data(tmp_path)
    assert d["claims"]["week"] == {"pass": 1, "fail": 1, "cannot_tell": 0}
    assert d["sources"]["week"] == {"pass": 1, "fail": 1, "cannot_tell": 1}
    assert {"kind": "claim", "what": 'Said "saved", turn t_2', "reason": "The reply says saved and no save ran."} in d["failing"]
    assert {"kind": "source", "what": "Donna's brief item 9", "reason": "The source contradicts the claim."} in d["failing"]
    assert not any("item 5" in f["what"] for f in d["failing"])                         # can't tell is not a failure


def test_a_claim_checked_again_counts_once_and_an_old_one_not_at_all(tmp_path):
    _inspect(tmp_path)
    _rec(tmp_path, "claim", "t_old", "fail", "sent")
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE verdicts SET created_at = ? WHERE subject = 't_old'",
                     ((datetime.now(UTC) - timedelta(days=9)).isoformat(timespec="seconds"),))
    _rec(tmp_path, "claim", "t_2", "fail", "saved")
    _rec(tmp_path, "claim", "t_2", "pass", "saved")                                   # checked again: the newest wins
    d = page.data(tmp_path)
    assert d["claims"] == {"week": {"pass": 1, "fail": 0, "cannot_tell": 0}, "fails": []}


def test_the_page_draws_the_two_tallies_with_the_same_three_marks():
    page_js = _body(JS, "gorPage")
    assert '["claims", "Claims checked"' in page_js and '["sources", "Donna\'s sources"' in page_js
    assert "if (!c || !c.week) continue;" in page_js and "gorMark(v)}${GOR_WORD[v]}" in page_js
