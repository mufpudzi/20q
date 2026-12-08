"""Evidence-bound email generation, validation, threading, and stop events."""
from __future__ import annotations

import html
import json
import re
import sqlite3
from datetime import datetime
from typing import Any

from app.config import Settings
from app.db import Database, new_id, utc_now
from app.services.schedule import meeting_cta

SUBJECTS = {
    27: "AI production bottlenecks",
    28: "AI deployment complexity",
    34: "AI tool sprawl",
    47: "Disconnected AI agents",
    50: "AI review at scale",
    8: "Secure AI deployment",
    10: "Central AI controls",
    12: "AI governance gaps",
}
FALLBACK_SUBJECT = "Central AI deployment"
SECTOR_USE_CASES = {
    "Financial Services": "review model-built fraud and service applications with shared audit context",
    "Hospitals and Health Care": "govern clinical and administrative AI apps before they reach sensitive data",
    "Utilities": "coordinate field-service and grid AI workflows with controlled releases",
    "Transportation and Logistics": "deploy fleet and supply-chain AI apps with shared operational context",
    "Manufacturing": "move plant and supply-chain AI apps through one secure review path",
    "Entertainment Providers": "coordinate content and audience AI workflows with central review",
    "Retail": "govern associate and customer AI apps across digital and store environments",
    "Oil, Gas, and Mining": "review asset and field AI applications before controlled deployment",
    "Real Estate and Rental": "coordinate leasing and property AI workflows with shared context",
}


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w&+'./-]+\b", text))


def subject_words(subject: str) -> int:
    return len(re.sub(r"^Re:\s*", "", subject, flags=re.IGNORECASE).split())


def proof_for_sector(conn: sqlite3.Connection, sector: str) -> sqlite3.Row:
    customer = {
        "Retail": "Loblaw Digital",
        "Manufacturing": "Gallo",
        "Hospitals and Health Care": "CentralReach",
        "Transportation and Logistics": "FlexiVan",
    }.get(sector, "Loblaw Digital")
    proof = conn.execute("SELECT * FROM proofs WHERE customer=? AND verified=1", (customer,)).fetchone()
    if proof is None:
        raise ValueError(f"no verified customer proof for {customer}")
    return proof


def primary_signal(conn: sqlite3.Connection, company_id: str) -> sqlite3.Row:
    signal = conn.execute(
        """SELECT * FROM signals WHERE company_id=? AND status='verified'
           ORDER BY CASE strength WHEN 'H' THEN 0 WHEN 'M' THEN 1 ELSE 2 END, observed_at DESC LIMIT 1""",
        (company_id,),
    ).fetchone()
    if signal is None:
        raise ValueError("cannot draft without a verified signal")
    if signal["challenge_id"] in {11, 13, 14}:
        alternative = conn.execute(
            """SELECT * FROM signals WHERE company_id=? AND status='verified' AND challenge_id NOT IN (11,13,14)
               ORDER BY observed_at DESC LIMIT 1""",
            (company_id,),
        ).fetchone()
        if alternative is None:
            raise ValueError("dark challenge cannot lead an introduction")
        return alternative
    return signal


def email_body(
    step: int,
    contact: sqlite3.Row,
    company: sqlite3.Row,
    signal: sqlite3.Row,
    proof: sqlite3.Row,
    send_at: datetime,
) -> str:
    first = contact["first_name"]
    company_name = company["name"]
    challenge = signal["challenge_name"].lower()
    use_case = SECTOR_USE_CASES[company["sector"]]
    kpi = proof["kpi"]
    customer = proof["customer"]
    url = proof["source_url"]
    cta = meeting_cta(send_at)
    role = contact["title"]
    proof_context = "For a similar-sector example" if proof["sector"] == company["sector"] else "For a cross-sector reference"
    bodies = {
        1: f"Hi {first},\n\nI saw {company_name}'s {signal['source_type']} about {challenge}. For a {role}, that can make each model-built app follow a different release path.\n\n{proof_context}, {customer} reports {kpi}: {url}\n\nWould you be open to learning how Shakudo could help your teams {use_case}? {cta}",
        2: f"Hi {first},\n\nThe {company_name} signal raised a useful question: can your AI teams share deployment context instead of rebuilding it in every environment?\n\n{proof_context}, {customer} reports {kpi}: {url}\n\nFor your {company['sector'].lower()} teams, Shakudo could provide one path to {use_case}. Would you like to see how? {cta}",
        3: f"Hi {first},\n\nA second issue often follows {challenge}: security review arrives after the AI-built app is already complete.\n\nShakudo combines governed deployment with application scanning and audit evidence. {proof_context}, {customer} reports {kpi}: {url}\n\nWould a short review of this approach for {company_name} be useful? {cta}",
        4: f"Hi {first},\n\nFor a {role}, the cost of {challenge} is not only delay. It is repeated review, missing context, and unclear ownership across teams.\n\n{proof_context}, {customer} reports {kpi}: {url}\n\nI can show how Shakudo helps teams {use_case}. Would you be open to learning more? {cta}",
        5: f"Hi {first},\n\nOne practical next step is to select one AI-built app at {company_name} and map its path from code to reviewed deployment.\n\nThat reveals where shared context and security checks break down. {proof_context}, {customer} reports {kpi}: {url}\n\nWould you like to discuss this use case? {cta}",
        6: f"Hi {first},\n\nI will close the loop on {challenge} at {company_name}. Shakudo gives teams one control plane to deploy, review, scan, and share context across AI workflows.\n\n{proof_context}, {customer} reports {kpi}: {url}\n\nWould you be open to learning how this could help your teams {use_case}? {cta}",
    }
    return bodies[step]


