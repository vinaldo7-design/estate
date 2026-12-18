"""DETERMINISTIC EVAL -- `estate corpus export` (estate/ops/corpus_export.py).

The export is the only copy of the training record meant to be read by
someone else. Pinned here, with invented people:

  1. emails, phone numbers, known names and the home folder are replaced, the
     same value by the same placeholder within an episode; a date is not
     mistaken for a phone number
  2. a name is known from the owner's name, a subject in personal memory,
     names.txt, a display name beside an email address, and `to`/`attendees`
  3. a third-party tool result is left out of the tool call and of the tool
     message, unless its source is switched on; an own-words result stays
  4. `calls`, `sdk` and `context` are never exported, and Shared Memory text
     is cut from the system prompt
  5. the "[tools used: ...]" note is cut from earlier turns
  6. --strict drops an episode that had a result left out; --bare writes
     only `messages` and `tools`
  7. the raw record is byte-for-byte unchanged, an export is never written
     inside it, and a file is never overwritten
  8. the two modules import the standard library and Alfred only
  9. the command line runs the same export
"""

from __future__ import annotations

import ast
import json
import sqlite3
import stat
from pathlib import Path

import pytest

from estate.ops import corpus, corpus_export
from estate.ops.corpus_export import Cleaner, clean_episode, export

OWNER = ("Sam", "Okoro")
MAIL = ("From: Priya Shah <priya.shah@example.org>\nCall me on +44 20 7946 0958 before "
        "2026-12-08 10:30. Ravi says hello.")
BRAIN = "\n\nWhat Shared Memory already holds:\n- Acme pays Northwind 4,000 a month.\n"


def _write(home: Path, episode_id: str = "t_00000000000000aa", *, mail_turn: bool = True) -> None:
    """One episode on record: a mail read (third party) and a drafted message
    (own words), with an earlier turn in the chat window."""
    episode = corpus.Episode(home, "Sam here. What did Priya want? Mail sam.okoro@example.com.",
                             source="dashboard")
    episode.id = episode_id
    episode.begin(system="You are Alfred, butler to Sam Okoro." + BRAIN,
                  history=[{"role": "user", "content": "Any post?"},
                           {"role": "assistant", "content":
                            "One letter.\n[tools used: read_apple_mail({}) -> From: Ravi Menon ...]"}],
                  tools=[{"name": "send_message", "description": "Message someone for Sam.",
                          "input_schema": {"type": "object"}}])
    episode.add_context("shared_memory", BRAIN)
    steps = []
    if mail_turn:
        steps.append(("tu_1", "read_apple_mail", {"days": 1}, MAIL))
    steps.append(("tu_2", "send_message", {"to": "Priya Shah", "body": "Sam will ring at ten."},
                  "Drafted a message to Priya Shah in /Users/samokoro/.estate/outbox."))
    blocks = [{"type": "tool_use", "id": i, "name": name, "input": args}
              for i, name, args, _ in steps]
    episode.calls.append({"n": 1, "kind": "loop", "model": "m", "stream": False,
                          "request": {"messages": [], "system": episode.system},
                          "response": {"content": blocks, "stop_reason": "tool_use", "usage": {}},
                          "error": None, "ms": 5})
    for call_id, name, args, output in steps:
        episode.observe("tool", {"tool": name, "args": args, "output": output,
                                 "call_id": call_id, "duration_ms": 2})
    episode.finish(reply="Priya wants a call before half ten. I have drafted a reply.",
                   route="api", meta={"model": "m", "provider": "anthropic"})
    assert episode.write() is not None


def _exported(summary: dict) -> list[dict]:
    return [json.loads(line) for file in summary["files"]
            for line in Path(file).read_text().splitlines()]


def test_emails_phones_names_and_the_home_folder_are_replaced():
    cleaner = Cleaner({"sam", "okoro", "priya"})
    out = cleaner.text("Sam Okoro <sam.okoro@example.com> rang Priya on +44 20 7946 0958 at "
                       "2026-12-08 10:30, then 020 7946 0958 and (+44) 20-7946-0958 again. "
                       "Notes are in /Users/samokoro/notes. SAM replied to sam.okoro@example.com.")

    assert out == ("<NAME_1> <NAME_2> <<EMAIL_1>> rang <NAME_3> on <PHONE_1> at "
                   "2026-12-08 10:30, then <PHONE_2> and (<PHONE_1> again. "
                   "Notes are in /Users/<USER>/notes. <NAME_1> replied to <EMAIL_1>.")
    # a name inside a longer word is left alone, and so is a short number
    assert cleaner.text("Samples for room 1204, ext 5521.") == "Samples for room 1204, ext 5521."
    # a key-shaped string goes too
    assert "sk-" not in cleaner.text("key sk-abcdefgh12345678 was used")


