# 0158: The Estate chat: pick any agent and its model, and see them talk to each other

Date: 2026-12-11. Asked by Mr Nair, 15:00 SGT: "toggle between all the agents here and set the
models too ... this chat should be the groupchat where i can see them interact with one another".

## Frame

The Command page's composer reaches Alfred and Fox by a Tab flip; Donna and Gordon are reached
only by typing their name, and no agent's model can be set from the dashboard. The chat shows the
owner's turns and two trace sparks (pass_to_fox, forward), nothing else the agents say to each other.

After this change:

1. The composer has a switcher for the four agents, Alfred, Fox, Donna and Gordon (ids alfred, fox,
   oracle, gordon). It sets who the next message goes to, as typing the name does; the server's
   `agents.route(message, picked=...)` already honours a picked Fox or peer, so nothing changes there.
2. Beside it, a model list for the picked agent: the plan models (Haiku, Sonnet, Opus, Fable). A pick
   is saved on Mr Nair's click, as the Settings switches are today, to `<home>/agents/talk_models.json`
   and noted in the switchboard's change list. It sets that agent's talk model only: Alfred's chat
   turn, Fox's talk turn, Donna's and Gordon's talk turns. It is read only on the plan route. It never
   touches Fox's build routing (decision 0150: slices start on Sonnet, Opus only with a reason, Fable
   only by step-up; `tree.pick`, `tree.step_up`, `jobs.pick_model`) nor the per-step routing table
   (`model_router`), which still decides above Alfred's pick. The control says so beside it.
3. The chat is the group chat: one stream, today, oldest first, where the agents' messages to each
   other sit in place, labelled from and to, folded to one line each, with an "only to me" filter.
   Every line is read from what is already recorded; no line is invented:
   - Alfred passing a build to Fox: `<home>/logs/handoffs.jsonl` (accepted or refused, the job), and
     the trace's `pass_to_fox` and `forward` tool events where no hand-off row covers the turn.
   - Fox's reports: the job board (`state.db`, jobs.report), Fox to you.
   - Gordon's verdicts on Fox's PRs: `<home>/gordon/gordon.db`, check review, item overall, Gordon to Fox.
   - Donna's brief reaching Alfred: `brief_items` of a night, Donna to Alfred (private items counted,
     never shown); her proposals for Fox: `proposals`, Donna to Fox.
   - Requests to Donna from Alfred, Fox or Gordon, and her answer: `requests`.

Files: estate/runtime/talk_models.py (new), estate/runtime/fox.py, estate/runtime/peers.py,
estate/ops/dashboard.py, estate/ops/groupchat.py (new), estate/ops/command.py,
estate/ops/static/views/command.js, estate/ops/static/views/command.css, the views README, the
evals named below, docs/status.md and docs/architecture.md.

Done means:

- The switcher routes: a pick of each of the four agents is the `agent` the composer sends, and the
  server's route takes it (test_command_groupchat_page.py, test_talk_models.py).
- A model pick saves, is read by that agent's talk turn, and leaves `tree.pick`, `tree.step_up` and
  `jobs.pick_model` unchanged for every size and brief (test_talk_models.py).
- The stream shows a recorded hand-off and a Gordon verdict in time order, labelled from and to
  (test_groupchat.py).

## Chosen

Three slices, no file shared:

- talk-models: a small module that keeps each agent's talk model, its route `POST /api/talk-model`,
  the readers in fox.talk, peers.respond and Alfred's chat turn, and the payload the composer draws.
- groupchat: a read-only module that turns the recorded sources above into side lines, merged into
  `command.channel`, which also learns Donna and Gordon as agents of the owner's own lines.
- composer: the four-agent switcher, the model list and its note, folded side lines and the
  "only to me" filter, in command.js and command.css.

## Why

A new module for each part keeps command.py (already over the size cap) from growing much, and
keeps the reading of five stores in one place a newcomer can follow. A JSON file in the agents'
folder is the smallest setting that needs no dependency and no .env write, and a talk model kept
apart from the build tables cannot reach a slice's model by construction; the eval pins it.

## Second choice

One `ESTATE_<AGENT>_MODEL` env var each, written through the Settings path's dotenv `set_key`.
Turned down: it writes .env, which this job may not touch, and needs a restart to read.

## Unsure

- Gordon's review is recorded against a PR, not sent to Fox; "Gordon to Fox" is the label the
  brief asked for, read from the subject "PR n".
- `handoffs.jsonl` holds no words of the message (decision 0078), so a hand-off line says what
  happened (passed job n, or refused and why), never what was said.
