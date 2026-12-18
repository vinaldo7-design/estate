"""Labelled memory sets for the retrieval evals (decision 0020).

Two sets, both played against a seeded temp store, both deterministic:

- `RECALL_FACTS` and `RECALL_QUESTIONS`: 40 facts (four of them later change,
  two are repeated) and 26 questions, each labelled with the text its answer
  needs and, for a fact that changed, the old text that should no longer win.
  `recall_at_5` scores a fact store on them.
- `SESSIONS` and `LME_QUESTIONS`: 30 dated multi-session conversations, each
  one fact and one episode, and 25 questions in the five LongMemEval kinds
  (single fact, multi-session, temporal, knowledge update, abstain).
  `score_lme` scores the retrieval layer on them.

The helpers use the stores' write path when it exists (`facts.write`), and
plain `add` otherwise, so the same set measures the code before and after.
"""

from __future__ import annotations

import inspect
from datetime import date

TODAY = date(2026, 12, 8)

RECALL_FACTS = [
    ("alex", "Alex lives in Paris"),
    ("alex", "Alex works at Acme as a designer"),
    ("alex", "Alex's birthday is 3 March"),
    ("priya", "Priya is Vinay's sister"),
    ("priya", "Priya lives in Lisbon"),
    ("priya", "Priya is allergic to peanuts"),
    ("vinay", "Vinay prefers morning meetings"),
    ("vinay", "Vinay drinks flat whites with oat milk"),
    ("vinay", "Vinay's dentist is Dr Okafor in Marylebone"),
    ("vinay", "Vinay runs the Thames path on Sundays"),
    ("acme-project", "The Acme demo is due on 14 January"),
    ("acme-project", "The Acme budget is 40,000 pounds"),
    ("sam", "Sam is Vinay's accountant at Hollis and Reed"),
    ("sam", "Sam's phone number ends in 4471"),
    ("mum", "Vinay's mum lives in Lyon"),
    ("mum", "Vinay's mum's birthday is 21 August"),
    ("car", "Vinay's car is a grey Golf, registration ends AE21"),
    ("car", "The car's MOT is due in April"),
    ("london-flat", "The London flat is in Islington"),
    ("london-flat", "The flat's boiler was serviced in October"),
    ("jo", "Jo is Vinay's manager"),
    ("jo", "Jo prefers Slack to email"),
    ("travel", "Vinay flies British Airways and has a Silver card"),
    ("travel", "Vinay's preferred seat is an aisle seat"),
    ("gym", "Vinay's gym is Third Space in Islington"),
    ("vinay", "Vinay is vegetarian"),
    ("ben", "Ben is Priya's husband"),
    ("ben", "Ben plays cello in an orchestra"),
    ("bank", "Vinay banks with Monzo"),
    ("vinay", "Vinay's favourite restaurant is Dishoom in King's Cross"),
    # what changed later
    ("alex", "Alex lives in Berlin"),
    ("vinay", "Vinay prefers afternoon meetings"),
    ("acme-project", "The Acme budget is 55,000 pounds"),
    ("priya", "Priya lives in Porto"),
    # said twice
    ("vinay", "Vinay is vegetarian"),
    ("jo", "Jo prefers Slack to email"),
    # neighbours that compete for the same words
    ("alfred", "Alfred should address Vinay as Master Nair"),
    ("kochi", "Lyon is in Kerala"),
    ("berlin-trip", "Vinay visited Berlin in May for a conference"),
    ("lisbon", "Vinay likes the pastries in Lisbon"),
]

# (question, text the answer needs, the old fact's text or None)
RECALL_QUESTIONS = [
    ("Where does Alex live?", "Alex lives in Berlin", "Alex lives in Paris"),
    ("What time of day does Vinay like meetings?", "afternoon meetings", "morning meetings"),
    ("What is the Acme budget?", "55,000", "40,000"),
    ("Which city is Priya in now?", "Priya lives in Porto", "Priya lives in Lisbon"),
    ("When is Alex's birthday?", "3 March", None),
    ("Who is Sam?", "accountant", None),
    ("What is Sam's phone number?", "4471", None),
    ("Where does mum live?", "mum lives in Lyon", None),
    ("When is mum's birthday?", "21 August", None),
    ("When is the MOT due for the car?", "MOT is due in April", None),
    ("What car does Vinay drive?", "grey Golf", None),
    ("Where is the flat?", "flat is in Islington", None),
    ("When was the boiler serviced?", "boiler", None),
    ("How does Jo like to be contacted?", "Slack", None),
    ("Who is Vinay's manager?", "Jo is Vinay's manager", None),
    ("Which airline does Vinay fly?", "British Airways", None),
    ("What seat does Vinay prefer on flights?", "aisle seat", None),
    ("Which gym does Vinay go to?", "Third Space", None),
    ("Is Vinay vegetarian?", "vegetarian", None),
    ("Who is Ben?", "Priya's husband", None),
    ("What instrument does Ben play?", "cello", None),
    ("Which bank does Vinay use?", "Monzo", None),
    ("What is Vinay's favourite restaurant?", "Dishoom", None),
    ("Is Priya allergic to anything?", "peanuts", None),
    ("Who is Vinay's dentist?", "Okafor", None),
    ("When is the Acme demo due?", "14 January", None),
]


