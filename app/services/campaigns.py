"""Campaign creation with hard volume gates and six-step draft generation."""
from __future__ import annotations

from datetime import date

from app.config import Settings
from app.db import Database, new_id, utc_now
from app.services.emailing import build_step
from app.services.rules import readiness, select_campaign_contacts
from app.services.schedule import business_days, sequence_schedule


def create_campaign(db: Database, settings: Settings, name: str, start: date, include_demo: bool = False) -> str:
    days = business_days(start, 15)
    campaign_id = new_id("cmp")
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO campaigns(id,name,start_date,status,created_at) VALUES (?,?,?,?,?)",
            (campaign_id, name, start.isoformat(), "draft", utc_now()),
        )
        selected = select_campaign_contacts(conn, start, campaign_id, include_demo)
        report = readiness(selected, 1500, 300)
        if not report["ready"]:
            raise ValueError(f"campaign is not ready: {report['gaps']}")
        for index, contact in enumerate(selected):
            delivery_day = days[index // 100]
            company = conn.execute("SELECT * FROM companies WHERE id=?", (contact["company_id"],)).fetchone()
            conn.execute(
                "INSERT INTO campaign_members(campaign_id,contact_id,company_id,status,created_at) VALUES (?,?,?,?,?)",
                (campaign_id, contact["id"], contact["company_id"], "selected", utc_now()),
            )
            slots = sequence_schedule(delivery_day, contact["id"])
            sequence_id = new_id("seq")
            first = build_step(conn, sequence_id, 1, contact, company, slots[0], settings)
            conn.execute(
                """INSERT INTO sequences(id,campaign_id,contact_id,company_id,root_subject,status,started_at,created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (sequence_id, campaign_id, contact["id"], contact["company_id"], first["root"], "draft", slots[0].isoformat(), utc_now()),
            )
            for step_number, slot in enumerate(slots, 1):
                step = build_step(conn, sequence_id, step_number, contact, company, slot, settings)
                conn.execute(
                    """INSERT INTO email_steps(id,sequence_id,step_number,subject,body_text,body_html,scheduled_for,status)
                       VALUES (?,?,?,?,?,?,?,'draft')""",
                    (new_id("eml"), sequence_id, step_number, step["subject"], step["body_text"], step["body_html"], slot.isoformat()),
                )
        conn.execute("UPDATE campaigns SET status='review' WHERE id=?", (campaign_id,))
    db.audit("system", "campaign_created", "campaign", campaign_id, {"contacts": 1500, "companies": 300, "email_steps": 9000, "demo": include_demo})
    return campaign_id


def approve_campaign(db: Database, campaign_id: str, approved_by: str, notes: str) -> None:
    if not approved_by.strip():
        raise ValueError("approver identity is required")
    with db.transaction() as conn:
        campaign = conn.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if campaign is None:
            raise ValueError("campaign not found")
        count = conn.execute("SELECT COUNT(*) AS n FROM campaign_members WHERE campaign_id=?", (campaign_id,)).fetchone()["n"]
        companies = conn.execute("SELECT COUNT(DISTINCT company_id) AS n FROM campaign_members WHERE campaign_id=?", (campaign_id,)).fetchone()["n"]
        steps = conn.execute("SELECT COUNT(*) AS n FROM email_steps WHERE sequence_id IN (SELECT id FROM sequences WHERE campaign_id=?)", (campaign_id,)).fetchone()["n"]
        if (count, steps) != (1500, 9000) or companies < 300:
            raise ValueError(f"campaign volume validation failed: contacts={count}, companies={companies}, steps={steps}")
        demo = conn.execute("SELECT COUNT(*) AS n FROM campaign_members cm JOIN contacts c ON c.id=cm.contact_id WHERE cm.campaign_id=? AND c.is_demo=1", (campaign_id,)).fetchone()["n"]
        if demo:
            raise ValueError("demo contacts cannot be approved for live outreach")
        sectors = [row["sector"] for row in conn.execute("SELECT DISTINCT co.sector FROM campaign_members cm JOIN companies co ON co.id=cm.company_id WHERE cm.campaign_id=?", (campaign_id,)).fetchall()]
        missing_proof = [sector for sector in sectors if not conn.execute("SELECT 1 FROM proofs WHERE sector=? AND verified=1", (sector,)).fetchone()]
        if missing_proof:
            raise ValueError(f"verified same-sector customer proof is required for: {', '.join(sorted(missing_proof))}")
        conn.execute(
            "INSERT OR REPLACE INTO approvals(id,object_type,object_id,approved_by,approved_at,notes) VALUES (?,?,?,?,?,?)",
            (new_id("apr"), "campaign", campaign_id, approved_by, utc_now(), notes),
        )
        conn.execute("UPDATE campaigns SET status='approved' WHERE id=?", (campaign_id,))
        conn.execute("UPDATE email_steps SET status='approved' WHERE sequence_id IN (SELECT id FROM sequences WHERE campaign_id=?) AND status='draft'", (campaign_id,))
    db.audit(approved_by, "campaign_approved", "campaign", campaign_id, {"notes": notes})
