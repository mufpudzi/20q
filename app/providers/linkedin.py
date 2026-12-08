"""Approved LinkedIn partner API adapter. No browser automation or scraping."""
from __future__ import annotations

import os

import httpx


class OfficialLinkedInProvider:
    def __init__(self):
        self.token = os.getenv("LINKEDIN_ACCESS_TOKEN")
        self.connection_url = os.getenv("LINKEDIN_CONNECTION_REQUEST_URL")
        self.inmail_url = os.getenv("LINKEDIN_INMAIL_URL")
        if not self.token or not self.connection_url or not self.inmail_url:
            raise RuntimeError("approved LinkedIn API token and both action URLs are required")

    def send(self, kind: str, profile_url: str, message: str) -> dict[str, str]:
        if os.getenv("OUTREACH_LIVE", "").lower() not in {"1", "true", "yes"}:
            raise RuntimeError("LinkedIn action blocked: OUTREACH_LIVE is not true")
        url = self.connection_url if kind == "connection" else self.inmail_url
        response = httpx.post(url, headers={"Authorization": f"Bearer {self.token}"}, json={"profileUrl": profile_url, "message": message}, timeout=30)
        if response.status_code not in {200, 201, 202}:
            raise RuntimeError(f"LinkedIn {kind} failed: HTTP {response.status_code}: {response.text[:500]}")
        data = response.json()
        return {"external_id": str(data.get("id") or data.get("actionId") or "")}
