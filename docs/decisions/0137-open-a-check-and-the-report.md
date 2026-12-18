# 0137: Open a check, and the full report, on Gordon's page

Date: 2026-12-11. Built by Claude Code.

## Frame

Gordon's page (decision 0124) shows one line a check: the worst row's verdict and reason. "Sprawl" hides whether it was the files or the functions, and "Fox's builds" hides which build. The inspection also writes a full report with every dead name and big file, and nothing on the phone opened it.

## Chosen

- **A check opens to its rows.** A tap on a check in "All checks" shows every row behind it, each with its own mark and reason: the two sprawl rows, the two Alfred rows, three rows a live build. A second tap closes it.
- **"Open the full report".** `GET /phone/api/gordon/report` (`gordon/page.py` `report`) returns the newest `reports/estate-<day>.md` from his store, cut at 40,000 characters. It opens in the sheet Selina's reports use. The button is drawn only when a report is on file.
- **The report is set as text.** It quotes file names and can quote a diff.

## Why

The rows were already in the page's data, so opening a check costs nothing on the Mac. The report is the one place the full lists live, and reading it on the phone saves a walk to the Mac. Both are reads.

## Second choice

Render the report's markdown. It reads better, but the report holds text from diffs, and plain text is the form that cannot go wrong.

## Open

- **Only the newest report opens.** Older ones stay on the Mac.
- **Not checked on a real handset.**
