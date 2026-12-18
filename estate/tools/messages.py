"""send_message — drafts a message into a local outbox.

Local-first: nothing is actually sent. Each message becomes a file in
.estate/outbox/ that you can read, edit, and send yourself. Wiring a real
channel (email, Slack) is a great community contribution.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from estate.tools import imessage
from estate.tools.registry import Tool


def make_tool(home: Path) -> Tool:
    def send_message(to: str, body: str) -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        safe_to = "".join(c if c.isalnum() else "-" for c in to)[:40]
        path = home / "outbox" / f"{stamp}-{safe_to}.txt"
        path.write_text(f"To: {to}\n\n{imessage.once(body)}\n", encoding="utf-8")   # 0235
        return f"Message to {to} placed in outbox ({path.name}). Nothing was sent — review it there."

    return Tool(
        name="send_message",
        description=(
            "Draft an email-style message into the local outbox for the user to review and "
            "send himself; nothing is sent. Not for texting: use send_imessage."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Recipient name or address"},
                "body": {"type": "string", "description": "The message text"},
            },
            "required": ["to", "body"],
        },
        fn=send_message,
    )
