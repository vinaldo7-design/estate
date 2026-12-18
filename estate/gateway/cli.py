"""CLI gateway — the zero-setup way to talk to your Alfred.

The Gateway Interface box: a gateway only moves text in and out; everything
interesting happens in the loop. The Discord and WhatsApp gateways do the same
job over a network client instead of input().
"""

from __future__ import annotations

import sqlite3

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from estate.app import Alfred
from estate.gateway import door

console = Console()


def _memory_snapshot(conn: sqlite3.Connection) -> str:
    """Render a bounded, read-only view of Alfred's local memory."""
    # decision 0020: open facts only
    fact_count = conn.execute("SELECT COUNT(*) FROM facts WHERE valid_to IS NULL").fetchone()[0]
    facts = conn.execute("SELECT subject, content FROM facts WHERE valid_to IS NULL "
                         "ORDER BY id DESC LIMIT 8").fetchall()
    episode_count = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
    episodes = conn.execute(
        "SELECT happened_at, summary FROM episodes ORDER BY happened_at DESC, id DESC LIMIT 5"
    ).fetchall()
    pending = conn.execute("SELECT COUNT(*) FROM chat_log WHERE consolidated = 0").fetchone()[0]

    lines = [f"Semantic facts ({fact_count})"]
    lines.extend(f"- [{row['subject']}] {row['content']}" for row in facts)
    if not facts:
        lines.append("- none yet")

    lines.extend(["", f"Recent episodes ({episode_count})"])
    lines.extend(f"- {row['happened_at']} - {row['summary']}" for row in episodes)
    if not episodes:
        lines.append("- none yet")

    lines.extend(["", f"Unconsolidated chat messages: {pending}"])
    return "\n".join(lines)


def _observer(kind: str, event: dict) -> None:
    """Show the loop's internals live — the video's 'transparent harness' beat."""
    if kind == "tool":
        console.print(f"  [dim]tool · {event['tool']}({event['args']}) → {event['output'][:80]}[/dim]")
    elif kind == "gate":
        console.print(f"  [dim]gate · {event['decision']} — {event.get('reason','')}[/dim]")
    elif kind == "consolidation":
        missed = sum(1 for k in event.get("kept") or [] if k.get("sent") is False)
        note = f"; Shared Memory did not answer, {missed} kept here only" if missed else ""
        console.print(f"  [dim]memory · consolidated {event['new_facts']} fact(s) from recent chats{note}[/dim]")


def run_turn(alfred: Alfred, text: str, emit) -> object:
    """One terminal turn, its events the kinds every channel uses
    (estate/gateway/door.py EVENTS): turn_start, the turn's own events, done."""
    emit("turn_start", door.channel("cli"))
    result = alfred.respond(text, observer=emit, source="cli")
    emit("done", {"reply": result.reply})
    return result


def _show(kind: str, event: dict) -> None:
    if kind == "done":
        console.print(f"[bold green]alfred ›[/bold green] {event['reply']}\n")
    else:
        _observer(kind, event)


def main() -> None:
    alfred = Alfred()
    alfred.session.session_id = "terminal"   # its own conversation thread in the inbox
    console.print(Panel.fit(
        "[bold]Alfred[/bold] — local, yours, transparent.\n"
        f"home: {alfred.settings.home.resolve()}   model: {alfred.settings.model}\n"
        "Commands: /memory · /quit",
        border_style="cyan",
    ))
    from estate.config import home_notice
    if notice := home_notice():
        console.print(f"[yellow]{notice}[/yellow]", markup=True)
    while True:
        try:
            user_message = console.input("[bold cyan]you ›[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user_message:
            continue
        if user_message in ("/quit", "/exit"):
            break
        if user_message == "/memory":
            console.print(
                Panel(
                    Text(_memory_snapshot(alfred.conn)),
                    title="Memory snapshot",
                    border_style="cyan",
                )
            )
            continue
        run_turn(alfred, user_message, _show)
    console.print("[dim]bye — your memory stays in state.db[/dim]")


if __name__ == "__main__":
    main()
