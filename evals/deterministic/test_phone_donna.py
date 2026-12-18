"""Donna's page on the phone (decision 0132): what the Mac sends, the two
things the page writes, and the app's files. Offline and 0/1.

1. the page's data comes from her store, and a store with nothing says so
2. a thumb from the page is the thumb "more like 3" writes; a second tap clears it
3. his answer goes through the request's own record and her privacy check
4. a report is read only from inside her store
5. the switch has her name, her palette is one colour family in the token block
6. her files hold no colour literal and write nothing as markup
7. his talk with her is on her page and off Alfred's
"""
from __future__ import annotations

import re

import pytest

from estate.ops import dashboard, phone
from estate.runtime.oracle import feedback, page, requests, store
from evals.deterministic.test_phone_round3 import COLOUR, _body, _rules

JS = (phone.APP / "donna.js").read_text(encoding="utf-8")
CSS = (phone.APP / "donna.css").read_text(encoding="utf-8")
PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
PHONE_CSS = (phone.APP / "phone.css").read_text(encoding="utf-8")
HTML = (phone.APP / "index.html").read_text(encoding="utf-8")


def _night(home, status="done", kept=(("estate", "Faster compaction", 0), ("career", "A role in London", 1))):
    with store.connect(home) as conn:
        run = conn.execute("INSERT INTO runs (kind, status, tokens, started_at, ended_at) VALUES "
                           "('night', ?, 2400, '2026-12-10T17:00:00+00:00', ?)",
                           (status, None if status == "running" else "2026-12-10T21:21:00+00:00")).lastrowid
        for n, desk in enumerate(["estate"] * 3 + ["news"] * 4 + ["career"] * 2):
            conn.execute("INSERT INTO findings (run_id, desk, claim, source_url, source_type, key, score, place, "
                         "created_at) VALUES (?, ?, 'c', ?, 'primary', ?, 1, 'shelf', ?)",
                         (run, desk, f"https://example.com/{n}", f"k{n}", store.now()))
        for score, (desk, headline, private) in enumerate(kept, 5):
            fid = conn.execute("INSERT INTO findings (run_id, desk, claim, source_url, source_type, key, score, "
                               "place, created_at) VALUES (?, ?, 'c', 'https://example.com/b', 'primary', ?, ?, "
                               "'brief', ?)", (run, desk, f"b{score}", score, store.now())).lastrowid
            conn.execute("INSERT INTO brief_items (day, run_id, desk, headline, why_it_matters, rests_on, private, "
                         "finding_id, created_at) VALUES ('2026-12-11', ?, ?, ?, 'Why.', 'paper', ?, ?, ?)",
                         (run, desk, headline, private, fid, store.now()))
    return run


# ---- 1. the data ----------------------------------------------------------------------

def test_before_her_first_night_the_page_says_so_and_creates_nothing(tmp_path):
    assert page.data(tmp_path) == {"filed": False, "requests": []}
    assert not (tmp_path / "oracle").exists()


def test_the_page_is_her_last_night_from_her_store(tmp_path, monkeypatch):
    monkeypatch.setenv("ORACLE_NIGHT_TOKENS", "3000")
    _night(tmp_path)
    d = page.data(tmp_path)
    assert d["run"]["read"] == 11 and d["run"]["kept"] == 2
    assert d["run"]["tokens"] == 2400 and d["run"]["budget"] == 3000 and d["run"]["window"] == ["01:00", "05:30"]
    # the desks in the page's fixed order, a desk with nothing read left out
    assert [(x["desk"], x["read"], x["kept"]) for x in d["desks"]] == [("estate", 4, 1), ("news", 4, 0), ("career", 3, 1)]
    assert [x["short"] for x in d["desks"]] == ["Estate", "News", "Career"]
    # the brief, best first, with where each item went
    assert [(i["headline"], i["went"]) for i in d["brief"]] == [("A role in London", "private"),
                                                                 ("Faster compaction", "to Fox")]
    assert d["shown"] == 5 and all(i["thumb"] == "" for i in d["brief"])


def test_a_run_in_progress_is_sent_as_running(tmp_path):
    _night(tmp_path, status="running", kept=())
    d = page.data(tmp_path)
    assert d["run"]["status"] == "running" and d["run"]["ended"] is None and d["brief"] == []


def test_requests_carry_who_asked_the_status_and_one_line(tmp_path):
    a = requests.ask(tmp_path, "How do fjords form?", "fox", "", "tonight")
    b = requests.ask(tmp_path, "Quiet restaurants by the bay", "vinay", "", "now")
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE requests SET status = 'needs_answer', clarify = 'Which evening?' WHERE id = ?", (b["id"],))
    requests.file_result(tmp_path, a["id"], "## Fjords\nGlaciers.")
    mine, foxs = page.data(tmp_path)["requests"]
    assert (mine["asker"], mine["status"], mine["detail"], mine["answer"]) == ("You", "needs answer", "Which evening?", True)
    assert (foxs["asker"], foxs["status"], foxs["report"], foxs["answer"]) == ("Fox", "filed", True, False)


