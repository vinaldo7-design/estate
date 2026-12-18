"""What a reader returns: findings, checked field by field (decision 0103).

A reader's reply is a JSON list. `parse` keeps only the fields of a finding,
of the right type and length, and drops everything else, so a page that
talks a reader into adding a field, an instruction or a long passage gets
nothing past this point. The desk is set by the harness, never the reader.

    claim        one sentence, at most CLAIM_MAX characters
    source_url   http or https
    source_type  primary or secondary
    quote        under QUOTE_MAX characters
    published    a date as the page gives it, or ""

`key` is what the ledger compares: the URL with its query, fragment, "www."
and trailing slash taken off, so the same page read twice is one key.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

CLAIM_MAX = 400
QUOTE_MAX = 299          # "under 300 characters"
PUBLISHED_MAX = 40
TYPES = ("primary", "secondary")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ARRAY = re.compile(r"\[.*\]", re.DOTALL)


@dataclass(frozen=True)
class Finding:
    desk: str
    claim: str
    source_url: str
    source_type: str
    quote: str = ""
    published: str = ""

    @property
    def key(self) -> str:
        return key(self.source_url)

    def as_dict(self) -> dict:
        return {**asdict(self), "key": self.key}


def key(url: str) -> str:
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}"


def _text(value, cap: int) -> str:
    if not isinstance(value, str):
        return ""
    value = " ".join(_CONTROL.sub(" ", value).split())
    return value[:cap].rstrip()


def _url(value) -> str:
    if not isinstance(value, str):
        return ""
    value = value.strip()
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc or " " in value:
        return ""
    return value[:600]


def check(raw: dict, desk: str) -> Finding | None:
    """One finding from one dict, or None when it is not a finding."""
    if not isinstance(raw, dict):
        return None
    claim, url = _text(raw.get("claim"), CLAIM_MAX), _url(raw.get("source_url"))
    kind = raw.get("source_type") if raw.get("source_type") in TYPES else ""
    if not claim or not url or not kind:
        return None
    return Finding(desk=desk, claim=claim, source_url=url, source_type=kind,
                   quote=_text(raw.get("quote"), QUOTE_MAX),
                   published=_text(raw.get("published"), PUBLISHED_MAX))


def parse(reply: str, desk: str) -> list[Finding]:
    """The findings in a reader's reply. A reply with no JSON list is an empty desk."""
    match = _ARRAY.search(reply or "")
    if not match:
        return []
    try:
        data = json.loads(match.group())
    except json.JSONDecodeError:
        return []
    found, seen = [], set()
    for raw in data if isinstance(data, list) else []:
        f = check(raw, desk)
        if f is not None and (f.key, f.claim) not in seen:
            seen.add((f.key, f.claim))
            found.append(f)
    return found
