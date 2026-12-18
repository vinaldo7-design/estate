"""DETERMINISTIC EVAL: the people book (decision 0055).

- A fact's subject is a person only when it is shaped like a name and has
  evidence: a promise names it, or a fact uses a relation word, pronoun or
  person verb. The owner is never a card.
- Variants merge by case, spacing and title; a first name joins a full name
  only when exactly one full name starts with it.
- A card holds the relation, the current facts with their source, the last
  mention and the open promises either way.
- GET /api/people serves the cards, reading state.db only, and the page is
  wired into the dashboard.
Every store is a tmp state.db, never the owner's.
"""

from __future__ import annotations

import re
from pathlib import Path

from estate import db
from estate.memory import people

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"


def _db(tmp_path):
    return db.connect(tmp_path)


def _fact(conn, subject, content, *, source="consolidation", origin="", confirmed=0,
          created="2026-12-01 10:00:00", episodes="[]", closed=False):
    conn.execute(
        "INSERT INTO facts (subject, content, source, origin, confirmed, created_at, episode_ids, valid_to) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (subject, content, source, origin, confirmed, created, episodes,
         "2026-12-02" if closed else None))
    conn.commit()


def _promise(conn, owes, to, what, *, due="", status="open", origin="", created="2026-12-03 09:00:00"):
    conn.execute("INSERT INTO promises (owes, owed_to, what, due, status, origin, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (owes, to, what, due, status, origin, created))
    conn.commit()


def _names(book):
    return [p["name"] for p in book["people"]]


# --- who counts as a person -------------------------------------------------

def test_a_name_shaped_subject_with_evidence_is_a_person(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "priya", "Priya is his sister and lives in Pune")
    _fact(conn, "acme", "Acme raised a seed round")                      # no evidence
    _fact(conn, "vinay's project: kbai", "He is building a knowledge base")  # possessive
    _fact(conn, "user's vault location", "The vault is in iCloud")
    _fact(conn, "acme-project 2", "she owns it")                         # digits
    _fact(conn, "the project lead", "She is his manager")                # a not-a-person word
    assert _names(people.book(conn, owner=())) == ["Priya"]


def test_the_owner_is_never_a_card(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "user", "He prefers short answers and his sister is Priya")
    _fact(conn, "vinay", "He lives in London")
    _fact(conn, "priya nair", "She is his sister")
    book = people.book(conn, owner=("Vinay", "Nair"))
    assert _names(book) == ["Priya Nair"]          # shares his surname, still her own card


def test_the_owners_surname_alone_is_not_him(tmp_path):
    """git's user.name gives his full and first name; a friend called Lee
    stays a card when the owner is Sam Lee."""
    conn = _db(tmp_path)
    _fact(conn, "lee", "Lee is his friend from school")
    _fact(conn, "sam", "He prefers mornings")
    _fact(conn, "sam lee", "He lives in London")
    assert _names(people.book(conn, owner=("Sam", "Lee"))) == ["Lee"]


def test_names_in_any_script_and_with_full_stops_are_people(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "José", "José is his flatmate", created="2026-12-02 08:00:00")
    _fact(conn, "Rao Jr.", "He is his cousin")
    assert _names(people.book(conn, owner=())) == ["José", "Rao Jr."]


def test_a_company_that_is_a_client_or_partner_is_not_a_person(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "acme", "Acme is a client of the user and a partner of Birchline")
    assert _names(people.book(conn, owner=())) == []


def test_a_name_only_a_promise_gives_is_a_person(tmp_path):
    conn = _db(tmp_path)
    _promise(conn, "user", "Sam", "send the deck", due="2026-12-11")
    _fact(conn, "sam", "Sam prefers the deck as a PDF")   # no evidence of its own
    card, = people.book(conn, owner=())["people"]
    assert card["name"] == "Sam" and len(card["facts"]) == 1


# --- merging name variants --------------------------------------------------

def test_case_spacing_and_titles_merge(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "Dr  Meera Rao", "She is his GP")
    _fact(conn, "meera rao", "Her clinic is in Kensington")
    card, = people.book(conn, owner=())["people"]
    assert card["name"] == "Meera Rao"
    assert len(card["facts"]) == 2 and set(card["variants"]) == {"Dr  Meera Rao", "meera rao"}


def test_a_first_name_joins_the_only_full_name_that_starts_with_it(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "sam patel", "Sam Patel is his colleague at the bank")
    _fact(conn, "sam", "He is training for a marathon")
    card, = people.book(conn, owner=())["people"]
    assert card["name"] == "Sam Patel" and card["variants"] == ["sam patel", "sam"]


def test_an_ambiguous_first_name_stays_its_own_card(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "sam patel", "He is his colleague")
    _fact(conn, "sam lee", "She is his cousin")
    _fact(conn, "sam", "He said the meeting moved")
    book = people.book(conn, owner=())
    assert sorted(_names(book)) == ["Sam", "Sam Lee", "Sam Patel"]
    bare = next(p for p in book["people"] if p["name"] == "Sam")
    assert bare["maybe"] == ["Sam Lee", "Sam Patel"]


def test_merge_keys_are_pinned():
    assert people.key("  Dr.  Meera   RAO. ") == "meera rao"
    assert people.key("Ms Priya") == "priya"
    assert people.key("Mr") == "mr"                 # a title alone is left as it is


# --- what a card holds -------------------------------------------------------

def test_a_card_has_its_relation_facts_with_source_and_last_mention(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "priya", "Priya lives in Pune", created="2026-11-20 08:00:00")
    _fact(conn, "priya", "Priya is his sister", source="user", confirmed=1,
          created="2026-11-25 08:00:00", episodes="[4]")
    _fact(conn, "priya", "She moved to Delhi", origin="mail", created="2026-11-28 08:00:00")
    _fact(conn, "priya", "She lived in Mumbai", created="2026-10-01 08:00:00", closed=True)
    conn.execute("INSERT INTO episodes (happened_at, summary) VALUES ('2026-12-05', 'Called Priya about the wedding')")
    conn.execute("INSERT INTO episodes (happened_at, summary) VALUES ('2026-12-07', 'Worked on Alfred')")
    conn.commit()
    card, = people.book(conn, owner=())["people"]
    assert card["relation"] == {"word": "sister", "fact": "Priya is his sister"}
    assert [f["content"] for f in card["facts"]] == [
        "She moved to Delhi", "Priya is his sister", "Priya lives in Pune"]   # newest first, closed left out
    told = card["facts"][1]
    assert (told["source"], told["confirmed"], told["episode_ids"]) == ("user", True, [4])
    assert card["facts"][0]["origin"] == "mail"
    assert card["last_mention"] == "2026-12-05"     # the episode that names her


def test_open_promises_either_way_and_never_closed_ones(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "sam", "Sam is his colleague")
    _promise(conn, "user", "Sam", "send the deck", due="2026-12-11")
    _promise(conn, "Sam", "user", "the contract", origin="mail", status="waiting")
    _promise(conn, "user", "sam", "lunch", status="done")
    _promise(conn, "user", "Priya", "call back")
    book = people.book(conn, owner=())
    assert sorted(_names(book)) == ["Priya", "Sam"]   # a promise alone makes a card
    card = next(p for p in book["people"] if p["name"] == "Sam")
    assert [(p["way"], p["what"], p["status"]) for p in card["promises"]] == [
        ("you owe", "send the deck", "open"), ("owes you", "the contract", "waiting")]
    assert card["promises"][0]["line"] == "You owe Sam: send the deck"
    assert book["counts"]["open_promises"] == 3       # done ones are left out


def test_a_promise_to_a_first_name_lands_on_the_merged_card(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "sam patel", "He is his colleague")
    _promise(conn, "user", "Sam", "send the deck")
    card, = people.book(conn, owner=())["people"]
    assert card["name"] == "Sam Patel" and [p["what"] for p in card["promises"]] == ["send the deck"]


def test_a_promise_between_two_others_and_one_with_both_sides_the_same(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "sam", "He is his colleague")
    _fact(conn, "priya", "She is his sister")
    _promise(conn, "Sam", "Priya", "the keys")
    _promise(conn, "Sam", "sam", "a note to self")
    book = people.book(conn, owner=())
    sam = next(p for p in book["people"] if p["name"] == "Sam")
    priya = next(p for p in book["people"] if p["name"] == "Priya")
    assert [(p["way"], p["what"]) for p in sam["promises"]] == [
        ("owes Priya", "the keys"), ("owes sam", "a note to self")]   # the second once only
    assert [p["way"] for p in priya["promises"]] == ["is owed by Sam"]
    assert book["counts"]["open_promises"] == 2


def test_an_older_promises_table_without_origin_still_reads(tmp_path):
    import sqlite3
    conn = sqlite3.connect(tmp_path / "old.db")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE promises (id INTEGER PRIMARY KEY, owes TEXT, owed_to TEXT, what TEXT)")
    conn.execute("INSERT INTO promises (owes, owed_to, what) VALUES ('user', 'Sam', 'the deck')")
    card, = people.book(conn, owner=())["people"]
    assert card["promises"][0]["origin"] == "" and card["promises"][0]["status"] == "open"


def test_cards_are_newest_mention_first_with_counts(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "priya", "She is his sister", created="2026-11-01 08:00:00")
    _fact(conn, "sam", "He is his colleague", created="2026-12-01 08:00:00")
    book = people.book(conn, owner=())
    assert _names(book) == ["Sam", "Priya"]
    assert book["counts"] == {"people": 2, "facts": 2, "open_promises": 0}


def test_a_store_without_the_promises_table_still_reads(tmp_path):
    import sqlite3
    conn = sqlite3.connect(tmp_path / "old.db")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, subject TEXT, content TEXT, "
                 "source TEXT, created_at TEXT)")
    conn.execute("INSERT INTO facts (subject, content, source, created_at) "
                 "VALUES ('priya', 'She is his sister', 'user', '2026-11-01 08:00:00')")
    card, = people.book(conn, owner=())["people"]
    assert card["name"] == "Priya" and card["promises"] == []


