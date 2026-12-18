"""Tag each merge to the trunk with a version and its release notes (decision 0143).

Run by .github/workflows/release.yml on every push to the trunk. It is code,
not an agent: the same history gives the same tag and the same notes.

    version   estate/__init__.py's __version__, the one number (test_version.py),
              plus the merge's place since that number was set:
              v0.1.9+1, v0.1.9+2, ... Raising __version__ itself stays a
              person's choice, made in a PR like any other change.
    notes     the PR's title from GitHub's merge commit, then the subject of
              each commit the merge brought in, oldest first.

Nothing is committed: the script makes one annotated tag, and the workflow
pushes it and opens the GitHub release. A commit that already has a version
tag gets no second one.

    python scripts/release.py [--commit SHA] [--tag] [--notes FILE]

Prints the tag name. Without --tag it only prints (a dry run).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_MERGE = re.compile(r"^Merge pull request #(\d+) from \S+")


def git(*args: str, repo: Path = ROOT) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=True).stdout.strip()


def version(repo: Path = ROOT) -> str:
    text = (repo / "estate" / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r'^__version__ = "([0-9]+\.[0-9]+\.[0-9]+)"', text, re.MULTILINE)
    if not found:
        raise SystemExit("estate/__init__.py has no __version__")
    return found.group(1)


def existing(commit: str, repo: Path = ROOT) -> str | None:
    """The version tag already on `commit`, if any."""
    tags = git("tag", "--points-at", commit, "--list", "v*", repo=repo).split()
    return tags[0] if tags else None


def next_tag(base: str, repo: Path = ROOT) -> str:
    seen = [int(m.group(1)) for t in git("tag", "--list", f"v{base}+*", repo=repo).split()
            if (m := re.fullmatch(rf"v{re.escape(base)}\+(\d+)", t))]
    return f"v{base}+{max(seen, default=0) + 1}"


def notes(commit: str, repo: Path = ROOT) -> str:
    """The release notes for one commit on the trunk."""
    message = git("log", "-1", "--format=%B", commit, repo=repo)
    first, _, rest = message.partition("\n")
    parents = git("log", "-1", "--format=%P", commit, repo=repo).split()
    head = first
    if (m := _MERGE.match(first)) and rest.strip():
        head = f"{rest.strip().splitlines()[0]} (PR {m.group(1)})"
    lines = [head, ""]
    if len(parents) > 1:
        subjects = git("log", "--reverse", "--no-merges", "--format=%s",
                       f"{parents[0]}..{commit}", repo=repo).splitlines()
        lines += [f"- {s}" for s in subjects if s.strip()]
    return "\n".join(lines).strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--tag", action="store_true", help="make the annotated tag")
    ap.add_argument("--notes", type=Path, help="write the notes to this file")
    ap.add_argument("--repo", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    commit = git("rev-parse", args.commit, repo=args.repo)
    if already := existing(commit, args.repo):
        print(already)
        return 0
    tag, text = next_tag(version(args.repo), args.repo), notes(commit, args.repo)
    if args.notes:
        args.notes.write_text(text, encoding="utf-8")
    if args.tag:
        git("tag", "-a", tag, commit, "-m", text, repo=args.repo)
    print(tag)
    return 0


if __name__ == "__main__":
    sys.exit(main())
