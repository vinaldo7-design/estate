"""Desks, clocks and the budget (decision 0104, Oracle step 4).

Six good findings yield five; an empty desk is logged, not padded; the run
stops at the cap and files a partial brief; the sport feed is read by code;
the career desk is off until approved; the scheduler starts one run a night,
inside the window. Every runner and feed is a fake.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from estate.runtime import scheduler
from estate.runtime.oracle import desks, editor, night, requests, standing, store, turns

SGT = timezone(timedelta(hours=8))
THU = datetime(2026, 12, 10, 2, 30, tzinfo=SGT)     # a Thursday, inside the window
SUN = datetime(2026, 12, 13, 2, 30, tzinfo=SGT)
NEVER = lambda: False  # noqa: E731 -- the daily meter, never over

FEED = b"""<?xml version="1.0"?><rss><channel>
<item><title>United beat Spurs 2-1 at Old Trafford</title><link>https://www.bbc.co.uk/sport/football/1</link>
<description>A late winner.</description><pubDate>Wed, 09 Dec 2026 22:00:00 GMT</pubDate></item>
<item><title>Team news before Saturday</title><link>https://www.bbc.co.uk/sport/football/2</link>
<description>Two back from injury.</description><pubDate>Thu, 10 Dec 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""


def feed(url):
    return FEED


class Fake:
    """Readers return `per_desk` findings each (or none for the desks in
    `empty`); the editor marks every finding it is given."""

    def __init__(self, per_desk=2, empty=(), tokens=100):
        self.per_desk, self.empty, self.tokens, self.calls = per_desk, set(empty), tokens, []

    def __call__(self, home, *, system, prompt, model, builtin, hook, max_iterations, label):
        self.calls.append(label)
        if label.startswith("reader"):
            d = label.split(":", 1)[1]
            if d in self.empty:
                return turns.Turn("[]", self.tokens)
            rows = [{"claim": f"{d} finding {i}.", "source_url": f"https://example.com/{d}/{i}",
                     "source_type": "primary", "quote": "q"} for i in range(self.per_desk)]
            return turns.Turn(json.dumps(rows), self.tokens)
        n = prompt.count('"id":')
        marks = [{"id": i, "relevance": 3 if i % 2 else 1, "novelty": 2, "source_quality": 3,
                  "headline": f"H{i}", "why_it_matters": "Matters."} for i in range(1, n + 1)]
        return turns.Turn(json.dumps(marks), self.tokens)


RUN = night.run


def _run(home, now=THU, **kw):
    kw.setdefault("runner", Fake())
    kw.setdefault("get", feed)
    return RUN(home, now, env={}, over_daily=NEVER, **kw)


def test_a_busy_night_briefs_up_to_the_cap_with_no_desk_crowding_out_the_rest(tmp_path):
    got = _run(tmp_path, runner=Fake(per_desk=6))
    assert len(got.briefed) == editor.CAP and len(got.shelved) >= 1
    per = {}
    for it in got.briefed:
        per[it.finding.desk] = per.get(it.finding.desk, 0) + 1
    assert max(per.values()) <= editor.PER_DESK and {"sport", "markets", "career"} <= set(per)
    assert got.status == "done"
    (row,) = store.rows(tmp_path, "SELECT * FROM runs WHERE kind = 'night'")
    assert row["status"] == "done" and row["desk"] == "2026-12-10"
    assert len(store.rows(tmp_path, "SELECT * FROM brief_items")) == editor.CAP
    brief = (store.folder(tmp_path) / "briefs" / "2026-12-10.md").read_text()
    assert "\n## Sport\n" in brief and "\n## Markets\n" in brief and "Tokens:" in brief
    assert brief.index("## The Estate") < brief.index("## Sport")


def test_an_empty_desk_is_logged_not_padded(tmp_path):
    got = _run(tmp_path, runner=Fake(per_desk=1, empty={"ai", "news"}))
    assert got.desks["ai"] == "empty" and got.desks["news"] == "empty"
    assert got.desks["estate"] == "ran" and got.desks["sport"] == "ran"
    assert not any(it.finding.desk in ("ai", "news") for it in got.briefed + got.shelved)
    brief = (store.folder(tmp_path) / "briefs" / "2026-12-10.md").read_text()
    assert "- ai: empty" in brief