# ---- 2. the thumbs ----------------------------------------------------------------------

def test_a_thumb_from_the_page_is_the_same_thumb_and_a_second_tap_clears_it(tmp_path):
    _night(tmp_path)
    item = page.data(tmp_path)["brief"][0]["item"]
    assert page.thumb(tmp_path, {"item": item, "verdict": "up"}) == (200, {"ok": True, "item": item, "thumb": "up"})
    assert page.data(tmp_path)["brief"][0]["thumb"] == "up"
    assert [r["verdict"] for r in feedback.recent(tmp_path)] == ["up"]
    page.thumb(tmp_path, {"item": item, "verdict": "down"})
    assert [r["verdict"] for r in feedback.recent(tmp_path)] == ["down"]          # one thumb an item
    page.thumb(tmp_path, {"item": item, "verdict": ""})
    assert feedback.recent(tmp_path) == [] and page.data(tmp_path)["brief"][0]["thumb"] == ""


@pytest.mark.parametrize("body, status", [({"item": 999, "verdict": "up"}, 404), ({"item": "x", "verdict": "up"}, 400),
                                          ({"item": 1, "verdict": "sideways"}, 400), ({}, 400)])
def test_a_bad_thumb_is_refused_and_writes_nothing(tmp_path, body, status):
    _night(tmp_path)
    assert page.thumb(tmp_path, body)[0] == status
    assert feedback.recent(tmp_path) == []


# ---- 3. his answer ----------------------------------------------------------------------

def test_his_answer_requeues_his_own_request_and_no_one_elses(tmp_path):
    mine = requests.ask(tmp_path, "Quiet restaurants by the bay", "vinay", "", "now")
    foxs = requests.ask(tmp_path, "How do fjords form?", "fox", "", "tonight")
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE requests SET status = 'needs_answer', clarify = 'Which?'")
    assert page.answer(tmp_path, {"request": mine["id"], "text": "Friday, for two"})[0] == 200
    assert requests.get(tmp_path, mine["id"])["status"] == "queued"
    assert page.answer(tmp_path, {"request": foxs["id"], "text": "the Norwegian ones"})[0] == 404
    assert requests.get(tmp_path, foxs["id"])["status"] == "needs_answer"
    assert page.answer(tmp_path, {"request": mine["id"], "text": "  "})[0] == 400


def test_an_answer_holding_a_private_detail_is_refused(tmp_path):
    mine = requests.ask(tmp_path, "Quiet restaurants by the bay", "vinay", "", "now")
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE requests SET status = 'needs_answer', clarify = 'Which?'")
    status, out = page.answer(tmp_path, {"request": mine["id"], "text": "call me on +44 7700 900123"})
    assert status == 409 and "7700" not in out["error"]
    assert requests.get(tmp_path, mine["id"])["status"] == "needs_answer"


# ---- 4. a report ----------------------------------------------------------------------

def test_a_filed_report_opens_and_an_unfiled_one_does_not(tmp_path):
    a = requests.ask(tmp_path, "How do fjords form?", "fox", "", "tonight")
    assert page.report(tmp_path, a["id"])[0] == 404
    requests.file_result(tmp_path, a["id"], "## Fjords\nGlaciers.")
    status, out = page.report(tmp_path, a["id"])
    assert status == 200 and out["report"].startswith("## Fjords") and out["question"] == "How do fjords form?"
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE requests SET result_ref = '../../state.db' WHERE id = ?", (a["id"],))
    assert page.report(tmp_path, a["id"])[0] == 404                               # nothing outside her store
    assert page.report_at(tmp_path, "/phone/api/donna/report/x")[0] == 404


# ---- 5. the switch and her palette --------------------------------------------------------

def test_the_switch_names_her_and_the_page_takes_her_palette():
    top = HTML[HTML.index('<header class="ph-top">'):HTML.index("</header>")]
    assert re.findall(r'data-face="(\w+)"', top) [:4] == ["estate", "alfred", "fox", "donna"]
    rules = dict(_rules(PHONE_CSS))
    root = rules[":root"]
    for token in ("--ph-s-acc:#b4123a", "--ph-s-acct:#ff5d7a", "--ph-s-on:#ffffff", "--ph-s-ink:#fff0f2",
                  "--ph-s-dim:#d39aa6", "--ph-s-ground:#2b0612"):
        assert token in root, token
    assert "--ph-acc:var(--ph-s-acc)" in rules['body[data-agent="donna"]']
    assert "--ph-on:var(--ph-s-on)" in rules['body[data-agent="donna"]']             # white on every fill
    assert 'body[data-s="peer"] .ph-l-peer' in PHONE_CSS and "ph-l-peer" in HTML
    assert "grid-auto-columns:1fr" in rules[".ph-seg"]                                # one row, a column a name
    assert 'donna: ["Donna", "DONNA"]' in PHONE_JS
    assert 'phPeerIs(PH.face) ? "peer" : "home"' in _body(PHONE_JS, "phShow")


