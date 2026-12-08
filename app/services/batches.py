"""Readiness, daily call CSV, LinkedIn queues, and meeting attribution."""
from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path

from app.config import Settings
from app.db import Database, new_id, utc_now
from app.services.emailing import primary_signal
from app.services.rules import contact_errors, readiness, select_daily_contacts
from app.services.schedule import is_business_day


def readiness_check(db: Database, delivery: date, campaign_id: str | None = None, include_demo: bool = False) -> dict:
    if not is_business_day(delivery):
        raise ValueError(f"{delivery} is not a business day")
    with db.transaction() as conn:
        selected = select_daily_contacts(conn, delivery, campaign_id, include_demo)
        report = readiness(selected)
        report.update({"delivery_date": delivery.isoformat(), "demo": include_demo, "campaign_id": campaign_id})
        conn.execute(
            "INSERT OR REPLACE INTO job_runs(id,job_name,scheduled_for,status,details_json,created_at) VALUES (?,?,?,?,?,?)",
            (new_id("job"), "daily_readiness", delivery.isoformat(), "ready" if report["ready"] else "failed", json.dumps(report), utc_now()),
        )
    return report


def create_daily_batch(db: Database, settings: Settings, delivery: date, campaign_id: str | None = None, include_demo: bool = False) -> str:
    if not is_business_day(delivery):
        raise ValueError(f"{delivery} is not a business day")
    existing = db.fetch_one("SELECT id,status,readiness_json FROM daily_batches WHERE delivery_date=?", (delivery.isoformat(),))
    if existing:
        prior = json.loads(existing["readiness_json"])
        if bool(prior.get("demo")) != include_demo or prior.get("campaign_id") != campaign_id:
            raise ValueError("daily batch already exists for another campaign or data mode")
        return existing["id"]
    batch_id = new_id("batch")
    with db.transaction() as conn:
        selected = select_daily_contacts(conn, delivery, campaign_id, include_demo)
        report = readiness(selected)
        report.update({"delivery_date": delivery.isoformat(), "demo": include_demo, "campaign_id": campaign_id})
        if not report["ready"]:
            conn.execute(
                "INSERT OR REPLACE INTO job_runs(id,job_name,scheduled_for,status,details_json,created_at) VALUES (?,?,?,?,?,?)",
                (new_id("job"), "daily_delivery", delivery.isoformat(), "failed", json.dumps(report), utc_now()),
            )
            raise ValueError(f"daily list is not ready: {report['gaps']}")
        conn.execute(
            "INSERT INTO daily_batches(id,delivery_date,status,contact_count,company_count,readiness_json,created_at) VALUES (?,?,?,?,?,?,?)",
            (batch_id, delivery.isoformat(), "ready", len(selected), report["company_count"], json.dumps(report), utc_now()),
        )
        rows = []
        for contact in selected:
            company = conn.execute("SELECT * FROM companies WHERE id=?", (contact["company_id"],)).fetchone()
            signal = primary_signal(conn, company["id"])
            solution = conn.execute("SELECT * FROM solutions WHERE challenge_id=? ORDER BY id LIMIT 1", (signal["challenge_id"],)).fetchone()
            if solution is None:
                solution = conn.execute("SELECT * FROM solutions ORDER BY id LIMIT 1").fetchone()
            if solution is None:
                raise ValueError("no Shakudo solution mapping is configured")
            challenge = f"#{signal['challenge_id']} {signal['challenge_name']}"
            conn.execute(
                "INSERT INTO daily_batch_items(batch_id,contact_id,company_id,challenge_summary,solution_summary) VALUES (?,?,?,?,?)",
                (batch_id, contact["id"], company["id"], challenge, solution["description"]),
            )
            signals = conn.execute("SELECT source_type,source_url,quote FROM signals WHERE company_id=? AND status='verified'", (company["id"],)).fetchall()
            rows.append({
                "delivery_date": delivery.isoformat(), "company": company["name"], "domain": company["domain"],
                "sector": company["sector"], "employee_count": company["employee_count"], "hq_country": company["hq_country"],
                "contact": contact["full_name"], "title": contact["title"], "role_start_date": contact["role_start_date"],
                "role_source_url": contact["role_source_url"], "email": contact["email"], "phone": contact["phone"] or "",
                "linkedin_url": contact["linkedin_url"] or "", "contact_tier": contact["tier"], "challenge": challenge,
                "primary_signal_type": signal["source_type"], "primary_signal_url": signal["source_url"],
                "primary_signal_quote": signal["quote"], "all_signal_urls": " | ".join(s["source_url"] for s in signals),
                "shakudo_solution": solution["description"], "solution_url": solution["url"], "demo": str(include_demo).lower(),
            })
        export_dir = Path(settings.export_dir)
        if not export_dir.is_absolute():
            export_dir = Path(__file__).resolve().parent.parent.parent / export_dir
        export_dir.mkdir(parents=True, exist_ok=True)
        path = export_dir / f"20q-calls-{delivery.isoformat()}.csv"
        def spreadsheet_safe(value):
            text = str(value)
            return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows([{key: spreadsheet_safe(value) for key, value in row.items()} for row in rows])
        conn.execute("UPDATE daily_batches SET csv_path=? WHERE id=?", (str(path), batch_id))
    db.audit("system", "daily_batch_created", "daily_batch", batch_id, {"contacts": 100, "companies": report["company_count"], "csv": str(path), "demo": include_demo})
    return batch_id


