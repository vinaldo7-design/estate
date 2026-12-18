"""DETERMINISTIC EVAL — the semantic-memory store, held to its contract.

This suite exists because the contract was never written down, so a second
backend silently didn't meet it: it had two of the six methods, which broke the
dashboard's memory page, the manage_memory tool's update and delete, and worst
of all made `search_with_ids` return `[]` through a `hasattr(...) else []`
guard, so the agent told users a fact didn't exist while it sat in the
database.

The hosted backends are gone (decision 0052); SQLite is the only store, so the
contract is the six methods named in CONTRACT below, the ones the dashboard and
manage_memory call. The first test is the one that would have caught the
original bug: every method is PRESENT. It cannot check signatures or
behaviour, so the rest of the file does that by exercising them. (The contract
used to be a typing.Protocol in semantic/base.py; with one store and nothing
else reading it, it moved here, in stage 1 of the code cut.)

Offline: SQLite in tmp_path, no keys, no network.
"""

from __future__ import annotations

import inspect

import pytest

from estate.db import connect
from estate.memory.semantic.store import SqliteFactStore


@pytest.fixture
def store(tmp_path):
    return SqliteFactStore(connect(tmp_path))


def test_the_backend_declares_every_method_the_contract_requires(store):
    """THE regression. A second store shipped missing four of the six and
    nothing anywhere noticed until a user switched backends."""
    missing = [m for m in CONTRACT if not callable(getattr(store, m, None))]
    assert missing == [], f"{type(store).__name__} is missing: {', '.join(missing)}"


def test_add_then_search_round_trips(store):
    store.add("jensen", "Jensen always wears a leather jacket")
    assert any("leather jacket" in hit for hit in store.search("jensen leather jacket"))


def test_a_miss_returns_empty_rather_than_raising(store):
    """A memory backend that throws takes the whole turn down with it."""
    assert store.search("nothing here matches this at all") == []


def test_search_with_ids_returns_ids_that_update_accepts(store):
    """The lookup step of every correction. When this returns [] on failure
    instead of raising, the agent reports the memory does not exist — which is
    precisely what the `hasattr` guard in manage_memory used to cause."""
    store.add("elon", "The launch is in March")
    rows = store.search_with_ids("elon launch")
    assert rows, "search_with_ids found nothing it just stored"
    assert "id" in rows[0] and "content" in rows[0]
    assert store.update(rows[0]["id"], "The launch is in June") is True


def test_update_changes_what_search_returns(store):
    store.add("elon", "The launch is in March")
    rid = store.search_with_ids("elon launch")[0]["id"]
    store.update(rid, "The launch is in June")
    assert any("June" in hit for hit in store.search("elon launch"))


def test_delete_removes_the_fact(store):
    store.add("tom", "Tom Holland cannot keep a secret")
    rid = store.search_with_ids("tom holland secret")[0]["id"]
    assert store.delete(rid) is True
    assert not any("secret" in hit for hit in store.search("tom holland secret"))


@pytest.mark.parametrize("method", ["update", "delete"])
def test_an_unknown_id_is_false_not_an_exception(store, method):
    """False means "no such row". Raising here would turn a stale id in the
    dashboard into a 500."""
    assert getattr(store, method)(*( (999_999, "x") if method == "update" else (999_999,) )) is False


def test_list_returns_what_was_added(store):
    store.add("pikachu", "Pikachu is coming to the dinner party")
    rows = store.list(50)
    assert any("Pikachu" in r["content"] for r in rows)
    assert all({"id", "subject", "content"} <= set(r) for r in rows)


def test_non_ascii_round_trips_on_every_backend(store):
    """The 2026-08-05 bug (see test_memory_search.py) was one backend's query
    builder dropping non-ASCII. Pinning it HERE means a new backend cannot
    reintroduce it — the failure mode was users silently receiving somebody
    else's memories, which no amount of English test coverage would catch."""
    store.add("сергей", "Сергей любит плавать")
    assert store.search("Сергей") != [], "a Cyrillic fact stored but not findable"


def test_a_fact_is_searchable_the_moment_add_returns(store):
    """The row and its FTS5 index land in one transaction, so nothing waits
    (the hosted stores needed a settle() wait; it went with them, decision 0052)."""
    store.add("alex", "runs a robotics startup")
    assert store.search("robotics") != []


# --- memory with no hosted backend (decision 0052) ----------------------------

def test_memory_loads_and_searches_with_no_hosted_backend(tmp_path, monkeypatch):
    """Memory builds the SQLite store from default settings and finds what it
    stored, with no key and no network. A leftover ESTATE_SEMANTIC_STORE from
    an old .env is ignored, never an error: the hosted stores are gone."""
    from types import SimpleNamespace

    from estate.config import Settings
    from estate.memory import Memory

    monkeypatch.setenv("ESTATE_SEMANTIC_STORE", "mem0")
    monkeypatch.delenv("ESTATE_EPISODIC_STORE", raising=False)
    settings = Settings(home=tmp_path)
    assert not hasattr(settings, "semantic_store")
    memory = Memory(connect(tmp_path), settings, client=SimpleNamespace())
    assert type(memory.facts) is SqliteFactStore
    memory.facts.add("priya", "Priya prefers morning meetings")
    assert memory.facts.search("Priya morning") == ["[priya] Priya prefers morning meetings"]


# --- the suite keeps itself honest -------------------------------------------

# What the dashboard and manage_memory call on the store, in that order. It
# sits below the marker so its own quoted names do not count as tests.
CONTRACT = ("add", "search", "list", "search_with_ids", "update", "delete")


def test_every_method_on_the_contract_is_actually_exercised_here():
    """A contract only helps if the suite grows with it. Add a method to
    CONTRACT without testing it and this fails — otherwise the contract
    silently widens and we are back to trusting that backends implement it,
    which is the exact assumption that broke."""
    source = inspect.getsource(inspect.getmodule(test_add_then_search_round_trips))
    body = source.split("# --- the suite keeps itself honest", 1)[0]
    untested = [m for m in CONTRACT if f"store.{m}(" not in body
                and f'"{m}"' not in body]
    assert untested == [], f"CONTRACT methods with no test in this file: {untested}"


def test_no_hosted_store_or_its_setting_comes_back():
    """Decision 0052: the semantic folder holds the SQLite store only, and no
    Connections card offers a hosted fact store."""
    from pathlib import Path

    from estate import integrations

    semantic = Path(__file__).resolve().parents[2] / "estate" / "memory" / "semantic"
    assert sorted(p.name for p in semantic.glob("*_store.py")) == []
    assert {"mem0", "zep", "langmem", "supabase"} & {i.key for i in integrations.INTEGRATIONS} == set()
    fields = {f.name for i in integrations.INTEGRATIONS for f in i.env}
    assert "ESTATE_SEMANTIC_STORE" not in fields