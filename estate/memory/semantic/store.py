"""Semantic memory — durable facts, keyword-searched with SQLite FTS5.

The Hermes insight from the whiteboard: "keyword top-k, no embedding". For a
single user's facts, ranked keyword search (BM25) is fast, fully local, and —
crucially for teaching — you can read the whole index with sqlite3.
This is the only fact store: the hosted ones went in decision 0052.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import UTC, date, datetime

# The scripts unicode61 does not segment. It counts these as alphanumeric but
# puts no word boundary between them, so a whole run — 「阿历克斯喜欢游泳」 — is
# indexed as ONE term. An exact match on a name inside that run can therefore
# never hit, which is why these tokens, and only these, are searched as
# prefixes. Turning *every* token into `token*` would quietly make "car" match
# "carpet": a worse failure than this one, because it still looks like it works.
_UNSEGMENTED = re.compile(
    "["
    "\u3040-\u309f"  # Hiragana
    "\u30a0-\u30ff"  # Katakana
    "\u3400-\u4dbf"  # CJK Unified Ideographs Extension A
    "\u4e00-\u9fff"  # CJK Unified Ideographs
    "\uf900-\ufaff"  # CJK Compatibility Ideographs
    "]"
)


def _fts_query(text: str, drop: frozenset[str] = frozenset()) -> str:
    r"""User text isn't a valid FTS5 query (quotes/punctuation break MATCH).
    Reduce it to `word OR word OR ...` over alphanumeric tokens.

    "Alphanumeric" has to mean what the *index* means by it. facts_fts and
    episodes_fts declare no tokenizer, so they get FTS5's default — unicode61,
    which keeps every Unicode alphanumeric and folds diacritics ("München" is
    stored as `munchen`). An ASCII-only `[a-zA-Z0-9]` disagreed with that
    index, and the index was not the side that was wrong:

      * accented Latin was truncated to a fragment — "Müller" became `ller`,
        which matches nothing, so German, French, Spanish, Portuguese, Turkish
        and Vietnamese users got silently wrong answers;
      * every non-Latin script reduced to "" — and an empty query is not a
        no-op. SqliteEpisodeStore.search() reads it as "just give me the recent
        ones", so a user asking about Сергей got an unrelated English episode
        handed to the model under the heading "Relevant memory". Alfred wasn't
        skipping memory for those users, it was confidently supplying someone
        else's.

    `[^\W_]` is the same set unicode61 keeps. Underscore is excluded because
    unicode61 treats it as a separator, so `alfred` is two terms in the
    index and has to be two terms here too, or it matches nothing.

    Everything stays lowercased, and that is load-bearing beyond tidiness:
    FTS5's AND/OR/NOT/NEAR are operators only in UPPERCASE, so lowercasing is
    what stops a user's "Alex and Bob" from parsing as a boolean expression.
    """
    words = [w for w in re.findall(r"[^\W_]{2,}", text.lower()) if w not in drop]
    if not words:
        return ""
    return " OR ".join(
        f"{w}*" if _UNSEGMENTED.search(w) else w for w in dict.fromkeys(words)
    )


# Decision 0020: the words two facts are compared on. Three letters or more,
# or any token with a digit ("40", "q1", "10k"), less the words every sentence has.
_WORD = re.compile(r"[^\W_]+")
STOP = frozenset(["a", "an", "and", "any", "anything", "are", "as", "at", "be", "been", "by", "did", "do", "does", "for", "from", "had", "has", "have", "how", "i", "in", "is", "it", "its", "me", "my", "of", "on", "or", "our", "tell", "that", "the", "their", "there", "this", "to", "us", "was", "we", "were", "what", "when", "where", "which", "who", "whom", "why", "with", "you", "your"])


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower())
            if w not in STOP and (len(w) >= 3 or any(c.isdigit() for c in w))}


def write_decision(content: str, open_facts: list[dict]) -> tuple[str, int | None]:
    """("skip", id) when an open fact already says all of it, ("update", id)
    when the new fact restates an open one more fully or changes it (a Jaccard
    overlap of 0.5 or more), else ("add", None). `open_facts` are the same
    subject's open facts, each with `id` and `content`."""
    new = words(content)
    if not new:
        return "add", None
    best, best_overlap = None, 0.0
    for fact in open_facts:
        old = words(fact["content"])
        if not old:
            continue
        if new <= old:
            return "skip", fact["id"]
        overlap = len(new & old) / len(new | old)
        if (old <= new or overlap >= 0.5) and overlap > best_overlap:
            best, best_overlap = fact["id"], overlap
    return ("update", best) if best is not None else ("add", None)


