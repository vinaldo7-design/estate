# 0122: A morning brief and an evening wrap, put together by code

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair approved the feature on 2026-12-10 (rank 11 of the Instinct list). The number skips ahead of the Oracle's and the Estate's so it cannot collide.

## Chosen

- **Two pieces a day, written by code from local stores** (`estate/runtime/daily.py`). No model call writes them, so they cost no tokens and add nothing to any prompt.
  - Morning, 08:00: today's calendar, promises due, writes waiting for a verdict, chats waiting on a reply, Fox's builds that await a ship, and the Oracle's slot.
  - Evening, 22:00: builds that went live today, what still waits, the day's tokens, tomorrow's first event.
- **The Oracle has a slot, not a second feed.** The morning names how many items she filed overnight and her first three headlines, read from her `brief_items` rows. Private items are counted and never named. Nothing here searches or summarises.
- **The scheduler runs both** as built-ins `morning_brief` and `evening_wrap`, once a day at their hour, local time. Each is kept as a nudge, so it shows on the Nudges page and as a macOS notification like any other. A piece whose hour passed more than three hours ago is skipped for the day.
- **On the phone, the next call opens with it.** The call's greeting carries the newest piece once, while it is fresh (six hours for the morning, five for the evening). A call with Fox never does.

## Why

He asked for a brief he hears, and for every turn to stay lean. A brief written by a model turn would read the same stores through tool calls and cost tens of thousands of tokens a day for the same facts.

## Second choice

An `ask` check that runs an agent turn at 08:00. It would read better and could weigh what matters. It lost on cost, and because a turn can only run when the agent is free.

## Not done

- It does not reach the phone on its own. He hears it when he next opens a call. Web push is its own change.
- Mail is not in the morning piece. The inbox sorter's count can join once Gmail is connected.
- The hours are constants. `checks.json` can move them (`{"name": "brief", "run": "morning_brief", "at": "07:30"}`).
- Not heard on a real phone yet.

## Added 2026-12-11: on request

`/brief` and `/wrap` typed in chat give the same piece at once, at any hour (`daily.reply`). No model is asked. Nothing is stored or marked said, so the scheduled one still arrives.

The wrap's "Today used" figure is the whole house's, from the ledger (`job_spend.today`, decision 0126). The training record it read before holds Alfred's own turns only, and said 69,344 tokens on a day the ledger held 134.7 million.
