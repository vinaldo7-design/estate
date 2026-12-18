# 0103: The Oracle, step 3 of 7: readers and the editor

Date: 2026-12-11. Built by Claude Code from the Oracle build spec.

## Frame

She reads the open web, and a page can say anything. The spec's answer is two stages that never merge: readers see pages and return structured findings; the editor sees findings and the ledger, never a page, and has no web tools.

## Chosen

- **Readers** (`reader.py`) run on Opus 5.5 (`turns.MODEL`; Sonnet 5.5 until 2026-12-12) with exactly Claude Code's WebSearch and WebFetch. Their PreToolUse hook (`guard`) refuses any other tool, runs every query and page address through `requests.outbound` (wall 5), and refuses calls past twelve.
- **Findings are fields, parsed by code** (`findings.py`). A reader's reply must hold a JSON list; each entry keeps claim (400 characters), source URL (http or https), source type (primary or secondary), quote (under 300) and published date, and loses everything else. The desk is set by the harness. Duplicates in one reply are dropped.
- **The editor** (`editor.py`) runs on Opus 5.5 (`turns.MODEL`; Fable 5.2 until 2026-12-12, when Mr Nair asked that nothing start on Fable) with no tools, built-in or Alfred's, and no hook. Its message is built by code from the standing brief, the ledger's headlines and the findings' fields inside a data block. It returns three marks per finding (relevance, novelty, source quality, 0 to 3) and the words of an item; code scores (relevance x3 + novelty x2 + quality), keeps five and shelves the rest. An entry for a finding it was not given is ignored, and an item's link always comes from its finding, so the editor cannot add one.
- **The ledger decides novelty first.** A finding whose page (URL without query, fragment, "www." or trailing slash) is in the ledger with the same claim is dropped before the editor sees it; a changed claim goes through.
- **One desk on demand** (`desk.run_desk`): readers in parallel threads (four at once), the editor, then filing to her store only: a run row, every finding with where it went, brief items, ledger rows and a markdown file per desk. An empty desk is logged `empty`, not padded.
- **One request on demand** (`desk.run_request`): a reader on the request, then a report written by code from the findings (claim, what it rests on, link, quote, or "Nothing found") to the asker's inbox. Its findings go to the shelf; a result is never a brief item unless the night's editor picks it on merit.
- **Every model turn goes through `turns.run`'s signature**, so the evals pass a fake runner: no network, no model.

## Why

Code that parses fields is the quarantine; a prompt that asks the editor to ignore instructions is not. The editor still reads the claims and quotes, which are page words, but cut to length, in a data block, and with no tool to act on them; its only power is to order findings and word their items.

## Second choice

A reader with Alfred's `search_web` and `read_page` tools, which spotlight page text. Rejected for tonight: they need a Tavily key or SearXNG, and Claude Code's built-ins run on the plan with nothing to set up.

## Done means

`evals/deterministic/test_oracle_pipeline.py` passes: the editor never receives page text and has no tools; a page carrying an instruction changes nothing that is filed; duplicates against the ledger are dropped; the reader's hook allows only web tools, private-checked and budgeted; more than five good findings brief five; an empty desk is logged; a request from Fox runs and its report reaches him as data. `make eval` shows no new failure and `make lint` is clean.

## Out of scope

The night plan across desks, clocks, the token cap and the sport feed (step 4). Hand-offs and pages (steps 5 and 6).
