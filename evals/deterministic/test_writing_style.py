"""DETERMINISTIC EVAL: writes like you (decision 0062).

The profile is counted from the owner's own messages on fixture text, saved in
a tmp home, and its block joins the prompt only on a turn that drafts
something for him to send. No model, no key, no real data.
"""

from __future__ import annotations

import json

from estate.config import Settings
from estate.db import connect
from estate.memory import writing_style as ws
from estate.runtime import session as session_mod

FIXTURE = [
    "hey can you move my dentist to friday",
    "thanks, that works",
    "hey whats on tomorrow",
    "book dinner with sam at 8\ncheers",
    "can you check the train times to oxford?",
    "hey remind me about the oxford trip, thanks",
    "ok perfect.",
]


def test_profile_counts_the_fixture():
    p = ws.build_profile(FIXTURE)
    assert p["messages"] == 7 and p["version"] == ws.VERSION
    assert p["words"] == {"median": 6, "p90": 8}
    assert p["greeting"] == {"rate": 0.43, "common": ["hey"]}
    assert sorted(p["sign_off"]["common"]) == ["cheers", "thanks"]
    assert p["sign_off"]["rate"] == 0.29
    punct = p["punctuation"]
    assert punct["em_dash"] == 0
    assert punct["lowercase_start"] == 1.0
    assert punct["question"] == 0.14 and punct["exclamation"] == 0.0
    assert punct["full_stop_end"] == 0.14
    assert p["uses"][0] == "hey" and "oxford" in p["uses"]
    assert "regards" in p["avoids"] and "furthermore" in p["avoids"]


def test_a_word_he_uses_is_not_avoided_and_em_dashes_are_counted():
    p = ws.build_profile(FIXTURE + ["kind regards — v"])
    assert "regards" not in p["avoids"]
    assert p["punctuation"]["em_dash"] == 0.12           # one message in eight
    assert "rarely an em-dash" in ws.block(p)


def test_a_sign_off_is_a_last_line_or_after_a_comma():
    assert ws._closing("see you at 8\ncheers", ws.SIGN_OFFS) == "cheers"
    assert ws._closing("see you at 8, thanks", ws.SIGN_OFFS) == "thanks"
    assert ws._closing("no worries thanks", ws.SIGN_OFFS) == ""
    assert ws._closing("which one is the best", ws.SIGN_OFFS) == ""


def test_a_damaged_profile_gives_no_block():
    p = ws.build_profile(FIXTURE)
    del p["punctuation"]
    assert ws.block(p) == ""
    assert ws.block({"version": 1}) == ""


def test_too_few_messages_build_nothing():
    assert ws.build_profile(FIXTURE[:4]) is None
    assert ws.block(None) == ""


def _seed(home, rows):
    conn = connect(home)
    conn.executemany("INSERT INTO chat_log (role, content, source) VALUES (?, ?, ?)", rows)
    conn.commit()
    return conn


def test_only_the_owners_own_messages_are_read(tmp_path):
    sources = ["dashboard", "cli", "phone", "voice", None, "dashboard", "cli"]
    rows = [("user", t, s) for t, s in zip(FIXTURE, sources, strict=True)]
    rows += [("assistant", "Very good, Master Nair — done.", "dashboard"),
             ("user", "Build the whole feature, please, with regards", "workshop"),
             ("user", "Kind regards from a stranger on discord", "discord"),
             ("user", "a message someone else sent on whatsapp", "whatsapp"),
             ("user", "Brief me on my week", "brief"),
             ("user", "A nudge prompt written by code", "scheduler"),
             ("user", "/model haiku", "dashboard"),
             ("user", "x" * (ws.MAX_CHARS + 1), "dashboard")]
    conn = _seed(tmp_path, rows)
    texts = ws.owner_texts(conn)
    assert sorted(texts) == sorted(FIXTURE)
    profile = ws.rebuild(conn, tmp_path)
    assert profile["punctuation"]["em_dash"] == 0      # Alfred's dash is not his
    assert json.loads(ws.path_for(tmp_path).read_text()) == profile
    assert ws.load(tmp_path) == profile


