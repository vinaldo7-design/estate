"""DETERMINISTIC EVAL: the speech model's files are read from the cache before the network.

Asked plainly, `hf_hub_download` checks each file online at every load. That
cost a round trip per file and logged "unauthenticated requests to the HF
Hub" at each dashboard start on 2026-12-10 and 11.
"""
from __future__ import annotations

import sys
import types

from estate.gateway import hearing


def _fake_hub(monkeypatch, cached: set[str]):
    calls = []

    def hf_hub_download(repo, filename, local_files_only=False):
        calls.append((filename, local_files_only))
        if local_files_only and filename not in cached:
            raise FileNotFoundError(filename)   # the real one raises LocalEntryNotFoundError
        return f"/cache/{repo}/{filename}"

    monkeypatch.setitem(sys.modules, "huggingface_hub",
                        types.SimpleNamespace(hf_hub_download=hf_hub_download))
    return calls


def test_a_cached_file_never_touches_the_network(monkeypatch):
    calls = _fake_hub(monkeypatch, {"config.json"})
    assert hearing._download("org/model", "config.json") == "/cache/org/model/config.json"
    assert calls == [("config.json", True)]


def test_a_missing_file_is_downloaded(monkeypatch):
    calls = _fake_hub(monkeypatch, set())
    assert hearing._download("org/model", "model.safetensors").endswith("model.safetensors")
    assert calls == [("model.safetensors", True), ("model.safetensors", False)]
