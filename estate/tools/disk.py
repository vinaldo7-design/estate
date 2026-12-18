"""Mac clean-up: what fills the disk, and a move to the Bin (decision 0064).

    disk_report     a read: sizes and ages in the places that usually fill a
                    Mac, big files untouched for 90 days, and duplicates by
                    size then SHA-256. Capped in time; never follows a link.
    move_to_trash   a write: renames the listed paths into ~/.Trash. Nothing is
                    deleted. In approvals.WRITES, so one call is one request
                    the owner approves, its summary led by the total size.

A batch is refused whole, and nothing moves, if any path is outside the home
folder, touches ~/.estate, Alfred's home or the repository, is a top-level
folder, sits in ~/Library outside Caches and Developer, in a hidden folder
other than ~/.cache and ~/.ollama, in the Bin already, or inside a Photos or
Music library. The list of what may be cleared is closed: a path nobody
thought of is refused.

File names are chosen by whoever sent the file, so the report is spotlighted
and disk_report is `files` in approvals.UNTRUSTED.
"""

from __future__ import annotations

import hashlib
import os
import stat as stat_mod
import time
from collections import defaultdict
from pathlib import Path

from estate.tools.registry import Tool, spotlight

HOME = Path.home()
REPO = Path(__file__).resolve().parents[2]
SOURCE = "disk report"
DAY = 86400

# (label, folder under home): the places that usually fill a Mac
PLACES = (
    ("Downloads", "Downloads"),
    ("Caches", "Library/Caches"),
    ("Hugging Face and MLX models", ".cache/huggingface"),
    ("Ollama models", ".ollama/models"),
    ("Xcode DerivedData", "Library/Developer/Xcode/DerivedData"),
    ("Xcode archives", "Library/Developer/Xcode/Archives"),
    ("iOS device support", "Library/Developer/Xcode/iOS DeviceSupport"),
    ("Simulators", "Library/Developer/CoreSimulator/Devices"),
    ("Simulator caches", "Library/Developer/CoreSimulator/Caches"),
)
# also searched for big old files and duplicates, not totalled
LOOSE = ("Desktop", "Documents", "Movies", "Music")
# a package whose insides belong to one app; moving a file out breaks it
BUNDLES = (".photoslibrary", ".musiclibrary", ".tvlibrary", ".imovielibrary", ".fcpbundle")
SF_DATALESS = 0x40000000   # macOS: an iCloud file whose bytes are not on this Mac

MAX_SECONDS = 20
MAX_ENTRIES = 500_000
BIG_MIN = 100_000_000
DUP_MIN = 1_000_000
OLD_DAYS = 90
TOP_CHILDREN, TOP_BIG, TOP_DUPS, DUP_PATHS = 5, 10, 5, 4
CHUNK = 1 << 20
MAX_BATCH = 100

# Compared case-blind: a Mac's volume usually is, so ~/library is ~/Library.
TOP_LEVEL = frozenset(p.casefold() for p in (
    "Applications", "Desktop", "Documents", "Downloads", "Library", "Movies", "Music",
    "Pictures", "Public", "Sites", "Library/Caches", "Library/Developer", ".cache", ".ollama",
))
LIBRARY_OK = ("caches", "developer")
HIDDEN_OK = (".cache", ".ollama")
MOVE_SECONDS = 15   # to size a batch and look inside it for a library

NEEDS = ("move_to_trash needs a list of full paths in `paths`. Call disk_report first, then "
         "call it again with the paths the owner picked.")
TOO_MANY = (f"move_to_trash takes at most {MAX_BATCH} paths in one batch. Call it again with "
            "fewer, or with their folder.")
FOOTER = ("Nothing has been moved. To clear space, call move_to_trash with the full paths the "
          "owner picks: it waits for his approval, then moves them to the Bin and deletes nothing.")


# ---- small helpers ---------------------------------------------------------------

def human(n: float) -> str:
    """A size in decimal units, as Finder counts: 6710 is 6.7 KB."""
    if n < 1000:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1000
        if n < 1000 or unit == "TB":
            return f"{n:.1f} {unit}"
    return ""


