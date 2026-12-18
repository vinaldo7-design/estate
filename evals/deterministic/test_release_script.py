"""DETERMINISTIC EVAL: the release script (decision 0143).

Each merge to the trunk gets the next v<__version__>+N tag and notes made from
git alone; a tagged commit is not tagged twice; nothing is committed.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.invalid"}


def sh(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], env=ENV, capture_output=True,
                          text=True, check=True).stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", "-b", "trunk", str(repo)], check=True)
    (repo / "estate").mkdir()
    (repo / "estate" / "__init__.py").write_text('__version__ = "0.1.9"\n')
    sh(repo, "add", ".")
    sh(repo, "commit", "-q", "-m", "start")
    sh(repo, "checkout", "-q", "-b", "feature")
    for n in ("one", "two"):
        (repo / f"{n}.txt").write_text(n)
        sh(repo, "add", ".")
        sh(repo, "commit", "-q", "-m", f"Add {n}")
    sh(repo, "checkout", "-q", "trunk")
    sh(repo, "merge", "-q", "--no-ff", "feature", "-m",
       "Merge pull request #7 from owner/feature\n\nTwo small files")
    return repo


def test_a_merge_gets_the_next_tag_and_its_notes(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    notes = tmp_path / "notes.md"
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, ENV[key])
    assert release.main(["--repo", str(repo), "--tag", "--notes", str(notes)]) == 0
    assert sh(repo, "tag", "--list") == "v0.1.9+1"
    assert notes.read_text() == "Two small files (PR 7)\n\n- Add one\n- Add two\n"
    before = sh(repo, "rev-parse", "HEAD")
    # the same commit is not tagged again, and nothing was committed
    assert release.main(["--repo", str(repo), "--tag"]) == 0
    assert sh(repo, "tag", "--list") == "v0.1.9+1" and sh(repo, "rev-parse", "HEAD") == before


def test_the_count_carries_on_from_the_last_tag(tmp_path):
    repo = _repo(tmp_path)
    sh(repo, "tag", "v0.1.9+4", "HEAD~1")
    sh(repo, "tag", "v0.1.8+9", "HEAD~1")
    assert release.next_tag("0.1.9", repo) == "v0.1.9+5"
    assert release.version(repo) == "0.1.9"
