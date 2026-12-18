# 0136: Stop a request from Selina's page

Date: 2026-12-11. Built by Claude Code.

## Frame

Mr Nair can file a watch by saying "Selina, keep an eye on X" (decision 0123), and a watch runs every night until it is stopped. Her page lists his requests but gave no way to stop one: he had to remember the number and say "stop watching 4".

## Chosen

- **A button on his own waiting requests.** A request of his that is queued or waiting on his answer shows "Stop watching" when it is a watch and "Cancel this" otherwise. One tap cancels it and it leaves the page.
- **`POST /phone/api/selina/cancel`** (`oracle/page.py` `cancel`). It stops only a request he asked, and only one that is waiting.
- **A running request is refused.** Filing its result would put a watch back in the queue and undo the stop, so the page says to stop it once it is filed. The button is not drawn while it runs.

## Why

A watch costs tokens every night, so stopping one should be as easy as starting one. The rule is the same one the chat request uses, so the two ways cannot disagree. Another agent's request is not his to stop from a page: Fox may be waiting on it.

## Second choice

Ask "are you sure?" first. A stopped watch is filed again by saying it once more, so a second tap would cost more than the mistake.

## Open

- **A stopped request cannot be brought back** from the page. He asks again.
- **Not checked on a real handset.**
