# 0173: The phone app's typed chat runs the dashboard's slash commands

Date: 2026-12-11. Written by Claude Code, not Fox. The owner's words: "why can't i use / commands in the app it should have the same functionality as the dashboard".

## Chosen

- **A typed slash command from the phone app runs as it does in the dashboard.** `phone.chat` takes `commands=True` from the `/phone/api/chat` route and passes the message to `dashboard.chat_stream`, which already parses and runs every command for any source. There is one command path, so the phone cannot drift from the Mac.
- **`/connect` stays on the Mac.** Signing in opens a browser window on the Studio and the request waits there until someone clicks Allow. From the phone it answers with the command to type on the Studio and runs nothing.
- **Only the typed chat.** A call (`channel: "voice"`), Siri's `/phone/api/ask` and the share sheet still refuse a slash command, so a dictated or shared "/" never runs one. `/pair <code>` works everywhere, as before.

## Why

The owner uses the phone more than the dashboard (75 of his messages this week came from it), and commands such as `/nudges`, `/owed`, `/brief` and `/promises` read his own stores. Decision 0009 refused commands because `/workshop` could change Alfred's code from a phone. `/workshop` is retired (0073), and builds go to Fox by name, which the phone already allowed. The phone's key is per phone, revocable, and reached only over his private network.

## Second choice

- **Allow a fixed list of read-only commands** (`/nudges`, `/owed`, `/brief`, `/wrap`, `/promises`, `/help`). Safer by default, but the owner asked for the same functionality as the dashboard, and `/model` and `/route` are his to use from anywhere.

## Not done

- No command list or autocomplete in the phone's input. Typing `/help` lists them.