def render_html(body: str, contact_id: str, settings: Settings) -> str:
    def linkify(text: str) -> str:
        escaped = html.escape(text)
        return re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', escaped)

    paragraphs = "".join(f"<p>{linkify(part)}</p>" for part in body.split("\n\n"))
    optout = f"{settings.public_app_base_url}/optout/{contact_id}"
    signature = f"""
    <p>{html.escape(settings.sender_name)}<br>Data &amp; AI Business Development<br>
    +1 (604) 356-9309<br><a href="https://www.shakudo.io/">Shakudo</a></p>
    <p class="footer"><a href="{html.escape(optout)}">Unsubscribe</a> | Shakudo, Toronto, Canada</p>
    """
    return f"<html><body>{paragraphs}{signature}</body></html>"


def validate_email(subject: str, body: str, body_html: str) -> None:
    errors: list[str] = []
    if subject_words(subject) > 5:
        errors.append("subject exceeds five words")
    if not 25 <= word_count(body) <= 100:
        errors.append(f"body word count is {word_count(body)}, outside 25-100")
    for value in (subject, body, body_html):
        if "\u2014" in value:
            errors.append("em dash found")
            break
    if "<a href=" not in body_html or "https://www.shakudo.io/" not in body_html:
        errors.append("required hyperlinks are missing")
    if "Unsubscribe" not in body_html:
        errors.append("opt-out link is missing")
    if "Would" not in body and "would" not in body:
        errors.append("CTA is missing")
    if errors:
        raise ValueError("; ".join(errors))


def build_step(
    conn: sqlite3.Connection,
    sequence_id: str,
    step: int,
    contact: sqlite3.Row,
    company: sqlite3.Row,
    send_at: datetime,
    settings: Settings,
) -> dict[str, Any]:
    signal = primary_signal(conn, company["id"])
    proof = proof_for_sector(conn, company["sector"])
    root = SUBJECTS.get(signal["challenge_id"], FALLBACK_SUBJECT)
    subject = root if step == 1 else f"Re: {root}"
    body = email_body(step, contact, company, signal, proof, send_at)
    body_html = render_html(body, contact["id"], settings)
    validate_email(subject, body, body_html)
    return {"subject": subject, "root": root, "body_text": body, "body_html": body_html}


def threading_headers(previous: list[sqlite3.Row]) -> tuple[str, str]:
    ids = [row["provider_message_id"] for row in previous if row["provider_message_id"]]
    if not ids:
        return "", ""
    return ids[-1], " ".join(ids)


def record_event(db: Database, contact_id: str, event_type: str, email_step_id: str | None = None, payload: dict | None = None) -> None:
    terminal = {"reply", "opt_out", "hard_bounce", "complaint", "manual_stop"}
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO events(id,contact_id,email_step_id,event_type,payload_json,created_at) VALUES (?,?,?,?,?,?)",
            (new_id("evt"), contact_id, email_step_id, event_type, json.dumps(payload or {}), utc_now()),
        )
        if event_type in terminal:
            conn.execute(
                """UPDATE email_steps SET status='stopped', error=? WHERE sequence_id IN
                   (SELECT id FROM sequences WHERE contact_id=?) AND status IN ('draft','approved','scheduled')""",
                (event_type, contact_id),
            )
            conn.execute("UPDATE sequences SET status='stopped' WHERE contact_id=?", (contact_id,))
        if event_type in {"opt_out", "hard_bounce", "complaint", "manual_stop"}:
            contact = conn.execute("SELECT email FROM contacts WHERE id=?", (contact_id,)).fetchone()
            if contact:
                conn.execute(
                    "INSERT OR REPLACE INTO suppressions(id,contact_id,email,reason,source,reengage_at,created_at) VALUES (?,?,?,?,?,?,?)",
                    (new_id("sup"), contact_id, contact["email"].lower(), event_type, "20Q event", None, utc_now()),
                )
    db.audit("system", event_type, "contact", contact_id, payload or {})