def _write(facts, subject: str, content: str, learnt_at: str | None = None) -> None:
    if hasattr(facts, "write"):
        facts.write(subject, content, learnt_at=learnt_at)
    else:
        facts.add(subject, content)


def seed_recall(facts) -> None:
    for subject, content in RECALL_FACTS:
        _write(facts, subject, content)


def recall_at_5(facts) -> dict:
    """hits: questions whose answer text is in the top 5. stale: questions
    whose top 5 still holds the fact that changed."""
    hits, stale, misses = 0, 0, []
    for question, needs, old in RECALL_QUESTIONS:
        top = facts.search(question, 5)
        if any(needs in line for line in top):
            hits += 1
        else:
            misses.append(question)
        if old and any(line.endswith(old) for line in top):
            stale += 1
    return {"hits": hits, "questions": len(RECALL_QUESTIONS), "stale": stale, "misses": misses}


# (date, channel, fact subject, fact, episode)
SESSIONS = [
    ("2026-09-02", "dashboard", "priya", "Priya's daughter is called Meera",
     "Dinner with Priya at Dishoom; talked about Meera starting school"),
    ("2026-09-05", "phone", "alex", "Alex works at Acme as a designer",
     "Call with Alex about the Acme logo brief"),
    ("2026-09-08", "dashboard", "lisbon-trip", "The Lisbon trip is planned for October",
     "Started planning a Lisbon trip, looked at flights"),
    ("2026-09-11", "cli", "gym", "Vinay trains at Third Space",
     "Signed up at Third Space gym in Islington"),
    ("2026-09-14", "voice", "sam", "Sam's fee is 750 pounds a year",
     "Meeting with Sam the accountant about the tax return"),
    ("2026-09-17", "dashboard", "car", "The car insurance renews in March",
     "Renewed breakdown cover for the car"),
    ("2026-09-20", "phone", "ben", "Ben is learning Portuguese",
     "Ben said he is learning Portuguese for Porto"),
    ("2026-09-23", "dashboard", "book-club", "The book club meets on the first Thursday",
     "Book club discussed Middlemarch"),
    ("2026-09-26", "cli", "alfred", "Alfred runs on a Mac mini",
     "Moved Alfred to the Mac mini in the study"),
    ("2026-09-29", "dashboard", "mum", "Mum's flight to London lands on 12 December",
     "Booked mum's flight from Lyon to London"),
    ("2026-10-02", "dashboard", "lisbon-trip", "The Lisbon hotel is the Memmo Alfama",
     "Booked the Memmo Alfama hotel for the Lisbon trip"),
    ("2026-10-05", "phone", "jo", "Jo approved the Q1 roadmap",
     "Review with Jo of the Q1 roadmap"),
    ("2026-10-08", "dashboard", "priya", "Priya's birthday is 19 October",
     "Bought a birthday present for Priya, a ceramics class"),
    ("2026-10-11", "voice", "running", "Vinay's 10k best is 48 minutes",
     "Ran the Regent's Park 10k in 48 minutes"),
    ("2026-10-14", "dashboard", "lisbon-trip", "Vinay flew to Lisbon on 14 October",
     "Flew to Lisbon; tram 28 to Alfama"),
    ("2026-10-17", "dashboard", "acme-project", "The Acme launch moved to February",
     "Acme launch slipped to February after the security review"),
    ("2026-10-20", "cli", "flat", "The flat's boiler was replaced in October",
     "Boiler replaced at the Islington flat by British Gas"),
    ("2026-10-23", "phone", "alex", "Alex left Acme and joined Monzo",
     "Coffee with Alex, who has just joined Monzo"),
    ("2026-10-26", "dashboard", "book-club", "The book club meets on the last Thursday",
     "Book club chose Rebecca by Daphne du Maurier"),
    ("2026-10-29", "dashboard", "photography", "Vinay shoots on a Fujifilm X100",
     "Photo walk along the canal with the Fujifilm"),
    ("2026-11-01", "voice", "sam", "Sam's fee is 900 pounds a year",
     "Sam sent the engagement letter"),
    ("2026-11-04", "dashboard", "priya", "Priya moved to Porto",
     "Helped Priya plan her move to Porto"),
    ("2026-11-07", "dashboard", "running", "Vinay's 10k best is 46 minutes",
     "Ran a 46 minute 10k in Battersea; entered the Brighton marathon"),
    ("2026-11-10", "phone", "jo", "Jo is on leave until 5 January",
     "Jo said she is on leave from mid December until 5 January"),
    ("2026-11-13", "dashboard", "gym", "Vinay cancelled Third Space and joined Gymbox",
     "Cancelled Third Space and joined Gymbox in Farringdon"),
    ("2026-11-16", "dashboard", "mum", "Mum is staying three weeks in London",
     "Planned mum's three week stay, spare room ready"),
    ("2026-11-19", "cli", "acme-project", "The Acme budget is 55,000 pounds",
     "Acme budget raised at the steering meeting"),
    ("2026-11-24", "dashboard", "priya", "Priya flies to Porto on 25 November",
     "Dinner with Priya at Gymkhana before she left for Porto"),
    ("2026-12-01", "phone", "alex", "Alex's new team at Monzo works on payments",
     "Lunch with Alex about the Monzo payments team"),
    ("2026-12-03", "dashboard", "car", "The car's MOT is booked for 9 January",
     "Booked the car's MOT for 9 January"),
]

