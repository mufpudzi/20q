from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.config import Settings
from app.db import utc_now
from app.seed import seed_demo
from app.services.batches import record_meeting
from app.services.campaigns import approve_campaign, create_campaign
from app.services.dispatch import send_due_steps
from app.services.emailing import build_step
from app.services.research import evidence_from_bytes, visible_text
from app.worker import run_once


def test_full_campaign_volume_and_demo_approval_gate(db):
    seed_demo(db, companies=300)
    settings = Settings.from_env()
    campaign_id = create_campaign(db, settings, "Full test", date(2027, 1, 4), include_demo=True)
    assert db.fetch_one("SELECT COUNT(*) n FROM campaign_members WHERE campaign_id=?", (campaign_id,))["n"] == 1500
    assert db.fetch_one("SELECT COUNT(DISTINCT company_id) n FROM campaign_members WHERE campaign_id=?", (campaign_id,))["n"] == 300
    assert db.fetch_one("SELECT COUNT(*) n FROM email_steps WHERE sequence_id IN (SELECT id FROM sequences WHERE campaign_id=?)", (campaign_id,))["n"] == 9000
    with pytest.raises(ValueError, match="demo contacts"):
        approve_campaign(db, campaign_id, "test@shakudo.io", "must fail")


def test_outbox_dispatch_and_threading(db, qualified, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_LIVE", "false")
    company_id, contact_id = qualified
    settings = Settings.from_env()
    object.__setattr__(settings, "export_dir", tmp_path)
    now = datetime(2027, 1, 4, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    with db.transaction() as conn:
        conn.execute("INSERT INTO campaigns(id,name,start_date,status,created_at) VALUES ('cmp','Test','2027-01-04','review',?)", (utc_now(),))
        conn.execute("""INSERT INTO sequences(id,campaign_id,contact_id,company_id,root_subject,status,started_at,created_at)
            VALUES ('seq','cmp',?,?,'AI deployment complexity','draft',?,?)""", (contact_id, company_id, now.isoformat(), utc_now()))
        contact = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
        company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        for step_number in (1, 2):
            step = build_step(conn, "seq", step_number, contact, company, now, settings)
            conn.execute("""INSERT INTO email_steps(id,sequence_id,step_number,subject,body_text,body_html,scheduled_for,status)
                VALUES (?,?,?,?,?,?,?,'approved')""", (f"step-{step_number}", "seq", step_number, step["subject"], step["body_text"], step["body_html"], now.isoformat()))
    assert send_due_steps(db, settings, now)["sent"] == 1
    assert send_due_steps(db, settings, now)["sent"] == 0
    next_day = now.replace(day=5)
    assert send_due_steps(db, settings, next_day)["sent"] == 1
    second = db.fetch_one("SELECT * FROM email_steps WHERE id='step-2'")
    assert second["in_reply_to"] and second["references_header"]
    assert second["in_reply_to"] in second["references_header"]
    assert len(list((tmp_path / "outbox").glob("*.eml"))) == 2


def test_demo_dispatch_is_blocked(db, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_LIVE", "false")
    seed_demo(db, companies=1)
    settings = Settings.from_env()
    object.__setattr__(settings, "export_dir", tmp_path)
    now = datetime(2027, 1, 4, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    with db.transaction() as conn:
        conn.execute("INSERT INTO campaigns(id,name,start_date,status,created_at) VALUES ('cmp','Test','2027-01-04','review',?)", (utc_now(),))
        conn.execute("""INSERT INTO sequences(id,campaign_id,contact_id,company_id,root_subject,status,started_at,created_at)
            VALUES ('seq','cmp','demo_ct_0000_0','demo_co_0000','Subject','draft',?,?)""", (now.isoformat(), utc_now()))
        conn.execute("""INSERT INTO email_steps(id,sequence_id,step_number,subject,body_text,body_html,scheduled_for,status)
            VALUES ('step','seq',1,'Subject','Body','<html></html>',?,'approved')""", (now.isoformat(),))
    result = send_due_steps(db, settings, now)
    assert result["failed"] == 1 and result["sent"] == 0
    assert not list((tmp_path / "outbox").glob("*.eml"))


def test_meeting_requires_timezone_and_attributes_sequence(db, qualified):
    _, contact_id = qualified
    with pytest.raises(ValueError, match="timezone"):
        record_meeting(db, contact_id, "2027-01-15T15:00:00", "booked", "test")
    meeting_id = record_meeting(db, contact_id, "2027-01-15T15:00:00-05:00", "booked", "test")
    assert db.fetch_one("SELECT status FROM meetings WHERE id=?", (meeting_id,))["status"] == "booked"


def test_evidence_parser_excludes_scripts_and_preserves_quote():
    raw = b"<html><script>AI agent deployment should not count.</script><p>Acme AI agent deployment moved to production with shared context and central review.</p></html>"
    text = visible_text(raw)
    assert "should not count" not in text
    findings = evidence_from_bytes(raw)
    assert findings and findings[0][2] in text


def test_worker_skips_holiday(db):
    settings = Settings.from_env()
    run_once(db, settings, datetime(2027, 1, 1, 10, 0, tzinfo=ZoneInfo("America/New_York")))
    assert db.fetch_one("SELECT COUNT(*) n FROM job_runs")["n"] == 0


def test_worker_runs_monthly_on_first_business_day(db, monkeypatch):
    settings = Settings.from_env()
    called = {}
    monkeypatch.setattr("app.worker.create_daily_batch", lambda *args: "batch-test")
    monkeypatch.setattr("app.worker.publish_daily_batch", lambda *args: {"status": "dry_run"})
    monkeypatch.setattr("app.worker.TwentyProvider", lambda *args, **kwargs: object())
    def monthly(db, month, on_date):
        called["month"] = month
        return ("connection", "inmail")
    monkeypatch.setattr("app.worker.create_linkedin_batches", monthly)
    run_once(db, settings, datetime(2027, 2, 1, 9, 0, tzinfo=ZoneInfo("America/New_York")))
    assert called["month"] == "2027-02"


def test_live_approval_requires_same_sector_proof(db, qualified):
    company_id, contact_id = qualified
    with db.transaction() as conn:
        conn.execute("UPDATE proofs SET verified=0 WHERE sector='Retail'")
        conn.execute("INSERT INTO campaigns(id,name,start_date,status,created_at) VALUES ('cmp','Test','2027-01-04','review',?)", (utc_now(),))
        conn.execute("INSERT INTO campaign_members(campaign_id,contact_id,company_id,created_at) VALUES ('cmp',?,?,?)", (contact_id, company_id, utc_now()))
    from app.services.campaigns import approve_campaign
    with pytest.raises(ValueError):
        approve_campaign(db, "cmp", "tester", "volume should fail before proof")