# Decision 0020: hybrid ranking. Reciprocal rank fusion over three orders of
# the BM25 candidates: BM25 with the subject weighted SUBJECT_WEIGHT to 1 over
# the body, newest learnt first, and most used first once the counts differ.
# Equal scores go to the newer fact. ESTATE_MEMORY_RANK=bm25 keeps the order
# from before, FTS5's plain rank.
RRF_K = 60
WEIGHTS = {"bm25": 1.0, "recent": 1.0, "used": 1.0}
CANDIDATES = 50
SUBJECT_WEIGHT = 3.0


def rank_mode() -> str:
    return "bm25" if os.getenv("ESTATE_MEMORY_RANK", "").strip().lower() == "bm25" else "rrf"


def fuse(rows: list) -> list:
    """`rows` in BM25 order, each with `learnt`, `id` and `used`; returns them
    in reciprocal-rank-fusion order."""
    keys = {"bm25": lambda r: r["bm"],                       # lower is better
            "recent": lambda r: _neg(r["learnt"] or ""),     # newer is better
            "used": lambda r: -(r["used"] or 0)}             # more is better
    score = [0.0] * len(rows)
    for name, key in keys.items():
        values = [key(r) for r in rows]
        for i, v in enumerate(values):
            # Equal values share a place, so a list with no signal (nothing
            # used yet) moves no fact above another.
            place = 1 + sum(1 for w in values if w < v)
            score[i] += WEIGHTS[name] / (RRF_K + place)
    return [rows[i] for i in sorted(range(len(rows)), key=lambda i: (-score[i], -rows[i]["id"]))]


def _neg(text: str) -> tuple:
    """A sort key that orders dates newest first. A bare date is read as its
    midnight, so it never outranks a later time the same day."""
    if len(text) == 10:
        text += " 00:00:00"
    return tuple(-ord(c) for c in text)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _episode_list(raw) -> list[int]:
    """A fact's episode_ids column as ints. An old or damaged value (NULL,
    not JSON, not a list, a non-number) reads as no episodes rather than
    breaking the page that shows it (decision 0056)."""
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    out = []
    for e in value:
        try:
            out.append(int(e))
        except (TypeError, ValueError):
            continue
    return out


# Decision 0087: memory keeps its sources. Where a fact was said, and by whom.
# SAID_WHERE holds the four places the brief names; another third-party source
# ('messages', 'web') is stored as given. A speaker outside SAID_BY is stored
# as '': Alfred does not know who said it.
SAID_WHERE = ("chat", "mail", "call", "told")
SAID_BY = ("owner", "inferred")


def _row_ids(values) -> list[int]:
    """chat_log ids as a list of ints, each once, in the order given. Anything
    that is not a list of numbers reads as no rows (decision 0087)."""
    out: list[int] = []
    for value in values if isinstance(values, (list, tuple)) else []:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number not in out:
            out.append(number)
    return out


def _end_date(raw) -> str | None:
    """A known end as an ISO date (YYYY-MM-DD), or None for anything else
    (decision 0087). A guess such as 'next Friday' is never stored as a date."""
    if not isinstance(raw, str) or len(raw.strip()) != 10:
        return None
    try:
        return date.fromisoformat(raw.strip()).isoformat()
    except ValueError:
        return None


def _provenance(when: str, quote: str = "", said_at: str = "", said_where: str = "",
                said_by: str = "", source_rows: list | None = None,
                ends_at: str | None = None) -> dict:
    """The decision 0087 fields as they are stored, in column order. `when` is
    the write time: a fact with a sentence or a place but no date was said then."""
    quote = str(quote or "").strip()
    said_where = str(said_where or "").strip().lower()
    said_at = str(said_at or "").strip()
    if not said_at and (quote or said_where):
        said_at = when
    said_by = str(said_by or "").strip().lower()
    return {"quote": quote, "said_at": said_at, "said_where": said_where,
            "said_by": said_by if said_by in SAID_BY else "",
            "source_rows": json.dumps(_row_ids(source_rows)),
            "ends_at": _end_date(ends_at)}


class SqliteFactStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add(self, subject: str, content: str, source: str = "user", origin: str = "", *,
            quote: str = "", said_at: str = "", said_where: str = "", said_by: str = "",
            source_rows: list | None = None, ends_at: str | None = None) -> int:
        """Store one fact as said, with no write decision; returns its id.
        Decision 0087: the keywords are where it came from (see `write`)."""
        when = _now()
        said = _provenance(when, quote, said_at, said_where, said_by, source_rows, ends_at)
        cur = self.conn.execute(
            "INSERT INTO facts (subject, content, source, origin, valid_from, learnt_at, "
            "quote, said_at, said_where, said_by, source_rows, ends_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (subject.lower().strip(), content, source, origin, when, when, *said.values()),
        )
        self.conn.commit()
        return cur.lastrowid

    def decide(self, subject: str, content: str) -> dict:
        """What `write` would do, without writing: {decision, old, confirmed},
        where `confirmed` says whether the fact an update or skip names was
        confirmed by the owner (decision 0021)."""
        open_facts = [dict(r) for r in self.conn.execute(
            "SELECT id, content, confirmed FROM facts WHERE subject = ? AND valid_to IS NULL ORDER BY id",
            (subject.lower().strip(),))]
        decision, old = write_decision(content, open_facts)
        named = next((f for f in open_facts if f["id"] == old), {})
        return {"decision": decision, "old": old, "old_content": named.get("content"),
                "confirmed": bool(named.get("confirmed"))}

    def write(self, subject: str, content: str, source: str = "user", origin: str = "",
              learnt_at: str | None = None, synced: int = 1, scope: str = "global",
              episode_ids: list | None = None, confirmed: bool = False, *,
              quote: str = "", said_at: str = "", said_where: str = "", said_by: str = "",
              source_rows: list | None = None, ends_at: str | None = None) -> dict:
        """Decision 0020: store a fact after comparing it with the subject's
        open facts. Returns {decision, id, replaced}: a skip names the fact
        that already says it; an update closes the fact it replaces, which
        stays in the table as history. Decision 0021: `episode_ids` are the
        episodes it came from (a skip adds them to the fact that says it), and
        `confirmed` marks a fact the owner asked for.

        Decision 0087: `quote` is the sentence the fact was taken from,
        `said_at` when it was said (the write time when left blank),
        `said_where` the place (see SAID_WHERE), `said_by` one of SAID_BY,
        `source_rows` the chat_log ids behind it and `ends_at` a known end
        date, YYYY-MM-DD. A skip fills the blanks of the fact that already
        says it and never replaces a value that fact has."""
        subject = subject.lower().strip()
        plan = self.decide(subject, content)
        decision, old = plan["decision"], plan["old"]
        episode_ids = [int(e) for e in (episode_ids or [])]
        when = learnt_at or _now()
        said = _provenance(when, quote, said_at, said_where, said_by, source_rows, ends_at)
        if decision == "skip":
            if episode_ids or confirmed:
                self._add_sources(old, episode_ids, confirmed)
            self._fill_provenance(old, said)
            return {"decision": "skip", "id": old, "replaced": None}
        cur = self.conn.execute(
            "INSERT INTO facts (subject, content, source, synced, scope, origin, valid_from, "
            "learnt_at, episode_ids, confirmed, quote, said_at, said_where, said_by, "
            "source_rows, ends_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (subject, content, source, synced, scope, origin, when, when,
             json.dumps(episode_ids), int(bool(confirmed)), *said.values()))
        if decision == "update":
            self.conn.execute(
                "UPDATE facts SET valid_to = ?, superseded_by = ? WHERE id = ? AND valid_to IS NULL",
                (when, cur.lastrowid, old))
        self.conn.commit()
        return {"decision": decision, "id": cur.lastrowid, "replaced": old}

    def _add_sources(self, fact_id: int, episode_ids: list[int], confirmed: bool) -> None:
        row = self.conn.execute("SELECT episode_ids FROM facts WHERE id = ?", (fact_id,)).fetchone()
        have = json.loads((row["episode_ids"] if row else None) or "[]")
        merged = have + [e for e in episode_ids if e not in have]
        self.conn.execute("UPDATE facts SET episode_ids = ?, confirmed = MAX(COALESCE(confirmed, 0), ?) "
                          "WHERE id = ?", (json.dumps(merged), int(bool(confirmed)), fact_id))
        self.conn.commit()

    def _fill_provenance(self, fact_id: int, said: dict) -> None:
        """Decision 0087: a repeat of a fact may know what the first telling
        did not. Each blank field of the stored fact takes the new value; a
        field that has a value is never replaced. The chat rows are merged."""
        row = self.conn.execute(
            "SELECT quote, said_at, said_where, said_by, source_rows, ends_at FROM facts WHERE id = ?",
            (fact_id,)).fetchone()
        if row is None:
            return
        names = ("quote", "said_at", "said_where", "said_by", "ends_at")
        kept = {name: row[name] or said[name] for name in names}
        have = _episode_list(row["source_rows"])
        rows = _row_ids(have + json.loads(said["source_rows"]))
        if rows == have and all(kept[name] == row[name] for name in names):
            return   # the repeat knew nothing new
        self.conn.execute(
            "UPDATE facts SET quote = ?, said_at = ?, said_where = ?, said_by = ?, ends_at = ?, "
            "source_rows = ? WHERE id = ?", (*kept.values(), json.dumps(rows), fact_id))
        self.conn.commit()

    # --- decision 0021: facts that wait for the owner, in pending_facts. The
    # prompt never reads that table, so nothing waiting is ever used.
    def hold(self, subject: str, content: str, reason: str, origin: str = "",
             contradicts: int | None = None, episode_ids: list | None = None, *,
             quote: str = "", said_at: str = "", said_where: str = "", said_by: str = "",
             source_rows: list | None = None, ends_at: str | None = None) -> int:
        """One waiting fact; the same subject and text already waiting is
        not added twice, so a page read in every batch nudges once. Decision
        0087: it waits with where it came from (see `write`)."""
        same = self.conn.execute(
            "SELECT id FROM pending_facts WHERE subject = ? AND content = ? AND status = 'waiting'",
            (subject.lower().strip(), content)).fetchone()
        if same:
            return same["id"]
        said = _provenance(_now(), quote, said_at, said_where, said_by, source_rows, ends_at)
        cur = self.conn.execute(
            "INSERT INTO pending_facts (subject, content, reason, origin, contradicts, episode_ids, "
            "quote, said_at, said_where, said_by, source_rows, ends_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (subject.lower().strip(), content, reason, origin, contradicts,
             json.dumps([int(e) for e in (episode_ids or [])]), *said.values()))
        self.conn.commit()
        return cur.lastrowid

    def pending(self) -> list[dict]:
        """The facts waiting for the owner, oldest first, each with the
        confirmed fact it would replace when there is one, and where it came
        from (decision 0087; `source_rows` is a list of chat_log ids)."""
        rows = self.conn.execute(
            "SELECT p.id, p.subject, p.content, p.reason, p.origin, p.contradicts, p.episode_ids, "
            "p.created_at, p.quote, p.said_at, p.said_where, p.said_by, p.source_rows, p.ends_at, "
            "f.content AS contradicts_content FROM pending_facts p "
            "LEFT JOIN facts f ON f.id = p.contradicts WHERE p.status = 'waiting' ORDER BY p.id").fetchall()
        out = [dict(r) for r in rows]
        for r in out:
            r["source_rows"] = _episode_list(r["source_rows"])
        return out

    def decide_pending(self, pending_id: int, verb: str) -> dict:
        """The owner's verdict on one waiting fact. 'confirm' writes it as a
        confirmed fact, closing the fact it contradicts; 'reject' keeps the
        row as rejected. Either way nothing is deleted."""
        row = self.conn.execute("SELECT * FROM pending_facts WHERE id = ? AND status = 'waiting'",
                                (pending_id,)).fetchone()
        if row is None or verb not in ("confirm", "reject"):
            return {"ok": False, "error": "no such waiting fact, or the verb is not confirm or reject"}
        fact_id = None
        if verb == "confirm":
            # synced=0: the next consolidation sends it to Shared Memory, when
            # one is connected, as it does every kept fact (spec 006)
            written = self.write(row["subject"], row["content"], source="owner-confirmed",
                                 origin=row["origin"] or "", confirmed=True, synced=0,
                                 episode_ids=json.loads(row["episode_ids"] or "[]"),
                                 # decision 0087: it keeps where it came from
                                 quote=row["quote"], said_at=row["said_at"],
                                 said_where=row["said_where"], said_by=row["said_by"],
                                 source_rows=_episode_list(row["source_rows"]),
                                 ends_at=row["ends_at"])
            fact_id = written["id"]
            if row["contradicts"] and written["decision"] != "skip" and row["contradicts"] != fact_id:
                self.conn.execute(
                    "UPDATE facts SET valid_to = ?, superseded_by = ? WHERE id = ? AND valid_to IS NULL",
                    (_now(), fact_id, row["contradicts"]))
        self.conn.execute("UPDATE pending_facts SET status = ?, decided_at = ?, fact_id = ? WHERE id = ?",
                          ("confirmed" if verb == "confirm" else "rejected", _now(), fact_id, pending_id))
        self.conn.commit()
        return {"ok": True, "fact_id": fact_id}

    def history(self, fact_id: int) -> list[dict]:
        """The versions a fact replaced, newest first."""
        out, current = [], fact_id
        for _ in range(50):
            row = self.conn.execute(
                "SELECT id, subject, content, COALESCE(valid_from, created_at) AS valid_from, "
                "valid_to, superseded_by FROM facts WHERE superseded_by = ? ORDER BY id DESC LIMIT 1",
                (current,)).fetchone()
            if row is None:
                break
            out.append(dict(row))
            current = row["id"]
        return out

    def origins(self, lines: list[str]) -> list[tuple[str, str]]:
        """(origin, line) for each line `search` returned whose fact was
        written from someone else's mail (decision 0003). Lines of facts
        with no origin are left out."""
        out = []
        for line in lines:
            if not line.startswith("[") or "] " not in line:
                continue
            subject, content = line[1:].split("] ", 1)
            row = self.conn.execute(
                "SELECT origin FROM facts WHERE subject = ? AND content = ? AND origin != '' LIMIT 1",
                (subject, content),
            ).fetchone()
            if row:
                out.append((row["origin"], line))
        return out

    # --- spec 006: kept facts on their way to Shared Memory. Stored unsynced
    # first and marked once the send succeeds, so a send that fails, or a
    # process that dies mid-send, leaves the fact waiting for the next try.
    def add_unsynced(self, subject: str, content: str, scope: str,
                     source: str = "consolidation", origin: str = "") -> int:
        when = _now()
        cur = self.conn.execute(
            "INSERT INTO facts (subject, content, source, synced, scope, origin, valid_from, "
            "learnt_at) VALUES (?,?,?,0,?,?,?,?)",
            (subject.lower().strip(), content, source, scope, origin, when, when),
        )
        self.conn.commit()
        return cur.lastrowid

    def unsynced(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, subject, content, scope FROM facts WHERE synced = 0 ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_synced(self, fact_id: int) -> None:
        self.conn.execute("UPDATE facts SET synced = 1 WHERE id = ?", (fact_id,))
        self.conn.commit()

    def _ranked(self, fts: str, top_k: int) -> list:
        """Open facts matching `fts`, best first, in the ranking mode set."""
        if rank_mode() == "bm25":
            return self.conn.execute(
                "SELECT f.id, f.subject, f.content FROM facts_fts JOIN facts f "
                "ON f.id = facts_fts.rowid WHERE facts_fts MATCH ? AND f.valid_to IS NULL "
                "ORDER BY rank LIMIT ?", (fts, top_k)).fetchall()
        rows = self.conn.execute(
            "SELECT f.id, f.subject, f.content, COALESCE(f.learnt_at, f.created_at) AS learnt, "
            "f.used, bm25(facts_fts, ?, 1.0) AS bm FROM facts_fts JOIN facts f ON f.id = facts_fts.rowid "
            "WHERE facts_fts MATCH ? AND f.valid_to IS NULL "
            "ORDER BY bm LIMIT ?",
            (SUBJECT_WEIGHT, fts, CANDIDATES)).fetchall()
        return fuse(rows)[:top_k]

    @staticmethod
    def _query(text: str) -> str:
        # In the hybrid mode, question words are dropped: "who is my dentist"
        # with no dentist stored finds nothing, not every fact holding "is".
        return _fts_query(text) if rank_mode() == "bm25" else _fts_query(text, STOP)

    def search(self, query: str, top_k: int = 4) -> list[str]:
        fts = self._query(query)
        if not fts:
            return []
        return [f"[{r['subject']}] {r['content']}" for r in self._ranked(fts, top_k)]

    def mark_used(self, lines: list[str]) -> None:
        """Count one use for each `[subject] content` line put in a prompt,
        and stamp when (decision 0087: `last_used`)."""
        when = _now()
        for line in lines:
            if line.startswith("[") and "] " in line:
                subject, content = line[1:].split("] ", 1)
                self.conn.execute("UPDATE facts SET used = COALESCE(used, 0) + 1, last_used = ? "
                                  "WHERE subject = ? AND content = ? AND valid_to IS NULL",
                                  (when, subject, content))
        self.conn.commit()

    # --- CRUD: humans (dashboard) and the agent (manage_memory tool) edit memory.
    # The facts_au / facts_ad triggers keep the FTS index in sync automatically.
    # Decision 0020: only open facts; closed ones are history().
    def list(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, subject, content, source, created_at FROM facts WHERE valid_to IS NULL "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def search_with_ids(self, query: str, top_k: int = 8) -> list[dict]:
        fts = self._query(query)
        if not fts:
            return self.list(top_k)
        return [{"id": r["id"], "subject": r["subject"], "content": r["content"]}
                for r in self._ranked(fts, top_k)]

    def update(self, fact_id: int, content: str, subject: str | None = None) -> bool:
        """An edit by a person or manage_memory. Decision 0087: it replaces and
        never overwrites. A new open fact takes the new text (and subject, when
        one is given) and counts as learnt now; the old fact is closed, points
        at the new one and stays as history. The new fact keeps the old one's
        source, origin, scope, episodes, confirmation and known end, but no
        quote, date, place or speaker: the old sentence did not say the new
        text. True when an open fact with that id existed, else False.

        Shared Memory (spec 006): the new fact takes the old one's `synced`
        and the closed one is marked sent, so an edit to a fact still waiting
        to be sent leaves the new text waiting and never the old."""
        old = self.conn.execute("SELECT * FROM facts WHERE id = ? AND valid_to IS NULL",
                                (fact_id,)).fetchone()
        if old is None:
            return False
        when = _now()
        new_subject = old["subject"] if subject is None else subject.lower().strip()
        cur = self.conn.execute(
            "INSERT INTO facts (subject, content, source, synced, scope, origin, valid_from, "
            "learnt_at, episode_ids, confirmed, ends_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (new_subject, content, old["source"], old["synced"], old["scope"], old["origin"],
             when, when, old["episode_ids"] or "[]", old["confirmed"] or 0, old["ends_at"]))
        self.conn.execute(
            "UPDATE facts SET valid_to = ?, superseded_by = ?, synced = 1 WHERE id = ?",
            (when, cur.lastrowid, fact_id))
        self.conn.commit()
        return True

    def delete(self, fact_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM facts WHERE id=?", (fact_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # --- decision 0056: "Your file" on the Memory page. The owner's three
    # buttons, each keeping history the bi-temporal way (decision 0020).
    def file(self) -> list[dict]:
        """Every open fact, grouped by topic (its subject), each with where it
        came from: source, origin, confirmed, and the episodes it was kept
        with (date and channel). Decision 0087: also its quote, said_at,
        said_where, said_by and ends_at, `ended` (True when the known end is
        before today) and `history`, the versions it replaced. Topics and
        facts newest first. Reads only."""
        rows = [dict(r) for r in self.conn.execute(
            "SELECT id, subject, content, source, origin, confirmed, episode_ids, "
            "quote, said_at, said_where, said_by, ends_at, "
            "COALESCE(learnt_at, created_at) AS learnt FROM facts WHERE valid_to IS NULL "
            "ORDER BY learnt DESC, id DESC")]
        today = date.today().isoformat()
        for r in rows:
            r["episode_ids"] = _episode_list(r["episode_ids"])
        ids = {e for r in rows for e in r["episode_ids"]}
        episodes = {}
        if ids:
            marks = ",".join("?" * len(ids))
            episodes = {e["id"]: dict(e) for e in self.conn.execute(
                f"SELECT id, happened_at, channel FROM episodes WHERE id IN ({marks})", sorted(ids))}
        topics: dict[str, list[dict]] = {}
        for r in rows:
            r["confirmed"] = bool(r["confirmed"])
            r["origin"] = r["origin"] or ""
            r["episodes"] = [episodes[e] for e in r.pop("episode_ids") if e in episodes]
            for name in ("quote", "said_at", "said_where", "said_by"):
                r[name] = r[name] or ""
            # ISO dates sort as text, so a plain comparison reads the calendar
            r["ended"] = bool(r["ends_at"]) and r["ends_at"] < today
            r["history"] = self.history(r["id"])
            topics.setdefault(r.pop("subject"), []).append(r)
        return [{"topic": t, "facts": fs} for t, fs in topics.items()]

    def retired(self, limit: int = 200) -> list[dict]:
        """Decision 0087: history stays readable. Closed facts, newest closed
        first, each with the text that replaced it (`replaced_by`, None when
        it was forgotten with no successor). Reads only."""
        rows = self.conn.execute(
            "SELECT f.id, f.subject, f.content, COALESCE(f.valid_from, f.created_at) AS valid_from, "
            "f.valid_to, f.superseded_by, s.content AS replaced_by FROM facts f "
            "LEFT JOIN facts s ON s.id = f.superseded_by WHERE f.valid_to IS NOT NULL "
            "ORDER BY f.valid_to DESC, f.id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def confirm(self, fact_id: int) -> bool:
        """The owner says an open fact is right (decision 0021)."""
        cur = self.conn.execute("UPDATE facts SET confirmed = 1 WHERE id = ? AND valid_to IS NULL",
                                (fact_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def correct(self, fact_id: int, content: str, subject: str | None = None) -> dict:
        """The owner's correction: a new confirmed fact in his words, with the
        old fact's episodes, and the old fact closed and pointing at it. The
        old text stays as history. Not sent to Shared Memory (synced = 1).
        Decision 0087: the correction is its own sentence, told by the owner
        now."""
        content = (content or "").strip()
        old = self.conn.execute("SELECT * FROM facts WHERE id = ? AND valid_to IS NULL",
                                (fact_id,)).fetchone()
        if old is None or not content:
            return {"ok": False, "error": "no such open fact, or the correction is empty"}
        when = _now()
        cur = self.conn.execute(
            "INSERT INTO facts (subject, content, source, origin, valid_from, learnt_at, "
            "episode_ids, confirmed, quote, said_at, said_where, said_by) "
            "VALUES (?,?,?,?,?,?,?,1,?,?,'told','owner')",
            ((subject or old["subject"]).lower().strip(), content, "owner-corrected", "",
             when, when, old["episode_ids"] or "[]", content, when))
        self.conn.execute("UPDATE facts SET valid_to = ?, superseded_by = ? WHERE id = ?",
                          (when, cur.lastrowid, fact_id))
        self.conn.commit()
        return {"ok": True, "id": cur.lastrowid, "replaced": fact_id}

    def forget(self, fact_id: int) -> bool:
        """Close an open fact with no successor. The row stays as history and
        is never searched again; nothing is deleted."""
        cur = self.conn.execute(
            "UPDATE facts SET valid_to = ?, superseded_by = NULL WHERE id = ? AND valid_to IS NULL",
            (_now(), fact_id))
        self.conn.commit()
        return cur.rowcount > 0
