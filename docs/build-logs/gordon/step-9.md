# Gordon build log: step 9, three more Estate checks

## Goal

Gordon's daily Estate inspection gains three rows: a secret or a new package in a Fox build, a file removed or renamed with no change-log line, and a private brief item of Selina's repeated by Alfred on a shared channel.

## What changed, file by file

- `estate/runtime/gordon/estate.py`: `build_secrets`, `change_log` and `private_items`, one function per row. `added_lines` reads a diff's added lines with their file and line number, and `secret_kind` names the kind of secret on one line. `_live` lists the Fox builds of the last day for `fox_builds` and the two new build rows, and `_per_build` runs one fixed command per build.
- `estate/runtime/gordon/profile.py`: `estate_command` takes two more kinds, `diff` and `names`. The `git show` flags for all three kinds sit in `ESTATE_SHOW`.
- `evals/deterministic/test_gordon_estate.py`: 13 new tests, and the fake runner answers the two new commands.
- Docs: decision 0133, PORT_LOG, architecture.

## Decisions and why

- **Rows per build, like `fox build`.** With no live build there is no row, and a build with no merge commit is cannot_tell. The two new build rows behave exactly as the existing row does.
- **Evidence gives a place and a kind.** A secret is `file:line kind`, and a private headline is a row id, a channel and an item id. The tests check that the key and the headline are absent from the report and from the stored verdicts.
- **`uv.lock` is the main signal for a new package.** Any change to it fails. The `pyproject.toml` rule is narrower, because a quoted string in that file is not always a requirement.
- **The secret-name rule needs quotes and a digit.** Without both, `SNAPSHOT_KEY = "reports/estate-snapshot.json"` and `cache_key = "a_long_name"` would fail every build that adds such a line.
- **The private trust tuple is defined in `estate.py`.** Selina's `handoff.py` is not in this branch, and Gordon's package should not import her handoff.

## Tried and dropped

- Comparing `chat_log.created_at` with an ISO time inside the SQL. SQLite writes `2026-12-11 05:00:00` and Python writes `2026-12-11T05:00:00+00:00`, and the two do not sort together, so the rows are filtered in Python.
- Treating every quoted line added to `pyproject.toml` as a requirement. A lint rule code such as `"E501",` would then count as a package.

## Not done

- No run against the real `~/.alfred`. The parser was run read-only over the last 40 commits of this worktree: none was flagged, and two older commits that changed `uv.lock` were flagged as expected.
- No nudge text changed. A fail on a new row raises the same nudge as any other Estate fail.
- Unquoted secrets, reworded headlines and an extra's requirement with no version are not caught (decision 0133, Open).
- Not pushed, and no pull request opened.
