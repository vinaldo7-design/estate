# 0216: A hello to the team is answered by all four, and no agent sees an old name

Written by Claude Code, not Fox.

On 12 December the owner said hello to the whole team in the Estate chat. Alfred drafted an approval request to Fox and called Donna and Gordon "tools". Alfred's prompt still described two agents, and several prompts and tool descriptions still said Oracle, Selina or Lucius.

Superseded in part by decision 0219: Fox answers to Lucius or Fox again, so Lucius is a current name.

## Chosen

Code decides a greeting to the team, with a word list and no model call (`estate/runtime/greeting.py`). A message is a team greeting when it is only a greeting (hello, hi, good morning, how are you) and was either sent with `to: "all"` ("All four" picked) or names the team (team, group, squad, everyone, all of you). `chat_stream` and `POST /phone/api/chat` accept the optional `to` field. A team greeting runs four tool-free talk turns in order: Alfred, Fox, Donna, Gordon. Each ends in its own `done` event carrying its `agent`, all but the last marked `more: true`. A message with more than a greeting in it, and a plain hello with no team named, go to Alfred as before. The fan-out runs on the Claude plan only, as Fox's, Donna's and Gordon's talks do.

Every string an agent reads now says Fox, Donna and Gordon. The roster Alfred reads lists all four agents, one line each, and says the other three are fellow agents, not tools. The identifiers `ask_oracle`, `oracle_results`, the `oracle` agent key and `estate/runtime/oracle/` stay, because renaming them would touch stored rows and many callers. `FOX.md` is refreshed in `~/.alfred` if it is still the old default.

## Why

A hello needs no tool and no approval, so a rule in code answers it the same way every time, and the owner hears from all four. A name an agent reads is a name it says, so the old ones had to go from every prompt and description. An eval now scans the built prompts and tool schemas.

## Second choice

Let Alfred's own loop decide, with a prompt line saying a hello to the team needs no approval. Rejected: it is the loop that went wrong on the night, and a prompt line cannot make Fox, Donna and Gordon answer.