def test_every_desk_empty_files_an_empty_brief(tmp_path):
    got = _run(tmp_path, runner=Fake(empty={"estate", "ai", "news", "markets", "career"}),
               get=lambda url: b"<rss/>")
    assert got.status == "empty" and got.briefed == []
    assert "Nothing new" in (store.folder(tmp_path) / "briefs" / "2026-12-10.md").read_text()


def test_the_run_stops_at_the_cap_and_files_a_partial_brief(tmp_path):
    # readers spend the whole budget; the editor is never called; the feed's
    # findings and the readers' are kept on the shelf, and the brief says capped
    fake = Fake(tokens=1000)
    got = night.run(tmp_path, THU, runner=fake, get=feed, env={}, spend_cap=1500, over_daily=NEVER)
    assert got.status == "capped" and "editor" not in fake.calls
    assert got.briefed == []
    (row,) = store.rows(tmp_path, "SELECT status FROM runs WHERE kind = 'night'")
    assert row["status"] == "capped"
    assert store.rows(tmp_path, "SELECT count(*) n FROM findings WHERE place = 'shelf'")[0]["n"] > 0
    assert "(capped)" in (store.folder(tmp_path) / "briefs" / "2026-12-10.md").read_text()


def test_the_run_stops_when_the_daily_meter_is_over(tmp_path):
    fake = Fake()
    got = night.run(tmp_path, THU, runner=fake, get=feed, env={}, over_daily=lambda: True)
    assert got.status == "capped" and fake.calls == []


def test_the_budget_is_ten_percent_of_the_daily_limit_unless_set():
    assert night.budget({"ESTATE_DAILY_TOKENS": "300000000"}) == 30_000_000
    assert night.budget({"ORACLE_NIGHT_TOKENS": "5_000_000", "ESTATE_DAILY_TOKENS": "300000000"}) == 5_000_000
    assert night.budget({}) == night.FALLBACK_TOKENS


def test_the_sport_desk_reads_its_feed_with_no_model(tmp_path):
    fake = Fake(empty={"estate", "ai", "news"})
    got = _run(tmp_path, runner=fake)
    assert not any(c == "reader:sport" for c in fake.calls)
    sport = [it for it in got.briefed + got.shelved if it.finding.desk == "sport"]
    assert {it.finding.source_url for it in sport} == {"https://www.bbc.co.uk/sport/football/1",
                                                     "https://www.bbc.co.uk/sport/football/2"}
    assert sport[0].finding.source_type == "secondary"


def test_a_quiet_sport_night_costs_no_model_call(tmp_path):
    _run(tmp_path, runner=Fake(empty={"estate", "ai", "news"}))      # the feed's two items are briefed
    fake = Fake(empty={"estate", "ai", "news"})
    got = _run(tmp_path, THU + timedelta(days=1), runner=fake)     # same feed: nothing new
    assert "editor" not in fake.calls and got.status == "empty"


def test_a_dead_feed_is_an_empty_desk(tmp_path):
    def dead(url):
        raise OSError("no route")
    got = _run(tmp_path, get=dead)
    assert got.desks["sport"] == "empty"


def test_the_career_desk_runs_nightly_while_the_brief_has_career(tmp_path):
    # Mr Nair gave his watch list (11 Dec), so the seed has Career and it runs
    from estate.runtime import approvals, ship

    assert "career" in {d.name for d in desks.active(tmp_path, THU)}
    assert "London" in desks.task(tmp_path, desks.BY_NAME["career"]).look_for
    card = standing.propose(tmp_path, "## News\n- AI policy\n", "alfred")
    approvals.decide(tmp_path, card, "approve", ship.runner(tmp_path, card, live=tmp_path, fallback=None))
    assert "career" not in {d.name for d in desks.active(tmp_path, THU)}   # his brief, no Career


