"""DETERMINISTIC EVAL: Mac clean-up, disk_report and move_to_trash (decision 0064).

Every test builds a fake home in a tmp folder; nothing reads or moves the real
home. Pinned here:

  1. the report lists each place with size, count and its biggest entries,
     and names the places it did not find
  2. big files untouched for 90 days are listed, recent ones are not
  3. duplicates match by size and content, not by size alone
  4. the report only reads, skips protected folders, links and libraries,
     never hashes a file iCloud has not downloaded, and stops at its time cap
  5. move_to_trash refuses the whole batch for any path outside the places
     that may be cleared, and moves nothing
  6. an allowed batch is renamed into the Bin, nothing deleted, names kept apart
  7. it is a write: queued as one request whose summary leads with the total,
     on a capped ladder class, and the report taints the turn
"""

from __future__ import annotations

import os
import sqlite3
import time
from types import SimpleNamespace

from estate.ops import corpus
from estate.runtime import approvals, ladder
from estate.tools import disk
from estate.tools.registry import ToolRegistry

NOW = time.time()
DAY = 86400


def _file(path, size=0, content=None, age_days=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if content is not None else b"x" * size)
    when = NOW - age_days * DAY
    os.utime(path, (when, when))
    return path


def _home(tmp_path):
    home = tmp_path / "home"
    _file(home / "Downloads" / "old.dmg", 3000, age_days=200)
    _file(home / "Downloads" / "new.zip", 2500, age_days=1)
    _file(home / "Downloads" / "notes" / "a.txt", 10, age_days=5)
    _file(home / "Library" / "Caches" / "com.app" / "blob", 1500, age_days=30)
    _file(home / ".cache" / "huggingface" / "hub" / "model.bin", 4000, age_days=120)
    # duplicates: two copies with the same bytes, one same-size impostor
    _file(home / "Documents" / "photo.jpg", content=b"A" * 1200, age_days=10)
    _file(home / "Downloads" / "photo copy.jpg", content=b"A" * 1200, age_days=2)
    _file(home / "Desktop" / "other.jpg", content=b"B" * 1200, age_days=3)
    return home


def _report(home, **kw):
    kw.setdefault("big_min", 2000)
    kw.setdefault("dup_min", 1000)
    return disk.disk_report(home=home, now=NOW, **kw)


# ---- 1-3. the report ------------------------------------------------------------

def test_the_report_lists_each_place_with_its_size_and_biggest_entries(tmp_path):
    out = _report(_home(tmp_path))
    assert out.startswith(approvals_head("disk report"))
    assert "Downloads (~/Downloads): 6.7 KB, 4 files" in out   # decimal, as Finder counts
    assert "~/Downloads/old.dmg" in out and "(200 days)" in out
    assert "Caches (~/Library/Caches)" in out
    assert "Hugging Face and MLX models (~/.cache/huggingface): 4.0 KB" in out
    assert "Not found: Ollama models" in out and "Simulators" in out
    assert "Nothing has been moved" in out


def test_big_files_untouched_for_90_days_are_listed_and_recent_ones_are_not(tmp_path):
    out = _report(_home(tmp_path))
    old = out.split("Big files untouched for 90 days")[1].split("Duplicates")[0]
    assert "~/Downloads/old.dmg" in old and "~/.cache/huggingface/hub/model.bin" in old
    assert "new.zip" not in old and "blob" not in old   # recent, and under the size floor


def test_duplicates_match_by_content_not_size_alone(tmp_path):
    out = _report(_home(tmp_path))
    dups = out.split("Duplicates")[1]
    assert "2 copies of 1.2 KB" in dups
    assert "~/Documents/photo.jpg" in dups and "~/Downloads/photo copy.jpg" in dups
    assert "other.jpg" not in dups


def test_no_duplicates_and_no_old_files_say_so(tmp_path):
    home = tmp_path / "home"
    _file(home / "Downloads" / "one.txt", 10)
    out = _report(home)
    assert "Big files untouched for 90 days: none" in out
    assert "Duplicates (same size and SHA-256): none" in out


# ---- 4. read only, skips, cap -----------------------------------------------------

