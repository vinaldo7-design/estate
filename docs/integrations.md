# Connect it to your life

Everything here is opt-in and behind its own extra. None of it changes the
loop — a gateway moves text in and out, an integration is a tool the agent
may call. The four pillars work with none of this installed.

Moved out of the README, which had grown to 569 lines for a project whose
promise is that you can read it in an afternoon. Nothing was rewritten.

## Talk to it

```bash
uv pip install -e '.[voice]'
estate voice        # hands-free: always-listening for "hey alfred"
```

**Hands-free by default.** `estate voice` listens for the wake word **"hey alfred"**: Parakeet
scans the mic; when it hears the phrase, the same model takes your command and he speaks the
reply. Change or disable it:

```bash
ALFRED_WAKE_WORD="hey alfred"  estate voice     # any phrase, no training
ALFRED_WAKE_WORD=""          estate voice     # push-to-talk instead (Enter, speak, Enter)
```

**Hearing (decision 0048).** Speech-to-text is NVIDIA's Parakeet TDT 0.6B v3 through
[parakeet-mlx](https://github.com/senstella/parakeet-mlx) (Apache-2.0), run natively on Apple
Silicon. The model is NVIDIA's, under CC-BY-4.0: "Parakeet TDT 0.6B v3 by NVIDIA, licensed
CC-BY-4.0"; the default build is the 8-bit MLX quantisation
`transcriber-app/parakeet-tdt-0.6b-v3-mlx-8bit` (744 MB). On a call, the end of your turn is
decided by Pipecat's [Smart Turn v3](https://huggingface.co/pipecat-ai/smart-turn-v3)
(BSD-2-Clause), asked after 200 ms of quiet, with a 2 s cap. Both download once, on first use,
into the Hugging Face cache (`~/.cache/huggingface/hub`): about 750 MB and 8 MB. To fetch them
ahead of a call, start a call on the dashboard once, or `estate voice`. Without the `[voice]`
extra a call says speech is off. Settings: `ESTATE_PARAKEET_MODEL` (for example
`mlx-community/parakeet-tdt-0.6b-v3`, the official 2.5 GB build) and `ESTATE_SMART_TURN_FILE`.

The matcher is ~15 transparent lines with a deterministic eval; it accepts cross-script
variants (`"hey alfred,ねえアルフレッド"`). A trained openWakeWord model is the efficient v2 upgrade.

**One voice: your own clone.** Alfred has one voice
([decision 0053](decisions/0053-one-voice.md)). Without it, replies are text:
`estate voice` prints each reply and says once that the voice is off. Alfred speaks in a voice cloned from a clip you
record yourself, through Qwen3-TTS (Apache-2.0) on a local
[MLX-Audio](https://github.com/Blaizzy/mlx-audio) server. The server lives in its
own folder, outside this repo, so the core gains no dependency:

```bash
mkdir -p ~/.local/share/alfred-tts && cd ~/.local/share/alfred-tts
uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python "mlx-audio[server]"
scripts/voice_server.sh start    # from the alfred folder; `stop` stops it
```

The script runs `mlx_audio.server` on 127.0.0.1:8880 with
`--tts-max-batch-size 1`, so lines are spoken one at a time. Alfred asks for each
line streamed, which keeps the server near 4.7 GB however long the line
([decision 0034](decisions/0034-on-demand-services-and-a-leaner-voice.md)).

Record 10 to 15 seconds of one or two calm, full sentences in a quiet room,
convert it with `afconvert -f WAVE -d LEI16@24000 -c 1 clip.m4a ref/alfred.wav`,
and write the exact words to `ref/alfred.txt`. Then:

```bash
ESTATE_TTS=mlx ESTATE_VOICE_REF=~/.local/share/alfred-tts/ref/alfred.wav estate voice
```

**Call Alfred from the dashboard.** With `ESTATE_TTS=mlx` and
`ESTATE_VOICE_REF` in `~/.estate/.env`, the phone button in the chat dock starts
a call. The mic stays open and the page hears when you stop talking. Each
sentence runs as a turn on the voice channel, so the reply is short and plain.
He says what he is doing as each tool starts, then speaks the reply. Talk over
him and he stops. A write that waits for approval is asked for out loud, and a
plain yes or no settles it, through the same verdict as the Approvals page.
The endpoints are `/api/voice`, `/api/voice/speak`, `/api/call/narrate` and
`/api/call/verdict`. The phone app's CALL ALFRED button runs the same call
through `/phone/api/` wrappers around the same code, behind the phone's key
(decision 0028); with the voice off it shows the reply as text and says the
voice is off. The
phone speaks the reply as soon as the loop's last call ends, a sentence at a
time, without waiting for memory consolidation (decision 0031).

Only clone a voice you have the right to use: your own, or someone who agreed.
`ESTATE_TTS_URL` must point at this Mac; anything else is refused. If the server
is down, Alfred says the voice is off and the reply stays as text; no other
voice is tried.

Every line is spoken with a fixed seed and a temperature of 0.15
(`ESTATE_TTS_SEED`, `ESTATE_TTS_TEMPERATURE`). At the model's own default each
sentence was a fresh random draw, so the voice drifted within one reply. On a
call the first sentence is spoken alone and later ones two to a request, and
every chunk is brought to one loudness (-18 dBFS, peaks under -1 dBFS) before
it plays (decision 0069). Record
the reference clip somewhere quiet: the model copies the clip's background
noise along with the voice, so a hissy clip gives a hissy Alfred.

## Send to Alfred from the iPhone, and talk to him through Siri

Two Apple Shortcuts reach the phone door (decision 0009), behind the same
per-phone key as the phone app ([decision 0063](decisions/0063-send-to-alfred.md)):

- **Send to Alfred**, in the share sheet of any app: a link, some text or a
  picture goes to `POST /phone/api/share`. The share sheet closes at once
  with "Alfred has it"; his answer is in the chat on the phone app and the
  dashboard.
- **Alfred**, for Siri: say "Hey Siri, Alfred", then your message. It goes to
  `POST /phone/api/ask` and Siri speaks the reply.

What you share is treated as someone else's text, not yours. It reaches
Alfred between the data markers every web page and email gets, so a sentence
in it is never taken as your instruction. The turn counts as tainted from its
first step, so anything that sends or remembers asks you first. A fact only
the shared text says waits on the Memory page for you to confirm it, and it
never counts toward how you write. Caps: 12 MB a request, 8 MB a picture,
2,048 characters a link; text over 6,000 characters is cut, and Alfred is
told so. A picture is saved in `~/.estate/shared/`. Alfred cannot see
pictures yet: he says where it is and asks what you want done.

**One-time install** (the phone door must already reach your phone, through
the tunnel you set up for `/phone/`):

1. On the Mac, make a key for the Shortcuts if you want them apart from the
   app's: `estate phone add iphone-shortcuts`. It is printed once.
2. Write the two Shortcut files, with your phone door's https address
   (without `/phone/`):

   ```bash
   python scripts/share_shortcuts.py --base https://<mac>.<tailnet>.ts.net:<port> --out ~/Desktop/alfred-shortcuts
   ```

3. Sign each one; iOS opens only signed Shortcut files:

   ```bash
   cd ~/Desktop/alfred-shortcuts
   shortcuts sign --mode anyone --input "Send to Alfred.unsigned.shortcut" --output "Send to Alfred.shortcut"
   shortcuts sign --mode anyone --input "Alfred.unsigned.shortcut" --output "Alfred.shortcut"
   ```

4. AirDrop both signed files to the iPhone and tap Add Shortcut on each.
5. In each Shortcut, open the first action, which reads `PASTE PHONE KEY`,
   and paste the key from step 1. The key lives only in the Shortcut on the
   phone; the script never writes it to a file.
6. Share a link from Safari, pick Send to Alfred, and check that the reply
   appears in the chat. Then say "Hey Siri, Alfred".

To stop them working, `estate phone revoke iphone-shortcuts`. Neither
Shortcut has yet been run on a real phone: if iOS rejects an action, open it
in the Shortcuts app and rebuild that step by hand (Get Contents of URL, POST,
JSON body, header `X-Alfred-Phone-Key`).

## Put Alfred's events in Apple Calendar, and on your phone

```bash
ESTATE_APPLE_CALENDAR=1
ESTATE_APPLE_CALENDAR_NAME=Alfred
```

With the first line set, every event `create_event` books is also written to
Calendar.app, in the calendar the second line names (`Alfred` when it is left
out). The event is always saved to Alfred's own `calendar.ics` and `state.db`
first.

Create that calendar yourself, once: in Calendar.app choose File > New
Calendar > iCloud and give it the same name. An iCloud calendar reaches your
phone. Alfred never creates the calendar, because AppleScript can only make one
under "On My Mac", and a calendar there does not sync. Alfred also never writes
to a different calendar. When no calendar has that name, the tool answers "No
calendar called 'Alfred' in Calendar. Create it under iCloud in Calendar.app,
then ask again." and the Connections page shows the same sentence.

If two calendars share the name, Calendar.app picks one of them. Delete or
rename the one under "On My Mac".

## Brief me on my week (Apple Calendar + Mail)

```bash
ESTATE_APPLE_TOOLS=1 make brief      # macOS; grant the permission prompts once
```

Alfred reads your **real** Calendar.app (including events invited by email) and
recent Apple Mail, cross-references your memory, and writes a focus-first briefing
with clickable `message://` links. Cron it for a morning greeting:

```
30 7 * * *  cd ~/alfred && make brief
```

It runs through the normal harness, so it animates on the dashboard like any turn.

## Mirror created events to Google Calendar

The local SQLite database and `calendar.ics` stay authoritative. To also write
`create_event` results to Google Calendar, install the opt-in extra and configure
[Application Default Credentials](https://cloud.google.com/docs/authentication/provide-credentials-adc):

```bash
pip install -e '.[gcal]'
# Keep the downloaded client file OUTSIDE the repo — it is only an input to
# gcloud, which stores the resulting credentials in ~/.config/gcloud/.
gcloud auth application-default login \
  --client-id-file=~/.config/alfred/gcal-client.json \
  --scopes=https://www.googleapis.com/auth/calendar.events
ESTATE_GOOGLE_CALENDAR=1 alfred
```

Nothing secret ever needs to live in the repo: the client file is read once by
`gcloud`, and the credentials it mints land in `~/.config/gcloud/`. (`.gitignore`
also blocks `credentials.json` and `*token*.json` as a second line of defence.)

The target defaults to the signed-in user's `primary` calendar; set
`ESTATE_GOOGLE_CALENDAR_ID` for another calendar. `list_events` still reads the
local database. Google failures never roll back the local event, and attendee
notifications are suppressed (`sendUpdates=none`).

## Let Jev decide which memories earn a slot

```bash
TYPESAFE_API_KEY=...      # typesafe.ai
ESTATE_SLOT_GATE=jev
```

With both set, Jev scores every retrieved memory against your message and only
the ones that change the answer go into the prompt; it also scores facts before
consolidation stores them. One call per turn, about a quarter of a second. Leave
either unset, or let TypeSafe be unreachable, and Alfred behaves as before. The
TypeSafe card on Connections sets both.

## Search the web

`search_web` tries Tavily, then SearXNG, then DuckDuckGo, and stops at the
first backend that returns results. A backend without its setting is
skipped. DuckDuckGo needs no setup, but it often blocks automated requests.

The model sets `kind` on every search, and the kind picks the route:

| kind | First | Then | Last |
|---|---|---|---|
| `news` | Tavily, `topic=news` | SearXNG, `categories=news` | DuckDuckGo |
| `reference` | SearXNG on wikipedia, wikidata, arxiv, semantic scholar, pubmed and crossref | Tavily, `topic=general` | DuckDuckGo |
| `general` | `ESTATE_SEARCH_ORDER`, default `tavily,searxng,duckduckgo` | | DuckDuckGo |

`time_range` (day, week, month or year) becomes Tavily's and SearXNG's
`time_range` and DuckDuckGo's `df`. When the user names a backend ("search
DuckDuckGo for..."), that backend goes first and the kind's route follows it.

### Tavily

Set `TAVILY_API_KEY` in `.env`. The free plan gives 1,000 credits a month,
and a basic search costs 1. Alfred counts the credits Tavily reports in
`<home>/search_state.json`. When Tavily answers HTTP 432 or 433 (the monthly
limit), Alfred skips Tavily until the 1st of next month. Delete the
`benched_until` line in that file to try Tavily sooner.

### SearXNG

SearXNG is a metasearch engine you run yourself. It is free, needs no
account, and reports which engines answered each search.

1. Install it into its own folder, without Docker:

   ```bash
   mkdir -p ~/searxng && cd ~/searxng
   git clone --depth 1 https://github.com/searxng/searxng src
   uv venv --python 3.13 .venv
   VIRTUAL_ENV=~/searxng/.venv uv pip install -U pip setuptools wheel pyyaml msgspec typing-extensions pybind11
   cd src && VIRTUAL_ENV=~/searxng/.venv uv pip install --no-build-isolation -e .
   ```

   With Docker, `docker run -p 127.0.0.1:8888:8080 -v ~/searxng:/etc/searxng searxng/searxng`
   does the same with the settings file below.

2. Write `~/searxng/settings.yml`. Alfred asks for `format=json`, and SearXNG
   answers HTTP 403 until `json` is listed under `search.formats`. Crossref,
   Google and Bing ship switched off, so the file turns them on:

   ```yaml
   use_default_settings: true
   server:
     secret_key: "<output of: openssl rand -hex 32>"
     bind_address: "127.0.0.1"
     port: 8888
     limiter: false
   search:
     formats: [html, json]
   engines:
     - {name: wikipedia, disabled: false}
     - {name: wikidata, disabled: false}
     - {name: arxiv, disabled: false}
     - {name: semantic scholar, disabled: false}
     - {name: pubmed, disabled: false}
     - {name: crossref, disabled: false}
     - {name: google, disabled: false}
     - {name: bing, disabled: false}
   ```

3. Start it, and leave the terminal open:

   ```bash
   cd ~/searxng/src && SEARXNG_SETTINGS_PATH=~/searxng/settings.yml ~/searxng/.venv/bin/python -m searx.webapp
   ```

4. Set `ESTATE_SEARXNG_URL=http://127.0.0.1:8888` in `.env`, or save it on
   the SearXNG card under Connections. The card's test reads `/config` and
   names any reference engine that is still switched off.

### Read a page

`read_page` returns the text of one web page, 5000 characters at a time, so
Alfred can read past a search snippet. It fetches the page straight from its
site. When that comes back too thin to be the page (a site that draws itself
with JavaScript), it asks your own Crawl4AI container to render it in a
headless Chromium. A site that refuses the fetch (HTTP 403 or 429) is left
alone. Private and local addresses are never opened, nor is a redirect to one.

An address from your message, or from a search or page earlier in the same
turn, opens at once. Any other waits on the Approvals page. An allow rule for
`read_page` lifts that.

To run Crawl4AI in Docker or OrbStack, bound to this Mac only:

```bash
mkdir -p ~/crawl4ai && cd ~/crawl4ai
printf 'CRAWL4AI_API_TOKEN=%s\n' "$(openssl rand -hex 32)" > .env && chmod 600 .env
docker run -d --name alfred-crawl4ai --restart unless-stopped --env-file .env \
  -p 127.0.0.1:11235:11235 --shm-size=1g unclecode/crawl4ai:0.9.6
```

Then set `ESTATE_CRAWL4AI_URL=http://127.0.0.1:11235` and
`ESTATE_CRAWL4AI_TOKEN` (the same token) in `.env`, or save them on the Crawl4AI
card under Connections. Without it, `read_page` still reads ordinary pages.

### Start heavy helpers only when needed

Set `ESTATE_ON_DEMAND=on` and Alfred starts the voice server and the Crawl4AI
container when he needs them, then stops each one after it has gone unused for
30 minutes. The first use after a stop waits for the start: about 10 seconds
for the voice, which the phone app and the mic start early, and about 5 seconds
for Crawl4AI. The services, their start and stop commands and their idle
minutes are listed in `estate/services.toml`, with commented entries for
Valhalla and a local model. The dashboard runs the idle check, so it must be
running for anything to stop.

### Weather

`get_weather` answers weather questions from [Open-Meteo](https://open-meteo.com):
current conditions, the next hours and the next days. It needs no key and no
account, and it spends no search credit. Alfred passes the city you are in,
or the latitude and longitude your device sent, rounded to two decimals.
Only that place name or those coordinates leave the Mac. The answer is
third-party data, so it counts for the Rule of Two like a web search.

### Clear space on your Mac

Ask "what is filling my disk?". `disk_report` lists sizes and ages in
`~/Downloads`, `~/Library/Caches`, the Hugging Face cache (MLX models land
there too), Ollama's models and Xcode's DerivedData, archives, device support
and simulators, then big files untouched for 90 days and duplicate files. It
only reads, stops after 20 seconds, never follows a link, never opens a
Photos or Music library, and never reads an iCloud file that is not on the Mac.
No setup: both tools are on for every Alfred.

Then say which to clear. `move_to_trash` puts them in the Bin (`~/.Trash`),
never deletes, and waits on the Approvals page as one request led by the total
size. A batch is refused whole if any path is outside your home folder, in
`~/.estate` or the repository, a top-level folder such as `~/Downloads`
itself, in `~/Library` outside Caches and Developer, or in a hidden folder
other than `~/.cache` and `~/.ollama`. Empty the Bin in Finder to free the
space. Decision 0064.

### See where each search went

The dashboard's Search page (`#search`) lists every search with its kind,
each backend it tried, why the route tried it (`kind`, `override` or
`fallback`) and what happened, and the SearXNG engines that answered or
failed. Its header shows Tavily's credits this month and whether Tavily is
benched.

## Connect MCP servers

```bash
pip install -e '.[mcp]'
```

Create `~/.estate/mcp.json` and any Model Context Protocol server's tools appear to
the agent, namespaced `<server>_<tool>` (and in the dashboard's Tools ▸ MCP tab):

```json
{"servers": [{"name": "fs", "command": "npx",
  "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]}]}
```

**Node-free demo** — a tiny self-contained Python MCP server ships in the repo:

```bash
cp examples/mcp.demo.json .estate/mcp.json   # points at evals/fixtures/mcp_demo_server.py
make dashboard                               # demo_word_count / demo_reverse_text appear in Tools
```

Same pattern scales to any server, yours or a vendor's — no changes to Alfred's code.

### Remote servers (Streamable HTTP)

A server that is already running somewhere else is named by `url` instead of
`command`. This is the MCP spec's transport for remote servers; the older
HTTP+SSE transport is deprecated and is not supported.

```json
{"servers": [{"name": "shared_memory",
              "url": "https://your-host/mcp",
              "auth_env": "ESTATE_MEMORY_API_KEY"}]}
```

`auth_env` names an **environment variable**; its value is sent as
`Authorization: Bearer <value>`. The credential never goes in `mcp.json` —
that file gets pasted into bug reports, and a bearer token in one is a leaked
credential. If the variable is not exported, Alfred says so by name rather than
connecting anonymously and letting the server's 401 look like an outage.

A remote server that restarts forgets every session it had, and answers the
next call with HTTP 404 "Session not found". Alfred then opens a new session and
sends that call once more, as the MCP spec asks of a client. Calls that find
the session gone at the same moment share one new session.

### Signing in instead of holding a key

A server that speaks MCP's authorization spec needs no key at all. Say so, and
Alfred opens your browser on first use:

```json
{"servers": [{"name": "shared_memory",
              "url": "https://your-host/mcp",
              "oauth": true}]}
```

Nothing is issued out of band and nothing is pasted anywhere. Alfred registers
itself with the server, catches the redirect on `127.0.0.1:41765`, and keeps
the result in `~/.estate/mcp-auth/<server>.json`, written `0600` — one file per
server, so a corrupt one costs a single connection rather than all of them.
Delete that file to sign out.

`oauth` and `auth_env` are two answers to one question, so naming both is
refused rather than resolved by precedence.

### Which account am I signed in as?

```bash
estate mcp                      # every server, and the account each knows you as
estate mcp login shared_memory    # sign in again — as someone else, or after expiry
estate mcp logout shared_memory   # forget the token
```

Two agents pointed at the same server as two different people look exactly
like a broken server: you write something in one and the other cannot find it.
`estate mcp` prints the email, so the mismatch is visible in one line instead of
inferred from missing memories.

`login` signs out first on purpose. Without that the stored token is still
valid, the server never asks who you are, and "sign in as someone else"
silently keeps the account you were trying to leave.

Headless or over SSH there is no browser to open: the authorization URL is
printed, and you can finish the sign-in from any machine that has one.

Try it against the demo server, no remote host required:

```bash
python evals/fixtures/mcp_demo_server.py --http --port 8931
# .estate/mcp.json → {"servers": [{"name": "demo", "url": "http://127.0.0.1:8931/mcp"}]}
```

Requires `mcp>=2.1` (`pip install -e '.[mcp]'`). The 1.x SDK spelled this
transport differently and the remote branch does not work on it.

