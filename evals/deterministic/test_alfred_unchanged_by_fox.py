"""Characterisation: adding Fox (decision 0070) changed nothing Alfred does.

The config hash names Alfred's persona, his profile file, every tool schema,
every skill and his model (decision 0013). PINNED was measured on the commit
before Fox existed (5de56b9), with the same home and settings as below. If
this test fails, something in the change reached Alfred's prompt or tools.
A later, deliberate change to Alfred updates the pin in its own commit.

Decision 0078 was such a change: Alfred gained pass_to_fox, forward and
builds, three tool schemas, and the pin moved from 419a999ce3cd.
"""
from __future__ import annotations

from evals.deterministic.test_plan_route import SONNET
from evals.helpers import ScriptedClient, make_alfred

PINNED = "3512300f2681"   # public copy: fixture names made up (2026-12-19); was b2bd6f632883, decision 0262: texting skill rule 10 and send_imessage ask for a natural introduction, with no prefix (2026-12-15); was 652c1f7b7d58, decision 0243: the texting skill says each agent texts in its own personality, with Alfred's texts from requests 52 and 55 (2026-12-13); was 28c5d20ceb25, decision 0239 on 0238 (decision 0241): the texting skill gains group rules, one text per person and no textspeak (2026-12-13); was a7d2b6919876, decision 0238 on 0235 (decision 0241): the texting skill writes to the reader in a text register, with bad and good pairs (2026-12-13); was b9fe0c58af0e, decision 0235: send_message says "Not for texting: use send_imessage", the texting skill names Lucius and never send_message (2026-12-13); was 8d4707c799ac, decision 0230: the texting skill, and read_imessage and send_imessage name "you" and "them" and the "Alfred here: " prefix (2026-12-13); was 7c1bdb831f75, decision 0216: the roster names all four agents, pass_to_fox says Fox, estate_log shows donna (2026-12-12); was 7359a90ccc8f, decision 0215: estate_log, read, stream and append as Alfred (2026-12-12); was 5e00cd12bdb9, decisions 0160 and 0172 together: ask_oracle says "Ask Donna", and gmail_setup, imessage_setup, whatsapp_setup on a Mac that cannot read them (2026-12-11); was 153e767fa5a4 (0160 alone) and 06f621d1742d (0172 alone); before them decision 0172: gmail_setup, imessage_setup, whatsapp_setup on a Mac that cannot read them (2026-12-11); was acaf40e27289, the rename to Estate (2026-12-11): tool descriptions say ESTATE_*, ~/.estate and Donna, nothing else moved; was 304757621795, decision 0120: gordon_verdicts (2026-12-11); was 1896755d7679, her tool descriptions name her Donna (2026-12-11); was 91c78dea269d, decision 0105: oracle_brief, ask_oracle, oracle_results; was 2e981e02ee47 (the Estate note asks for "ship" (2026-12-11); was afccbd0ab9c6 (newest-first news), 8bfcb785d5d3, before that 658183b1bcbb)


def _hash(home):
    app = make_alfred(home, client=ScriptedClient([]), model=SONNET)
    return app._config()["config_hash"]


def test_alfreds_config_hash_is_the_one_measured_before_fox(tmp_path):
    first, second = _hash(tmp_path / "a"), _hash(tmp_path / "b")
    assert first == second, "the hash depends on the home folder, so it cannot be pinned"
    assert first == PINNED