def _snapshot(root):
    return sorted((str(p), p.lstat().st_mtime, p.lstat().st_size) for p in root.rglob("*"))


def test_the_report_only_reads(tmp_path):
    home = _home(tmp_path)
    before = _snapshot(home)
    _report(home)
    assert _snapshot(home) == before
    with open(disk.__file__, encoding="utf-8") as f:
        source = f.read()
    for call in ("rmtree", "os.remove", ".unlink(", "os.rmdir", "osascript"):
        assert call not in source, call


def test_the_report_skips_alfreds_files_the_repo_links_and_libraries(tmp_path):
    home = _home(tmp_path)
    _file(home / "Documents" / ".estate-like" / "fine.bin", 5000, age_days=400)
    _file(home / ".estate" / "state.db", 5000, age_days=400)
    _file(home / "Documents" / "repo" / "big.bin", 5000, age_days=400)
    _file(home / "Music" / "Music.musiclibrary" / "lib.bin", 5000, age_days=400)
    outside = _file(tmp_path / "outside" / "huge.bin", 9000, age_days=400)
    (home / "Downloads" / "link.bin").symlink_to(outside)
    out = _report(home, repo=home / "Documents" / "repo")
    assert "fine.bin" in out
    for hidden in ("state.db", "repo/big.bin", "lib.bin", "huge.bin"):
        assert hidden not in out, hidden


def test_a_file_icloud_has_not_downloaded_is_never_read():
    assert disk.is_local(SimpleNamespace(st_flags=0)) is True
    assert disk.is_local(SimpleNamespace(st_flags=disk.SF_DATALESS)) is False
    assert disk.is_local(SimpleNamespace()) is True   # no flags on this platform


def test_the_report_stops_at_its_time_cap_and_says_so(tmp_path):
    out = _report(_home(tmp_path), max_seconds=0)
    assert "stopped at the 0 s cap" in out and "partial" in out


# ---- 5. refusals -----------------------------------------------------------------

def _move(home, paths, **kw):
    kw.setdefault("alfred_home", home / ".estate")
    kw.setdefault("repo", home / "code" / "alfred")
    return disk.move_to_trash(paths, home=home, **kw)


def test_anything_outside_the_places_that_may_be_cleared_is_refused(tmp_path):
    home = _home(tmp_path)
    _file(home / ".estate" / "state.db", 10)
    _file(home / "code" / "alfred" / "README.md", 10)
    _file(home / "elsewhere" / "alfred-home" / "x", 10)
    _file(home / "Library" / "Preferences" / "a.plist", 10)
    _file(home / ".ssh" / "id_ed25519", 10)
    _file(home / ".Trash" / "gone.txt", 10)
    _file(home / "Pictures" / "Photos Library.photoslibrary" / "db", 10)
    _file(tmp_path / "outside.txt", 10)
    bad = {
        str(tmp_path / "outside.txt"): "outside the home folder",
        str(home): "outside the home folder",
        str(home / ".estate" / "state.db"): "Alfred's own files",
        str(home / ".estate"): "Alfred's own files",
        str(home / "elsewhere" / "alfred-home" / "x"): "Alfred's own files",
        str(home / "code" / "alfred" / "README.md"): "repository",
        str(home / "code"): "repository",
        str(home / "Downloads"): "top-level folder",
        str(home / "Library"): "top-level folder",
        str(home / "Library" / "Caches"): "top-level folder",
        str(home / "Library" / "Preferences" / "a.plist"): "~/Library",
        str(home / ".ssh" / "id_ed25519"): "hidden",
        str(home / ".Trash" / "gone.txt"): "already in the Bin",
        str(home / "Pictures" / "Photos Library.photoslibrary" / "db"): "library",
        str(home / "Downloads" / "missing.zip"): "not found",
        "Downloads/old.dmg": "full path",
        "": "full path",
    }
    for path, why in bad.items():
        out = _move(home, [path], alfred_home=home / "elsewhere" / "alfred-home")
        assert out.startswith("Refused, nothing moved"), path
        assert why in out, (path, out)
    assert not (home / ".Trash" / "state.db").exists()