# --- people named by relation (decision 0057) --------------------------------
# The owner's real fact subjects, copied as he gave them, each pinned.

OWNER = ("Vinay", "Nair")
REAL_SUBJECTS = [
    ("user's mum", "Mum"),
    ("user's mother", "Mum"),
    ("user's dad", "Dad"),
    ("user's parents", "Parents"),
    ("vinay's mother's phone", "Mum"),
    ("tailscale connection issue with mother's phone", "Mum"),
    ("user's parents' health tracking", "Parents"),
    ("user's parents' meal logging system", "Parents"),
    ("user's project", None),
    ("user's location", None),
    ("vinay's mac setup", None),
    ("madhuram app", None),
]


def test_each_real_subject_is_a_person_or_not():
    import pytest

    for subject, card in REAL_SUBJECTS:
        got = people.relation_of(subject, OWNER)
        want = card.lower() if card else None
        if got != want:
            pytest.fail(f"{subject!r}: relation {got!r}, expected {want!r}")


def test_each_real_subject_alone_makes_its_card_or_none(tmp_path):
    for i, (subject, card) in enumerate(REAL_SUBJECTS):
        home = tmp_path / str(i)
        home.mkdir()
        conn = db.connect(home)
        _fact(conn, subject, "She said he set it up for her")   # pronouns must not matter
        assert _names(people.book(conn, owner=OWNER)) == ([card] if card else []), subject
        conn.close()