def test_rebuild_with_too_few_writes_nothing(tmp_path):
    conn = _seed(tmp_path, [("user", "hi", "cli")])
    assert ws.rebuild(conn, tmp_path) is None
    assert not ws.path_for(tmp_path).exists()


def test_a_broken_file_reads_as_no_profile(tmp_path):
    ws.path_for(tmp_path).write_text("{not json", encoding="utf-8")
    assert ws.load(tmp_path) is None
    ws.path_for(tmp_path).write_text('{"version": 99}', encoding="utf-8")
    assert ws.load(tmp_path) is None


def test_the_block_is_short_names_the_draft_tools_and_has_no_em_dash():
    text = ws.block(ws.build_profile(FIXTURE))
    assert len(text) < 900
    assert ws.EM_DASH not in text
    assert "send_message, draft_imessage or draft_whatsapp" in text
    assert "never an em-dash" in text
    assert 'often "hey"' in text
    assert text.endswith("Your own reply to him keeps your own voice.")


DRAFTING = ["draft a reply to the landlord", "text sam that I'm running late",
            "send a message to mum saying happy birthday", "reply to Priya's email",
            "email the dentist and ask to move it", "tell Sam I'll be there at 8",
            "can you whatsapp Raj", "compose a note to the team", "write back to her",
            "write a message to Sam", "write an email to the school", "send Sam an email",
            "let Sam know I'm late", "write to Priya about Friday"]
NOT_DRAFTING = ["what's on my calendar tomorrow", "tell me the weather",
                "remind me at 5 to call", "what was the last message from sam",
                "hi", "research agent memory vendors", "did my email go through?",
                "read this email and summarise it", "write to a file", "approve the draft",
                "what is his email address", "text and email are both fine"]


def test_is_drafting():
    assert [m for m in DRAFTING if not ws.is_drafting(m)] == []
    assert [m for m in NOT_DRAFTING if ws.is_drafting(m)] == []


def _built(home, message):
    session = session_mod.Session(Settings(home=home))
    system = session.build_system(message)
    return system, session.system_parts


def test_the_block_joins_only_a_drafting_turn(tmp_path):
    ws.path_for(tmp_path).write_text(json.dumps(ws.build_profile(FIXTURE)), encoding="utf-8")
    block = ws.block(ws.load(tmp_path))
    system, parts = _built(tmp_path, "text sam that I'm running late")
    rules = [p["rule"] for p in parts]
    assert block in system
    assert rules[-2:] == ["system.writing_style", "system.clock"]
    for message in NOT_DRAFTING:
        system, parts = _built(tmp_path, message)
        assert block not in system
        assert "system.writing_style" not in [p["rule"] for p in parts]


def test_no_profile_leaves_a_drafting_prompt_as_it_was(tmp_path):
    _, parts = _built(tmp_path, "text sam that I'm running late")
    assert "system.writing_style" not in [p["rule"] for p in parts]


def test_cli_rebuilds_and_prints(tmp_path, capsys):
    _seed(tmp_path, [("user", t, "cli") for t in FIXTURE]).close()
    assert ws.cli_main(["style-typo"], home=tmp_path) == 2
    assert ws.cli_main([], home=tmp_path) == 1
    assert ws.cli_main(["rebuild"], home=tmp_path) == 0
    assert "Counted 7 of your messages" in capsys.readouterr().out
    assert ws.cli_main([], home=tmp_path) == 0
    assert "never an em-dash" in capsys.readouterr().out


def test_alfred_style_is_dispatched(monkeypatch):
    import sys

    from estate import __main__ as entry

    seen = []
    monkeypatch.setattr(ws, "cli_main", lambda args: seen.append(args) or 0)
    monkeypatch.setattr(sys, "argv", ["alfred", "style", "rebuild"])
    try:
        entry.main()
    except SystemExit as stop:
        assert stop.code == 0
    assert seen == [["rebuild"]]