def test_a_name_is_known_from_memory_the_names_file_and_the_episode_itself(tmp_path):
    home = tmp_path / "home"
    (home / "corpus").mkdir(parents=True)
    (home / "corpus" / "names.txt").write_text("# people Alfred was never told about\nIfeoma\n")
    conn = sqlite3.connect(home / "state.db")
    conn.execute("CREATE TABLE facts (subject TEXT, content TEXT)")
    conn.execute("INSERT INTO facts VALUES ('Dev', 'Dev is the plumber who came in March.')")
    conn.commit()
    conn.close()

    names = corpus_export.known_names(home, OWNER)
    assert {"sam", "okoro", "dev", "ifeoma"} <= names

    episode = {"user": "Ask Dev and Ifeoma.", "reply": "Asked. Tunde Bello <tb@example.net> too.",
               "messages": [], "labels": [],
               "tool_calls": [{"call_id": "tu_1", "tool": "create_event", "third_party": False,
                               "source": "calendar", "output": "Created with Mei Lin.",
                               "args": {"attendees": ["Mei Lin", "the whole team"]}}]}
    cleaned = clean_episode(episode, names)
    assert cleaned["user"] == "Ask <NAME_1> and <NAME_2>."
    assert cleaned["reply"] == "Asked. <NAME_5> <NAME_6> <<EMAIL_1>> too."
    assert cleaned["tool_calls"][0]["output"] == "Created with <NAME_3> <NAME_4>."
    # "the whole team" is no name: only capitalised words of `attendees` are learned
    assert cleaned["tool_calls"][0]["args"] == {"attendees": ["<NAME_3> <NAME_4>", "the whole team"]}