def test_the_real_subjects_merge_into_mum_dad_and_parents(tmp_path):
    conn = _db(tmp_path)
    for i, (subject, _) in enumerate(REAL_SUBJECTS):
        _fact(conn, subject, f"Real fact number {i} about {subject}")
    book = people.book(conn, owner=OWNER)
    cards = {c["name"]: c for c in book["people"]}
    assert sorted(cards) == ["Dad", "Mum", "Parents"]
    assert len(cards["Mum"]["facts"]) == 4 and len(cards["Dad"]["facts"]) == 1
    assert len(cards["Parents"]["facts"]) == 3
    assert cards["Parents"]["linked"] == ["Dad", "Mum"]
    assert cards["Mum"]["linked"] == ["Parents"] and cards["Dad"]["linked"] == ["Parents"]
    assert cards["Mum"]["relation"]["word"] == "mum"
    assert set(cards["Mum"]["variants"]) >= {"user's mum", "user's mother"}


def test_parents_link_only_to_cards_that_exist(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "user's parents", "They live in Kerala")
    _fact(conn, "user's mum", "She uses a Libre sensor")
    cards = {c["name"]: c for c in people.book(conn, owner=OWNER)["people"]}
    assert cards["Parents"]["linked"] == ["Mum"]


def test_every_way_the_owner_is_written_owns_a_relation():
    for subject, want in [("my sister", "sister"), ("vinay nair's sister", "sister"),
                          ("master nair's brother", "brother"), ("the user's wife", "wife"),
                          ("me's flatmate", "flatmate"), ("Vinay’s Father", "dad"),
                          ("mum", "mum"), ("user's co-founder", "cofounder")]:
        assert people.relation_of(subject, OWNER) == want, subject


