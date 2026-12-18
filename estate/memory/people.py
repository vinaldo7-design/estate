"""The people book: one card per person Alfred knows about (decision 0055).

Built on request from what state.db already holds, and never written back:
the semantic facts whose subject is a person, and the promises ledger
(decision 0054). There is no people table; two rules merge name variants.

Who counts as a person:
    a subject shaped like a name (one to three words of letters, no digits,
    colons, slashes or possessives, and no word in NOT_A_PERSON), with
    evidence: a promise names it, or one of its facts uses a relation word,
    a pronoun or a person verb (PERSON_SIGN). The owner never gets a card.

How variants merge:
    1. the same `key`: case, spacing and a leading title (Dr, Mr, Ms, Mrs)
       dropped, so "Dr  Meera Rao" and "meera rao" are one person
    2. a first name alone joins a full name only when exactly one full name
       with evidence starts with it; otherwise it keeps its own card and
       lists the full names it might be (`maybe`)

People named by relation (decision 0057), tried first:
    a subject or promise party that holds the owner's relation ("user's mum",
    "vinay's mother's phone", "my sister", see `relation_of`) goes on that
    relation's card ("Mum"), with mum/mother and dad/father merged and
    Parents linked to both. Named people are untouched by this path.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable

from estate.memory.promises import is_owner, line

TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "sir", "dame"}
# Words that make a subject a thing, not a person ("the project lead", "user's vault")
NOT_A_PERSON = {
    "the", "a", "an", "my", "his", "her", "our", "their", "project", "projects", "vault",
    "environment", "location", "preference", "preferences", "company", "team", "app", "repo",
    "repository", "alfred", "user", "owner", "work", "home", "health", "diet", "schedule",
    "calendar", "email", "music", "travel", "trip", "car", "book", "course", "school",
    "university", "office", "meeting", "plan", "system", "setup", "config", "account",
    "phone", "laptop", "mac", "server", "lead", "group", "club",
}
RELATIONS = (
    "sister", "brother", "mother", "mum", "mom", "father", "dad", "wife", "husband",
    "partner", "girlfriend", "boyfriend", "fiancee", "fiance", "son", "daughter", "cousin",
    "aunt", "uncle", "niece", "nephew", "grandmother", "grandfather", "grandma", "grandpa",
    "friend", "colleague", "coworker", "boss", "manager", "cofounder", "co-founder",
    "client", "mentor", "teacher", "lecturer", "tutor", "doctor", "gp", "landlord",
    "flatmate", "roommate", "neighbour", "neighbor",
)
_RELATION = re.compile(r"\b(" + "|".join(re.escape(w) for w in RELATIONS) + r")\b", re.IGNORECASE)
# Evidence a subject is a person. "client" and "partner" are left out: a
# company is a client or a partner too.
PERSON_SIGN = re.compile(
    r"\b(" + "|".join(re.escape(w) for w in RELATIONS if w not in ("client", "partner"))
    + r"|he|she|his|her|him|hers|birthday|born|married|lives in|lived in|works at|works as)\b",
    re.IGNORECASE)
# A word of letters in any script ("josé", "søren"), with an inner ' or -
_WORD = re.compile(r"^[^\W\d_](?:[^\W\d_]|['\-])*$")

# Decision 0057: the owner's relations. "client" is left out: a company is one.
KIN = (set(RELATIONS) - {"client"}) | {"parents", "mummy", "daddy", "papa", "husband"}
# Spellings that are one card: mum and mother, dad and father.
KIN_CANON = {"mother": "mum", "mom": "mum", "mummy": "mum", "dad": "dad", "father": "dad",
             "daddy": "dad", "papa": "dad", "co-founder": "cofounder", "neighbor": "neighbour",
             "grandma": "grandmother", "grandpa": "grandfather", "coworker": "colleague",
             "roommate": "flatmate"}
# A relation card linked to others, and back: Parents to Mum and Dad.
KIN_LINKS = {"parents": ("dad", "mum")}


def _possessive(token: str) -> tuple[str, bool]:
    """'mother's' is ('mother', True), "parents'" is ('parents', True)."""
    t = token.strip(",.;:()\"")
    if t.endswith("'s"):
        return t[:-2], True
    if t.endswith("'") and len(t) > 1:
        return t[:-1], True
    return t, False


def relation_of(subject: str, owner: Iterable[str] = ()) -> str | None:
    """The owner's relation a subject holds, as its card's word ('mum'), or
    None. A relation word counts when it is the whole subject, when the owner
    owns it ("user's mum", "my sister", "master nair's brother"), or when it is
    possessive in a longer phrase with no one else owning it ("issue with
    mother's phone"). "priya's sister" is Priya's, so it is None."""
    owner_set = _owner_names(owner)
    tokens = str(subject or "").lower().replace("’", "'").split()
    if len(tokens) == 1 and _possessive(tokens[0])[0] in KIN:
        base = _possessive(tokens[0])[0]
        return KIN_CANON.get(base, base)
    for i, tok in enumerate(tokens):
        base, poss = _possessive(tok)
        if base not in KIN:
            continue
        prev, prev_poss = _possessive(tokens[i - 1]) if i else ("", False)
        # the owner's name may be several words: "master nair's", "vinay k nair's"
        owned = prev == "my" or (prev_poss and any(
            _is_owner(" ".join(tokens[j:i - 1] + [prev]), owner_set) for j in range(max(0, i - 4), i)))
        # unowned, it must open the subject or follow a small word: "with mother's
        # phone" counts, "project manager's report" and "the doctor's office" do not
        if owned or (poss and prev in _BEFORE_KIN):
            return KIN_CANON.get(base, base)
    return None


