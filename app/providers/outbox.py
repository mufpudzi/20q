"""Safe local email outbox. Writes .eml files and never calls a network provider."""
from __future__ import annotations

import os
from email.message import EmailMessage
from pathlib import Path

from app.db import new_id


class OutboxProvider:
    name = "local-outbox"

    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def send(self, *, to: str, sender: str, subject: str, html: str, message_id: str | None = None,
             in_reply_to: str = "", references: str = "", thread_id: str = "") -> dict[str, str]:
        if os.getenv("OUTREACH_LIVE", "").lower() in {"1", "true", "yes"}:
            raise RuntimeError("local outbox cannot be used while OUTREACH_LIVE is true")
        message_id = message_id or f"<{new_id('msg')}@20q.local>"
        msg = EmailMessage()
        msg["To"] = to
        msg["From"] = sender
        msg["Subject"] = subject
        msg["Message-ID"] = message_id
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = references
        msg.set_content("This message requires an HTML-capable email client.")
        msg.add_alternative(html, subtype="html")
        path = self.directory / f"{new_id('draft')}.eml"
        path.write_bytes(msg.as_bytes())
        return {"provider_message_id": message_id, "provider_thread_id": thread_id or message_id, "path": str(path)}
