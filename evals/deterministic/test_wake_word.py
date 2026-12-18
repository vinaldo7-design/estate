"""The wake-word matcher is a pure function — so it gets deterministic evals.
Whisper mangles phrases in predictable ways; these cases pin the fuzziness."""

import pytest

from estate.gateway.voice import matches_wake

SHOULD_WAKE = [
    ("hey alfred", "hey alfred"),
    ("Hey, Alfred!", "hey alfred"),               # punctuation
    ("heyalfred", "hey alfred"),               # whisper drops the space
    ("so anyway hey alfred schedule it", "hey alfred"),  # embedded in speech
    ("hey alfrid", "hey alfred"),              # one-letter mangle → fuzzy match
    ("Hey Alfred", "hey alfred"),
    ("hey computer, what's up", "hey computer"),
    # variants after a comma cover other scripts
    ("ねえアルフレッド", "hey alfred,ねえアルフレッド"),
    ("ねえアルフレッドねえ", "hey alfred,ねえアルフレッド"),
    ("小助手你好", "hey alfred,小助手"),
]

SHOULD_NOT_WAKE = [
    ("what a nice day", "hey alfred"),
    ("wake up call at nine", "hey alfred"),
    ("", "hey alfred"),
    ("hey alfred", ""),                        # no wake word configured
    ("walk to work", "hey alfred"),
]


@pytest.mark.parametrize("heard,wake", SHOULD_WAKE, ids=[h for h, _ in SHOULD_WAKE])
def test_wakes(heard, wake):
    assert matches_wake(heard, wake)


@pytest.mark.parametrize("heard,wake", SHOULD_NOT_WAKE, ids=[h or "empty" for h, _ in SHOULD_NOT_WAKE])
def test_stays_asleep(heard, wake):
    assert not matches_wake(heard, wake)
