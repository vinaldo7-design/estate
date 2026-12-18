"""The five desks and their clocks, and the sport feed (decision 0104).

    desk     looks for                                   runs                     goes to
    estate   answers to Fox's questions; new harness,     nightly, question-led    Fox's desk (step 5)
             voice and memory techniques
    ai       new papers and releases, primary only        nightly                  the brief
    career   companies, roles, openings                   nightly, while the       the brief, private
                                                          brief has a Career
                                                          section
    markets  companies doing well, market moves           nightly                  the brief
    sport    Premier League, Champions League, F1, the    nightly, from feeds in   the brief
             four Grand Slams, the NBA run-in             season: no model reads
                                                          a page
    news     the latest in AI, from the brief's topics    nightly                  the brief
    world    the day's major world stories                nightly, from a feed     the brief

Each desk's instructions are its own section of the standing brief, so what
she looks for is what Mr Nair approved. The sport and world desks read RSS
feeds with no model: only a new headline reaches the editor, so a quiet week
costs no model call at all. A feed with a season (the NBA from April, the
Grand Slams in their fortnights) is read only in it, so the brief is not
filled with a sport he is not following yet.
"""
from __future__ import annotations

import logging
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from estate.runtime.oracle import findings as fnd
from estate.runtime.oracle import reader, standing

log = logging.getLogger(__name__)


Day = tuple[int, int]                  # (month, day)


@dataclass(frozen=True)
class Feed:
    url: str
    label: str
    season: tuple[tuple[Day, Day], ...] = ()     # windows it is read in; none is all year

    def in_season(self, today: date) -> bool:
        if not self.season:
            return True
        md = (today.month, today.day)
        return any((a <= md <= b) if a <= b else (md >= a or md <= b) for a, b in self.season)


BBC = "https://feeds.bbci.co.uk"
SPORT_FEEDS: tuple[Feed, ...] = (
    Feed(f"{BBC}/sport/football/premier-league/rss.xml", "Premier League", (((8, 1), (5, 31)),)),
    Feed(f"{BBC}/sport/football/champions-league/rss.xml", "Champions League", (((7, 1), (6, 10)),)),
    Feed(f"{BBC}/sport/formula1/rss.xml", "Formula 1", (((2, 15), (12, 15)),)),
    # the four Grand Slams: Australian Open, Roland Garros, Wimbledon, US Open
    Feed(f"{BBC}/sport/tennis/rss.xml", "Tennis",
         (((1, 8), (2, 2)), ((5, 18), (6, 10)), ((6, 23), (7, 16)), ((8, 18), (9, 12)))),
    # the NBA only from the playoff run-in to the Finals
    Feed("https://www.espn.com/espn/rss/nba/news", "NBA", (((3, 25), (6, 25)),)),
)
WORLD_FEEDS: tuple[Feed, ...] = (Feed(f"{BBC}/news/world/rss.xml", "World"),)


@dataclass(frozen=True)
class Desk:
    name: str
    section: str              # its heading in the standing brief
    title: str
    look_for: str             # what a reader is told, before the brief's section
    weekly: bool = False      # Sunday night only
    feeds: tuple[Feed, ...] = ()   # RSS feeds read with no model


DESKS: tuple[Desk, ...] = (
    Desk("estate", "Estate", "The Estate desk",
         "New techniques for agent harnesses, voice agents and agent memory that Mr Fox could "
         "build into the Estate. Primary sources first."),
    Desk("ai", "AI research", "AI research",
         "New AI papers, model releases and system cards from the last few days. Primary sources only."),
    Desk("career", "Career", "Career",
         "Openings and company moves that match the role types and companies below, at most two roles "
         "from one company. Describe roles, "
         "never a person. Only roles open now."),
    Desk("sport", "Sport", "Sport",
         "Premier League and Champions League football, Formula 1, the four tennis Grand Slams, "
         "and the NBA from the playoff run-in to the Finals.",
         feeds=SPORT_FEEDS),
    Desk("markets", "Markets", "Markets",
         "Companies doing well in the last few days: earnings, funding, growth, big contracts, and the "
         "day's major market moves. Report what happened with the best sources to read. Information "
         "only: never recommend buying, selling or holding anything."),
    Desk("news", "News", "News",
         "The latest in AI from the last day: launches, deals, policy and regulation. "
         "Prefer the original report."),
    Desk("world", "News", "World news",
         "The day's major world news stories.", feeds=WORLD_FEEDS),
)
BY_NAME = {d.name: d for d in DESKS}
FEED_ITEMS = 4                # newest items taken from each feed
FEED_TIMEOUT = 15


def section(text: str, heading: str) -> str:
    """One `## heading` section of the standing brief, without its heading."""
    m = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""


def active(home: Path, now: datetime) -> list[Desk]:
    """The desks that run tonight. Career only once approved, and only on
    Sunday night (the run after Sunday evening, so Sunday or early Monday)."""
    out = []
    for d in DESKS:
        if d.name == "career" and not standing.career_on(home):
            continue
        if d.weekly and not (now.weekday() == 6 or (now.weekday() == 0 and now.hour < 12)):
            continue
        out.append(d)
    return out


def task(home: Path, desk: Desk, open_questions: list[str] = ()) -> reader.Task:
    """A reader's task for one desk: its line, its section of the brief, and,
    for the Estate desk, Fox's open questions."""
    brief = standing.current(home)
    look = desk.look_for + ("\n\n" + section(brief, desk.section) if section(brief, desk.section) else "")
    if desk.name == "estate" and open_questions:
        look += "\n\nMr Fox's open questions, answer these first:\n" + "\n".join(f"- {q}" for q in open_questions)
    return reader.Task(desk=desk.name, look_for=look)


# ---- the sport feed ---------------------------------------------------------------

Fetch = Callable[[str], bytes]


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "estate-oracle/1"})
    with urllib.request.urlopen(req, timeout=FEED_TIMEOUT) as r:  # noqa: S310 -- fixed https feed
        return r.read(2_000_000)


def feed_findings(desk: Desk, get: Fetch = fetch, today: date | None = None) -> list[fnd.Finding]:
    """Each in-season feed's newest items as findings, read by code: headline
    as the claim, the link, "secondary" (a news report), the date. No model
    call. A dead feed is skipped; the others are still read."""
    today = today or date.today()
    out: list[fnd.Finding] = []
    seen: set[str] = set()
    for feed in desk.feeds:
        if not feed.in_season(today):
            continue
        try:
            root = ET.fromstring(get(feed.url))
        except Exception as exc:     # noqa: BLE001 -- one dead feed is not a dead desk
            log.warning("the %s feed failed: %s", feed.label, exc)
            continue
        taken = 0
        for item in root.iter("item"):
            title, link = (item.findtext("title") or "").strip(), (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            when = item.findtext("pubDate") or ""
            try:
                when = parsedate_to_datetime(when).date().isoformat()
            except (TypeError, ValueError):
                when = ""
            f = fnd.check({"claim": f"{feed.label}: {title}", "source_url": link,
                           "source_type": "secondary", "quote": desc, "published": when}, desk.name)
            if f is not None and f.key not in seen:
                seen.add(f.key)
                out.append(f)
                taken += 1
            if taken >= FEED_ITEMS:
                break
    return out
