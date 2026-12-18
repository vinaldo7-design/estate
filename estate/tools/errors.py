"""Errors that say what to do next (decision 0015).

A tool's error is read by the model, not by a person, and the model's next
move depends on it. "No fact with id 7." leaves it guessing; "No fact with id
7. Search first (action search) for the id, then call it again." does not.

`says_next(text)` is the lint: True when the text names a next step, in one
of the phrasings below. evals/deterministic/test_tool_errors.py calls every
tool into its error paths and holds each answer to it. A new error should use
one of these phrasings, or add one here with its reason.
"""

from __future__ import annotations

import re

NEXT_STEP = re.compile(
    r"\b("
    r"call (it|\w+) again"            # retry with changed arguments
    r"|call \w+ first"                # another tool must run before this one
    r"|search first"                  # find the id, then act on it
    r"|try again"                     # a passing failure
    r"|(ask|tell) the (user|owner)"   # a person has to act
    r"|answer (from|with)"            # give up on the tool and answer
    r"|pick another"                  # a name was taken
    r"|do not call it again"          # final: stop asking
    r"|use one of"                    # a closed set of values
    r"|use the result"                # the answer is already in hand
    r")\b",
    re.IGNORECASE)


def says_next(text: str) -> bool:
    """True when `text` tells the model what to do next."""
    return bool(NEXT_STEP.search(text or ""))