# (kind, question, needs (all of), must not hold (or the old fact's text for an update))
LME_QUESTIONS = [
    ("single", "What is Priya's daughter called?", ["Meera"], None),
    ("single", "Which hotel did we book in Lisbon?", ["Memmo Alfama"], None),
    ("single", "Which camera do I use for photography?", ["Fujifilm"], None),
    ("single", "When does mum's flight land?", ["12 December"], None),
    ("single", "What is Alfred running on?", ["Mac mini"], None),
    ("multi", "What happened with the Lisbon trip?", ["Memmo Alfama", "14 October"], None),
    ("multi", "What do I know about Jo?", ["Q1 roadmap", "5 January"], None),
    ("multi", "What has mum got planned in London?", ["12 December", "three weeks"], None),
    ("multi", "What changed on the Acme project?", ["February", "55,000"], None),
    ("multi", "What do I know about the car?", ["March", "9 January"], None),
    ("temporal", "Who did I have dinner with in November?", ["Gymkhana"], "Dishoom"),
    ("temporal", "What did I do with Alex in October?", ["joined Monzo"], "logo brief"),
    ("temporal", "What did the book club do in September?", ["Middlemarch"], "Rebecca"),
    ("temporal", "What did I do last week?", ["payments team"], "Gymkhana"),
    ("temporal", "What did I sort out for the flat in October?", ["Boiler replaced"], None),
    ("update", "Which gym does Vinay go to?", ["Gymbox"], "Vinay trains at Third Space"),
    ("update", "Where does Alex work?", ["Monzo"], "Alex works at Acme as a designer"),
    ("update", "When does the book club meet?", ["last Thursday"],
     "The book club meets on the first Thursday"),
    ("update", "What is Sam's fee?", ["900"], "Sam's fee is 750 pounds a year"),
    ("update", "What is Vinay's 10k best?", ["46 minutes"], "Vinay's 10k best is 48 minutes"),
    ("abstain", "Who is my dentist?", [], None),
    ("abstain", "What is the wifi password?", [], None),
    ("abstain", "When is my passport renewal?", [], None),
    ("abstain", "What breed is the neighbour's dog?", [], None),
    ("abstain", "Which terminal at Heathrow?", [], None),
]

KINDS = ("single", "multi", "temporal", "update", "abstain")


def seed_sessions(facts, episodes) -> None:
    """Each session writes its fact and its episode, dated that day. A store
    with the structured episode columns gets the channel and fact ids too."""
    structured = "channel" in inspect.signature(episodes.add).parameters
    for day, channel, subject, fact, episode in SESSIONS:
        before = facts.search_with_ids(fact, 50) if structured else []
        _write(facts, subject, fact, learnt_at=day)
        if structured:
            ids = [r["id"] for r in facts.search_with_ids(fact, 50)
                   if r["id"] not in {b["id"] for b in before}]
            episodes.add(episode, happened_at=day, channel=channel, fact_ids=ids)
        else:
            episodes.add(episode, happened_at=day)


def answer(facts, episodes, question: str, today: date = TODAY) -> tuple[list[str], list[str]]:
    """What the retrieval layer hands the model: the top 5 facts and the top
    3 episodes, the episodes kept to the question's dates when it names any."""
    from estate.memory.retrieval_gate import date_window

    window = date_window(question, today)
    kw = {"since": window[0], "until": window[1]} if window else {}
    if "today" in inspect.signature(episodes.search).parameters:
        kw["today"] = today.isoformat()
    return facts.search(question, 5), episodes.search(question, top_k=3, **kw)


def passes(kind: str, needs: list[str], avoid: str | None, found_facts: list[str],
           found_episodes: list[str]) -> bool:
    lines = found_facts + found_episodes
    if kind == "abstain":
        return not lines
    if not all(any(n in line for line in lines) for n in needs):
        return False
    if kind == "update":
        # The newest value wins: the old fact is gone, or ranks below the new one.
        new = next((i for i, f in enumerate(found_facts) if needs[0] in f), None)
        old = next((i for i, f in enumerate(found_facts) if f.endswith(avoid)), None)
        return new is not None and (old is None or new < old)
    return not (avoid and any(avoid in line for line in lines))


def score_lme(facts, episodes, today: date = TODAY) -> dict:
    """{kind: [passed, total]} and the questions that failed."""
    out = {k: [0, 0] for k in KINDS}
    failed = []
    for kind, question, needs, avoid in LME_QUESTIONS:
        f, e = answer(facts, episodes, question, today)
        ok = passes(kind, needs, avoid, f, e)
        out[kind][0] += ok
        out[kind][1] += 1
        if not ok:
            failed.append(question)
    out["failed"] = failed
    return out
