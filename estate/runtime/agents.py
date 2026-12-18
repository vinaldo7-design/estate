"""The agent registry: who lives in the house, and who may call whom (decision 0070).

Four profiles today. `alfred` is the butler, everything Alfred has always
been. `fox` is Lucius Fox, the house's only builder. `oracle` is Donna,
the Estate's researcher by day and by night and its only reader of the open
web (decision 0101);
she has no name rule yet, so no message is routed to her. `gordon` is the
Estate's inspector, who certifies work he did not do and changes nothing
(decision 0111); no message is routed to him either. Each profile has its
own folder under <home>/agents/<name>/ and a persona file there, and an
allowlist of the agents it may call.

Who a message is for is a rule written in code, never a model's guess:
a message whose first word is "Fox" or "Lucius" (with or without a comma,
colon or dash), or the /fox command, is Fox's.
Everything else is Alfred's, as before. Decision 0074 makes `route` the one
rule every door uses: a handover ("put me through to Fox"), then the name,
then the agent the owner picked.

Phase 0 leaves Alfred byte-identical, so his persona still lives where it
always has, at <home>/SOUL.md (estate/runtime/session.py). Moving it into
his folder is a later phase's job.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ALFRED, FOX, ORACLE, GORDON = "alfred", "fox", "oracle", "gordon"
FOLDER = "agents"
PERSONAS = Path(__file__).resolve().parent / "personas"   # shipped defaults
# Shipped defaults that have since been replaced. A copy in the agent's folder
# that is still byte for byte one of these was never edited by the owner, so
# it is refreshed to the new default; an edited copy is never touched.
OLD_DEFAULTS = {
    "FOX.md": {"b03bbdbf4ad775da638395cccce90caae1cbef47603511b8a3c7477c1e8b89d0",   # before the Estate persona, 2026-12-10
               "b9379e6d0e4d52cd6614f762148307cdb467ea12c753e9dece97a5ffab9108f1",    # "You are Lucius Fox", 2026-12-12
               "23a58b273d55ac1e53d14dfde95a77e8afb3e87d0c8799a109742c6804c007ee",    # before texting, 2026-12-13
               "69dde4c69c979af0b99db82a698dc14c00d199b3c2937b9a93d35349640de115",    # with texting, before "Lucius or Fox", 2026-12-14
               "939662000f851616239e6bc07fa4cfee04375c62d8a5ef5c756398e9d09dbbac"},   # before "Introduce yourself naturally", decision 0262, 2026-12-15
    "GORDON.md": {"7dd6cd900b5e0fc3616f8a712d4801f093ffe47c5c6e436277b09f06015b5c95",   # "Vinay as Mr Nair", 2026-12-14
                  "0919404815324ceebf91d8697b226a14a3ff26f3902f1c2faa15e79aacaaac28"},  # "Do not suggest the fix", 2026-12-18
    "ORACLE.md": {"5fab26bc114f47f574552b69f715c1f0eb9776e9093f41dd2921f9f3e553a54a",   # "You are Oracle", before Donna, 2026-12-11
                  "54bf9eab6772faba4489d7ad4a8a22aa32c6897b55d056e121c89099f846debb",   # Donna before essay help, 2026-12-13
                  "7f177f4d122020828db815ae80178e74aae502146d4269b4faa4a6dc68fed386",   # Donna with texting, before essay help, 2026-12-14
                  "a5aa3c3d95a73edb37cee975330d5d12df200a442dcfd5bd3c6c7b6c0be96161"},  # before "Introduce yourself naturally", decision 0262, 2026-12-15
}


@dataclass(frozen=True)
class Profile:
    name: str
    persona: str              # the persona file's name in the agent's folder
    calls: tuple[str, ...]    # the agents this one may call: the allowlist
    persona_tokens: int = 0   # the persona's cap; 0 means another module caps it


PROFILES: dict[str, Profile] = {
    # Alfred may pass a build to Fox when the owner asks (Phase 5 adds the tool).
    ALFRED: Profile(ALFRED, "SOUL.md", calls=(FOX,)),
    # Fox calls nobody: he answers the owner, and his subagents are his own.
    FOX: Profile(FOX, "FOX.md", calls=(), persona_tokens=500),
    # Donna calls nobody either: what she files is data for the others,
    # never a call (decision 0101). Her tools are estate/runtime/oracle/profile.py.
    ORACLE: Profile(ORACLE, "ORACLE.md", calls=(), persona_tokens=500),
    # Gordon calls nobody: a verdict is a record, never a call or an action
    # (decision 0111). His tools are estate/runtime/gordon/profile.py.
    GORDON: Profile(GORDON, "GORDON.md", calls=(), persona_tokens=500),
}


def profile(name: str) -> Profile:
    if name not in PROFILES:
        raise KeyError(f"no agent called {name!r}; the house has {', '.join(PROFILES)}")
    return PROFILES[name]


def folder(home: Path, name: str) -> Path:
    """<home>/agents/<name>/: the agent's own folder. Not created here."""
    return Path(home) / FOLDER / profile(name).name


