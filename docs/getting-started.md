# Getting started

Four steps take you from nothing to an Alfred that remembers you. Each step ends
with a check, so you know it worked before you move on. Everything runs on your
own machine.

## 1. Install

```bash
pip install estate
```

To read or change the code, clone it instead:

```bash
cd ~/code/alfred
uv venv && uv pip install -e .
```

### Other ways to run it

In a checkout, `uv run alfred …` needs no venv activation. Three ways to run it:

| Command | When |
|---|---|
| `uv run estate dashboard` | quick start, zero activation (recommended) |
| `source .venv/bin/activate` → `estate dashboard` | activate once, bare `alfred` all session |
| `uv tool install .` → `estate dashboard` | install `alfred` **globally**, forever |

**Check:** `estate connections` prints a list of integrations.

## 2. Add one key

```bash
cp .env.example .env
```

Set `ESTATE_PROVIDER=` and paste that provider's key. Anthropic is the default;
OpenAI, Gemini, DeepSeek, MiniMax, Kimi, GLM, OpenRouter, OpenCode Zen and
OpenCode Go work the same way. You can also paste a key in the dashboard
later. Either way the key stays in a `.env` on your machine and is never sent
to the browser.

To run turns on a Claude subscription instead of an API key, install the
`plan` extra with `uv sync --extra plan`, sign in once with `claude /login`,
and set `ESTATE_PROVIDER=claude-plan`. Each receipt then shows route `plan`
and $0 of API spend. Set `ESTATE_PROVIDER=anthropic` to go back to the API.

Alfred reads a model key from three places, and the first one that has it wins:
environment variables set before Alfred starts, the `.env` in the folder you run
Alfred from (or the nearest folder above it), and `~/.estate/.env`. A key you paste
in the dashboard goes to the folder's `.env` when there is one, and to
`~/.estate/.env` when there is not, so Alfred finds it from any folder. When Alfred
finds no key, the dashboard's "Set up Alfred" page lists the paths it checked,
and `estate connections` prints the same list under "Model key". A git worktree
does not see the main checkout's `.env`: start Alfred in the main checkout, or
copy the key's line into `~/.estate/.env`.

**Check:** run `alfred` and say hi. It answers in the terminal.

## 3. Open the dashboard

```bash
estate dashboard          # → http://localhost:7777
```

`alfred` and `estate dashboard` are two doors into the **same** Alfred. The dashboard
is a small web server on your machine (`127.0.0.1`): the browser is the UI, and
the same process runs every turn. Set `DISCORD_BOT_TOKEN` and it starts your
Discord bot too.

**Check:** send a message from the chat dock and watch the Overview diagram
light up as it flows through the harness.

## 4. Watch it remember

Say *"Remember that Alex prefers morning meetings."* Quit, and restart. Then
say *"Book a catch-up with Alex on Friday."*

**Check:** it books 9am, and **Memory ▸ Your file** lists the fact. Your memory
is one file: `~/.estate/state.db`, the same from every folder. Set `ESTATE_HOME`
to keep it somewhere else. If you ran Alfred before v0.2, your memory is in the
`.estate/` folder you ran it from, and Alfred keeps using it there until you copy
it: `mkdir -p ~/.estate && cp -R ./.estate/. ~/.estate/`.

## Connect Gmail (optional, read-only)

```bash
uv pip install -e '.[gmail]'
estate connect gmail      # or type /connect gmail in the dashboard chat
```

Alfred has no bundled Google client yet, so first save a Desktop OAuth client
with the Gmail API enabled as `~/.estate/credentials.json`. The grant is
`gmail.readonly`: Alfred can list and read mail, never change or send it. The
token is `~/.estate/gmail-token.json`; delete it to disconnect.

**Check:** type `/inbox` in the chat. It replies with a count per category,
and the Inbox page lists each message with a link to open it in Gmail.

## Next

- [The tour](tour.md): the dashboard's tabs, things to try, and the loop up close.
- [Integrations](integrations.md): voice, calendars and MCP servers.
- [Commands](commands.md): every `alfred` and `make` command.
