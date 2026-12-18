# 0215: The Estate log, one shared record every agent writes and reads

Date: 2026-12-12. Written by Fox (job 40). Approved by Mr Nair on 2026-12-11 at 02:01 SGT.

## What happened

Each agent kept its own notes: Fox's journal, the port log, the traces, each agent's memory store. They disagreed about what happened, a hand-off had to be relayed by hand, and Gordon had no one stream to audit or replay.

## Chosen

One append-only table, `estate_log`, in `state.db`, owned by `estate/runtime/estate_log.py`.

- **A row** is `id, ts (UTC ISO), agent, kind, summary, links (JSON), source, visibility, supersedes, origin`. `agent` is one of alfred, fox, oracle, gordon, claude-code, owner; `kind` one of build, research, decision, fact, turn, check, handoff; `source` one of trace, journal, port_log, tool, owner, or a private source (mail, diary, messages, contacts, memory). `origin` is the import key (`journal:<file>`, `port_log:<heading>:<sha1 of row>`); it is unique, so an import run twice adds nothing.
- **Never changed, never deleted.** Two SQLite triggers raise on any UPDATE or DELETE of the table, so not even a stray `sqlite3` call can rewrite history. A correction is a new row whose `supersedes` names the old one; the default read leaves out a row once something supersedes it, and the raw stream marks it `replaced_by`.
- **Private by default where it must be.** A row whose source is mail, diary, messages, contacts or memory is stored private whatever the caller asked for. The caller may make any row private, never one of those public.
- **Reads, by rule in code.** `read(home, agent)` gives current facts: rows not superseded, newest first, as one plain line each. `stream(home, agent)` gives every row, the superseded ones marked. Donna (`oracle`) never gets a private row from either; the filter is in the SQL, so a mistake in a caller cannot widen it. The raw stream is given to Fox, Gordon, claude-code and the owner (`RAW_READERS`); Alfred and Donna get current facts only.
- **Writes wired in, all by code, no model call.** A Fox job changing status (`jobs.set_status`), a merged PR (the merge path), a decision record (imported from `docs/decisions/` like the journal), Donna's request filed, a Gordon check result, and Alfred's turn end (the turn id and its tool count, never his words). Each write is best effort: a failed append never breaks the thing it records.
- **Gordon's rows are pulled, not pushed.** Gordon writes only `<home>/gordon/` (decision 0111), so he never appends to `state.db`. `import_checks(home)` reads his `gordon.db` read-only and adds one row per verdict, keyed `gordon:<verdict id>`, so a second pull adds nothing. It runs on every read of the dashboard page and in `estate log import`. `append` refuses a `gordon` row without that key before `state.db` is opened. A hook in `gordon/store.py` from the wiring slice still calls `record`; it is now a refused no-op, and is left in place because job 41 held that file during this build. Remove it after job 41 merges.
- **Absorb, not copy.** `import_docs(home, repo)` reads `docs/journal/*.json`, `docs/PORT_LOG.md` table rows and `docs/decisions/*.md` once each. A turn row links its trace turn id; trace lines are not copied. The journal and port log files stay as they are.
- **The tool and the page.** A tool `estate_log` (read, stream, append) for every agent; the agent comes from the turn, not the model's arguments. The dashboard page `#estatelog` (`views/estatelog.js`) lists the stream with an agent and a kind filter, from `GET /api/estate-log`.

## Why

One table in the file every agent already opens costs no new dependency and no service. Triggers make "append-only" a property of the data, not of polite callers. Putting Donna's wall in the read's SQL keeps the line between web reading and private data in one place a test can pin.

## Second choice

- **A JSONL file per day.** Simple to append, but nothing stops an edit, supersession needs a scan of every file, and filters by agent and kind would be done in Python on every read.
- **Make the journal and port log the log.** They are prose for people; rows need fixed fields. They are absorbed instead, and stay where they are for now.

## Not done

- Moving the journal or port log; sending anything off the Mac; any model call in the write path.
