"""Decision 0081: on the plan route, Alfred's system prompt is only the
parts that are the same turn to turn (SOUL.md, YOU.md, the rules), so the
prompt cache reads it; memory, the clock and the chat window go before the
message in the prompt. A workshop or Fox turn keeps its own layout."""
from __future__ import annotations

from estate.loop import plan_route


def test_the_stable_prefix_stays_and_the_rest_moves_before_the_message():
    system = "SOUL\\nYOU\\nRULES" + "\nRelevant memory:\n- dentist Thursday\nRight now it is Monday 09:00."
    stable = len("SOUL\\nYOU\\nRULES")
    head, prompt = plan_route.split_prompt(system, stable, [{"role": "user", "content": "Hi"},
                                                           {"role": "assistant", "content": "Hello"}],
                                           "What is on tomorrow?")
    assert head == "SOUL\\nYOU\\nRULES"
    assert prompt.index("conversation so far") < prompt.index("Relevant memory") \
        < prompt.index("Right now it is") < prompt.index("## The message\n\nWhat is on tomorrow?")


def test_two_turns_a_minute_apart_share_the_whole_system_prompt():
    def system(minute):
        return "SOUL YOU RULES" + f"\nRight now it is Monday 09:{minute:02d}."
    a, _ = plan_route.split_prompt(system(1), 14, [], "x")
    b, _ = plan_route.split_prompt(system(2), 14, [], "y")
    assert a == b == "SOUL YOU RULES"


def test_the_session_marks_the_end_of_the_stable_parts(tmp_path):
    from estate.config import Settings
    from estate.runtime.session import Session

    settings = Settings(home=tmp_path, provider="claude-plan", model="claude-opus-5-5")
    settings.ensure_home()
    session = Session(settings)
    system = session.build_system("What is on tomorrow?")
    head = system[:session.stable_chars]
    assert "Right now it is" not in head and "Right now it is" in system[session.stable_chars:]
    assert "Your model:" in head
