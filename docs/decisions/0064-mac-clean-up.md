# 0064: Mac clean-up, a disk report and a move to the Bin

**Date:** 2026-12-09

Rank 13 of the owner's second-you list (2026-12-09). Alfred can say what is
filling the Mac and, with the owner's approval, move what he picks to the Bin.

## What it does

Two tools in a new module, `estate/tools/disk.py`, registered on every Alfred:

- `disk_report` (a read): sizes and ages in the places that usually fill a
  Mac: `~/Downloads`, `~/Library/Caches`, the Hugging Face cache (where MLX
  models land too), Ollama's models, and Xcode's DerivedData, archives, device
  support and simulators. For each place: total, file count, newest change,
  and its five biggest entries with their ages. Then big files (100 MB and up)
  untouched for 90 days, and duplicate files (1 MB and up) that match by size
  and then SHA-256, across those places and Desktop, Documents, Movies and
  Music. It only reads metadata and, for duplicates, file contents. It stops at
  a 20 second cap and says the totals are partial. It never follows a
  symbolic link, never enters a Photos or Music library, never reads a file
  iCloud has not downloaded (hashing one would download it), and skips
  `~/.alfred`, Alfred's home and the repository.
- `move_to_trash(paths)` (a write): moves every listed path into `~/.Trash` by
  rename. Nothing is deleted. It is in `approvals.WRITES`, so one call is one
  request on the Approvals page, and its summary leads with the item count and
  total size. It is on a ladder class of its own, `files`, capped so it never
  reaches Earned. The whole batch is refused, and nothing moves, if any path
  is: missing, relative, outside the home folder or the home folder itself,
  inside or above `~/.alfred`, Alfred's home or the repository, a top-level
  folder (Downloads, Library and the like), in `~/Library` other than under
  Caches or Developer, in a hidden folder other than `~/.cache` or `~/.ollama`,
  already in the Bin, or inside a Photos, Music, TV or iMovie library. A
  folder that holds such a library is refused too, as is a batch too big to
  look through in 15 seconds. Every check is case-blind, because a Mac's
  volume usually is (`~/library` is `~/Library`). Two spellings of one path
  move it once, and a `~/.Trash` that is a link is refused. The summary lists
  the paths largest first, so the 160-character cut hides only the smallest,
  and says "Will be refused" when a batch would be, so the owner sees it
  before approving. A place that is itself a link is not scanned.

The report's text holds file names, which anyone who sent the owner a file
chose, so it is spotlighted and `disk_report` is in `approvals.UNTRUSTED` as
`files`: after it runs, outbound writes in that turn ask.

Files: `estate/tools/disk.py` (new), `estate/tools/__init__.py`,
`estate/runtime/approvals.py`, `estate/runtime/ladder.py`,
`estate/ops/corpus.py`, `estate/ops/interchange.py`, `estate/gateway/call.py`,
`evals/deterministic/test_disk.py` (new), `test_approvals.py`,
`docs/architecture.md`, `docs/status.md`, `docs/integrations.md`.

Done means the evals in `test_disk.py` pass on tmp folders, and `make eval` is
green.

## Chosen

A rename into `~/.Trash`, checked path by path against a closed list of
places that may be cleared, all or nothing per batch. The report is one walk
with `os.scandir`, standard library only, capped in time and in entries.

## Why

- A rename is the smallest write that cannot lose data: the file is in the
  Bin, whole, until the owner empties it. No new dependency, no permission
  prompt.
- The list of places that may be cleared is closed, so a path nobody thought
  of is refused rather than allowed. Refusing the whole batch means the owner
  approves exactly what moves.
- The approval summary is computed when the request is queued, so the total
  the owner approves is the size on disk at that moment.

## Second choice

Ask Finder to delete each path (`tell application "Finder" to delete`), which
gives "Put Back" in the Bin. It needs the Automation permission for Finder,
runs AppleScript with paths in it, and cannot be tested without Finder. A
file moved by rename can still be dragged back out of the Bin by hand.

## Not checked

Neither tool has been run on the owner's Mac. Whether `~/.Trash` accepts a
rename without Full Disk Access on this macOS is unverified; if it does not,
the move fails and says so, and nothing is lost.