def test_her_files_are_served_and_nothing_is_fetched_from_outside():
    assert phone.FILES["donna.js"].is_file() and phone.FILES["donna.css"].is_file()
    assert dashboard.PHONE_FILES["/phone/donna.js"] == "donna.js"
    assert dashboard.PHONE_FILES["/phone/donna.css"] == "donna.css"
    assert HTML.index("/phone/donna.js") < HTML.index("/phone/phone.js")           # phone.js calls into it
    assert "http://" not in JS and "https://" not in JS and "url(" not in CSS


# ---- 6. no colour literal, nothing from her store as markup ----------------------------------

def test_her_files_hold_no_colour_literal():
    assert not COLOUR.search(JS), "donna.js has a colour literal"
    assert not COLOUR.search(CSS), "donna.css has a colour literal"


def test_everything_from_her_store_is_escaped():
    item, request = _body(JS, "selItem"), _body(JS, "selRequest")
    for field in ("i.title", "i.headline", "i.why", "i.went"):
        assert f"selEsc({field})" in item, field
    assert "selEsc(r.question)" in request and "selEsc(detail)" in request and "selEsc(r.status)" in request
    assert 'sheet.querySelector("pre").textContent = d.report' in _body(JS, "selReport")
    assert "selEsc(d.short)" in _body(JS, "selEye") and "selEsc(said)" in _body(JS, "selEye")


def test_the_eye_draws_only_what_it_was_sent():
    eye = _body(JS, "selEye")
    assert 'if (!total) return "";' in eye                                           # nothing read, no drawing
    assert "for (let i = 0; i < d.read; i++)" in eye                                 # one fibre a source
    assert "const pw = 4 + (share ?? 0) * 20;" in eye                                # 4px at none, 24px at all of it
    assert "aria-label" in eye and 'role="img"' in eye
    assert "return null" in _body(JS, "selShare")                                    # no budget, no share shown
    assert "animation" not in CSS and "@keyframes" not in CSS                        # no idle motion


# ---- 7. his talk with her ---------------------------------------------------------------------

def test_his_talk_with_her_is_on_her_page_and_off_alfreds(tmp_path):
    from estate.db import connect
    from estate.memory import log_chat_row

    conn = connect(tmp_path)
    log_chat_row(conn, "what is on tomorrow?", "The dentist at three.", source="phone")
    log_chat_row(conn, "what did you find?", "A paper, Vinny.", source="oracle")
    log_chat_row(conn, "are we clean?", "One failure, Mr Nair.", source="gordon")
    assert [t["text"] for t in phone.peer_history("oracle", tmp_path)["turns"]] == ["what did you find?", "A paper, Vinny."]
    assert [t["text"] for t in phone.history(tmp_path)["turns"]] == ["what is on tomorrow?", "The dentist at three."]


# ---- stopping a request from the page (decision 0136) -------------------------------------

def test_he_can_stop_his_own_waiting_request_and_a_watch(tmp_path):
    watch = requests.ask(tmp_path, "The Fed's next move", "vinay", "", "standing")
    once = requests.ask(tmp_path, "Quiet restaurants by the bay", "vinay", "", "tonight")
    rows = {r["id"]: r for r in page.data(tmp_path)["requests"]}
    assert rows[watch["id"]]["stop"] and rows[watch["id"]]["watch"]
    assert rows[once["id"]]["stop"] and not rows[once["id"]]["watch"]
    assert page.cancel(tmp_path, {"request": watch["id"]}) == (200, {"ok": True, "request": watch["id"]})
    assert requests.get(tmp_path, watch["id"])["status"] == "cancelled"
    assert watch["id"] not in {r["id"] for r in page.data(tmp_path)["requests"]}       # gone from the page
    assert page.cancel(tmp_path, {"request": watch["id"]})[0] == 409                     # already stopped


