# Commands

The `alfred` command is installed with the package. In a checkout, the `make`
targets are aliases for the same things, plus the eval and tracing tools.

## alfred

| Command | Does |
|---|---|
| `alfred` | chat in the terminal |
| `estate dashboard` | the live cockpit at localhost:7777 (+ Discord if `DISCORD_BOT_TOKEN` is set) |
| `estate voice` | talk to it — the "hey alfred" wake word, or push-to-talk (needs the `[voice]` extra) |
| `estate discord` | answer in a Discord server (needs `DISCORD_BOT_TOKEN`) |
| `estate whatsapp` | answer WhatsApp messages (needs `WHATSAPP_TOKEN` and a public URL) |
| `estate brief` | a morning briefing from calendar + mail + memory, run as a loop |
| `estate gather` | the same job as a graph: four sources fetched together, then one digest |
| `estate evals turns` | grade your own traced turns with the five turn checks and list the failing ones (`--window today`, `7d` or `all`) |
| `estate golden save <turn_id>` | keep a traced turn's tool calls (tool, arguments, ran, queued or refused) and reply shape as `evals/deterministic/golden/<turn_id>.json`, which `make eval` replays; refuses a turn holding anything personal (`--out DIR`; decision 0012) |
| `estate checks` | run every scheduled check in `~/.estate/checks.json` once (or the built-ins when there is no file: an event soon, a write waiting, mail needing a reply, a fact waiting, a promise due today, an iMessage or WhatsApp chat waiting on your reply, a red scoreboard, and today's tokens past `ESTATE_DAILY_TOKENS`) and print what it found; new findings are kept as nudges in `~/.estate/nudges.db` and nothing is sent (decision 0008) |
| `estate phone add <name>` | make a key for one phone's door (`/phone/` on the dashboard: a call with Alfred, typed chat, approvals and history only; decision 0028) and print it once; only its SHA-256 is kept, in `~/.estate/phones.json` (decision 0009) |
| `estate phone list` | the phones, when each was added, and which are revoked |
| `estate phone revoke <name>` | stop that phone's key working at once |
| `estate pair` | print a six-digit code, good once for 10 minutes; sending `/pair <code>` from the phone or a Discord account links it to you in the identity map, so it is the same person as the Mac (decision 0017) |

The phone door is served by `estate dashboard`, which binds to 127.0.0.1. To
reach it from outside the Mac you would set up a tunnel (for example Tailscale
Serve or a Cloudflare Tunnel) that forwards **only** `/phone/` over HTTPS: the
rest of the dashboard has no key. None is set up for you.
| `estate connections` | every integration and its health |
| `estate style rebuild` | count how you write from your own messages to Alfred (length, greeting and sign-off, punctuation, words you use, formal words you never use; workshop tasks, slash commands and pastes left out) and save it as `~/.estate/writing_style.json`; no model is called. A turn that drafts a message for you to send gets a short block from it; Alfred's own replies never do. `estate style` prints that block (decision 0062) |
| `estate backup` | write `~/.estate` into `~/.estate-backups/estate-YYYYMMDD-HHMMSS.tar.gz` (mode 600); databases are copied with SQLite's backup API, so rows still in a WAL file are kept, and `~/.estate` is never changed. `.env`, `credentials.json`, token files and `mcp-auth/` are left out and listed unless `--with-secrets` (decision 0022) |
| `estate doctor` | one line per check: provider and key, which secret names hold a value (never the values), each SQLite file's integrity, free disk, the dashboard port, the workshop worktree's branch and cleanliness; a failing line says what to do, and any failure exits 1 (decision 0022) |
| `estate connect google` | sign in to Google Calendar (opens your browser) |
| `estate mcp` | MCP servers, and which account each one knows you as |
| `estate mcp login <name>` | sign in again — as someone else, or after expiry |
| `estate mcp logout <name>` | forget a server's token |
| `estate skill install <url>` | install a community skill from a GitHub or Gist link |
| `estate skill export --to claude,codex` | copy Alfred's skills to Claude Code and Codex (`--project` for `./.claude/skills`, `--force` to replace) |
| `estate corpus export` | write a cleaned copy of the training record in `~/.estate/corpus` to `~/.estate/corpus-export/<time>/`: names, emails and phone numbers replaced, other people's words left out (`--include web,calendar` keeps those sources, `--strict` drops every episode that had a result left out, `--bare` writes only `messages` and `tools`, `--month YYYY-MM`, `--out DIR`) |
| `estate import claude <path>` | a dry run: how many conversations and messages it would import from Claude Code memory files (`*/memory/*.md`), Claude Code transcripts (`*.jsonl`) or the claude.ai export zip, what it leaves out and why, and a sample of the facts the summariser would propose. `--apply` writes each conversation as an episode on channel `claude-import` and its facts to `state.db`, reading only the owner's own messages; secrets are skipped and a second run adds nothing. Sessions started by code (`entrypoint` sdk-py or sdk-cli) and temporary or scratch project folders are left out and counted as automated runs, and in a project thread only `trust="principal"` messages count as his (`--sample N`; decisions 0045 and 0050) |

In the dashboard chat, `/connect google` does the same
as its `estate connect` command, and `/help` lists the graph workflows.
`/workshop <task>` runs one turn that can change Alfred's own code, on the
Claude plan, in the separate worktree `ESTATE_WORKSHOP_DIR` names.
`/route` says whether turns run on the Claude plan or the API, and `/route plan`
or `/route api` switches from the next message. You can also just ask Alfred
("switch to the API", "go back to the plan"); he asks once before moving to the
API, because it costs money.
`/model` lists every model the current route can run, read live (Claude Code's
list on the plan, the provider's catalog on the API), and `/model haiku` or
`/model opus 4.8` switches from the next message. Alfred does the same when you
say "use haiku". A model you choose this way wins over model routing until
`/model auto`, which hands the choice back and shows the routing table.
`/spend` says what today cost in tokens, by agent, and what each of the newest
builds cost with the share its tree workers spent. It is added up from the
ledger and the trace, so asking costs nothing (decision 0126).
`/nudges` lists the nudges the scheduled checks left since you last looked,
and marks them seen. The checks run inside the dashboard only with
`ESTATE_SCHEDULER=on`, and `ESTATE_NOTIFY=on` also shows each new nudge as a
macOS notification. Both are off by default, and nothing leaves the Mac.
`/promises` lists the promises Alfred noted from your conversations (you owe
someone, or someone owes you), open ones first, then the ones only mail or the
web said, which wait for you. `/promises done N`, `/promises drop N` and
`/promises keep N` close one or open a waiting one. An open promise nudges once
on its due day (decision 0054). Nothing is deleted or sent.
`/brief` gives the morning brief now and `/wrap` the evening wrap, at any
hour: today's calendar, promises due, who is waiting, what Fox shipped and what
waits for you. Code writes both from Alfred's own stores, so neither costs a
token (decision 0122). Nothing is stored or sent.
`/owed` lists everyone waiting on a reply from you, oldest first: mail the
inbox sorter marked "needs a reply", and iMessage and WhatsApp chats whose last
message is someone else's and over 4 hours old (a group only when it names
you). Each line says who, how long, and a link to open it. Below them is the
mail you sent that nobody answered in 3 to 30 days. A waiting chat nudges once
(`replies_owed`). Nothing is stored or sent (decision 0061).

## make

| Command | Does |
|---|---|
| `make run` | chat with Alfred in the terminal |
| `make dashboard` | the dashboard at localhost:7777 (restart it after pulling backend changes) |
| `make voice` | push-to-talk, or always-on with `ALFRED_WAKE_WORD` |
| `make discord` · `make whatsapp` | the messaging gateways |
| `make brief` · `make gather` | the morning briefing, as a loop or as a graph |
| `make eval` | deterministic evals (0/1, no judge involved) |
| `make e2e` | the dashboard in headless Chromium (views, chat, approvals, phone) with a fake model, no key and no network; skips with a sentence until `uv sync --inexact --extra e2e` (a plain `uv sync --extra e2e` removes every other extra, ruff included) and `uv run --extra e2e playwright install chromium --only-shell` (decision 0023) |
| `make eval-capability` | only the tests marked `capability`, the ones expected to fail today; prints a pass rate and records a capability row on the scoreboard (decision 0012) |
| `make recall` | memory recall@5 on 26 labelled questions over a seeded temp store, and the LongMemEval-style scores by question kind; calls no model (decision 0020) |
| `make consolidate-preview` | what the next consolidation would add, update, skip, hold for you or drop, written nowhere; one call to the small model (decision 0021) |
| `make eval-changed` | only the deterministic evals the uncommitted change touches; run `make eval` before committing |
| `make workshop-stats` | steps, minutes and eval runs of each `/workshop` turn, read from the trace |
| `make curate` | fades candidate lessons untouched for 30 days, folds duplicate lessons, and lists promotion proposals in `docs/journal/promotions.md` (decision 0004) |
| `make checks` | the same as `estate checks`: every scheduled check once, and what it found |
| `make judge-k K=3` | run the judge suite K times and report pass@k and pass^k per case (needs a key, costs K judge runs, never in CI; decision 0012) |
| `make judge-calibration` | send the 30 labelled synthetic turns to the turn judge and report judge-human agreement as Cohen's kappa (30 model calls, needs a key; decision 0012) |
| `make eval-judge` | LLM-as-judge evals (scored %, needs an API key) |
| `make gate` | the release gate: deterministic must pass, no case that passed at the last open gate may fail now, and the judge must clear its threshold; prints passed, failed, median latency, tokens and cost per turn before and after, and appends a release record (config hash, counts, commit, rollback command) to `~/.estate/releases.jsonl`, listed on the Evals page (decision 0014) |
| `make canary` | replay every golden fixture against the current prompt and tools in a throwaway home, with write tools stubbed, and list each call whose tool, arguments or outcome changed; calls no model (decision 0014) |
| `make route-replay N=20` | list the last N routed turns from `~/.estate/routing.jsonl`: the size, the model that answered, the other choice, why, and any signal from the turn before; calls no model (decision 0016) |
| `make propose` | write `docs/journal/proposals.md`: up to five next workshop tasks, ranked by fixed weights, each with its evidence (a failing or flaky test, a slow workshop turn, a candidate lesson, a backlog line); starts nothing (decision 0014) |
| `make lint` | ruff over the code and the evals |
| `make trace` | trace waterfalls in Phoenix at localhost:6006 |
| `make shootout RUNS="…"` | the same tasks on different models, e.g. `RUNS="kimi:kimi-k3 anthropic:claude-opus-4-8"` |
| `make shootout-coding RUNS="…"` | a coding round through pi, scored by tests |

Tests live in `evals/`, not `tests/`. [evals.md](evals.md) explains the two
kinds.
