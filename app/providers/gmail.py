"""Gmail API provider with explicit live gates and no fallback sender."""
from __future__ import annotations

import base64
import os
from email.message import EmailMessage

import httpx


class GmailProvider:
    name = "gmail-api"

    def __init__(self, access_token: str | None = None):
        self.access_token = access_token or os.getenv("GMAIL_ACCESS_TOKEN")
        if not self.access_token:
            raise RuntimeError("GMAIL_ACCESS_TOKEN is required for Gmail live sending")

    def send(self, *, to: str, sender: str, subject: str, html: str, message_id: str | None = None,
             in_reply_to: str = "", references: str = "", thread_id: str = "") -> dict[str, str]:
        if os.getenv("OUTREACH_LIVE", "").lower() not in {"1", "true", "yes"}:
            raise RuntimeError("Gmail send blocked: OUTREACH_LIVE is not true")
        msg = EmailMessage()
        msg["To"] = to
        msg["From"] = sender
        msg["Subject"] = subject
        if message_id:
            msg["Message-ID"] = message_id
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = references
        msg.set_content("This message requires an HTML-capable email client.")
        msg.add_alternative(html, subtype="html")
        payload = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")}
        if thread_id:
            payload["threadId"] = thread_id
        response = httpx.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": f"Bearer {self.access_token}"}, json=payload, timeout=30,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Gmail send failed: HTTP {response.status_code}: {response.text[:500]}")
        data = response.json()
        if not data.get("id") or not data.get("threadId"):
            raise RuntimeError("Gmail response lacked id or threadId")
        metadata = httpx.get(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{data['id']}",
            headers={"Authorization": f"Bearer {self.access_token}"},
            params={"format": "metadata", "metadataHeaders": "Message-ID"}, timeout=30,
        )
        if metadata.status_code != 200:
            raise RuntimeError(f"Gmail message metadata failed: HTTP {metadata.status_code}: {metadata.text[:500]}")
        headers = metadata.json().get("payload", {}).get("headers", [])
        rfc_message_id = next((h.get("value") for h in headers if h.get("name", "").lower() == "message-id"), "")
        if not rfc_message_id:
            raise RuntimeError("Gmail metadata lacked the RFC Message-ID header")
        return {"provider_message_id": rfc_message_id, "provider_thread_id": data["threadId"], "provider_id": data["id"]}
