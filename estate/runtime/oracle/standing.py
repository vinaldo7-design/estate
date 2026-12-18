"""The standing brief: what Donna looks for, changed only on Mr Nair's approval (decision 0102).

`<home>/oracle/standing-brief.md` holds one section per desk: topics, named
sources, companies and role types, exclusions. It holds only what Mr Nair
accepts a web-facing agent knowing, so every proposed text is checked by
`selfmem.find_private` before it becomes a card.

It changes one way only. Alfred, Mr Nair or the seed below propose a text;
the proposal is a card in the in-tray (the approvals queue, tool
EDIT_TOOL); Mr Nair's approve (or edit) runs `apply`, which writes the file.
`write` refuses any call that does not name an approval it can find in the
queue, for this tool, with his verdict on it, not already used.

Until the first card is approved the desks read SEED without its Career
section, and the career desk stays off (`career_on`).
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from estate.runtime import approvals
from estate.runtime.oracle import store

EDIT_TOOL = "oracle_standing_brief"
VERDICT = ("running", "approved", "edited")   # "running": his approve is being carried out now
CAREER = "## Career"
MAX_CHARS = 8000

SEED = """# Donna's standing brief

From the owner's answers on 11 Dec 2026, 02:30 SGT. Every line here is something a
web-facing agent may know. Nothing personal.

## Estate
- First: what Mr Fox asks her to look into: where the Estate is slow and what could be upgraded.
- Topics: agent harnesses and agent loops; tool use and sandboxing; prompt caching;
  memory for agents; evals for agents; voice agents (speech to text, text to speech,
  turn taking); local models on Apple silicon.
- Learning: the general concepts of harness engineering and AI development, explained
  well, so the owner learns and the project improves. One good explainer beats three news items.
- Named sources: Anthropic engineering blog and docs; Claude Code release notes;
  OpenAI and Google DeepMind research posts; arXiv cs.CL, cs.AI and cs.LG; Simon Willison's blog.
- Goes to: Mr Fox, as proposals, and the brief.
- Exclude: funding news, opinion threads, listicles.

## AI research
- Topics: new model releases and system cards; agent benchmarks; interpretability;
  long context and memory; reasoning and test-time compute.
- Named sources: primary only. arXiv, lab blogs and papers, official release notes.
- Exclude: posts about a paper when the paper itself can be read.

## Career
- Role types: deployment strategist; forward deployed engineer or strategist; solutions
  and deployment roles at AI companies, where strategy meets the technical stack.
- Companies: LangChain; Anthropic; Google; OpenAI; Google DeepMind; Sierra; Decagon;
  and firms of the same quality and prestige with high growth potential that are hiring actively.
- Regions: London only.
- Look for: open roles, hiring announcements, growth and funding that signal hiring.
- Exclude: recruiter spam; roles outside London.

## Sport
- Football: the Premier League and the Champions League (results, fixtures, major news).
- Formula 1: race weekends, results and major news.
- Tennis: the four Grand Slams (Australian Open, Roland Garros, Wimbledon, US Open) while they are on.
- NBA: only from the run-up to the playoffs through the Finals.
- Exclude: transfer rumours with no named source.

## Markets
- Companies doing well: strong earnings, large funding rounds, fast revenue growth, major
  contracts and partnerships, especially in AI, cloud and chips, plus the day's big market moves.
- What happened and good sources to read on it. Information, not advice: never say buy, sell or hold.
- Exclude: crypto prices, penny stocks, tips and forum posts.

