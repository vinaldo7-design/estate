"""Decision 0273: each agent's screen shows only his own duties, and every card
says plainly what approving it does.

Builds live on Fox's face only. Fox's PR opens with the four-part "For Mr
Nair" block, or ship_open_pr refuses it. Alfred's and Donna's cards carry a
headline built by code: who asked, what approving does, the reason, and the
body quoted exactly.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import (
    agent_skills,
    approvals,
    build_notes,
    card_headline,
    pr_block,
    review_gate,
    ship,
)
from estate.runtime.oracle import profile
from evals.deterministic.test_indepth_wing_works import NODE, needs_node
from evals.helpers import js_function, run_node

ROOT = Path(__file__).resolve().parents[2]
PHONE = ROOT / "estate" / "ops" / "static" / "phone"
BUILDS_JS = PHONE / "builds.js"

WHOLE = """## For Mr Nair

**What changes for you.** Builds show only on Fox's page.

**How to try it.**

1. Open the phone app.
2. Tap Fox's face.
3. Tap Approvals.

**What could go wrong.** A build card could hide on Alfred's page.

**Undo.** Revert the merge.

## Then, for Gordon

estate/ops/static/phone/builds.js: bdShownOn."""


def _node(script: str):
    run = subprocess.run([NODE, "-e", f"const B = require({json.dumps(str(BUILDS_JS))});\n{script}"],
                         capture_output=True, text=True, timeout=30, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


# Part 1: builds on Fox's page only

@needs_node
def test_build_cards_show_on_foxs_face_and_no_other():
    reqs = json.dumps([{"id": 1, "tool": "merge_pr", "status": "pending", "args": {"pr": 9}},
                       {"id": 2, "tool": "send_imessage", "status": "pending", "args": {}}])
    out = _node(f"const r = {reqs};\nconsole.log(JSON.stringify("
                "['estate','alfred','donna','gordon','fox'].map(f => B.bdShownOn(f, r).length)));")
    assert out == [0, 0, 0, 0, 1]


def test_the_approvals_link_is_hidden_until_foxs_face():
    html = (PHONE / "index.html").read_text(encoding="utf-8")
    js = (PHONE / "phone.js").read_text(encoding="utf-8")
    assert 'id="ph-bd-link" class="ph-link" hidden' in html
    assert 'phEl("ph-bd-link").hidden = PH.face !== "fox"' in js
    assert 'if (tab === "builds" && PH.face !== "fox") tab = "home"' in js


def test_the_dashboard_folds_merge_cards_under_fox():
    js = (ROOT / "estate" / "ops" / "static" / "views" / "approvals.js").read_text(encoding="utf-8")
    assert 'const AP_FOX_TOOLS = new Set(["merge_pr", "pass_to_fox"]);' in js
    # waiting and decided both come from the cards that are not Fox's
    assert "theirs = rows.filter(r => !isFox(r))" in js
    assert 'waiting = theirs.filter(r => r.status === "pending"), done = theirs.filter(r => r.status !== "pending")' in js
    assert '<details class="ap-fox"><summary>Fox (' in js
    assert '<details class="ap-fox" open' not in js   # collapsed by default
    # the rail badge counts what the waiting list shows, so Fox's cards are not in it
    assert 'r.status === "pending" && !AP_FOX_TOOLS.has(r.tool)' in js_function(js, "lgApprovalsBadge")


def _requests_db(home: Path) -> None:
    store = approvals.Store(home)
    store.queue("merge_pr", {"pr": 9})
    store.queue("pass_to_fox", {"brief": "b"})
    store.queue("save_note", {"subject": "s", "content": "c"})
    with sqlite3.connect(home / approvals.FILE) as conn:
        conn.execute("UPDATE requests SET status = 'approved', decided_at = created_at")


def test_alfreds_in_depth_page_and_centre_leave_out_foxs_cards(tmp_path):
    from estate.ops import centre_manor, indepth_manor
    _requests_db(tmp_path)
    assert [c["tool"] for c in indepth_manor._read(tmp_path)["cards"]] == ["save_note"]
    nums = {n["label"]: n["series"] for n in centre_manor.numbers(tmp_path, datetime.now(UTC))}
    assert sum(nums["Asked for your word"]) == 1 and sum(nums["You approved"]) == 1


# Part 2: each face shows only its own duties

def _ph_owner(rows: list[dict]) -> list[str]:
    js = (PHONE / "phone.js").read_text(encoding="utf-8")
    head = js[js.index("const PH_FOX_TOOLS"):js.index("function phOwner(")]
    return run_node(f"{head}\n{js_function(js, 'phOwner')}\n"
                    f"console.log(JSON.stringify({json.dumps(rows)}.map(phOwner)));")


def test_each_card_lands_on_its_own_agents_face():
    assert _ph_owner([{"tool": "merge_pr"}, {"tool": "pass_to_fox"},
                      {"tool": "send_imessage", "args": {"agent": "oracle"}},
                      {"tool": "oracle_standing_brief", "args": {"text": "t"}, "origin": "oracle"},
                      {"tool": "save_note", "args": {}, "origin": ""}]) == \
        ["fox", "fox", "donna", "donna", "alfred"]


@needs_node
def test_gordons_face_lists_each_pr_with_its_verdict_and_date_and_no_approve():
    data = {"recorded": False, "builds": {"week": {"pass": 1, "fail": 1}, "list": [
        {"subject": "PR 231", "verdict": "fail", "reason": "Two points not met.",
         "at": "2026-12-18T09:00:00+00:00", "lines": []},
        {"subject": "PR 230", "verdict": "pass", "reason": "Does what it says.",
         "at": "2026-12-17T09:00:00+00:00", "lines": []}]}}
    gordon_js = json.dumps(str(PHONE / "gordon.js"))
    html = run_node(f"const G = require({gordon_js});\n"
                    f"console.log(JSON.stringify(G.gorPage({json.dumps(data)}, {{}})));")
    assert "<b>PRs checked</b>" in html
    assert html.count('data-act="gor-build"') == 2
    assert "PR 231" in html and "Two points not met." in html and "<time>18 Dec</time>" in html
    assert "<time>17 Dec</time>" in html
    assert "approve" not in html.lower()


# Part 3: Fox describes each PR for Mr Nair

def test_the_block_parses_into_four_parts_with_numbered_steps():
    parts, rest = pr_block.split(WHOLE)
    assert parts["changes"] == "Builds show only on Fox's page."
    assert parts["try"] == ["Open the phone app.", "Tap Fox's face.", "Tap Approvals."]
    assert parts["wrong"].startswith("A build card")
    assert parts["undo"] == "Revert the merge."
    assert rest.startswith("## Then, for Gordon") and "For Mr Nair" not in rest


def test_ship_open_pr_refuses_a_summary_without_the_block_naming_the_gap(tmp_path):
    fn = ship.tools(tmp_path, tmp_path, job=1).get("ship_open_pr").fn
    text = fn(title="t", summary="What changes for you: a thing.\nUndo: revert.", plain="p")
    assert text.startswith("Refused")
    assert '"How to try it"' in text and '"What could go wrong"' in text
    assert '"Undo"' not in text and '"What changes for you"' not in text


def test_the_pr_body_starts_with_the_block_and_ends_with_the_attribution():
    body = ship._body(WHOLE, {"passed": 1})
    assert body.startswith("## For Mr Nair")
    assert "1. Open the phone app.\n2. Tap Fox's face." in body
    assert body.index("## For Mr Nair") < body.index("## Summary")
    assert body.rstrip().endswith(ship.ATTRIBUTION.rstrip())


def test_foxs_note_asks_for_the_four_headed_parts():
    for head in ("What changes for you:", "How to try it:", "What could go wrong:", "Undo:"):
        assert head in build_notes.FOX_SYSTEM
    assert "numbered steps" in build_notes.FOX_SYSTEM and "Touches" not in build_notes.FOX_SYSTEM


def test_the_describe_pr_skill_rides_in_foxs_turn_message():
    skill = agent_skills.load("fox", "describe-pr")
    text = review_gate.turn_message({"brief": "Say goodbye", "fix": "Gordon failed it."})
    assert text.startswith("Say goodbye\n\nGordon failed it.") and skill and text.endswith(skill)


def test_the_describe_pr_skill_rides_in_the_tool(tmp_path):
    desc = ship.tools(tmp_path, tmp_path, job=1).get("ship_open_pr").description
    skill = agent_skills.load("fox", "describe-pr")
    assert skill and skill in desc and not skill.startswith("---")


@needs_node
def test_the_build_card_shows_the_four_headings_and_an_ordered_list():
    parts = json.dumps(pr_block.split(WHOLE)[0])
    html = _node(f"console.log(JSON.stringify(B.bdFox({{for_mr_nair: {parts}}})));")
    for head in ("What changes for you", "How to try it", "What could go wrong", "Undo"):
        assert f">{head}</h4>" in html
    assert '<ol class="ph-bd-steps">' in html and "<li>Tap Fox&#39;s face.</li>" in html


def test_a_step_that_starts_with_undo_stays_a_step():
    parts, _ = pr_block.split("What changes for you: x.\nHow to try it:\n1. Turn it on.\n"
                              "2. Undo the toggle and watch it go.\nWhat could go wrong: y.\nUndo: revert.")
    assert parts["try"] == ["Turn it on.", "Undo the toggle and watch it go."]
    assert parts["undo"] == "revert."


@needs_node
def test_an_empty_block_falls_back_to_foxs_sentences():
    html = _node("console.log(JSON.stringify(B.bdFox({for_mr_nair: {}, fox: 'I built it.'})));")
    assert "I built it." in html


# Part 4: Alfred's and Donna's cards say what happens on approve

def test_a_named_text_headline_has_the_name_and_no_number_or_emoji():
    names = {"6591234192": "Rosa \U0001F338"}
    h = card_headline.headline("send_imessage", {"to": "+6591234192", "body": "On my way!  x",
                                                 "reason": "She asked when you land."}, names)
    assert h["text"] == "Alfred: Sends this text to Rosa."
    assert "192" not in h["text"] and "\U0001F338" not in h["text"]
    assert h["quote"] == "On my way!  x"   # byte for byte
    assert h["reason"] == "She asked when you land."


def test_an_unknown_number_is_named_by_its_last_three_digits():
    h = card_headline.headline("send_imessage", {"to": "+6591234192", "body": "b"}, {})
    assert h["what"] == "Sends this text to a number ending 192"


def test_donnas_drafted_card_says_drafted_by_donna():
    h = card_headline.headline("send_imessage", {"to": "+6591234192", "body": "b", "agent": "oracle"},
                               {"6591234192": "Rosa"})
    assert h["text"].startswith("Drafted by Donna:")


def test_donnas_standing_brief_card_says_drafted_by_donna_from_its_origin(tmp_path):
    approvals.Store(tmp_path).queue("oracle_standing_brief", {"text": "Watch  rates.\n", "by": "x"},
                                    origin="oracle")
    h = approvals.listing(tmp_path)["requests"][0]["headline"]
    assert h["text"] == "Drafted by Donna: Changes what Donna looks for each night."
    assert h["quote"] == "Watch  rates.\n"   # byte for byte


def test_an_email_card_names_its_recipient_and_quotes_the_body():
    h = card_headline.headline("send_email", {"to": "rosa@example.com", "body": "Hi,\n\nSee you."}, {})
    assert h["text"] == "Alfred: Sends this email to rosa@example.com."
    assert h["quote"] == "Hi,\n\nSee you."


def test_a_build_card_gets_no_headline_and_the_listing_adds_one(tmp_path):
    assert card_headline.headline("merge_pr", {"pr": 1}) == {}
    approvals.Store(tmp_path).queue("save_note", {"subject": "s", "content": "c"})
    row = approvals.listing(tmp_path)["requests"][0]
    assert row["headline"]["text"] == "Alfred: Saves this fact to your memory."


def test_the_listing_summary_is_the_headline_and_the_old_line_is_the_detail(tmp_path):
    store = approvals.Store(tmp_path)
    store.queue("save_note", {"subject": "s", "content": "c"})
    queued = store.all()[0]["summary"]
    row = approvals.listing(tmp_path)["requests"][0]
    assert row["summary"] == "Alfred: Saves this fact to your memory."
    assert row["detail"] == queued


def test_the_spoken_ask_still_names_the_recipient_from_the_listing_detail(tmp_path):
    from estate.gateway.call import ask_line

    g = approvals.Gate(None, tmp_path, turn_id="t1", conversation="phone:s1")
    g.signer = "alfred"
    g.check("send_imessage", {"to": "+6591234192", "body": "Alfred here. Eight?"})
    row = approvals.listing(tmp_path)["requests"][0]
    # The call screens send the old line (detail), as the Files list shows it
    line = ask_line({"tool": row["tool"], "summary": row["detail"]})
    assert "Send iMessage to " in line and "Eight" not in line
    for path in (ROOT / "estate" / "ops" / "static" / "js" / "call.js", PHONE / "phone.js"):
        assert "summary: next.detail || next.summary" in path.read_text(encoding="utf-8"), path



# Job 98: approvals.summary is the headline for every card that is not a build

def test_the_summary_of_a_text_to_a_named_contact_is_its_headline(monkeypatch):
    monkeypatch.setattr(card_headline, "_names", lambda: {"6591234192": "Rosa \U0001F338"})
    args = {"to": "+6591234192", "body": "Alfred here. Eight?"}
    line = approvals.summary("send_imessage", args)
    assert line == card_headline.headline("send_imessage", args, {"6591234192": "Rosa"})["text"]
    assert line == "Alfred: Sends this text to Rosa."
    assert approvals.summary("save_note", {"subject": "s", "content": "c"}, origin="oracle") == \
        "Drafted by Donna: Saves this fact to your memory."
    assert approvals.summary("merge_pr", {"pr": 9}) == approvals.merge_sentence({"pr": 9})
    # the queue still keeps the detail line, so the spoken ask can name the recipient
    assert approvals.detail("send_imessage", args).startswith("Send iMessage to ")


@needs_node
def test_the_phone_files_card_opens_with_the_headline_then_reason_then_quote():
    js = (PHONE / "phone.js").read_text(encoding="utf-8")
    head = ("const PHC = {ask: null};\n"
            "function phEsc(s){ return String(s); }\nfunction phTidy(s){ return String(s); }\n"
            "function phToolName(t){ return t; }\nfunction phWhen(){ return ''; }\n"
            "function phPrLink(){ return ''; }\nfunction phGordon(){ return ''; }\n")
    fns = "".join(js_function(js, n) for n in ("phHeadline", "phFileLead", "phFileCard"))
    rows = [{"id": 1, "tool": "send_imessage", "status": "pending",
             "summary": "Alfred: Sends this text to Rosa.", "detail": "Send iMessage to +6591234192: Hi",
             "headline": {"text": "Alfred: Sends this text to Rosa.", "reason": "You asked me to.",
                          "quote": "Hi"}},
            {"id": 2, "tool": "merge_pr", "status": "pending", "summary": "Fox wants to put this live."}]
    out = run_node(f"{head}{fns}\nconsole.log(JSON.stringify({json.dumps(rows)}.map(phFileCard)));")
    text, merge = out
    body = text[text.index("</div>"):]
    first = body.index("Alfred: Sends this text to Rosa.")
    assert first < body.index("You asked me to.") < body.index("<blockquote")
    assert "+6591234192" not in text   # the detail line is not shown
    assert "Fox wants to put this live." in merge


def test_every_write_tool_says_what_it_does_in_words_not_its_name():
    for tool in approvals.WRITES | {"pass_to_fox"}:
        assert tool in card_headline.DOES, tool
    assert card_headline.headline("some_new_tool", {})["what"] == card_headline.OTHER


def test_the_quoted_body_is_byte_for_byte_the_body_sent_after_a_redraft(tmp_path):
    def gate(turn):
        g = approvals.Gate(None, tmp_path, turn_id=turn, conversation="phone:s1")
        g.signer = "alfred"
        return g

    gate("t1").check("send_imessage", {"to": "+6591234192", "body": "Alfred here. Eight?"})
    sent_body = "Alfred here. Half  past eight?\n See you."
    gate("t2").check("send_imessage", {"to": "+6591234192", "body": sent_body})
    pending = [r for r in approvals.listing(tmp_path)["requests"] if r["status"] == approvals.PENDING]
    assert len(pending) == 1   # the redraft replaced the first card
    quote = pending[0]["headline"]["quote"]
    ran = []
    approvals.decide(tmp_path, pending[0]["id"], "approve",
                     lambda tool, args, origin: ran.append(args["body"]) or "sent")
    assert ran == [quote] == [sent_body]


def test_every_card_view_opens_with_the_headline():
    js = (ROOT / "estate" / "ops" / "static" / "views" / "approvals.js").read_text()
    row = js[js.index("function lgApprovalRow"):js.index("let APV_ROWS")]
    assert row.index("${esc(r.summary)}") < row.index("${hl}") < row.index("${lgState(")
    phone = (PHONE / "phone.js").read_text()
    full = phone[phone.index("function phAskFull"):phone.index("function phHeaderData")]
    assert "phHeadline(r)" in full
    donna = (PHONE / "donna.js").read_text()
    text = donna[donna.index("function selText"):donna.index("function selPage")]
    assert text.index("h.text") < text.index("h.reason") < text.index("selEsc(a.body")


def test_the_skills_ride_in_alfreds_card_text_and_donnas_prompt(tmp_path):
    assert agent_skills.load("alfred", "explain-a-card") in card_headline.card_skill()
    assert agent_skills.load("donna", "write-finding") in profile.system_prompt(tmp_path)
