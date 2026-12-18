"""Gordon's tests rules: net losses across the diff, moves and renames as notes,
and an allow-list read whole (decisions 0225 and 0233)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from estate.runtime.gordon import review, testrules

HERE = Path(__file__).resolve().parent
GORDON = HERE.parents[1] / "estate" / "runtime" / "gordon"


def _diff(path: str, body: str) -> str:
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1,4 +1,4 @@\n{body}"


def _flags(diff: str) -> list[str]:
    return testrules.check(diff)[0]


def _notes(diff: str) -> list[str]:
    return testrules.check(diff)[1]


def _fixture(pr: int) -> str:
    return (HERE / "gordon_diffs" / f"pr{pr}.diff").read_text(encoding="utf-8")


# ---- job 50's rules (decision 0225) ------------------------------------------------------

def test_a_rename_within_a_file_is_noted_not_flagged():
    d = _diff("evals/deterministic/test_a.py", "-def test_old_name(tmp_path):\n+def test_new_name(tmp_path):\n")
    assert _flags(d) == []
    assert _notes(d) == ["evals/deterministic/test_a.py: renamed test_old_name to test_new_name"]


def test_skip_words_in_a_source_file_do_not_flag():
    d = _diff("estate/runtime/gordon/x.py",
              '+_SKIP = re.compile(r"pytest\\.mark\\.(?:skip|xfail)")\n+    pytest.skip("not a test file")\n'
              "-def test_like_name():\n")
    assert _flags(d) == []


def test_skip_words_in_a_string_or_comment_of_a_test_file_do_not_flag():
    d = _diff("evals/test_a.py",
              '+    for line in ("+@pytest.mark.skip", "+    pytest.skip(\'x\')"):\n'
              "+    x = 1  # pytest.mark.skip would be wrong here\n")
    assert _flags(d) == []


def test_a_net_deleted_test_still_flags():
    d = _diff("evals/test_a.py", "-def test_one():\n-def test_two():\n+def test_three():\n")
    assert _flags(d) == ["evals/test_a.py: test_two deleted"]
    assert _notes(d) == ["evals/test_a.py: renamed test_one to test_three"]


def test_an_unexplained_new_skip_still_flags():
    d = _diff("evals/test_a.py", '+@pytest.mark.skip(reason="flaky")\n')
    assert _flags(d) == ['evals/test_a.py: adds @pytest.mark.skip(reason="flaky")']
    assert len(_flags(_diff("tests/test_b.py", '+    pytest.skip("later")\n'))) == 1


def test_an_allow_listed_skip_does_not_flag():
    line = '+@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")\n'
    assert _flags(_diff("evals/test_a.py", line)) == []
    assert testrules.allowed_skip(line[1:]) == "node"
    assert testrules.allowed_skip('@pytest.mark.skipif(True, reason="slow")') == ""
    assert testrules.allowed_skip("@pytest.mark.skipif(NODE is None, reason='x')") == "node"
    for bad in ('@pytest.mark.skip(reason="NODE is None")', "@pytest.mark.skip  # needs_node = 1",
                '@pytest.mark.skipif(True, reason="which(\'node\') is None")'):
        assert testrules.allowed_skip(bad) == "", bad
        assert _flags(_diff("evals/test_a.py", f"+{bad}\n")), bad


def test_which_files_are_test_files():
    for path in ("evals/deterministic/test_a.py", "tests/helpers.py", "estate/foo/test_bar.py",
                 "pkg/bar_test.py", "sub/evals/x.py"):
        assert testrules.is_test_file(path), path
    for path in ("estate/runtime/gordon/review.py", "docs/test_notes.md", "evals/deterministic/gordon_diffs/pr174.diff"):
        assert not testrules.is_test_file(path), path


def test_the_blocked_prs_174_and_176_come_out_unflagged():
    for pr in (174, 176):
        assert _flags(_fixture(pr)) == [], pr
    assert any("renamed test_his_persona_is_shipped_capped_plain_and_calls_the_owner_mr_nair" in n
               for n in _notes(_fixture(174)))


def test_the_rule_set_is_defined_once():
    pattern = re.compile(re.escape(r"pytest\.mark\.(?:skip"))
    holders = [p.name for p in sorted(GORDON.glob("*.py")) if pattern.search(p.read_text(encoding="utf-8"))]
    assert holders == ["testrules.py"]


def test_review_flags_and_notes_come_from_testrules(tmp_path):
    """Decision 0242: review.py's tests flag and notes are testrules.check's, one rule set."""
    d = _diff("evals/deterministic/test_a.py", "-def test_old_name(tmp_path):\n+def test_new_name(tmp_path):\n")
    ev = review.Evidence(pr=1, diff=d, goal="", words=(), done_means=(), out_of_scope="", pointers=())
    assert review.flags(ev)["tests"] == []
    result = review.review(tmp_path, ev, judge=lambda *a: "{}")
    assert result["notes"] == review.notes(ev) == _notes(d)
    assert "tests" not in result["reason"]
    moved = (_diff("evals/test_a.py", "-def test_x():\n-    pass\n")
             + _diff("evals/test_b.py", "+def test_x():\n+    pass\n"))
    ev = review.Evidence(pr=1, diff=moved, goal="", words=(), done_means=(), out_of_scope="", pointers=())
    assert review.flags(ev)["tests"] == [] and review.notes(ev) == _notes(moved)


# ---- done means 1: moves across files ----------------------------------------------------

def test_pr_184_moves_tests_to_a_new_file_and_comes_out_unflagged():
    flags, notes = testrules.check(_fixture(184))
    assert flags == []
    group = [n for n in notes if "test_command_groupchat_page.py" in n]
    assert len(group) == 3, notes


def test_a_same_name_test_in_another_file_is_a_move():
    d = (_diff("evals/test_a.py", "-def test_x():\n-    pass\n")
         + _diff("evals/test_b.py", "+def test_x():\n+    pass\n"))
    assert _flags(d) == []
    assert _notes(d) == ["moved test_x from evals/test_a.py to evals/test_b.py"]


def test_a_net_loss_across_files_still_flags():
    d = (_diff("evals/test_a.py", "-def test_x():\n-def test_y():\n")
         + _diff("evals/test_b.py", "+def test_z():\n"))
    assert _flags(d) == ["evals/test_a.py: test_y deleted"]


# ---- done means 2: judge evals -----------------------------------------------------------

def test_pr_185_judge_skip_on_a_missing_key_is_allowed_only_under_judge():
    judge = _fixture(185)
    assert _flags(judge) == []
    det = judge.replace("evals/judge/", "evals/deterministic/")
    flags = _flags(det)
    assert len(flags) == 1 and "HAS_KEY" in flags[0]


# ---- done means 3: the allow-list is read whole ------------------------------------------

@pytest.mark.parametrize("stmt", [
    '@pytest.mark.skipif(True or NODE is None, reason="x")',
    '@pytest.mark.skipif(NODE is None or X, reason="x")',
    '@pytest.mark.skipif(NODE is None, reason="x"); pytest.skip("y")',
    '@pytest.mark.skipif(NODE is None, reason="x") or pytest.mark.skip',
])
def test_an_allowed_condition_with_more_beside_it_flags(stmt):
    assert testrules.allowed_skip(stmt) == ""
    assert _flags(_diff("evals/test_a.py", f"+{stmt}\n"))


def test_a_skip_is_read_across_lines_until_its_parens_close():
    good = '+@pytest.mark.skipif(\n+    NODE is None,\n+    reason="needs node",\n+)\n'
    assert _flags(_diff("evals/test_a.py", good)) == []
    bad = '+@pytest.mark.skipif(\n+    NODE is None\n+    or True,\n+    reason="x",\n+)\n'
    assert _flags(_diff("evals/test_a.py", bad)) == ["evals/test_a.py: adds @pytest.mark.skipif("]


# ---- done means 4: a rename needs a similar body -----------------------------------------

def test_an_unrelated_delete_and_add_in_one_file_flags():
    d = _diff("evals/test_a.py",
              "-def test_old():\n-    assert parse('a') == 1\n-    assert parse('b') == 2\n"
              "+def test_new():\n+    page = render()\n+    assert 'x' in page\n")
    assert _flags(d) == ["evals/test_a.py: test_old deleted"]
    assert _notes(d) == []
    assert testrules.RENAME_SIMILARITY == 0.5
    assert testrules.similarity([], []) == 1.0
    assert testrules.similarity(["a", "b"], ["a", "c"]) == 0.5
