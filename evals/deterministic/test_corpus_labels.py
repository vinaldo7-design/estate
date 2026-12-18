"""DETERMINISTIC EVAL -- the owner's verdicts in the training record.

A verdict is a label on an episode (estate/ops/corpus.py `label`). Pinned here:

  1. the six verdicts are accepted and every other word is refused
  2. an edited label keeps both versions, and is refused without both
  3. a label reaches its episode when the record is read, oldest first, and
     the episode's own line in the month file is never rewritten
  4. a label for a turn that is not on record, or for a tool call the turn
     did not make, is refused and nothing is written
  5. POST /api/corpus/label records a thumb and GET /api/corpus/thumbs returns
     the latest one per turn, with no episode text in the answer
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from estate.ops import corpus, dashboard
from evals.helpers import serve

HOME = "home"


def _episode(tmp_path, episode_id="t_00000000000000aa", user="Book the dentist.") -> str:
    """Write one finished episode with one tool call, and return its id."""
    episode = corpus.Episode(tmp_path / HOME, user, source="dashboard")
    episode.id = episode_id
    episode.observe("tool", {"tool": "create_event", "args": {"title": "Dentist"},
                             "output": "Created.", "call_id": "tu_1", "duration_ms": 3})
    episode.finish(reply="Booked.", route="api", meta={"model": "m"})
    assert episode.write() is not None
    return episode_id


def _label_lines(tmp_path) -> list[dict]:
    return [json.loads(line) for f in sorted((tmp_path / HOME / "corpus" / "labels").glob("*.jsonl"))
            for line in f.read_text().splitlines()]


def test_the_six_verdicts_are_accepted_and_no_other_word(tmp_path):
    home, turn = tmp_path / HOME, _episode(tmp_path)
    for verdict in ("approved", "declined", "undone", "thumbs_up", "thumbs_down"):
        assert corpus.label(home, turn, verdict)["verdict"] == verdict
    corpus.label(home, turn, "edited", before="Dentist 3pm", after="Dentist 4pm")
    assert len(_label_lines(tmp_path)) == 6

    for word in ("liked", "", "THUMBS_UP", "thumbs"):
        with pytest.raises(corpus.Refused, match="is not a verdict"):
            corpus.label(home, turn, word)
    assert len(_label_lines(tmp_path)) == 6


def test_an_edited_label_keeps_both_versions(tmp_path):
    home, turn = tmp_path / HOME, _episode(tmp_path)
    written = corpus.label(home, turn, "edited", target="tu_1",
                           before="Dentist at 3pm", after="Dentist at 4pm", note="wrong hour")

    assert (written["before"], written["after"]) == ("Dentist at 3pm", "Dentist at 4pm")
    assert written["target"] == "tu_1" and written["note"] == "wrong hour"
    assert _label_lines(tmp_path)[0] == written

    with pytest.raises(corpus.Refused, match="both versions"):
        corpus.label(home, turn, "edited", before="Dentist at 3pm")
    with pytest.raises(corpus.Refused, match="both versions"):
        corpus.label(home, turn, "edited", after="Dentist at 4pm")
    with pytest.raises(corpus.Refused, match="the same text"):
        corpus.label(home, turn, "edited", before="x", after="x")
    with pytest.raises(corpus.Refused, match="Only an edited label"):
        corpus.label(home, turn, "approved", before="x", after="y")
    assert len(_label_lines(tmp_path)) == 1


def test_labels_reach_their_episode_in_order_and_its_line_is_not_rewritten(tmp_path):
    home = tmp_path / HOME
    first, second = _episode(tmp_path), _episode(tmp_path, "t_00000000000000bb", "And the vet.")
    month = corpus.months(home)[0]
    before = month.read_bytes()

    corpus.label(home, first, "thumbs_down")
    corpus.label(home, first, "approved", target="tu_1")
    corpus.label(home, first, "thumbs_up")

    assert month.read_bytes() == before
    one, two = corpus.episodes(home)
    assert [(g["verdict"], g["target"]) for g in one["labels"]] == [
        ("thumbs_down", "reply"), ("approved", "tu_1"), ("thumbs_up", "reply")]
    assert two["episode_id"] == second and two["labels"] == []
    assert corpus.thumbs(home) == {first: "up"}       # the latest thumb wins
    assert corpus.find(home, first)["labels"] == one["labels"]


def test_a_label_for_nothing_on_record_is_refused(tmp_path):
    home, turn = tmp_path / HOME, _episode(tmp_path)

    with pytest.raises(corpus.Refused, match="No turn t_00000000000000ff is on record"):
        corpus.label(home, "t_00000000000000ff", "thumbs_up")
    with pytest.raises(corpus.Refused, match="needs the id of a turn"):
        corpus.label(home, "../../etc/passwd", "thumbs_up")
    with pytest.raises(corpus.Refused, match="has no tool call 'tu_404'"):
        corpus.label(home, turn, "approved", target="tu_404")
    with pytest.raises(corpus.Refused, match="given to the reply"):
        corpus.label(home, turn, "thumbs_up", target="tu_1")
    assert not (home / "corpus" / "labels").exists()


def test_the_thumb_routes_record_and_return_a_verdict(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / HOME))
    turn = _episode(tmp_path, user="A message nobody else should read.")
    httpd = serve(dashboard.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(payload: dict) -> dict:
        request = urllib.request.Request(base + "/api/corpus/label", json.dumps(payload).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as reply:
            return json.loads(reply.read())

    try:
        said = post({"turn_id": turn, "verdict": "thumbs_down"})
        assert said["ok"] is True and said["label"]["verdict"] == "thumbs_down"
        refused = post({"turn_id": turn, "verdict": "meh"})
        assert refused["ok"] is False and "is not a verdict" in refused["error"]
        edited = post({"turn_id": turn, "verdict": "edited", "target": "tu_1",
                       "before": "3pm", "after": "4pm"})
        assert edited["ok"] is True and edited["label"]["after"] == "4pm"
        with urllib.request.urlopen(base + "/api/corpus/thumbs", timeout=10) as reply:
            body = reply.read().decode()
    finally:
        httpd.shutdown()
        httpd.server_close()

    assert json.loads(body) == {"thumbs": {turn: "down"}}
    assert [g["verdict"] for g in corpus.find(tmp_path / HOME, turn)["labels"]] == [
        "thumbs_down", "edited"]