def test_he_cannot_stop_another_agents_request_or_one_that_is_running(tmp_path):
    foxs = requests.ask(tmp_path, "How do fjords form?", "fox", "", "tonight")
    mine = requests.ask(tmp_path, "Quiet restaurants by the bay", "vinay", "", "standing")
    assert not {r["id"]: r for r in page.data(tmp_path)["requests"]}[foxs["id"]]["stop"]
    assert page.cancel(tmp_path, {"request": foxs["id"]})[0] == 404
    assert requests.get(tmp_path, foxs["id"])["status"] == "queued"
    requests.start(tmp_path, mine["id"])
    assert not {r["id"]: r for r in page.data(tmp_path)["requests"]}[mine["id"]]["stop"]
    status, out = page.cancel(tmp_path, {"request": mine["id"]})
    assert status == 409 and "filed" in out["error"]
    assert requests.get(tmp_path, mine["id"])["status"] == "running"
    assert page.cancel(tmp_path, {"request": "x"})[0] == 400 and page.cancel(tmp_path, {"request": 999})[0] == 404


def test_the_page_draws_the_stop_only_where_the_mac_says_so():
    js = (phone.APP / "donna.js").read_text(encoding="utf-8")
    assert '(r.stop ? `<button type="button" class="ph-b ph-line" data-act="sel-stop"' in js
    assert 'r.watch ? "Stop watching" : "Cancel this"' in js
    assert '"/phone/api/donna/cancel", {request: Number(id)}' in js


# ---- what his thumbs have done (decision 0139) ----------------------------------------------

def test_with_no_thumbs_there_is_no_steer_and_the_page_creates_no_table(tmp_path):
    _night(tmp_path)
    assert "steer" not in page.data(tmp_path)
    with store.connect(tmp_path) as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'feedback'").fetchall()


def test_the_steer_counts_his_thumbs_by_desk_and_the_places_they_moved(tmp_path):
    _night(tmp_path, kept=(("estate", "A", 0), ("estate", "B", 0), ("estate", "C", 0), ("career", "D", 1),
                           ("news", "E", 0)))
    by_headline = {i["headline"]: i["item"] for i in page.data(tmp_path)["brief"]}
    for headline in ("A", "B", "C"):
        page.thumb(tmp_path, {"item": by_headline[headline], "verdict": "up"})
    page.thumb(tmp_path, {"item": by_headline["D"], "verdict": "down"})
    steer = page.data(tmp_path)["steer"]
    assert (steer["days"], steer["lean"]) == (feedback.DAYS, feedback.LEAN)
    assert steer["desks"] == [{"title": "Estate", "up": 3, "down": 0, "places": feedback.STEP},
                              {"title": "Career", "up": 0, "down": 1, "places": 0}]       # the page's desk order
    assert feedback.caps(tmp_path) == {"estate": 4 + feedback.STEP}                          # the pick uses the same rule


def test_three_thumbs_down_lose_a_desk_places():
    rows = [{"desk": "sport", "verdict": "down"}] * 3 + [{"desk": "ai", "verdict": "up"}, {"desk": "ai", "verdict": "down"}]
    assert feedback.steer(rows) == [{"desk": "sport", "up": 0, "down": 3, "places": -feedback.STEP},
                                    {"desk": "ai", "up": 1, "down": 1, "places": 0}]


def test_the_steer_is_drawn_only_when_sent_and_escaped():
    js = (phone.APP / "donna.js").read_text(encoding="utf-8")
    steer = _body(js, "selSteer")
    assert 'if (!steer || !steer.desks || !steer.desks.length) return "";' in steer
    assert "selEsc(s.title)" in steer and "out += selSteer(d.steer);" in js


def test_her_texts_wait_on_her_page_oldest_first_and_off_alfreds_card():
    """15 Dec: her two texts waited on Alfred's card, newest first, so part 2
    was approved first and the two went out reversed."""
    sel = JS.split("function selWaiting(){", 1)[1].split("\n}\n", 1)[0]
    # decision 0269: whose a request is lives in phone.js's phOwner
    assert 'phOwner(r) === "donna"' in sel and ".sort((a, b) => a.id - b.id)" in sel
    assert "selWaiting()" in JS.split("function selPage(d, ui){", 1)[1].split("\n}\n", 1)[0]
    text = JS.split("function selText(r, n, of){", 1)[1].split("\n}\n", 1)[0]
    assert 'data-act="approve"' in text and 'data-act="decline"' in text and "selEsc(a.body" in text
    pend = PHONE_JS.split("function phPendingFor(face){", 1)[1].split("\n}\n", 1)[0]
    assert "phOwner(r) === face" in pend and ".sort((a, b) => a.id - b.id)" in pend
    assert 'PH.face === "donna" && typeof selDraw === "function"' in PHONE_JS


def test_a_peer_face_never_lands_on_the_home_layer():
    # 15 Dec: Donna's page showed the shared approval card and no research,
    # with nothing to scroll, because a path asked for "home" on her face.
    body = PHONE_JS.split("function phState(s){", 1)[1].split("\n}", 1)[0]
    assert 'if (s === "home"' in body and "phPeerIs(PH.face)" in body and 's = "peer"' in body
