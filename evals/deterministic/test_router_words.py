"""DETERMINISTIC EVAL: the model router reads whole words, and says why in plain English.

In ~/.estate/routing.jsonl for 2026-12-08 to 11, 10 of 107 chat turns got
the wrong kind: "latest" held "test", so a news question was logged as code,
and "retrieval" held "eval". The reasons read "it asks to why do" and "a short
message (1 words)".
"""
from __future__ import annotations

import pytest

from estate.runtime.model_router import kind_of, size_up


@pytest.mark.parametrize("message,kind", [
    ("what's the latest on the election", "research"),
    ("how does retrieval work in your memory", "chat"),
    ("my credit card bill", "chat"),
    ("the test is failing again", "code"),
    ("run the evals", "code"),
    ("summarise this thread", "writing"),
    ("plan my week", "planning"),
    ("debug why the page hangs", "code"),
])
def test_kind_matches_whole_words(message, kind):
    assert kind_of(message) == kind


def test_reasons_read_as_plain_english():
    assert size_up("why do cats purr so loudly at night when they sleep")[1] == \
        'it holds a deep-work word ("why do")'
    assert size_up("ping")[1] == "a short message (1 word)"
    assert size_up("tell me a joke please")[1] == "a short message (5 words)"