def create_linkedin_batches(db: Database, month: str, on_date: date, include_demo: bool = False) -> tuple[str, str]:
    datetime.strptime(month + "-01", "%Y-%m-%d")
    existing = db.fetch_all("SELECT id FROM linkedin_batches WHERE month=? ORDER BY kind", (month,))
    if existing:
        if len(existing) != 2:
            raise ValueError(f"LinkedIn month {month} is incomplete and needs manual review")
        return existing[0]["id"], existing[1]["id"]
    with db.transaction() as conn:
        demo_clause = "" if include_demo else " AND c.is_demo=0 AND co.is_demo=0"
        candidates = conn.execute(f"""SELECT c.*,co.name company_name,co.sector FROM contacts c
            JOIN companies co ON co.id=c.company_id WHERE co.qualification_status='qualified'{demo_clause}
            ORDER BY co.name,c.full_name""").fetchall()
        candidates = [c for c in candidates if c["linkedin_url"] and not contact_errors(c, on_date)]
        candidates = [c for c in candidates if not conn.execute(
            "SELECT 1 FROM suppressions WHERE email=? AND (reengage_at IS NULL OR reengage_at>?)",
            (c["email"].lower(), on_date.isoformat()),
        ).fetchone()]
        signal_scores = {row["company_id"]: row["score"] for row in conn.execute("""SELECT company_id,
            SUM(CASE strength WHEN 'H' THEN 3 WHEN 'M' THEN 2 ELSE 1 END) score
            FROM signals WHERE status='verified' GROUP BY company_id""").fetchall()}
        candidates.sort(key=lambda c: (-signal_scores.get(c["company_id"], 0), {"A": 0, "B": 1, "C": 2}.get(c["tier"], 3), c["company_name"], c["full_name"]))
        if len(candidates) < 100:
            raise ValueError(f"LinkedIn queues need 100 eligible contacts with profile URLs, found {len(candidates)}")
        ids = []
        for kind, subset in (("connection", candidates[:50]), ("inmail", candidates[50:100])):
            batch_id = new_id("li")
            conn.execute("INSERT INTO linkedin_batches(id,month,kind,status,created_at) VALUES (?,?,?,?,?)", (batch_id, month, kind, "prepared", utc_now()))
            for contact in subset:
                company = conn.execute("SELECT * FROM companies WHERE id=?", (contact["company_id"],)).fetchone()
                signal = primary_signal(conn, company["id"])
                if kind == "connection":
                    message = f"Hi {contact['first_name']}, your role as {contact['title']} and {company['name']}'s {signal['challenge_name']} signal caught my interest. I would love to connect because of our work at Shakudo."
                    if len(message) > 300:
                        message = f"Hi {contact['first_name']}, your role and {company['name']}'s {signal['challenge_name']} signal caught my interest. I would love to connect because of our work at Shakudo."
                else:
                    message = f"Hi {contact['first_name']}, has {company['name']} started building enterprise web applications with AI models? How are you deploying them to the wider team? We have been helping enterprises address similar deployment, review, and shared-context challenges at Shakudo."
                conn.execute("INSERT INTO linkedin_items(id,batch_id,contact_id,message,status) VALUES (?,?,?,?,?)", (new_id("lii"), batch_id, contact["id"], message, "prepared"))
            ids.append(batch_id)
    db.audit("system", "linkedin_batches_created", "linkedin_month", month, {"connection": 50, "inmail": 50, "overlap": 0, "demo": include_demo})
    return ids[0], ids[1]


def record_meeting(db: Database, contact_id: str, scheduled_for: str, status: str, source: str, notes: str = "") -> str:
    parsed = datetime.fromisoformat(scheduled_for)
    if parsed.tzinfo is None:
        raise ValueError("meeting time must include a timezone offset")
    if status not in {"booked", "held", "cancelled", "no_show"}:
        raise ValueError("invalid meeting status")
    meeting_id = new_id("mtg")
    with db.transaction() as conn:
        contact = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
        if contact is None:
            raise ValueError("contact not found")
        sequence = conn.execute("SELECT id FROM sequences WHERE contact_id=? ORDER BY started_at DESC LIMIT 1", (contact_id,)).fetchone()
        conn.execute(
            "INSERT INTO meetings(id,contact_id,company_id,sequence_id,scheduled_for,status,source,notes,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (meeting_id, contact_id, contact["company_id"], sequence["id"] if sequence else None, scheduled_for, status, source, notes, utc_now()),
        )
    db.audit("sales", "meeting_recorded", "meeting", meeting_id, {"status": status, "source": source})
    return meeting_id


def publish_daily_batch(db: Database, provider, batch_id: str, canary_approved: bool = False) -> dict:
    """Publish an existing batch to Twenty, or return an explicit dry-run plan."""
    batch = db.fetch_one("SELECT * FROM daily_batches WHERE id=?", (batch_id,))
    if not batch:
        raise ValueError("daily batch not found")
    items = db.fetch_all("""SELECT c.id,c.is_demo FROM daily_batch_items bi JOIN contacts c ON c.id=bi.contact_id
        WHERE bi.batch_id=?""", (batch_id,))
    if len(items) != 100 or batch["company_count"] < 20:
        raise ValueError("daily batch no longer meets 100 contacts and at least 20 companies")
    missing = [item["id"] for item in items if not item["id"].startswith("twenty_ct_")]
    if missing:
        raise ValueError(f"daily batch has {len(missing)} contacts without Twenty person IDs")
    people_ids = [item["id"].removeprefix("twenty_ct_") for item in items]
    result = provider.create_call_list(batch["delivery_date"], people_ids, canary_approved=canary_approved)
    if result.get("status") == "created":
        db.execute("UPDATE daily_batches SET twenty_list_id=? WHERE id=?", (result["list_id"], batch_id))
    db.audit("system", "daily_batch_published", "daily_batch", batch_id, {"status": result["status"], "people": len(people_ids)})
    return result
