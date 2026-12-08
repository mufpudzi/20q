"""Twenty REST adapter. Reads are safe; writes need dry-run, live flag, and canary."""
from __future__ import annotations

import os
from typing import Any

import httpx


class TwentyProvider:
    def __init__(self, base_url: str, token: str | None = None, live: bool = False):
        self.base_url = base_url.rstrip("/")
        self.token = token or os.getenv("TWENTY_CRM_TOKEN")
        self.live = live
        if not self.token:
            raise RuntimeError("TWENTY_CRM_TOKEN is required")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = httpx.get(f"{self.base_url}{path}", headers=self._headers(), params=params or {}, timeout=30)
        if response.status_code != 200:
            raise RuntimeError(f"Twenty GET {path} failed: HTTP {response.status_code}: {response.text[:500]}")
        return response.json()

    def metadata(self) -> dict[str, Any]:
        return self.get("/rest/metadata/objects")

    def plan_call_list(self, delivery_date: str, people_ids: list[str]) -> dict[str, Any]:
        if not people_ids:
            raise ValueError("cannot create an empty Twenty call list")
        return {
            "list": {"name": f"20Q Calls {delivery_date}", "description": "Evidence-linked 20Q daily call list"},
            "members": [{"listId": "<created-list-id>", "personId": person_id} for person_id in people_ids],
        }

    def create_call_list(self, delivery_date: str, people_ids: list[str], canary_approved: bool = False) -> dict[str, Any]:
        plan = self.plan_call_list(delivery_date, people_ids)
        if not self.live:
            return {"status": "dry_run", "plan": plan}
        if not canary_approved:
            raise RuntimeError("Twenty live write blocked: canary approval is required")
        created = self._write("POST", "/rest/messageLists", plan["list"])
        list_id = (created.get("data", {}).get("createMessageList") or {}).get("id")
        if not list_id:
            raise RuntimeError(f"Twenty list response lacked createMessageList.id: {created}")
        canary = dict(plan["members"][0], listId=list_id)
        created_member = self._write("POST", "/rest/messageListMembers", canary)
        member_id = (created_member.get("data", {}).get("createMessageListMember") or {}).get("id")
        if not member_id:
            raise RuntimeError(f"Twenty canary response lacked createMessageListMember.id: {created_member}")
        verified = self.get(f"/rest/messageListMembers/{member_id}", {"depth": 0})
        member = (verified.get("data", {}) or {}).get("messageListMember") or {}
        if member.get("listId") != list_id or member.get("personId") != canary["personId"]:
            raise RuntimeError(f"Twenty canary read-back mismatch: {verified}")
        for member in plan["members"][1:]:
            self._write("POST", "/rest/messageListMembers", dict(member, listId=list_id))
        return {"status": "created", "list_id": list_id, "member_count": len(people_ids)}

    def _write(self, method: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = httpx.request(method, f"{self.base_url}{path}", headers=self._headers(), json=payload, timeout=30)
        if response.status_code not in {200, 201}:
            raise RuntimeError(f"Twenty {method} {path} failed: HTTP {response.status_code}: {response.text[:500]}")
        return response.json()

    def plan_meeting(self, *, company_id: str, person_id: str, contact_name: str, scheduled_for: str, source: str) -> dict[str, Any]:
        """Build a Twenty opportunity plan. Calendar events remain calendar-synced."""
        if not company_id or not person_id:
            raise ValueError("Twenty company and person IDs are required")
        return {
            "name": f"20Q meeting: {contact_name}",
            "stage": "DISCO_1_MEDDPICC",
            "closeDate": scheduled_for,
            "companyId": company_id,
            "pointOfContactId": person_id,
            "dealSource": "OUTBOUND",
            "dealSourceDetails": source,
            "useCaseType": "AI_AGENTS_AUTOMATION",
            "opportunityDescription": f"Meeting booked for {scheduled_for}. Calendar details remain in Google Calendar until sync is approved.",
        }

    def create_meeting(self, **kwargs) -> dict[str, Any]:
        plan = self.plan_meeting(**kwargs)
        if not self.live:
            return {"status": "dry_run", "plan": plan}
        raise RuntimeError("Twenty meeting write requires a verified opportunity relation canary and workflow review")
