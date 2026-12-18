"""A card's headline, built by code: who asked, and what approving does (decision 0273).

Every card that is not a build gets one line before its detail:

    Alfred: Sends this text to Rosa.
    Drafted by Donna: Sends this text to a number ending 192.

The words come from the call's own arguments, never from the model, so a
headline cannot print a number when a name is known, or carry an emoji from
the contact's name. Then the card shows the agent's reason and the body, quoted
byte for byte.
"""

from __future__ import annotations

import sqlite3
import unicodedata

DONNA = frozenset({"oracle", "donna"})
FOX = frozenset({"fox", "lucius"})
TEXTS = frozenset({"send_message", "send_imessage", "draft_imessage", "draft_whatsapp"})
EMAILS = frozenset({"send_email", "draft_email"})
DOES = {
    "send_message": "Sends this message to {to}",
    "send_imessage": "Sends this text to {to}",
    "draft_imessage": "Drafts this iMessage to {to}",
    "draft_whatsapp": "Drafts this WhatsApp message to {to}",
    "create_event": "Puts \"{title}\" on your calendar",
    "save_note": "Saves this fact to your memory",
    "update_soul": "Adds this standing rule",
    "create_skill": "Adds the skill \"{name}\"",
    "edit_skill": "Changes the skill \"{name}\"",
    "manage_memory": "Changes your memory",
    "move_to_trash": "Moves this to the trash",
    "send_email": "Sends this email to {to}",
    "draft_email": "Drafts this email to {to}",
    "oracle_standing_brief": "Changes what Donna looks for each night",
    "create_reminder": "Adds a reminder to Apple Reminders",
    "create_note": "Adds a note to Apple Notes",
    "run_command": "Runs a command in a sealed container on the Mac",
    "schedule_task": "Sets up a task that runs on a schedule",
    "read_page": "Opens a web page",
    "remember": "Saves this to Shared Memory",
    "pass_to_fox": "Hands this build to Fox",
}
# Any other card still says what it does in words, never by the tool's name.
OTHER = "Does what the details below say"
# The argument quoted byte for byte under the headline, by tool; any other
# card quotes its "body" when it has one.
QUOTED = {"save_note": "content", "update_soul": "rule", "oracle_standing_brief": "text"}


def who(args: dict, origin: str = "") -> str:
    """Who asked: "Drafted by Donna", "Fox" or "Alfred": the signer in the
    call's arguments, else the agent whose turn queued the card."""
    agent = str((args or {}).get("agent") or origin or "").strip().lower()
    if agent in DONNA:
        return "Drafted by Donna"
    return "Fox" if agent in FOX else "Alfred"


def plain_name(name: str) -> str:
    """A contact's name with its emoji and joiners taken out."""
    kept = "".join(c for c in str(name or "")
                   if unicodedata.category(c) not in ("So", "Sk", "Cs", "Co")
                   and c not in "‍️︎")
    return " ".join(kept.split())


def _names() -> dict[str, str]:
    from estate.tools import imessage  # noqa: PLC0415
    try:
        return imessage.contact_names()
    except (sqlite3.Error, OSError):
        return {}


def recipient(to: str, names: dict[str, str] | None = None) -> str:
    """The contact's name when it is known, else "a number ending 192"."""
    from estate.tools import imessage  # noqa: PLC0415
    to = str(to or "").strip()
    if not to:
        return "someone not named"
    name = plain_name((names if names is not None else _names()).get(imessage._key(to), ""))
    if name:
        return name
    if "@" in to:
        return to
    digits = "".join(c for c in to if c.isdigit())
    return f"a number ending {digits[-3:]}" if len(digits) >= 3 else "an unknown contact"


def headline(name: str, args: dict | None, names: dict[str, str] | None = None,
             origin: str = "") -> dict:
    """{"who", "what", "reason", "quote", "text"} for a non-build card; {} for a build."""
    a = args if isinstance(args, dict) else {}
    if name == "merge_pr":
        return {}
    form = DOES.get(name, OTHER)
    if name in TEXTS and a.get("chat_id") not in (None, ""):
        what = form.format(to="a group conversation")
    elif name in TEXTS or name in EMAILS:
        what = form.format(to=recipient(a.get("to") or "", names))
    else:
        what = form.format(title=a.get("title", "an event"), name=a.get("name", "?"))
    quote = a.get(QUOTED.get(name, "body"))
    out = {"who": who(a, origin), "what": what, "reason": str(a.get("reason") or "").strip(),
           "quote": quote if isinstance(quote, str) else ""}
    out["text"] = f"{out['who']}: {what}."
    return out


def summary(name: str, args: dict | None, origin: str = "") -> str:
    """The line a card opens with: a build keeps its merge sentence, every other
    card its headline (decision 0273, job 98). approvals.summary is this."""
    from estate.runtime.merge_card import merge_sentence  # noqa: PLC0415

    if name == "merge_pr":
        return merge_sentence(args if isinstance(args, dict) else {})
    return headline(name, args, None, origin)["text"]


def annotate(rows: list[dict]) -> None:
    """Give each non-build row of the approvals listing its headline, as the
    row's summary: the line every card opens with. approvals.summary's own line,
    written when the card was queued, is kept as "detail" for the spoken ask and the Files list."""
    names = _names() if any(r.get("tool") in TEXTS for r in rows) else {}
    for row in rows:
        if hl := headline(row.get("tool", ""), row.get("args"), names, str(row.get("origin") or "")):
            row["headline"] = hl
            row["detail"] = row.get("summary") or ""
            row["summary"] = hl["text"]


def card_skill(queued: int = 1) -> str:
    """The explain-a-card procedure, read by Alfred with the first card he
    raises in a turn (``queued`` is 1), so he tells the owner what it does."""
    if queued != 1:
        return ""
    from estate.runtime import agent_skills  # noqa: PLC0415
    body = agent_skills.load("alfred", "explain-a-card")
    return f"\n\nHow to tell the owner about this card:\n\n{body}" if body else ""