_BEFORE_KIN = {"", "with", "from", "to", "about", "for", "of", "on", "and", "at", "via", "by"}


def key(name: str) -> str:
    """A name with case, spacing, a leading title and trailing full stops
    dropped: 'Dr. Meera RAO.' is 'meera rao'. A title alone stays as it is."""
    words = [w.rstrip(".,") or w for w in str(name or "").lower().split()]
    if len(words) > 1 and words[0] in TITLES:
        words = words[1:]
    return " ".join(words)


def _display(name: str) -> str:
    words = str(name or "").split()
    if len(words) > 1 and words[0].lower().rstrip(".") in TITLES:
        words = words[1:]
    text = " ".join(words)
    return text.title() if text.islower() else text


def _owner_names(owner: Iterable[str]) -> set[str]:
    """The owner's full name, first name and "master <surname>", from git's
    user.name words. His surname alone is not him: a relative shares it."""
    words = [w.lower() for w in owner]
    if not words:
        return set()
    return {" ".join(words), words[0]} | ({"master " + words[-1]} if len(words) > 1 else set())


def _is_owner(k: str, owner: set[str]) -> bool:
    return bool(k) and (is_owner(k) or k in owner)


def name_shaped(k: str) -> bool:
    """One to three words of letters, none a possessive or a NOT_A_PERSON word."""
    words = k.split()
    return (0 < len(words) <= 3
            and all(_WORD.match(w) and not w.endswith("'s") and w not in NOT_A_PERSON for w in words))


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    """A table's columns; none when it does not exist. A file that is not a
    database raises, so the page says so instead of showing nobody."""
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _facts(conn: sqlite3.Connection) -> list[dict]:
    cols = _columns(conn, "facts")
    if not cols:
        return []

    def col(name: str, default: str) -> str:
        return name if name in cols else f"{default} AS {name}"

    where = " AND ".join(c + " IS NULL" for c in ("valid_to", "superseded_by") if c in cols) or "1"
    rows = conn.execute(
        f"SELECT id, subject, content, {col('source', repr('user'))}, {col('origin', repr(''))}, "
        f"{col('confirmed', '0')}, created_at, {col('learnt_at', 'NULL')}, "
        f"{col('episode_ids', repr('[]'))} FROM facts WHERE {where} ORDER BY id").fetchall()
    out = []
    for r in rows:
        try:
            episodes = [int(i) for i in json.loads(r["episode_ids"] or "[]")]
        except (ValueError, TypeError):
            episodes = []
        out.append({"id": r["id"], "subject": r["subject"] or "", "content": r["content"] or "",
                    "source": r["source"] or "user", "origin": r["origin"] or "",
                    "confirmed": bool(r["confirmed"]),
                    "learnt": str(r["learnt_at"] or r["created_at"] or "")[:10],
                    "episode_ids": episodes})
    return out


def _promises(conn: sqlite3.Connection) -> list[dict]:
    """Every promise as a dict; a column an older table lacks reads as empty."""
    if not _columns(conn, "promises"):
        return []
    cur = conn.execute("SELECT * FROM promises ORDER BY id")
    names = [d[0] for d in cur.description]
    blank = {"due": "", "origin": "", "status": "open", "episode_id": None, "created_at": ""}
    return [{**blank, **dict(zip(names, tuple(r), strict=True))} for r in cur.fetchall()]


def _last_episode(conn: sqlite3.Connection, keys: Iterable[str]) -> str:
    best = ""
    for k in keys:
        try:
            row = conn.execute(
                "SELECT max(e.happened_at) FROM episodes e JOIN episodes_fts f ON f.rowid = e.id "
                "WHERE episodes_fts MATCH ?", ('"' + k.replace('"', "") + '"',)).fetchone()
        except sqlite3.Error:
            return best
        if row and row[0]:
            best = max(best, str(row[0])[:10])
    return best


