# 0123: More to ask Selina and Gordon

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

Decision 0119 gave Selina and Gordon three requests that code decides: "look into X", a thumb, and "Gordon, inspect". Mr Nair could not ask Selina to watch a topic every night, see or cancel what she watches, or hold a question for her night run. He could not ask Gordon to run his drills, list what is failing, or read back a review. Each of those needed the dashboard or a talk turn that could only describe the record.

## Chosen

Seven more requests are decided by code in `peers.act`, with no model call. `peers.ACTS` lists each agent's patterns in the order they are tried, and `act_matches` reads the same list.

- **"Selina, keep an eye on X"** (also "watch X", "keep watching X", "track X") files a standing request from him. She replies with its number and looks again each night.
- **"What are you watching?"** (also "what's on your list", "your watches") lists his open standing requests by number, each question cut to 120 characters.
- **"Stop watching 4"** (also "drop request 4", "cancel 4") cancels a request of his that is queued or waiting on his answer. A request of another asker, a missing number, a running request and a finished request each get one plain sentence and are left alone.
- **"Tonight, look into X"** (also "look into X tonight", "add X to tonight") files a `tonight` request and starts nothing. "Look into X" with no "tonight" still runs now.
- **"Gordon, run the drills"** (also "run your drills", "drill the agents") starts `drills.run` in the background, the call the scheduler's `gordon_drills` makes.
- **"Gordon, what failed?"** (also "what's failing", "failures") lists the newest verdict for each check, subject and item that is a fail: at most eight lines, each with the reason cut to 160 characters, then "and N more". Evidence lines are left out.
- **"Gordon, review PR 41"** (also "review 41") reads back the review `review.for_pr` has stored: the overall verdict, the count of "Done means" lines by verdict, and up to ten lines and flags with their reasons. It starts no review.

His standing watches are also on Selina's desk in a talk turn, and each agent's talk note names the new phrases.

## Why

A request decided by a regex cannot be talked into doing something else and costs no tokens. Every watch and every tonight request passes the same outbound privacy check as "look into X", and a refusal is answered without the private detail. Each pattern for a list, a cancel, a failure listing or a review ends at the end of the message, so "what failed in the market today?" and "what are you watching on TV?" stay talk turns.

"Review PR 41" reads the record because a new review needs three things a chat request does not have: the diff from GitHub, the job's brief matched to the PR number, and a judge call on the strong tier. No function in the repository assembles those for a PR number today; `review.review` is called only by the diff drill. Starting one from chat would add a network call and a model call to a request that is meant to be decided by code.

`requests.cancel` lets Mr Nair cancel any asker's request. The chat request checks the asker first, so a number typed by mistake cannot drop a request Fox or Alfred filed.

## Second choice

Let the talk turn decide these with tools (a tool to file a watch, a tool to read verdicts). It would accept looser wording, but it puts a model between his words and her request queue, and between a web-fed store and a tool call. Decision 0119 kept the talk turn free of tools for that reason.
