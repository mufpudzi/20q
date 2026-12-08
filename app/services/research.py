"""Public-source discovery with direct-fetch evidence verification. No LinkedIn collection."""
from __future__ import annotations

import hashlib
import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from app.db import Database, new_id, utc_now
from app.services.rules import refresh_company_qualification

CHALLENGES = [
    (47, "Inter-Agent Coordination Failure", re.compile(r"agent.{0,50}(context|silo|orchestrat)|shared context", re.IGNORECASE)),
    (28, "Deployment Complexity", re.compile(r"(AI|LLM|model|agent).{0,80}(deploy|production|release)|deploy.{0,50}(AI|LLM|agent)", re.IGNORECASE)),
    (8, "Security Concerns / IP Exposure", re.compile(r"(AI|agent|LLM).{0,80}(security|vulnerabilit|AppSec)|security.{0,50}(AI|agent)", re.IGNORECASE)),
    (34, "Tool Sprawl / Platform Fragmentation", re.compile(r"(AI|agent|LLM).{0,80}(tool sprawl|fragment|silo|multiple platforms)", re.IGNORECASE)),
]
BLOCKED = ("linkedin.com/", "sec.gov/", "tavily.com/")


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def visible_text(raw: bytes) -> str:
    parser = TextParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def evidence_from_bytes(raw: bytes) -> list[tuple[int, str, str]]:
    text = visible_text(raw)
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text)
    found = []
    for challenge_id, name, pattern in CHALLENGES:
        for sentence in sentences:
            clean = sentence.strip()
            if 40 <= len(clean) <= 700 and pattern.search(clean):
                assert clean in text
                found.append((challenge_id, name, clean))
                break
    return found


def source_type(url: str) -> str:
    lowered = url.lower()
    if any(token in lowered for token in ("job", "career", "greenhouse", "lever", "workday")):
        return "job_posting"
    if any(token in lowered for token in ("blog", "engineering", "news", "press")):
        return "engineering_blog" if "engineering" in lowered else "news"
    return "company_page"


def research_company(db: Database, company_id: str, max_results: int = 5) -> dict[str, Any]:
    token = os.getenv("TAVILY_API_KEY")
    if not token:
        raise RuntimeError("TAVILY_API_KEY is required for public-source research")
    company = db.fetch_one("SELECT * FROM companies WHERE id=?", (company_id,))
    if not company:
        raise ValueError("company not found")
    query = f'"{company["name"]}" (AI agent OR LLM OR "AI-built") (deployment OR production OR security OR "shared context")'
    response = httpx.post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {token}"}, json={"query": query, "max_results": max_results, "search_depth": "advanced"}, timeout=60)
    if response.status_code != 200:
        raise RuntimeError(f"Tavily search failed: HTTP {response.status_code}: {response.text[:500]}")
    results = response.json().get("results", [])
    report = {"company_id": company_id, "attempted": 0, "succeeded": 0, "blocked": 0, "signals": 0, "errors": []}
    for result in results:
        url = result.get("url") or ""
        if not url.startswith("https://") or any(blocked in url for blocked in BLOCKED):
            report["blocked"] += 1
            continue
        report["attempted"] += 1
        try:
            fetched = httpx.get(url, headers={"User-Agent": "20Q-Evidence-Research/1.0"}, timeout=30, follow_redirects=True)
            content_type = fetched.headers.get("content-type", "")
            if fetched.status_code != 200 or "html" not in content_type or not fetched.content:
                report["errors"].append({"url": url, "status": fetched.status_code, "content_type": content_type})
                continue
            text = visible_text(fetched.content)
            if company["name"].lower() not in text.lower():
                report["errors"].append({"url": url, "error": "company name is absent from fetched evidence text"})
                continue
            report["succeeded"] += 1
            findings = evidence_from_bytes(fetched.content)
            evidence_root = Path(os.getenv("EVIDENCE_DIR", "data/evidence")) / company_id
            evidence_root.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(text.encode()).hexdigest()
            evidence_path = evidence_root / f"{digest}.txt"
            evidence_path.write_text(text, encoding="utf-8")
            raw_path = evidence_root / f"{digest}.html"
            raw_path.write_bytes(fetched.content)
            report.setdefault("evidence_artifacts", []).append({"url": url, "sha256": digest, "text_path": str(evidence_path), "raw_path": str(raw_path)})
            with db.transaction() as conn:
                for challenge_id, name, quote in findings[:1]:
                    duplicate = conn.execute("SELECT 1 FROM signals WHERE company_id=? AND source_url=? AND challenge_id=?", (company_id, url, challenge_id)).fetchone()
                    if duplicate:
                        continue
                    verification = "verified" if company["name"].lower() in quote.lower() else "pending"
                    conn.execute("""INSERT INTO signals(id,company_id,challenge_id,challenge_name,source_type,source_url,quote,observed_at,published_at,strength,status,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (new_id("sig"), company_id, challenge_id, name, source_type(url), url, quote, utc_now(), result.get("published_date"), "M", verification, utc_now()))
                    report["signals"] += int(verification == "verified")
                    report["pending"] = report.get("pending", 0) + int(verification == "pending")
        except (httpx.HTTPError, ValueError) as exc:
            report["errors"].append({"url": url, "error": str(exc)[:300]})
    with db.transaction() as conn:
        refresh_company_qualification(conn, company_id)
    report["coverage_verdict"] = "sufficient" if report["succeeded"] >= 2 and report["signals"] >= 2 else "insufficient"
    with db.transaction() as conn:
        conn.execute("""INSERT INTO coverage_records(id,company_id,attempted,succeeded,blocked,signals_found,verdict,details_json,created_at)
            VALUES (?,?,?,?,?,?,?,?,?)""", (new_id("cov"), company_id, report["attempted"], report["succeeded"], report["blocked"], report["signals"], report["coverage_verdict"], json.dumps(report), utc_now()))
    return report