def test_someone_elses_relation_or_a_stray_word_is_not_the_owners():
    for subject in ["priya's sister", "priya's sister's car", "mother tongue",
                    "user's preference for dad jokes", "user's client", "acme's manager's report",
                    "project manager's report", "the doctor's office", "business partner's company"]:
        assert people.relation_of(subject, OWNER) is None, subject


def test_a_longer_git_name_and_master_surname_are_the_owner(tmp_path):
    assert people.relation_of("vinay k nair's sister", ("Vinay", "K", "Nair")) == "sister"
    conn = _db(tmp_path)
    _fact(conn, "master nair", "He prefers short answers")
    assert _names(people.book(conn, owner=OWNER)) == []


def test_the_owner_comes_from_git_names_not_a_fixed_name():
    assert people.relation_of("sam's dad", ("Sam", "Lee")) == "dad"
    assert people.relation_of("master lee's dad", ("Sam", "Lee")) == "dad"
    assert people.relation_of("vinay's dad", ("Sam", "Lee")) is None


def test_a_bare_relation_subject_joins_the_relation_card(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "mum", "Mum lives in Lyon")
    _fact(conn, "user's mother", "She checks her glucose daily")
    card, = people.book(conn, owner=OWNER)["people"]
    assert card["name"] == "Mum" and len(card["facts"]) == 2


def test_a_promise_to_a_relation_lands_on_its_card(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "user's mother", "She uses LibreLinkUp")
    _promise(conn, "user", "Mum", "set up Tailscale on her phone")
    _promise(conn, "user's dad", "user", "send his Whoop login")
    cards = {c["name"]: c for c in people.book(conn, owner=OWNER)["people"]}
    assert [(p["way"], p["what"]) for p in cards["Mum"]["promises"]] == [
        ("you owe", "set up Tailscale on her phone")]
    assert [p["way"] for p in cards["Dad"]["promises"]] == ["owes you"]


def test_relation_cards_leave_named_people_alone(tmp_path):
    conn = _db(tmp_path)
    _fact(conn, "priya", "Priya is his sister")
    _fact(conn, "user's sister", "She lives in Pune")
    _fact(conn, "sam", "He is his colleague")
    book = people.book(conn, owner=OWNER)
    assert sorted(_names(book)) == ["Priya", "Sam", "Sister"]
    priya = next(c for c in book["people"] if c["name"] == "Priya")
    assert priya["relation"]["word"] == "sister" and priya["linked"] == []


# --- the route and the page --------------------------------------------------

def test_the_route_reads_state_db_and_writes_nothing(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setattr(dashboard, "load_settings", lambda: type("S", (), {"home": tmp_path})())
    assert dashboard.people_data() == {"people": [], "counts": {"people": 0, "facts": 0, "open_promises": 0}}
    assert not (tmp_path / "state.db").exists()                  # no store made by a read
    conn = _db(tmp_path)
    _fact(conn, "priya", "She is his sister")
    conn.close()
    before = (tmp_path / "state.db").read_bytes()
    data = dashboard.people_data()
    assert [p["name"] for p in data["people"]] == ["Priya"]
    assert (tmp_path / "state.db").read_bytes() == before


def test_an_unreadable_store_is_an_error_not_a_crash(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setattr(dashboard, "load_settings", lambda: type("S", (), {"home": tmp_path})())
    (tmp_path / "state.db").write_bytes(b"not a database at all, just bytes" * 10)
    assert "could not be read" in dashboard.people_data()["error"]


def test_the_view_is_loaded_linked_and_prefixed():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/views/people.js"></script>' in html
    assert '<link rel="stylesheet" href="/static/views/people.css">' in html
    assert 'href="#people"' in html
    js = (STATIC / "views" / "people.js").read_text(encoding="utf-8")
    assert "VIEWS.people = lgView(" in js and '"/api/people"' in js
    tops = re.findall(r"^(?:function|const|let|var)\s+([A-Za-z_$][\w$]*)", js, re.MULTILINE)
    assert tops and all(name.startswith(("ppl", "PPL")) for name in tops), tops
    assert "postJSON" not in js and "fetch(" not in js            # a read-only page
    css = (STATIC / "views" / "people.css").read_text(encoding="utf-8")
    classes = re.findall(r"\.([a-z][\w-]*)\s*[{,]", css)
    assert classes and all(c.startswith("pp-") for c in classes), classes