## News
- The latest in AI: launches, deals, policy and regulation.
- The major world news stories of the day, the ones everyone will be talking about.
- Exclude: celebrity news; crypto prices.
"""


class NotApproved(PermissionError):
    """A write to the standing brief with no approval behind it."""


def _path(home: Path) -> Path:
    return store.folder(home) / store.STANDING


def approved(home: Path) -> str:
    """The standing brief Mr Nair approved, or "" before there is one."""
    p = _path(home)
    return p.read_text(encoding="utf-8").strip() if p.is_file() else ""


def current(home: Path) -> str:
    """What the desks read: the approved brief, else the seed. The seed holds
    the owner's own answers (11 Dec), Career included, so the career desk
    runs before the first card is approved."""
    return approved(home) or SEED.strip()


def career_on(home: Path) -> bool:
    """The career desk runs while the brief it reads has a Career section.
    Approving a brief without one switches it off."""
    return CAREER in current(home)


def _check(home: Path, text: str) -> None:
    from estate.runtime.selfmem import find_private, private_terms  # noqa: PLC0415

    if not isinstance(text, str) or not text.strip():
        raise ValueError("A standing brief needs some text.")
    if len(text) > MAX_CHARS:
        raise ValueError(f"A standing brief is at most {MAX_CHARS:,} characters.")
    if (hit := find_private(text, private_terms(Path(home)))) is not None:
        from estate.runtime.oracle.requests import kind  # noqa: PLC0415

        raise ValueError(f"Refused: the text holds {kind(hit)}, and Donna shows her brief to the web.")


def propose(home: Path, text: str, by: str, why: str = "") -> int:
    """Put a new standing brief in the in-tray as a card for Mr Nair. Returns
    the card's request id. Nothing is written until he approves it."""
    _check(home, text)
    said = f"Donna's standing brief, proposed by {by}" + (f": {why}" if why else ".")
    return approvals.Store(Path(home)).queue(EDIT_TOOL, {"text": text, "by": by}, origin="oracle",
                                             said=said)


def pending(home: Path) -> list[dict]:
    return [r for r in approvals.Store(Path(home)).all(500)
            if r["tool"] == EDIT_TOOL and r["status"] == approvals.PENDING]


def seed(home: Path) -> int | None:
    """File the seeded first draft as a card, once: not while one is waiting,
    and not once a brief has been approved. Returns the card's id, or None."""
    if approved(home) or pending(home):
        return None
    return propose(home, SEED, "the build", "the first draft, from the desks in her spec")


_APPLIED = "CREATE TABLE IF NOT EXISTS standing_edits (request_id INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"


def write(home: Path, text: str, approval_id: int) -> None:
    """The only writer of the standing brief. `approval_id` must be a card for
    EDIT_TOOL carrying his verdict and not used before, and `text` must be the
    text he approved."""
    row = approvals.Store(Path(home)).get(int(approval_id)) if approval_id else None
    if row is None or row["tool"] != EDIT_TOOL:
        raise NotApproved(f"No standing-brief card {approval_id!r} in the in-tray.")
    if row["status"] not in VERDICT:
        raise NotApproved(f"Card {approval_id} is {row['status']}, not approved.")
    agreed = (row.get("run_args") or row["args"] or {}).get("text") if row["status"] != "running" else None
    if agreed is not None and agreed != text:
        raise NotApproved(f"That text is not the one approved on card {approval_id}.")
    _check(home, text)
    with closing(store.connect(home)) as conn, conn:
        conn.execute(_APPLIED)
        try:
            conn.execute("INSERT INTO standing_edits VALUES (?, ?)", (int(approval_id), store.now()))
        except sqlite3.IntegrityError:
            raise NotApproved(f"Card {approval_id} was used already.") from None
    p = _path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.strip() + "\n", encoding="utf-8")


def apply(home: Path, request_id: int, args: dict) -> str:
    """What his approve runs (estate/runtime/ship.py `runner`): write the text
    he approved, or edited, on card `request_id`."""
    text = (args or {}).get("text", "")
    try:
        write(home, text, request_id)
    except (NotApproved, ValueError) as exc:
        return f"Error: {exc}"
    return "Donna's standing brief is updated. She reads it from her next run."


def describe(home: Path) -> dict:
    """For a page: the brief as it stands, whether it is approved, the cards waiting."""
    return {"text": current(home), "approved": bool(approved(home)),
            "career_on": career_on(home), "pending": [r["id"] for r in pending(home)],
            "edits": json.loads(json.dumps(_edits(home)))}


def _edits(home: Path) -> list[dict]:
    with closing(store.connect(home)) as conn:
        conn.execute(_APPLIED)
        return [dict(r) for r in conn.execute("SELECT * FROM standing_edits ORDER BY request_id")]