def test_each_desk_reads_its_own_section_of_the_brief(tmp_path):
    t = desks.task(tmp_path, desks.BY_NAME["sport"])
    assert "Premier League" in t.look_for and "AI policy" not in t.look_for
    fox_q = desks.task(tmp_path, desks.BY_NAME["estate"], ["Best TTS chunk size?"])
    assert "Best TTS chunk size?" in fox_q.look_for


def test_requests_are_served_first_and_within_their_shares(tmp_path):
    a = requests.ask(tmp_path, "Agent memory papers", "fox")
    b = requests.ask(tmp_path, "More agent memory papers", "fox")
    c = requests.ask(tmp_path, "AI policy UK", "vinay")
    fake = Fake(tokens=400)
    got = night.run(tmp_path, THU, runner=fake, get=feed, env={}, spend_cap=1000, over_daily=NEVER)
    # Mr Nair's first; Fox's share is 30% of 1000 = 300, so his second is out of budget
    assert list(got.requests) == [c["id"], a["id"], b["id"]]
    assert got.requests[c["id"]] == "filed" and got.requests[a["id"]] == "filed"
    assert got.requests[b["id"]] == "out_of_budget"


# ---- the clock ---------------------------------------------------------------------

@pytest.mark.parametrize(("hour", "minute", "inside"), [(0, 59, False), (1, 0, True), (5, 30, True),
                                                         (5, 31, False), (14, 0, False)])
def test_the_window_is_one_to_half_past_five(hour, minute, inside):
    assert night.in_window(THU.replace(hour=hour, minute=minute)) is inside


def test_the_scheduler_starts_one_run_a_night_inside_the_window(tmp_path, monkeypatch):
    assert scheduler.BUILTINS["oracle_night"][0] == 15
    calls = []
    monkeypatch.setattr(night, "run", lambda home, now, runner=None: calls.append(now) or _run(home, now))
    assert night.start_if_due(tmp_path, THU.replace(hour=12), background=False) is False
    assert night.start_if_due(tmp_path, THU, background=False) is True
    assert night.start_if_due(tmp_path, THU + timedelta(minutes=30), background=False) is False
    assert len(calls) == 1
    (finding,) = scheduler.oracle_night(tmp_path, THU + timedelta(minutes=45))
    assert finding.key == "oracle-brief:2026-12-10" and " item(s)" in finding.text


def test_sport_feeds_follow_their_seasons():
    from datetime import date

    def read(today):
        return {f.label for f in desks.BY_NAME["sport"].feeds if f.in_season(today)}
    december, april, july = read(date(2026, 12, 11)), read(date(2027, 4, 20)), read(date(2027, 7, 1))
    assert {"Premier League", "Champions League", "Formula 1"} <= december
    assert "NBA" not in december and "Tennis" not in december
    assert "NBA" in april and "Tennis" not in april
    assert "Tennis" in july and "Premier League" not in july      # Wimbledon, the close season
    assert "Tennis" in read(date(2027, 1, 20))                    # the Australian Open


def test_out_of_season_feeds_are_not_fetched_and_one_dead_feed_spares_the_rest():
    from datetime import date
    asked = []

    def get(url):
        asked.append(url)
        if "premier-league" in url:
            raise OSError("down")
        return FEED
    got = desks.feed_findings(desks.BY_NAME["sport"], get, date(2026, 12, 11))
    assert not any("nba" in u or "tennis" in u for u in asked)
    assert got and all(f.claim.startswith(("Champions League: ", "Formula 1: ")) for f in got)


def test_the_world_desk_reads_the_days_major_stories_with_no_model(tmp_path):
    fake = Fake(empty={"estate", "ai", "news"})
    got = _run(tmp_path, runner=fake)
    assert "world" in got.desks and not any(c == "reader:world" for c in fake.calls)
    assert desks.BY_NAME["world"].feeds[0].url.endswith("/news/world/rss.xml")


def test_the_markets_desk_reports_and_never_advises(tmp_path):
    look = desks.task(tmp_path, desks.BY_NAME["markets"]).look_for
    assert "never recommend buying, selling or holding" in look
    assert "Information, not advice" in look       # from his standing brief's Markets section
