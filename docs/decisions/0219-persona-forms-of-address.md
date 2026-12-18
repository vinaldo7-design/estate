# 0219: Names and forms of address in the persona files

Mr Nair's interview, 2026-12-13. Fox answers to Lucius or Fox and may call
himself either; he still calls the owner Mr Nair, never Master Nair. Gordon
calls the owner Vinay, not Mr Nair. Donna already calls him Vinny: unchanged.
Alfred stays Master Nair; SOUL.md is not touched (it lives in the owner's
home, not the repository).

Files: estate/runtime/personas/FOX.md, estate/runtime/personas/GORDON.md,
estate/runtime/agents.py (OLD_DEFAULTS), evals/deterministic/test_persona_address.py.
Done means: the eval pins each agent's address and each persona's 500-token cap.

Carried onto trunk on 2026-12-14 (PR 174 conflicted). Trunk had since added
texting to FOX.md, so both earlier FOX.md hashes are in OLD_DEFAULTS. Gordon's
call greetings in estate/gateway/call.py and the phone.js fallback now say
Vinay too, finished by Claude Code in the debug thread after Fox's rounds were
blocked by held files (2026-12-14).

## Chosen

Edit the shipped defaults and add the current defaults' sha256 to
`agents.OLD_DEFAULTS`, so the unedited live copies in `~/.estate/agents/` are
refreshed on their next read. One line added to FOX.md; one word changed in
GORDON.md's Address line.

## Why

The live copies are still byte for byte the shipped defaults, and the refresh
is the path built for exactly this; it leaves an owner-edited copy alone.

## Second choice

Hand-edit the live copies. Rejected: it bypasses the refresh, leaves the
shipped defaults stale for a new install, and the brief forbids it.
