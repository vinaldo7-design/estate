"""The inbox sorter: each message into one of six categories (decision 0007).

Rules first, in a fixed order, then an optional model pass for the leftovers:

  1. travel      a known travel sender domain, or a travel word in the subject
  2. bills       a known billing sender domain, or a billing word in the subject
  3. newsletters a List-Unsubscribe or List-Id header, or a newsletter domain
  4. noise       Gmail's promotions or social label, or a no-reply sender
  5. reply       a person's mail that asks something
  6. people      a person's mail that does not
  7. leftovers   `classify(message)` when given, accepted only when it is
                 exactly one of CATEGORIES; otherwise noise

Mail text is third-party data. The sorter reads it to match OUR word lists and
nothing else: the text never becomes an instruction, a lesson or a fact. The
`why` stored with each row is written by this code (a rule, a domain or word
from the lists below, or "model pass"), never copied from the mail.

`<home>/inbox.db` keeps one row per message: id, category, why, link and when
it was sorted. No subject, sender, snippet or body.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

FILE = "inbox.db"

# key -> the label the owner reads, in the order the page lists them
CATEGORIES = {
    "reply": "Needs a reply",
    "bills": "Bills and receipts",
    "travel": "Travel",
    "people": "People",
    "newsletters": "Newsletters",
    "noise": "Noise",
}

TRAVEL_DOMAINS = ("booking.com", "airbnb.com", "expedia.com", "britishairways.com", "ba.com",
                  "singaporeair.com", "emirates.com", "easyjet.com", "ryanair.com", "trainline.com",
                  "eurostar.com", "uber.com", "grab.com", "hotels.com", "agoda.com", "qantas.com")
TRAVEL_WORDS = ("flight", "boarding pass", "itinerary", "booking confirmation", "your trip",
                "check-in", "reservation", "e-ticket", "hotel")
BILL_DOMAINS = ("paypal.com", "stripe.com", "amazon.com", "amazon.co.uk", "apple.com",
                "octopus.energy", "thameswater.co.uk", "hmrc.gov.uk", "monzo.com", "revolut.com")
BILL_WORDS = ("invoice", "receipt", "payment", "your bill", "statement", "order confirmation",
              "your order", "subscription renewal", "direct debit")
NEWSLETTER_DOMAINS = ("substack.com", "mailchimp.com", "beehiiv.com", "list-manage.com")
NOISE_LABELS = ("CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL")
NO_REPLY = re.compile(r"\b(no-?reply|do-?not-?reply|notifications?|mailer-daemon|alerts?)@", re.IGNORECASE)
ASKS = ("?", "can you", "could you", "would you", "let me know", "please reply",
        "are you free", "what do you think", "please confirm")

SCHEMA = """CREATE TABLE IF NOT EXISTS sorted (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    why TEXT NOT NULL,
    link TEXT NOT NULL,
    sorted_at TEXT NOT NULL
)"""


def domain(sender: str) -> str:
    """The domain of a From header: 'A <a@b.example>' -> 'b.example'."""
    m = re.search(r"@([A-Za-z0-9.-]+)", sender or "")
    return m.group(1).lower().rstrip(".") if m else ""


def _known(dom: str, domains: tuple[str, ...]) -> str:
    """The listed domain this sender's domain is, or is under, or ""."""
    return next((d for d in domains if dom == d or dom.endswith("." + d)), "")


def _word(text: str, words: tuple[str, ...]) -> str:
    low = (text or "").lower()
    return next((w for w in words if w in low), "")


def by_rules(message: dict) -> tuple[str, str] | None:
    """(category, why) from the rules, or None for a leftover."""
    sender = message.get("from", "")
    dom = domain(sender)
    subject = message.get("subject", "")
    if d := _known(dom, TRAVEL_DOMAINS):
        return "travel", f"sender domain {d}"
    if w := _word(subject, TRAVEL_WORDS):
        return "travel", f"subject word '{w}'"
    if d := _known(dom, BILL_DOMAINS):
        return "bills", f"sender domain {d}"
    if w := _word(subject, BILL_WORDS):
        return "bills", f"subject word '{w}'"
    if message.get("list_unsubscribe") or message.get("list_id"):
        return "newsletters", "List-Unsubscribe or List-Id header"
    if d := _known(dom, NEWSLETTER_DOMAINS):
        return "newsletters", f"sender domain {d}"
    labels = set(message.get("labels") or [])
    if label := next((x for x in NOISE_LABELS if x in labels), ""):
        return "noise", f"Gmail label {label}"
    if NO_REPLY.search(sender):
        return None   # automated, and no rule above placed it
    if not dom:
        return None
    if w := _word(subject + " " + message.get("snippet", ""), ASKS):
        return "reply", f"a person's mail that asks ('{w}')"
    return "people", "a person's mail"


def sort_one(message: dict, classify: Callable[[dict], str] | None = None) -> tuple[str, str]:
    """(category, why) for one message summary (estate/tools/gmail.summary)."""
    found = by_rules(message)
    if found:
        return found
    if classify is not None:
        try:
            answer = str(classify(message) or "").strip().lower()
        except Exception:
            answer = ""
        if answer in CATEGORIES:
            return answer, "model pass"
        return "noise", "model pass gave no category"
    return "noise", "no rule matched"


def sort(messages: list[dict], classify: Callable[[dict], str] | None = None) -> list[dict]:
    """One row per message: id, category, why, link. Nothing else is kept."""
    rows = []
    for m in messages:
        category, why = sort_one(m, classify)
        rows.append({"id": str(m.get("id", "")), "category": category, "why": why,
                     "link": str(m.get("link", ""))})
    return rows


class Store:
    """The sorted copy, in <home>/inbox.db. Ids, categories, reasons, links."""

    def __init__(self, home: Path):
        self.path = Path(home) / FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(SCHEMA)

    def save(self, rows: list[dict]) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executemany(
                "INSERT OR REPLACE INTO sorted (id, category, why, link, sorted_at) VALUES (?, ?, ?, ?, ?)",
                [(r["id"], r["category"], r["why"], r["link"], now) for r in rows if r.get("id")])

    def all(self) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute("SELECT * FROM sorted ORDER BY sorted_at DESC, id")]


def counts(rows: list[dict]) -> dict[str, int]:
    out = dict.fromkeys(CATEGORIES, 0)
    for r in rows:
        out[r["category"]] = out.get(r["category"], 0) + 1
    return out


def listing(home: Path) -> dict:
    """GET /api/inbox: every stored row, grouped by category, in page order."""
    rows = Store(home).all()
    return {"categories": [{"key": k, "label": label, "rows": [r for r in rows if r["category"] == k]}
                           for k, label in CATEGORIES.items()],
            "total": len(rows)}


def run(home: Path, service=None, limit: int = 50,
        classify: Callable[[dict], str] | None = None) -> str:
    """The /inbox reply: fetch recent mail, sort it, save the rows, count them.
    A sentence when Gmail is not usable, as the tools answer."""
    from estate.tools import gmail

    if service is None:
        service, why = gmail.service_for(home)
        if service is None:
            return why
    try:
        messages = gmail.fetch(service, limit)
    except Exception as exc:
        return f"Gmail unavailable ({type(exc).__name__}: {str(exc)[:120]})"
    rows = sort(messages, classify)
    Store(home).save(rows)
    n = counts(rows)
    lines = [f"Sorted {len(rows)} recent messages (read-only; nothing in Gmail was changed):"]
    lines += [f"- {CATEGORIES[k]}: {n[k]}" for k in CATEGORIES]
    lines.append("The Inbox page lists each one with a link to open it in Gmail.")
    return "\n".join(lines)
