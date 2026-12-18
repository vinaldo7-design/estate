"""A long builtin read output goes to the blob store, not the day file.

Read, Grep and WebFetch outputs were half of all trace bytes (7.2 MB of
13.7 MB on 10 and 11 December). Past 4,000 characters the trace line keeps
the head and names the blob that holds the whole text.
"""

from __future__ import annotations

from estate.ops import blobs, tracing


def test_a_long_read_keeps_its_head_and_names_its_blob(tmp_path):
    text = "line one\n" + "x" * 20_000
    record = {"type": "tool", "tool": "Read", "output": text}
    tracing._shelve_long_read(tmp_path, record)
    assert record["output"].startswith("line one\n")
    assert len(record["output"]) < tracing.READ_KEEP + 100
    assert record["output_chars"] == len(text)
    assert blobs.get(tmp_path, record["output_blob"]) == text


def test_the_same_file_read_twice_is_one_blob(tmp_path):
    text = "y" * 9_000
    a = {"type": "tool", "tool": "Read", "output": text}
    b = {"type": "tool", "tool": "Grep", "output": text}
    tracing._shelve_long_read(tmp_path, a)
    tracing._shelve_long_read(tmp_path, b)
    assert a["output_blob"] == b["output_blob"]
    assert len(list(blobs.blob_dir(tmp_path).iterdir())) == 1


def test_short_reads_and_other_tools_stay_whole(tmp_path):
    short = {"type": "tool", "tool": "Read", "output": "z" * 100}
    other = {"type": "tool", "tool": "search_memory", "output": "z" * 20_000}
    bash = {"type": "tool", "tool": "Bash", "output": "z" * 20_000}
    for r in (short, other, bash):
        before = dict(r)
        tracing._shelve_long_read(tmp_path, r)
        assert r == before
