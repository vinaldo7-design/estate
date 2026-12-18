"""The curator: fade, fold and propose, so the lessons do not only grow.

    make curate

Decision 0004. Three steps, in this order:

  fade     a candidate nothing has touched for FADE_DAYS is retired
  fold     lessons with the same words after normalising, or reworded
           (selfmem.same_lesson, decision 0041), become one: the older
           keeps both lots of evidence, the newer is retired
  propose  a confirmed lesson with PROMOTE_EVIDENCE pieces of evidence, or
           PROMOTE_DAYS old, is listed in docs/journal/promotions.md

Every retirement stores its reason. The curator never edits AGENTS.md or any
other doc, and never promotes a lesson: promotions.md is a list for the owner
to read, and the owner moves a lesson on the Alfred page.
"""

from __future__ import annotations

import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.runtime.selfmem import JOURNAL_DIR, SelfMemory, same_lesson

FADE_DAYS = 30
PROMOTE_DAYS = 60
PROMOTE_EVIDENCE = 3
PROMOTIONS = JOURNAL_DIR / "promotions.md"
# Which status wins a fold: a confirmed lesson is never folded into a candidate.
RANK = {"candidate": 0, "confirmed": 1, "promoted": 2}


def normalise(text: str) -> str:
    """The lesson's words, lower case, without punctuation."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def evidence_count(lesson: dict) -> int:
    return sum(1 for line in lesson["evidence"].splitlines() if line.strip())


def _age(stamp: str, now: datetime) -> timedelta:
    return now - datetime.fromisoformat(stamp)


def fade(store: SelfMemory, now: datetime) -> list[dict]:
    retired = []
    for lesson in store.lessons("candidate"):
        if _age(lesson["updated_at"], now) >= timedelta(days=FADE_DAYS):
            reason = f"faded: a candidate untouched for {FADE_DAYS} days"
            retired.append(store.set_lesson_status(lesson["id"], "retired", reason=reason))
    return retired


def fold(store: SelfMemory) -> list[dict]:
    # Decision 0041: a lesson joins the first group whose first lesson says
    # the same thing, word for word after normalising or reworded.
    groups: list[list[dict]] = []
    for lesson in sorted(store.lessons(), key=lambda item: item["id"]):
        if lesson["status"] not in RANK:
            continue
        for group in groups:
            head = group[0]
            if (normalise(head["text"]) == normalise(lesson["text"])
                    or same_lesson(lesson["text"], [head]) is not None):
                group.append(lesson)
                break
        else:
            groups.append([lesson])
    folded = []
    for group in groups:
        if len(group) < 2:
            continue
        keeper = min(group, key=lambda item: (-RANK[item["status"]], item["id"]))
        for other in sorted(group, key=lambda item: item["id"]):
            if other is keeper:
                continue
            for line in other["evidence"].splitlines():
                if line.strip():
                    store.add_evidence(keeper["id"], line)
            store.set_lesson_status(other["id"], "retired",
                                    reason=f"folded into lesson {keeper['id']}")
            folded.append({"from": other["id"], "into": keeper["id"], "text": other["text"]})
    return folded


def proposals(store: SelfMemory, now: datetime) -> list[dict]:
    return [lesson for lesson in store.lessons("confirmed")
            if evidence_count(lesson) >= PROMOTE_EVIDENCE
            or _age(lesson["created_at"], now) >= timedelta(days=PROMOTE_DAYS)]


def promotions_text(items: list[dict], now: datetime) -> str:
    lines = ["# Promotion proposals", "",
             ("Written by `make curate`. Each lesson below is confirmed and has "
              f"{PROMOTE_EVIDENCE} pieces of evidence or more, or is {PROMOTE_DAYS} days old. "
              "The owner decides whether it belongs in AGENTS.md or a doc, and marks it "
              "promoted on the Alfred page. The curator edits neither."), ""]
    if not items:
        lines.append("No lesson is ready for promotion.")
    for item in items:
        days = _age(item["created_at"], now).days
        lines += [f"## Lesson {item['id']}", "", item["text"], "",
                  (f"Confidence {item['confidence']:.1f}, {evidence_count(item)} pieces of "
                   f"evidence, {days} days old. Source: {item['source']}."), ""]
        lines += [f"- {line}" for line in item["evidence"].splitlines() if line.strip()]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def curate(store: SelfMemory, now: datetime | None = None,
           promotions_path: Path = PROMOTIONS) -> dict:
    """Fade, fold, then write the promotion proposals. Returns what it did."""
    now = now or datetime.now(UTC)
    retired, folded = fade(store, now), fold(store)
    ready = proposals(store, now)
    text = promotions_text(ready, now)
    old = promotions_path.read_text(encoding="utf-8") if promotions_path.is_file() else None
    if text != old:
        promotions_path.parent.mkdir(parents=True, exist_ok=True)
        promotions_path.write_text(text, encoding="utf-8")
    return {"retired": retired, "folded": folded, "proposals": ready,
            "promotions": str(promotions_path)}


def report(done: dict) -> str:
    lines = [f"Faded {len(done['retired'])} candidates."]
    lines += [f"  retired lesson {item['id']}: {item['text']}" for item in done["retired"]]
    lines.append(f"Folded {len(done['folded'])} near-duplicates.")
    lines += [f"  lesson {item['from']} into lesson {item['into']}: {item['text']}"
              for item in done["folded"]]
    lines.append(f"{len(done['proposals'])} lessons proposed for promotion, "
                 f"listed in {done['promotions']}.")
    lines += [f"  lesson {item['id']}: {item['text']}" for item in done["proposals"]]
    return "\n".join(lines)


def main() -> int:
    from estate.config import resolve_home  # noqa: PLC0415

    print(report(curate(SelfMemory(resolve_home().path))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
