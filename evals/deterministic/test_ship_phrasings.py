"""Mr Nair's ship, as he really types it (decision 0248).

On 2026-12-14 "ship 199 fox" went to the model as text because the match was
exact. These pin the phrasings he uses, the near-misses that must stay plain
messages, and the one-line reply when several PRs ship at once.
"""
from __future__ import annotations

import pytest

from estate.runtime import approvals, ship, ship_word


@pytest.mark.parametrize("text, prs, override", [
    ("ship", [], False),
    ("ship 34", [34], False),
    ("ship 199 fox", [199], False),
    ("ship 199, fox", [199], False),
    ("Ship 199, Lucius.", [199], False),
    ("ship 199 alfred", [199], False),
    ("ship 198 and 197", [198, 197], False),
    ("ship 180, 188, 189", [180, 188, 189], False),
    ("ship 180, 188 and 189", [180, 188, 189], False),
    ("ship 180, 188, and 189", [180, 188, 189], False),
    ("ship PR 198 & #197", [198, 197], False),
    ("ship 199, approve anyway", [199], True),
    ("ship 199 override", [199], True),
    ("ship 199, fox, approve anyway", [199], True),
    ("ship, override", [], True),
    ("mr", [], False),
])
def test_his_phrasings_are_a_ship(text, prs, override):
    assert ship_word.parse(text) == {"prs": prs, "override": override}


@pytest.mark.parametrize("text", [
    "ship it to mum", "should we ship 199?", "ship 199?", "ship it now", "shipped",
    "ship 199 to donna", "ship 199 tomorrow", "can you ship 199", "ship 199 and then fix 200",
    "mr fox", "mr smith", "ship 199 and", "ship fox 199 please", "ship approve",
])
def test_ordinary_sentences_are_not_a_ship(text):
    assert ship.MR.match(text) is None and ship_word.parse(text) is None


def _card(store, pr, **extra):
    card = {"pr": pr, "url": f"local://pr/{pr}", "head": "abc", "title": f"PR {pr}",
            "tests": {}, "review": "approve", "notes": "", "job": None, **extra}
    return store.queue(ship.MERGE_TOOL, card, said=f"Merge PR {pr}")


class FakeVerdict:
    """The dashboard's approve, minus the merge: refused as not_ready refuses."""

    def __init__(self, home):
        self.home, self.calls = home, []

    def __call__(self, rid, override):
        self.calls.append((rid, override))
        ov = override and ship.overridable(self.home, rid)
        if (wait := ship.not_ready(self.home, rid, "approve", ov)) is not None:
            return {"ok": False, "error": wait}
        pr = approvals.Store(self.home).get(rid)["args"]["pr"]
        return {"ok": True, "request": {"id": rid, "status": "approved", "result": (
            f"Merged PR {pr} as 1234567. The restart waits until Alfred and Fox are idle "
            "and no call is on.")}}


def test_several_prs_ship_in_the_order_given(tmp_path):
    store = approvals.Store(tmp_path)
    a, b = _card(store, 197), _card(store, 198)
    verdict = FakeVerdict(tmp_path)
    line = ship_word.answer(tmp_path, "ship 198 and 197", verdict)
    assert [rid for rid, _ in verdict.calls] == [b, a]
    assert line == ("Merged PR 198 as 1234567; Merged PR 197 as 1234567. "
                    "The restart waits until Alfred and Fox are idle and no call is on.")
    assert "\n" not in line


def test_a_stuck_card_ships_on_the_owners_word_in_one_line(tmp_path):
    # Decision 0247: a card Gordon blocked reaches the owner only once it is
    # stuck after Fox's rounds, and then his approve always merges. The older
    # rule (0248, a typed ship refused a blocked card) went with it.
    store = approvals.Store(tmp_path)
    _card(store, 199, gate="block", review="changes", notes="The eval\nis missing.")
    _card(store, 200)
    verdict = FakeVerdict(tmp_path)
    line = ship_word.answer(tmp_path, "ship 199, 200 fox", verdict)
    assert "\n" not in line
    assert line.startswith("Merged PR 199 as 1234567; Merged PR 200 as 1234567.")


def test_approve_anyway_overrides_a_block(tmp_path):
    store = approvals.Store(tmp_path)
    rid = _card(store, 199, gate="block", review="changes", notes="No eval.")
    verdict = FakeVerdict(tmp_path)
    line = ship_word.answer(tmp_path, "ship 199, approve anyway", verdict)
    assert verdict.calls == [(rid, True)] and line.startswith("Merged PR 199")


def test_a_pr_with_no_card_is_named_as_refused(tmp_path):
    _card(approvals.Store(tmp_path), 198)
    line = ship_word.answer(tmp_path, "ship 198 and 404", FakeVerdict(tmp_path))
    assert line.startswith("Merged PR 198") and "Refused PR 404: no merge card is waiting for it." in line


def test_a_bare_ship_takes_the_newest_card_and_says_when_none_waits(tmp_path):
    assert ship_word.answer(tmp_path, "ship", FakeVerdict(tmp_path)) == "Nothing is waiting for your ship."
    store = approvals.Store(tmp_path)
    _card(store, 197)
    newest = _card(store, 198)
    verdict = FakeVerdict(tmp_path)
    assert ship_word.answer(tmp_path, "ship fox", verdict).startswith("Merged PR 198")
    assert verdict.calls == [(newest, False)]


@pytest.mark.parametrize("source, agent", [
    ("dashboard", ""),      # Alfred's chat
    ("dashboard", "fox"),   # Fox's chat
    ("phone", ""),
    ("phone", "fox"),
])
def test_every_typed_door_catches_the_ship_and_answers_in_one_line(monkeypatch, source, agent):
    from estate.ops import dashboard
    heard = []
    monkeypatch.setattr(dashboard, "mr_reply", lambda message: heard.append(message) or "Merged PR 199.")
    events = []
    dashboard.chat_stream("ship 199 fox", lambda kind, ev: events.append((kind, ev)),
                          source=source, agent=agent)
    assert heard == ["ship 199 fox"]
    assert events == [("done", {"reply": "Merged PR 199.", "tools": [], "iterations": 0,
                                "latency_ms": 0, "gate": None})]


def test_a_spoken_ship_on_a_call_is_caught_and_answered_in_one_line(monkeypatch):
    from estate.ops import dashboard
    heard = []
    monkeypatch.setattr(dashboard, "mr_reply", lambda message: heard.append(message) or "Merged PR 199.")
    events = []
    dashboard.chat_stream("ship 199 fox", lambda kind, ev: events.append((kind, ev)),
                          source="voice", spoken=True, agent="fox")
    assert heard == ["ship 199 fox"]
    assert events[-1] == ("done", {"reply": "Merged PR 199.", "tools": [], "iterations": 0,
                                   "latency_ms": 0, "gate": None})


def test_mr_reply_passes_his_override_to_the_dashboards_approve(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from estate.ops import dashboard
    rid = _card(approvals.Store(tmp_path), 199, gate="block", review="changes", notes="No eval.")
    calls = []
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    monkeypatch.setattr(dashboard, "approval_verdict", lambda r, verb, payload: calls.append(
        (r, verb, payload)) or {"ok": True, "request": {"id": r, "status": "approved", "result": "Merged PR 199 as 1234567."}})
    assert dashboard.mr_reply("ship 199, approve anyway").startswith("Merged PR 199")
    assert calls == [(rid, "approve", {"override": True})]
