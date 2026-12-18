"""A typed line to Fox is a job only when it asks for a build (Mr Nair,
2026-12-11: "hey fox whats up" and a question had become jobs 4 and 5)."""
from pathlib import Path

import pytest

from estate.ops import dashboard
from estate.runtime import fox


@pytest.mark.parametrize("text, build", [
    ("hey fox whats up", False),
    ("we can remove those since they aren't needed what do you think?", False),
    ("how did the memory job go", False),
    ("should we fix the sonar?", False),
    ("fix the sonar tap radius", True),
    ("please build the Settings page", True),
    ("can you add a test for the clock", True),
    ("/fox tidy the readme", True),
    (" ".join(["word"] * 40), True),
])
def test_only_a_build_request_makes_a_job(text, build):
    assert fox.is_build_request(text) is build


def test_the_door_sends_chat_to_the_talk_lane():
    src = Path(dashboard.__file__).read_text(encoding="utf-8")
    assert "or not (brief.GO.match(text) or fox.is_build_request(message)" in src
