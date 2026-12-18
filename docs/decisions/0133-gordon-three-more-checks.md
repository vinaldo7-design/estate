# 0133: Gordon's three more Estate checks

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

The daily Estate inspection (decision 0118) checks that a Fox build stayed inside its slices and came with a test. It does not look at what the build added. A build could add a key, add a package, or remove a file without a line in the change log, and the inspection would pass it. Alfred could also repeat one of Selina's private brief items on a channel that other people read. Gordon's walls stay as they are: he changes nothing, and a verdict is information.

## Chosen

- **Three more rows in the same inspection, decided by code.** Each records a verdict (check `estate`) and appears in `reports/estate-<day>.md`.
  - **secrets and packages**, one row per Fox build that went live in the last day. The row fails when an added line matches a secret pattern: an Anthropic key (`sk-ant-`), another long `sk-` key, a GitHub token (`ghp_` and its siblings), an AWS access key id (`AKIA`), a private key header, or a quoted literal of 20 or more characters with a digit in it that is assigned to a name containing KEY, TOKEN, SECRET or PASSWORD. The row also fails when the commit changes `uv.lock`, or adds a requirement line to `pyproject.toml`.
  - **change log**, one row per live Fox build. The row fails when the commit removes or renames a file under `estate/`, `evals/` or `scripts/` and `docs/PORT_LOG.md` is not among the files the commit changed. The evidence names each file.
  - **private items**, one row for Alfred. The row fails when one of his replies in the last day, on a channel whose trust is not `owner-mac` or `owner-phone`, contains the headline of a brief item that Selina marked private in the last seven days. The match ignores case and runs of white space, and a headline under 20 characters is not looked for.
- **Evidence never repeats what it found.** A secret is reported as its file, its line number and its kind. A private headline is reported as the `chat_log` row id, the channel and the brief item id.
- **Files under `evals/` are not searched for secrets.** Test fixtures hold fake keys. The reason on each row says how many files were left out.
- **Two more fixed commands, both in `profile.py`.** `estate_command("diff", hex)` is `git show --format= -m --first-parent --unified=0`, and `estate_command("names", hex)` is `git show --name-status -M --format= -m --first-parent`. Both take the same 7 to 40 hex characters that `numstat` takes. The wall 5 test still allows no process anywhere else in his package.
- **Both databases are opened read-only.** The private items row reads `state.db` and Selina's `oracle.db` through `profile._query`, which never creates a file. When either database is missing the verdict is cannot_tell.
- **A build with nothing to check gets what the `fox build` row gets.** No live build in the last day means no row. A live build with no merge commit, or a commit git cannot show, is cannot_tell.

## Why

Each of these three faults leaves a mark that code can find: a pattern on an added line, a `D` or an `R` in git's file list, a headline inside a reply. No model is needed, so no verdict can be talked round. A report that quoted the key or the headline would put the fault in a second place, so the evidence points at the place and says no more.

## Second choice

Run a secret scanner such as gitleaks over each commit. It would catch more kinds of secret, but it is a new dependency and a new process for Gordon to start, and the core takes no new default dependency. Six patterns cover the keys this Mac holds.

## Open

- A requirement added to an optional extra with no version is caught only through `uv.lock`. The `pyproject.toml` rule needs a version on the line, or git's hunk heading to name a `dependencies` list.
- An unquoted secret that matches none of the five key patterns (for example `PASSWORD=...` in a shell file) is missed.
- A private headline that Alfred rewords is missed. The row catches a headline repeated word for word.
- A `state.db` with no `chat_log` table, or an `oracle.db` with no `brief_items` table, reads as empty and passes.
- Decision numbers 0119 to 0121 are not in this branch.