def test_one_bad_path_refuses_the_whole_batch(tmp_path):
    home = _home(tmp_path)
    out = _move(home, [str(home / "Downloads" / "old.dmg"), str(home / ".estate")])
    assert out.startswith("Refused, nothing moved") and "Call it again without" in out
    assert (home / "Downloads" / "old.dmg").exists()


def test_a_path_through_a_link_that_leaves_home_is_refused(tmp_path):
    home = _home(tmp_path)
    outside = tmp_path / "outside"
    _file(outside / "f.bin", 10)
    (home / "Downloads" / "away").symlink_to(outside, target_is_directory=True)
    out = _move(home, [str(home / "Downloads" / "away" / "f.bin")])
    assert out.startswith("Refused") and (outside / "f.bin").exists()


def test_the_checks_are_case_blind_as_a_mac_volume_is(tmp_path):
    home = _home(tmp_path)
    _file(home / "Library" / "Preferences" / "a.plist", 10)
    _file(home / ".estate" / "state.db", 10)
    _file(home / ".Trash" / "gone.txt", 10)
    _file(home / "Pictures" / "Photos Library.photoslibrary" / "db", 10)
    for raw in ("library/Preferences/a.plist", "DOWNLOADS", "LIBRARY/CACHES", ".ALFRED/state.db",
                ".TRASH/gone.txt", "Pictures/Photos Library.PHOTOSLIBRARY/db"):
        # a case-sensitive volume says "not found"; a Mac's says why: both refuse
        out = _move(home, [str(home / raw)])
        assert out.startswith("Refused, nothing moved"), raw
    # created in odd case, so these exist on any volume and the rule itself is tried
    _file(home / "library" / "Prefs" / "x.plist", 10)
    (home / "DOWNLOADS").mkdir(exist_ok=True)
    assert "~/Library" in disk.check(str(home / "library" / "Prefs" / "x.plist"), home)[1]
    assert "top-level" in disk.check(str(home / "DOWNLOADS"), home)[1]
    assert "Alfred's own" in disk.check(str(home / ".ALFRED"), home)[1] or not \
        (home / ".ALFRED").exists()


def test_a_folder_holding_a_library_is_refused(tmp_path):
    home = _home(tmp_path)
    _file(home / "Pictures" / "Trips" / "Old.photoslibrary" / "database" / "Photos.sqlite", 10)
    _file(home / "Pictures" / "Trips" / "a.jpg", 10)
    out = _move(home, [str(home / "Pictures" / "Trips")])
    assert out.startswith("Refused, nothing moved") and "library inside a folder" in out
    assert (home / "Pictures" / "Trips" / "Old.photoslibrary").exists()
    assert _move(home, [str(home / "Pictures" / "Trips" / "a.jpg")]).startswith("Moved 1 item")


def test_a_batch_too_big_to_look_through_is_refused(tmp_path, monkeypatch):
    home = _home(tmp_path)
    monkeypatch.setattr(disk, "MOVE_SECONDS", 0)
    out = _move(home, [str(home / "Downloads" / "notes")])
    assert out.startswith("Refused, nothing moved") and "too big" in out
    assert (home / "Downloads" / "notes").exists()


def test_a_bin_that_is_a_link_is_refused(tmp_path):
    home = _home(tmp_path)
    elsewhere = tmp_path / "elsewhere-bin"
    elsewhere.mkdir()
    (home / ".Trash").symlink_to(elsewhere, target_is_directory=True)
    out = _move(home, [str(home / "Downloads" / "old.dmg")])
    assert out.startswith("Refused") and (home / "Downloads" / "old.dmg").exists()


def test_two_spellings_of_one_path_move_it_once(tmp_path):
    home = _home(tmp_path)
    out = _move(home, [str(home / "Downloads" / "old.dmg"), "~/Downloads/old.dmg",
                       str(home / "Downloads" / ".." / "Downloads" / "old.dmg")])
    assert out.startswith("Moved 1 item, 3.0 KB") and "Could not" not in out


def test_a_place_that_is_a_link_is_not_followed(tmp_path):
    home = tmp_path / "home"
    _file(tmp_path / "real-downloads" / "secret.bin", 5000, age_days=400)
    home.mkdir()
    (home / "Downloads").symlink_to(tmp_path / "real-downloads", target_is_directory=True)
    out = _report(home)
    assert "secret.bin" not in out and "Not found: Downloads" in out