def test_other_peoples_words_are_left_out_unless_their_source_is_switched_on(tmp_path):
    home = tmp_path / "home"
    _write(home)

    off = _exported(export(home, tmp_path / "off", owner=OWNER))[0]
    mail, sent = off["tool_calls"]
    assert mail["output"] == "[left out: mail]" and mail["third_party"] is True
    assert sent["output"] == "Drafted a message to <NAME_2> <NAME_4> in /Users/<USER>/.estate/outbox."
    tool_messages = [m for m in off["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in tool_messages] == ["[left out: mail]", sent["output"]]
    assert off["left_out"] == {"mail": 1, "shared_memory": 1}
    text = json.dumps(off)
    for private in ("Priya", "Shah", "Ravi", "7946", "example.org", "example.com", "Okoro",
                    "samokoro", "Northwind"):
        assert private not in text, private

    on = _exported(export(home, tmp_path / "on", include=["mail"], owner=OWNER))[0]
    assert on["tool_calls"][0]["output"] == (
        "From: <NAME_2> <NAME_4> <<EMAIL_2>>\nCall me on <PHONE_1> before 2026-12-08 10:30. "
        "Ravi says hello.")                     # Ravi: a name Alfred was never told stays
    assert on["left_out"] == {"shared_memory": 1}


def test_calls_sdk_and_context_never_leave_and_shared_memory_is_cut_from_the_prompt(tmp_path):
    home = tmp_path / "home"
    _write(home)
    raw = next(corpus.episodes(home))
    assert raw["calls"] and raw["context"] == {"shared_memory": BRAIN}

    off = _exported(export(home, tmp_path / "off", owner=OWNER))[0]
    assert not {"calls", "sdk", "context", "receipt", "routing"} & set(off)
    assert off["messages"][0] == {
        "role": "system",
        "content": "You are Alfred, butler to <NAME_1> <NAME_3>.\n[left out: shared_memory]\n"}

    on = _exported(export(home, tmp_path / "on", include=["shared_memory", "mail"], owner=OWNER))[0]
    assert "Northwind" in on["messages"][0]["content"] and on["left_out"] == {}

    # text that should be in the prompt and is not: the whole prompt goes
    moved = clean_episode({**raw, "context": {"shared_memory": "something else entirely"}})
    assert moved["messages"][0]["content"] == "[left out: shared_memory]"


def test_the_tool_note_is_cut_from_earlier_turns(tmp_path):
    home = tmp_path / "home"
    _write(home)

    off = _exported(export(home, tmp_path / "off", include=["mail"], owner=OWNER))[0]
    assert off["history_len"] == 2
    assert off["messages"][1:3] == [{"role": "user", "content": "Any post?"},
                                    {"role": "assistant", "content": "One letter."}]
    assert "Menon" not in json.dumps(off)


def test_strict_drops_an_episode_with_a_result_left_out_and_bare_keeps_two_keys(tmp_path):
    home = tmp_path / "home"
    _write(home)
    _write(home, "t_00000000000000bb", mail_turn=False)

    strict = export(home, tmp_path / "strict", include=["shared_memory"], strict=True, owner=OWNER)
    assert (strict["episodes"], strict["dropped"]) == (1, 1)
    assert [e["episode_id"] for e in _exported(strict)] == ["t_00000000000000bb"]

    bare = _exported(export(home, tmp_path / "bare", bare=True, owner=OWNER))
    assert len(bare) == 2 and all(set(e) == {"messages", "tools"} for e in bare)
    assert bare[0]["tools"] == [{"type": "function", "function": {
        "name": "send_message", "description": "Message someone for <NAME_1>.",
        "parameters": {"type": "object"}}}]
    call = bare[0]["messages"][4]["tool_calls"][1]["function"]
    assert json.loads(call["arguments"]) == {"to": "<NAME_2> <NAME_4>",
                                             "body": "<NAME_1> will ring at ten."}


def test_labels_are_exported_cleaned(tmp_path):
    home = tmp_path / "home"
    _write(home)
    corpus.label(home, "t_00000000000000aa", "edited", target="tu_2",
                 before="Sam will ring at ten.", after="Sam will ring Priya at eleven.")
    corpus.label(home, "t_00000000000000aa", "thumbs_up")

    labels = _exported(export(home, tmp_path / "out", owner=OWNER))[0]["labels"]
    assert [(g["verdict"], g["target"]) for g in labels] == [("edited", "tu_2"),
                                                             ("thumbs_up", "reply")]
    assert labels[0]["before"] == "<NAME_1> will ring at ten."
    assert labels[0]["after"] == "<NAME_1> will ring <NAME_2> at eleven."


def test_the_raw_record_is_never_changed_written_into_or_overwritten(tmp_path):
    home = tmp_path / "home"
    _write(home)
    before = {p: p.read_bytes() for p in (home / "corpus").rglob("*") if p.is_file()}

    summary = export(home, owner=OWNER)                  # the default folder
    assert Path(summary["out"]).parent == home / "corpus-export"
    assert {p: p.read_bytes() for p in (home / "corpus").rglob("*") if p.is_file()} == before
    assert stat.S_IMODE(Path(summary["files"][0]).stat().st_mode) == 0o600

    for inside in (home / "corpus", home / "corpus" / "clean"):
        with pytest.raises(corpus_export.ExportError, match="inside the raw record"):
            export(home, inside, owner=OWNER)
    with pytest.raises(corpus_export.ExportError, match="never overwrites"):
        export(home, summary["out"], owner=OWNER)
    assert export(home, tmp_path / "none", month="1999-01", owner=OWNER)["files"] == []


# The standard-library modules the two files may import. A closed list: a
# module that can open a connection is not on it.
STDLIB = {"__future__", "argparse", "collections", "dataclasses", "datetime", "json", "logging",
          "os", "pathlib", "re", "threading", "time"}


def test_the_record_and_the_export_import_the_standard_library_and_alfred_only():
    for module in (corpus, corpus_export):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, "a relative import hides what is imported"
                roots.add((node.module or "").split(".")[0])
        assert roots <= STDLIB | {"estate"}, sorted(roots - STDLIB - {"estate"})


def test_the_command_line_runs_the_export(tmp_path, monkeypatch, capsys):
    from estate.runtime import selfmem

    home = tmp_path / "home"
    _write(home)
    monkeypatch.setenv("ESTATE_HOME", str(home))
    monkeypatch.setattr(selfmem, "_git_owner", lambda: OWNER)

    assert corpus_export.cli_main(["export", "--out", str(tmp_path / "out"),
                                   "--include", "mail, shared_memory", "--bare"]) == 0
    said = capsys.readouterr().out
    assert "Wrote 1 episode(s)" in said and "read a sample before you share this" in said
    line = json.loads((tmp_path / "out").glob("*.jsonl").__next__().read_text())
    assert set(line) == {"messages", "tools"}
    assert "<PHONE_1>" in json.dumps(line) and "Okoro" not in json.dumps(line)

    assert corpus_export.cli_main(["export", "--out", str(tmp_path / "out")]) == 1
    assert "never overwrites" in capsys.readouterr().out