def may_call(caller: str, callee: str) -> bool:
    """True when `caller`'s allowlist names `callee`. Unknown agents call nobody."""
    return caller in PROFILES and callee in PROFILES[caller].calls


def _sha(data: bytes) -> str:
    import hashlib  # noqa: PLC0415

    return hashlib.sha256(data).hexdigest()


def persona(home: Path, name: str) -> str:
    """The agent's persona, from its folder, capped at its token limit.

    The first read copies the shipped default into the folder, so the owner
    can edit it there. A persona over its cap is cut, with a line saying so,
    and the file is left as he wrote it."""
    from estate.ops.manifest import CHARS_PER_TOKEN, estimate  # noqa: PLC0415

    p = profile(name)
    if name == ALFRED:
        raise ValueError("Alfred's persona is SOUL.md, read by estate/runtime/session.py")
    path = folder(home, name) / p.persona
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((PERSONAS / p.persona).read_text(encoding="utf-8"), encoding="utf-8")
    if _sha(path.read_bytes()) in OLD_DEFAULTS.get(p.persona, ()):
        path.write_text((PERSONAS / p.persona).read_text(encoding="utf-8"), encoding="utf-8")
    text = path.read_text(encoding="utf-8").strip()
    if p.persona_tokens and estimate(text) > p.persona_tokens:
        text = (text[:p.persona_tokens * CHARS_PER_TOKEN].rstrip()
                + f"\n[{p.persona} was cut to its cap of {p.persona_tokens} tokens.]")
    return text + "\n"


# "Fox, ...", "lucius: ...", "FOX - ...", "Lucius how are you" or "/fox ...".
# The name must be a whole first word: "Foxes eat grapes" and "Fox's den"
# are Alfred's. A comma, colon or dash after the name is taken off too.
# A dash counts only with a space before it, so "Fox-trot" stays Alfred's.
ADDRESS = re.compile(r"\s*(?:/fox|fox|lucius)(?:\s*[,:]|\s+-(?=\s|$)|\s+|$)\s*(?P<rest>.*)",
                     re.IGNORECASE | re.DOTALL)


# Decision 0119: Donna and Gordon are addressed by the same rule. "Donna,
# ...", "/donna ...", "Gordon: ...", "Commissioner, ..." and "Commissioner
# Gordon ..." reach them; "Gordon's report" and "Donnas" stay Alfred's.
PEER_ADDRESS = re.compile(
    r"\s*/?(?P<who>donna|commissioner\s+gordon|commissioner|gordon)(?:\s*[,:]|\s+-(?=\s|$)|\s+|$)\s*(?P<rest>.*)",
    re.IGNORECASE | re.DOTALL)
PEER_NAMES = {"donna": ORACLE, "gordon": GORDON, "commissioner": GORDON}
PEERS = (ORACLE, GORDON)                      # talked to, like Fox; neither builds
DISPLAY = {ALFRED: "Alfred", FOX: "Fox", ORACLE: "Donna", GORDON: "Gordon"}


def address(message: str) -> tuple[str, str]:
    """(agent, message for that agent). The name or /name is taken off the
    front of the message; Alfred's message is returned as it came."""
    if m := ADDRESS.match(message or ""):
        return FOX, m["rest"].strip()
    if m := PEER_ADDRESS.match(message or ""):
        return PEER_NAMES[m["who"].lower().split()[-1]], m["rest"].strip()
    return ALFRED, message


# Decision 0074: on a call, "put me through to Fox" hands the line over. The
# whole message must be the request, so "put me through to Fox's build log"
# and "can you put me through to Fox later" are ordinary turns.
TRANSFER = re.compile(
    r"\s*(?:(?:please|ok|okay|right)[\s,]+)?(?:put me (?:back )?through|transfer me|switch me|"
    r"pass me|hand me)\s+(?:back\s+|over\s+)?to\s+(?P<who>fox|lucius|alfred)"
    r"(?:[\s,]+please)?[\s.!]*$", re.IGNORECASE)
NAMES = {"fox": FOX, "lucius": FOX, "alfred": ALFRED}


def transfer(message: str) -> str | None:
    """The agent a handover asks for, or None when the message is not one."""
    m = TRANSFER.match(message or "")
    return NAMES[m["who"].lower()] if m else None


def route(message: str, picked: str = "") -> tuple[str, str, bool]:
    """(agent, text for that agent, handover) for every door (decision 0074).

    A handover wins; then the name rule (`address`); then the agent the owner
    picked (Fox's page, the call picker); else Alfred. A handover's text is
    empty: it runs no turn."""
    if who := transfer(message):
        return who, "", True
    to, text = address(message)
    if to != ALFRED:
        return to, text, False
    if picked == FOX or picked in PEERS:
        return picked, message, False
    return ALFRED, message, False
