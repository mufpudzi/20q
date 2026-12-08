"""Clay MCP read-only discovery and paid-submission safety boundary."""
from __future__ import annotations

import os
from typing import Any

import httpx


class ClayMCPProvider:
    def __init__(self):
        self.url = os.getenv("CLAY_MCP_URL")
        self.token = os.getenv("CLAY_ACCESS_TOKEN")
        if not self.url or not self.token:
            raise RuntimeError("CLAY_MCP_URL and CLAY_ACCESS_TOKEN are required")

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(self.url, headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json, text/event-stream"}, json=payload, timeout=60)
        if response.status_code != 200:
            raise RuntimeError(f"Clay MCP failed: HTTP {response.status_code}: {response.text[:500]}")
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            raise RuntimeError("Clay returned SSE; use the resumable SSE driver before submitting work")
        return response.json()

    def discover_tools(self) -> dict[str, Any]:
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "20q", "version": "1.0"}}})
        tools = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = {item.get("name") for item in tools.get("result", {}).get("tools", [])}
        required = {"list_subroutines", "run_subroutine_direct", "get-task-context"}
        if not required.issubset(names):
            raise RuntimeError(f"Clay MCP is missing required tools: {sorted(required - names)}")
        return tools

    def submit_paid_work(self, *_args, **_kwargs):
        raise RuntimeError("paid Clay submission requires a recorded pilot, saved task checkpoint, and credit approval")