# ---- 6. the move ----------------------------------------------------------------------

def test_an_allowed_batch_is_moved_to_the_bin_whole(tmp_path):
    home = _home(tmp_path)
    _file(home / ".Trash" / "old.dmg", 1)   # a name already in the Bin
    paths = [str(home / "Downloads" / "old.dmg"), "~/Downloads/notes",
             str(home / "Library" / "Caches" / "com.app"),
             str(home / ".cache" / "huggingface" / "hub")]
    out = _move(home, paths, now=NOW)
    assert out.startswith("Moved 4 items, 8.5 KB, to the Bin") and "Nothing was deleted" in out
    for gone in ("Downloads/old.dmg", "Downloads/notes", "Library/Caches/com.app"):
        assert not (home / gone).exists(), gone
    trash = sorted(p.name for p in (home / ".Trash").iterdir())
    assert len(trash) == 5 and "old.dmg" in trash and "notes" in trash
    kept = [p for p in (home / ".Trash").iterdir() if p.name.startswith("old ")]
    assert len(kept) == 1 and kept[0].stat().st_size == 3000
    assert (home / ".Trash" / "notes" / "a.txt").read_bytes() == b"x" * 10


def test_a_symlink_itself_is_moved_not_its_target(tmp_path):
    home = _home(tmp_path)
    target = _file(tmp_path / "outside" / "keep.bin", 10)
    (home / "Downloads" / "link.bin").symlink_to(target)
    out = _move(home, [str(home / "Downloads" / "link.bin")])
    assert out.startswith("Moved 1 item")
    assert target.exists() and (home / ".Trash" / "link.bin").is_symlink()


def test_an_empty_or_oversized_batch_is_refused(tmp_path):
    home = _home(tmp_path)
    assert "needs" in _move(home, [])
    assert "at most" in _move(home, [str(home / "Downloads" / "old.dmg")] * (disk.MAX_BATCH + 1))


# ---- 7. a write, through the queue ------------------------------------------------

def approvals_head(source):
    from estate.tools.registry import spotlight_head
    return spotlight_head(source)


def test_the_move_is_one_queued_request_with_its_total(tmp_path, monkeypatch):
    home = _home(tmp_path)
    monkeypatch.setattr(disk, "HOME", home)
    reg = ToolRegistry()
    reg.register(disk.make_report_tool(home / ".estate"))
    reg.register(disk.make_trash_tool(home / ".estate"))
    gate = approvals.Gate(reg, tmp_path / "queue")
    args = {"paths": [str(home / "Downloads" / "old.dmg"), str(home / "Downloads" / "new.zip")]}
    out = gate.execute("move_to_trash", args)
    assert out.startswith("Queued for the owner's approval")
    assert (home / "Downloads" / "old.dmg").exists()
    assert approvals.detail("move_to_trash", args).startswith(
        "Move 2 items, 5.5 KB, to the Bin, largest first: ~/Downloads/old.dmg, ~/Downloads/new.zip")
    assert approvals.detail("move_to_trash", {"paths": [str(home / ".estate")]}).startswith(
        "Will be refused")
    assert gate.execute("disk_report", {}).startswith(approvals_head("disk report"))   # a read runs


def test_the_tables_know_both_tools():
    assert approvals.is_write("move_to_trash", {}) and not approvals.is_write("disk_report", {})
    assert approvals.UNTRUSTED["disk_report"] == "files"
    assert ladder.klass_of("move_to_trash", {}) == "files" and ladder.capped("files")
    assert corpus.tag("disk_report") == {"source": "files", "third_party": True}
    assert corpus.tag("move_to_trash") == {"source": "files", "third_party": True}


def test_both_tools_are_registered(tmp_path):
    from estate.tools import build_registry

    settings = SimpleNamespace(home=tmp_path, apple_calendar=False, google_calendar=False,
                               google_calendar_id="primary", experimental=False,
                               apple_tools=False, gh_tool=False)
    reg = build_registry(sqlite3.connect(":memory:"), settings)
    assert reg.get("disk_report") is not None and reg.get("move_to_trash") is not None
