"""Entrypoints — installed as the `alfred` command (and `python -m estate`):

  alfred                       chat in the terminal (default)
  estate dashboard             the browser cockpit → localhost:7777 (+ any configured gateways)
  estate connections           list configured integrations and their health
  estate connect google        sign in to Google Calendar (opens your browser)
  estate connect shared-memory   one memory shared with your other agents (opens your browser)
  estate connect treg          live data for research, on your own treg account (opens your browser)
  estate mcp                   MCP servers, and which account each knows you as
  estate mcp login <name>      sign in again — as someone else, or after expiry
  estate voice                 talk to it (needs the [voice] extra)
  estate discord               Discord → laptop (needs DISCORD_BOT_TOKEN)
  estate whatsapp              WhatsApp → laptop (needs WHATSAPP_TOKEN, public URL)
  estate brief                 morning briefing (calendar + mail + memory) — as a LOOP
  estate gather                same job as a GRAPH: github, web, calendar and
                             memory fetched together, then one digest
  estate skill install <url>   install a community skill
  estate skill export          copy Alfred's skills to Claude Code / Codex (--to claude,codex)
  estate evals turns           grade your own traced turns with the five turn checks (--window today|7d|all)
  estate checks                run every scheduled check once and print what it found
  estate phone add <name>      a key for one phone's door to chat, approvals and history (list, revoke)
  estate doctor                one line per health check, and what to do when one fails
  estate backup                ~/.estate into ~/.estate-backups/estate-<time>.tar.gz
                             (credentials and tokens left out unless --with-secrets)
  estate corpus export        write a cleaned copy of the training record in ~/.estate/corpus
                             (--include web,calendar keeps those sources; --strict, --bare, --month, --out)
  estate import claude <path>  Claude memory files, transcripts or the claude.ai export,
                             into memory: a dry run unless --apply
  estate log import            absorb the journal, port log and decisions into the Estate log
  estate style rebuild        count how you write, from your own messages, for drafts
                             (estate style prints what a draft is told)
"""

from __future__ import annotations

import sys


def _tolerant_stdio() -> None:
    """Windows consoles default to a legacy codepage (cp1252) that cannot
    encode the arrows and middots in our output — printing the dashboard
    banner would crash with UnicodeEncodeError before the server even
    started. Keep the console's encoding but replace what it can't show."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass  # not a real console stream (tests, pipes) — leave it alone


def main() -> None:
    _tolerant_stdio()
    args = sys.argv[1:]
    if not args:
        from estate.gateway.cli import main as cli_main

        cli_main()
    elif args[0] == "dashboard":
        from estate.ops.dashboard import main as dash_main

        dash_main()
    elif args[0] == "connections":
        from estate.integrations import cli_main

        sys.exit(cli_main())
    elif args[0] == "connect":
        from estate.connect import cli_main as connect_main

        sys.exit(connect_main(args[1:]))
    elif args[0] == "voice":
        from estate.gateway.voice import main as voice_main

        voice_main()
    elif args[0] == "discord":
        from estate.gateway.discord import main as discord_main

        discord_main()
    elif args[0] == "whatsapp":
        from estate.gateway.whatsapp import main as wa_main

        wa_main()
    elif args[0] == "brief":
        from estate.ops.brief import main as brief_main

        brief_main()
    elif args[0] == "gather":
        from estate.ops.gather import main as gather_main

        gather_main()
    elif args[0] == "mcp":
        from estate.tools.mcp_cli import cli_main as mcp_main

        sys.exit(mcp_main())
    elif args[0] == "skill" and len(args) >= 2 and args[1] == "export":
        from estate.memory.procedural.exporter import cli_main as export_main

        sys.exit(export_main(args[2:]))
    elif args[0] == "evals" and len(args) >= 2 and args[1] == "turns":
        from estate.ops.turn_evals import cli_main as turns_main

        sys.exit(turns_main(args[2:]))
    elif args[0] == "golden":
        from estate.ops.golden import cli_main as golden_main

        sys.exit(golden_main(args[1:]))
    elif args[0] == "checks":
        from estate.runtime.scheduler import cli_main as checks_main

        sys.exit(checks_main(args[1:]))
    elif args[0] == "pair":
        from estate.gateway.door import cli_main as pair_main

        sys.exit(pair_main(args[1:]))
    elif args[0] == "phone":
        from estate.ops.phone import cli_main as phone_main

        sys.exit(phone_main(args[1:]))
    elif args[0] == "doctor":
        from estate.ops.upkeep import doctor_main

        sys.exit(doctor_main(args[1:]))
    elif args[0] == "backup":
        from estate.ops.upkeep import backup_main

        sys.exit(backup_main(args[1:]))
    elif args[0] == "corpus":
        from estate.ops.corpus_export import cli_main as corpus_main

        sys.exit(corpus_main(args[1:]))
    elif args[0] == "style":
        from estate.memory import writing_style

        sys.exit(writing_style.cli_main(args[1:]))
    elif args[0] == "import":
        from estate.ops.claude_import import cli_main as import_main

        sys.exit(import_main(args[1:]))
    elif args[0] == "log" and len(args) >= 2 and args[1] == "import":
        from pathlib import Path

        from estate.config import load_settings
        from estate.runtime import estate_log

        home = load_settings().home
        counts = estate_log.import_docs(home, Path(__file__).resolve().parents[1])
        counts["checks"] = estate_log.import_checks(home)
        print("Imported into the Estate log: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    elif args[0] == "skill" and len(args) >= 3 and args[1] == "install":
        from estate.memory.procedural.installer import install

        install(args[2])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