def book(conn: sqlite3.Connection, owner: Iterable[str] = ()) -> dict:
    """Every person's card, newest mention first, and the counts. Reads only.
    `owner`: the owner's own names (git's user.name), never a card."""
    owner = tuple(owner)
    owner_set = _owner_names(owner)
    groups: dict[str, dict] = {}
    kin: dict[str, dict] = {}       # decision 0057: one card per relation word

    def kin_group(name: str) -> dict | None:
        word = relation_of(name, owner)
        if word is None:
            return None
        g = kin.setdefault(word, {"keys": {word}, "variants": [], "facts": [], "promises": [],
                                  "evidence": True, "word": word})
        if name not in g["variants"]:
            g["variants"].append(name)
        return g

    def group(name: str) -> dict | None:
        g = kin_group(name)
        if g is not None:
            return g
        k = key(name)
        if not name_shaped(k) or _is_owner(k, owner_set):
            return None
        g = groups.setdefault(k, {"keys": {k}, "variants": [], "facts": [], "promises": [],
                                   "evidence": False})
        if name not in g["variants"]:
            g["variants"].append(name)
        return g

    for fact in _facts(conn):
        g = group(fact["subject"])
        if g is not None:
            g["facts"].append(fact)
            g["evidence"] = g["evidence"] or bool(PERSON_SIGN.search(fact["content"]))
    all_promises = _promises(conn)
    for p in all_promises:
        for side in (p["owes"], p["owed_to"]):
            g = group(side)
            if g is not None:
                g["evidence"] = True

    # Rule 2: a first name joins the one full name with evidence that starts with it.
    full = [k for k, g in groups.items() if " " in k and g["evidence"]]
    for k in [k for k in groups if " " not in k]:
        matches = [f for f in full if f.split()[0] == k]
        g = groups[k]
        if len(matches) == 1:
            target = groups[matches[0]]
            target["keys"] |= g["keys"]
            target["variants"] += [v for v in g["variants"] if v not in target["variants"]]
            target["facts"] += g["facts"]
            target["evidence"] = True
            del groups[k]
        else:
            g["maybe"] = matches

    owner_of = {k: g for g in groups.values() for k in g["keys"]}

    def card_of(side: str) -> dict | None:
        word = relation_of(side, owner)
        return kin.get(word) if word is not None else owner_of.get(key(side))

    seen: set[int] = set()
    for p in all_promises:
        if p["status"] not in ("open", "waiting"):
            continue
        for side, other, mine in ((p["owes"], p["owed_to"], "owes"), (p["owed_to"], p["owes"], "owed")):
            g = card_of(side)
            if g is None or any(q["id"] == p["id"] for q in g["promises"]):
                continue            # once per card, even when both sides are this person
            if mine == "owes":
                way = "owes you" if _is_owner(key(other), owner_set) else f"owes {other}"
            else:
                way = "you owe" if _is_owner(key(other), owner_set) else f"is owed by {other}"
            g["promises"].append({"id": p["id"], "way": way, "what": p["what"], "due": p["due"] or "",
                                  "status": p["status"], "origin": p["origin"] or "",
                                  "episode_id": p["episode_id"],
                                  "line": line(p["owes"], p["owed_to"], p["what"])})
            seen.add(p["id"])
    mentioned: dict[int, str] = {}
    for p in all_promises:
        for side in (p["owes"], p["owed_to"]):
            g = card_of(side)
            if g is not None:
                mentioned[id(g)] = max(mentioned.get(id(g), ""), str(p["created_at"] or "")[:10])

    # Parents links to Mum and Dad, and they back to it, when those cards exist.
    links: dict[str, list[str]] = {w: [] for w in kin}
    for word, others in KIN_LINKS.items():
        for other in others:
            if word in kin and other in kin:
                links[word].append(other.title())
                links[other].append(word.title())

    cards = []
    for g in [*groups.values(), *kin.values()]:
        if not g["evidence"]:
            continue
        facts = sorted(g["facts"], key=lambda f: (f["learnt"], f["id"]), reverse=True)
        if "word" in g:
            name = g["word"].title()
            relation = {"word": g["word"], "fact": g["variants"][0]}
            keys = sorted({g["word"], *(w for w, c in KIN_CANON.items() if c == g["word"])})
        else:
            name = _display(max(g["variants"], key=lambda v: len(key(v).split())))
            relation = {"word": "", "fact": ""}
            for f in sorted(facts, key=lambda f: not f["confirmed"]):
                hit = _RELATION.search(f["content"])
                if hit:
                    relation = {"word": hit.group(1).lower(), "fact": f["content"]}
                    break
            keys = sorted(g["keys"])
        last = max([f["learnt"] for f in facts] + [mentioned.get(id(g), ""),
                                                   _last_episode(conn, keys)])
        promises = sorted(g["promises"], key=lambda p: (p["status"] == "waiting", p["due"] == "",
                                                       p["due"], p["id"]))
        cards.append({"name": name, "variants": g["variants"], "relation": relation,
                      "facts": facts, "promises": promises, "last_mention": last,
                      "linked": sorted(links.get(g.get("word", ""), [])),
                      # full names are never merged away, so each is still in groups
                      "maybe": sorted(_display(groups[m]["variants"][0]) for m in g.get("maybe", []))})
    cards.sort(key=lambda c: c["name"])
    cards.sort(key=lambda c: c["last_mention"], reverse=True)
    return {"people": cards,
            "counts": {"people": len(cards), "facts": sum(len(c["facts"]) for c in cards),
                       "open_promises": len(seen)}}