def age(when: float, now: float) -> str:
    days = int(max(0.0, now - when) // DAY)
    return "today" if days == 0 else "1 day" if days == 1 else f"{days} days"


def _real(path) -> Path:
    return Path(os.path.realpath(path))


def _fold(path: Path) -> Path:
    return Path(str(path).casefold())


def _within(path: Path, other: Path) -> bool:
    """`path` is `other` or inside it, case-blind."""
    return _fold(path).is_relative_to(_fold(other))


def _bundle(name: str) -> bool:
    return name.casefold().endswith(BUNDLES)


def shown(path: Path, home: Path) -> str:
    try:
        return "~/" + str(path.relative_to(home))
    except ValueError:
        return str(path)


def is_local(st) -> bool:
    """False for an iCloud file whose bytes are not on this Mac: reading it
    would download it, and it takes no space here."""
    return not (getattr(st, "st_flags", 0) & SF_DATALESS)


def _guards(home: Path, alfred_home, repo) -> list[tuple[Path, str]]:
    guards = [(_real(home) / ".estate", "Alfred's own files")]
    if alfred_home:
        guards.append((_real(alfred_home), "Alfred's own files"))
    guards.append((_real(repo or REPO), "the repository"))
    return guards


# ---- the walk ----------------------------------------------------------------------

class _Scan:
    """One capped walk: stops at its deadline or entry count, and says so."""

    def __init__(self, max_seconds: float, skip: set[Path]):
        self.deadline = time.monotonic() + max_seconds
        self.skip = {_fold(p) for p in skip}
        self.entries = 0
        self.partial = False
        self.bundles: list[Path] = []   # libraries seen and not entered

    def out_of_time(self) -> bool:
        if time.monotonic() >= self.deadline or self.entries >= MAX_ENTRIES:
            self.partial = True
        return self.partial

    def files(self, root: Path):
        """(path, lstat) for every regular file under `root`, never through a
        link, a library bundle or a skipped folder."""
        stack = [root]
        while stack:
            if self.out_of_time():
                return
            try:
                with os.scandir(stack.pop()) as found:
                    entries = list(found)
            except OSError:
                continue
            for entry in entries:
                self.entries += 1
                if self.out_of_time():
                    return
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                path = Path(entry.path)
                if stat_mod.S_ISDIR(st.st_mode):
                    if _bundle(entry.name):
                        self.bundles.append(path)
                    elif _fold(path) not in self.skip:
                        stack.append(path)
                elif stat_mod.S_ISREG(st.st_mode):
                    yield path, st

    def digest(self, path: Path) -> str | None:
        h = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                while chunk := f.read(CHUNK):
                    if self.out_of_time():
                        return None
                    h.update(chunk)
        except OSError:
            return None
        return h.hexdigest()


# ---- disk_report ---------------------------------------------------------------------

def disk_report(home=None, alfred_home=None, repo=None, now: float | None = None,
                max_seconds: float = MAX_SECONDS, big_min: int = BIG_MIN,
                dup_min: int = DUP_MIN) -> str:
    """What fills the home folder, read only. Spotlighted: file names are data."""
    started = time.monotonic()
    now = time.time() if now is None else now
    home = _real(home or HOME)
    scan = _Scan(max_seconds, {g for g, _ in _guards(home, alfred_home, repo)})
    floor = min(big_min, dup_min)
    candidates: list[tuple[Path, os.stat_result]] = []

    places, missing = [], []
    for label, rel in PLACES:
        root = home / rel
        # a place that is a link, or behind one, is not followed
        if not root.is_dir() or _real(root) != root or _fold(root) in scan.skip:
            missing.append(label)
            continue
        total = count = 0
        newest = 0.0
        children: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
        for path, st in scan.files(root):
            total, count, newest = total + st.st_size, count + 1, max(newest, st.st_mtime)
            child = children[path.relative_to(root).parts[0]]
            child[0] += st.st_size
            child[1] = max(child[1], st.st_mtime)
            if st.st_size >= floor and is_local(st):
                candidates.append((path, st))
        places.append((label, rel, root, total, count, newest, children))
    for rel in LOOSE:
        root = home / rel
        if root.is_dir() and _real(root) == root and _fold(root) not in scan.skip:
            candidates += [(p, st) for p, st in scan.files(root) if st.st_size >= floor and is_local(st)]

    old = sorted(((p, st) for p, st in candidates if st.st_size >= big_min
                  and now - max(st.st_mtime, st.st_atime) >= OLD_DAYS * DAY),
                 key=lambda f: -f[1].st_size)[:TOP_BIG]

    by_size: dict[int, list[Path]] = defaultdict(list)
    for p, st in candidates:
        if st.st_size >= dup_min:
            by_size[st.st_size].append(p)
    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2 or scan.out_of_time():
            continue
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for p in paths:
            if (d := scan.digest(p)) is not None:
                by_hash[d].append(p)
        groups += [(size, sorted(same)) for same in by_hash.values() if len(same) > 1]
    groups.sort(key=lambda g: -g[0] * (len(g[1]) - 1))

    took = time.monotonic() - started
    cap = f", stopped at the {max_seconds:g} s cap, so totals are partial" if scan.partial else ""
    lines = [f"Disk report for ~ (read only, {took:.1f} s{cap}).", "", "Places:"]
    for label, rel, _root, total, count, newest, children in places:
        lines.append(f"- {label} (~/{rel}): {human(total)}, {count:,} file{'s' if count != 1 else ''}"
                     + (f", newest change {age(newest, now)}" if count else ""))
        for name, (size, when) in sorted(children.items(), key=lambda c: -c[1][0])[:TOP_CHILDREN]:
            lines.append(f"    {human(size)}  ~/{rel}/{name}  ({age(when, now)})")
    if missing:
        lines.append("Not found: " + ", ".join(missing))
    lines.append("")
    if old:
        lines.append(f"Big files untouched for {OLD_DAYS} days ({human(big_min)} and up):")
        lines += [f"- {human(st.st_size)}  {shown(p, home)}  "
                  f"({age(max(st.st_mtime, st.st_atime), now)})" for p, st in old]
    else:
        lines.append(f"Big files untouched for {OLD_DAYS} days: none")
    lines.append("")
    if groups:
        lines.append("Duplicates (same size and SHA-256):")
        for size, same in groups[:TOP_DUPS]:
            more = f", and {len(same) - DUP_PATHS} more" if len(same) > DUP_PATHS else ""
            lines.append(f"- {len(same)} copies of {human(size)}, {human(size * (len(same) - 1))} "
                         f"to gain: " + ", ".join(shown(p, home) for p in same[:DUP_PATHS]) + more)
    else:
        lines.append("Duplicates (same size and SHA-256): none")
    return spotlight(SOURCE, "\n".join(lines)) + "\n\n" + FOOTER


# ---- move_to_trash -------------------------------------------------------------------

def check(raw, home=None, alfred_home=None, repo=None) -> tuple[Path | None, str]:
    """(the real path, "") when `raw` may go to the Bin, else (None, why not)."""
    home = Path(home or HOME)
    real_home = _real(home)
    text = raw.strip() if isinstance(raw, str) else ""
    path = home if text == "~" else home / text[2:] if text.startswith("~/") else Path(text)
    if not text or not path.is_absolute():
        return None, "give the full path, starting with / or ~/"
    path = Path(os.path.abspath(path))
    if not os.path.lexists(path):
        return None, "not found"
    real = _real(path.parent) / path.name if path.name else _real(path)
    if _fold(real) == _fold(real_home) or not _within(real, real_home):
        return None, "outside the home folder"
    for guard, label in _guards(home, alfred_home, repo):
        if _within(real, guard) or _within(guard, real):
            return None, f"it holds {label}"
    rel = _fold(real).relative_to(_fold(real_home)).parts
    if rel[0] == ".trash":
        return None, "it is already in the Bin"
    if "/".join(rel) in TOP_LEVEL:
        return None, "it is a top-level folder; pick what is inside it"
    if rel[0] == "library" and rel[1] not in LIBRARY_OK:
        return None, "it is in ~/Library, where only Caches and Developer may be cleared"
    if rel[0].startswith(".") and rel[0] not in HIDDEN_OK:
        return None, "it is in a hidden settings folder"
    if any(_bundle(part) for part in rel):
        return None, "it is inside a Photos, Music, TV or iMovie library"
    return real, ""


def measure(paths, max_seconds: float | None = None) -> tuple[dict[Path, int], bool, list[Path]]:
    """Each path's size here (links not followed, iCloud-only files not
    counted), whether every walk finished, and the libraries found inside."""
    scan = _Scan(MOVE_SECONDS if max_seconds is None else max_seconds, set())
    sizes = {}
    for path in paths:
        try:
            st = path.lstat()
        except OSError:
            sizes[path] = 0
            continue
        sizes[path] = (sum(s.st_size for _, s in scan.files(path) if is_local(s))
                       if stat_mod.S_ISDIR(st.st_mode) else st.st_size)
    return sizes, not scan.partial, scan.bundles


def _checked(paths, home, alfred_home, repo):
    """(targets, refusals, sizes, complete). A target inside another is
    dropped; a folder holding a library, or too big to look through in
    time, is refused."""
    if isinstance(paths, str):
        paths = [paths]
    targets, refused = [], []
    for raw in dict.fromkeys(str(p) for p in paths):
        real, why = check(raw, home, alfred_home, repo)
        if why:
            refused.append(f"{raw or '(empty)'}: {why}")
        else:
            targets.append(real)
    targets = list(dict.fromkeys(targets))   # two spellings of one path
    targets = [t for t in targets if not any(t != o and t.is_relative_to(o) for o in targets)]
    sizes, complete, bundles = measure(targets) if not refused else ({}, True, [])
    real_home = _real(home or HOME)
    for b in bundles:
        refused.append(f"{shown(b, real_home)}: it is a Photos, Music, TV or iMovie library "
                       "inside a folder in this batch")
    if not complete:
        refused.append(f"the batch is too big to look through in {MOVE_SECONDS} s; pick "
                       "folders inside it")
    return targets, refused, sizes


def _free_name(trash: Path, name: str, now: float) -> Path:
    dest = trash / name
    if not os.path.lexists(dest):
        return dest
    stem, suffix = os.path.splitext(name)
    stamp = time.strftime("%H.%M.%S", time.localtime(now))
    n = 1
    while os.path.lexists(dest):
        dest = trash / f"{stem} {stamp}{'' if n == 1 else f' {n}'}{suffix}"
        n += 1
    return dest


def move_to_trash(paths, home=None, alfred_home=None, repo=None, now: float | None = None) -> str:
    """Rename every path into ~/.Trash, or refuse the whole batch."""
    if not paths or not isinstance(paths, list | str):
        return NEEDS
    if isinstance(paths, list) and len(paths) > MAX_BATCH:
        return TOO_MANY
    home = Path(home or HOME)
    targets, refused, sizes = _checked(paths, home, alfred_home, repo)
    if refused:
        return ("Refused, nothing moved. " + "; ".join(refused)
                + ". Call it again without those paths.")
    now = time.time() if now is None else now
    real_home = _real(home)
    trash = real_home / ".Trash"
    trash.mkdir(exist_ok=True)
    if _real(trash) != trash:
        return "Refused, nothing moved: ~/.Trash is a link, not the Bin. Tell the owner."
    moved, failed = [], []
    for path in targets:
        try:
            os.rename(path, _free_name(trash, path.name, now))
            moved.append(path)
        except OSError as e:
            failed.append(f"{shown(path, real_home)} ({e.strerror or e})")
    out = ""
    if moved:
        n = len(moved)
        out = (f"Moved {n} item{'s' if n != 1 else ''}, {human(sum(sizes[p] for p in moved))}, to "
               "the Bin (~/.Trash). Nothing was deleted: the owner can drag them back, or empty "
               "the Bin in Finder to free the space.")
    if failed:
        out += (" " if out else "Nothing moved. ") + "Could not move: " + "; ".join(failed) + "."
    return out


def batch_summary(args, alfred_home=None) -> str:
    """The approval line: count and total first, then the paths largest
    first, so a line cut short hides only the smallest."""
    paths = args.get("paths") if isinstance(args, dict) else None
    if not paths or not isinstance(paths, list | str):
        return "Move nothing to the Bin (no paths given)"
    if isinstance(paths, list) and len(paths) > MAX_BATCH:
        return f"Will be refused: more than {MAX_BATCH} paths"
    targets, refused, sizes = _checked(paths, HOME, alfred_home, None)
    if refused:
        return "Will be refused, nothing would move. " + "; ".join(refused)
    n = len(targets)
    biggest = sorted(targets, key=lambda t: -sizes[t])
    return (f"Move {n} item{'s' if n != 1 else ''}, {human(sum(sizes.values()))}, to the Bin, "
            "largest first: " + ", ".join(shown(t, _real(HOME)) for t in biggest))


# ---- the tools ---------------------------------------------------------------------

def make_report_tool(alfred_home=None) -> Tool:
    return Tool(
        name="disk_report",
        description=("What fills this Mac, read only: sizes and ages in Downloads, Library caches, "
                     "model caches (Hugging Face, MLX, Ollama) and Xcode and simulator data, then "
                     "big files untouched for 90 days and duplicate files. Takes up to 20 seconds. "
                     "To clear space, pass the paths the owner picks to move_to_trash."),
        input_schema={"type": "object", "properties": {}},
        fn=lambda **_: disk_report(alfred_home=alfred_home),
    )


def make_trash_tool(alfred_home=None) -> Tool:
    return Tool(
        name="move_to_trash",
        description=("Move files or folders the owner picked to the Bin; nothing is deleted. One "
                     "call is one batch the owner approves with its total size. Only paths in his "
                     "home folder; never ~/.estate, the repository, ~/Library settings, hidden "
                     "settings folders or a top-level folder."),
        input_schema={"type": "object", "properties": {
            "paths": {"type": "array", "items": {"type": "string"},
                      "description": f"full paths (~/ allowed), at most {MAX_BATCH}"}},
            "required": ["paths"]},
        fn=lambda paths=None, **_: move_to_trash(paths, alfred_home=alfred_home),
    )
