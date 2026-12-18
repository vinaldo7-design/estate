# 0135: A trend on Gordon's page, and counts in the switch

Date: 2026-12-11. Built by Claude Code.

## Frame

Gordon's page (decision 0124) shows this morning's inspection. It does not show whether the Estate is getting cleaner or worse. And from Alfred's page there is no sign that Gordon has failures or that Selina waits on an answer: Mr Nair has to open each page to find out.

## Chosen

- **A trend under the sight.** `gordon/page.py` splits his estate rows into inspections (a gap over ten minutes starts a new one) and sends, for the last seven, how many segments failed at each. The page draws a column an inspection, oldest first, as tall as that number, with the number under it. With one inspection on record no trend is drawn.
- **A count beside a name in the switch.** Gordon's name carries the number of things failing now. Selina's carries the number of his own requests that wait on an answer from him. Zero shows nothing. A screen reader hears "Gordon, 3 failing".
- **The counts come from the pages' own data.** `peers.js` asks each page to load on start and every two minutes while another page is up. A page's load draws only when its own page is on screen.

## Why

Both marks are counts already on record, so neither can drift from the page it points to. The trend uses height alone, in the one colour, so it keeps the rule that a verdict is never told by colour. Two minutes is slow enough that the phone makes two small reads and fast enough that a failing inspection shows before he would look.

## Second choice

Put the counts on Alfred's home data, so one request carries them. It would save two reads, but it puts Gordon's and Selina's stores behind Alfred's route, and each page's data is the one place that already knows its count.

## Open

- **Fox and Alfred have no count.** Alfred's approvals are already on his page; a count for Fox's builds would need his page's data and is left for him.
- **The trend counts segments, not rows.** A day with three failing builds and a day with one both count one failing segment.
- **Not checked on a real handset.**
