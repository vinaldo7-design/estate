"""DETERMINISTIC EVAL -- the blob store behind the context ledger (dashboard v2).

A block's text is stored once under the hash of its content. Files are
private to the user, and a sweep removes only blobs unused for longer than
ESTATE_BLOB_RETENTION_DAYS, and only inside traces/blobs.
"""

from __future__ import annotations

import os
import stat
import time

from estate.ops import blobs

DAY = 86400


def test_text_round_trips_under_a_stable_id(tmp_path):
    name = blobs.put(tmp_path, "the soul file")
    assert name == blobs.block_id("the soul file") and len(name) == blobs.ID_CHARS
    assert blobs.get(tmp_path, name) == "the soul file"
    assert blobs.put(tmp_path, "the soul file") == name
    assert [p.name for p in blobs.blob_dir(tmp_path).iterdir()] == [name]
    assert blobs.put(tmp_path, "another text") != name


def test_odd_text_round_trips(tmp_path):
    for text in ("", "naïve café ☕", "line one\nline two\r\n", "\ud800 lone surrogate"):
        assert blobs.get(tmp_path, blobs.put(tmp_path, text)) == text


def test_a_blob_is_readable_only_by_its_owner(tmp_path):
    name = blobs.put(tmp_path, "private")
    mode = stat.S_IMODE((blobs.blob_dir(tmp_path) / name).stat().st_mode)
    assert mode == 0o600


def test_only_a_block_id_can_be_read(tmp_path):
    (tmp_path / "secret.txt").write_text("not a blob")
    blobs.put(tmp_path, "x")
    for name in ("../../secret.txt", "..", "", "secret.txt", "/etc/passwd", "a" * 23,
                 "g" * blobs.ID_CHARS, None, 7):
        assert blobs.get(tmp_path, name) is None
    assert blobs.get(tmp_path, "0" * blobs.ID_CHARS) is None     # well formed, not stored


def test_the_sweep_removes_only_blobs_unused_for_the_retention_time(tmp_path):
    old, fresh = blobs.put(tmp_path, "old"), blobs.put(tmp_path, "fresh")
    now = time.time()
    os.utime(blobs.blob_dir(tmp_path) / old, (now - 40 * DAY, now - 40 * DAY))
    keep = tmp_path / "traces" / "2026-01-01.jsonl"
    keep.write_text("{}\n")
    os.utime(keep, (now - 400 * DAY, now - 400 * DAY))

    assert blobs.sweep(tmp_path, 30, now=now) == 1
    assert blobs.get(tmp_path, old) is None and blobs.get(tmp_path, fresh) == "fresh"
    assert keep.exists()                                  # a trace file is never swept


def test_retention_zero_keeps_everything(tmp_path):
    name = blobs.put(tmp_path, "old")
    now = time.time()
    os.utime(blobs.blob_dir(tmp_path) / name, (now - 4000 * DAY, now - 4000 * DAY))
    assert blobs.sweep(tmp_path, 0, now=now) == 0
    assert blobs.get(tmp_path, name) == "old"


def test_using_a_blob_again_resets_its_age(tmp_path):
    name = blobs.put(tmp_path, "soul")
    now = time.time()
    os.utime(blobs.blob_dir(tmp_path) / name, (now - 40 * DAY, now - 40 * DAY))
    blobs.put(tmp_path, "soul")                           # the next turn sends it again
    assert blobs.sweep(tmp_path, 30, now=time.time()) == 0
    assert blobs.get(tmp_path, name) == "soul"


def test_a_sweep_with_no_blob_folder_does_nothing(tmp_path):
    assert blobs.sweep(tmp_path, 30) == 0
