from datetime import date, datetime, timezone

from conftest import add_signal, make_company

from app.db import new_id, utc_now
from app.seed import seed_demo
from app.services.rules import (
    company_errors,
    contact_errors,
    eligible_contacts,
    readiness,
    select_campaign_contacts,
    select_daily_contacts,
    suppression_reason,
)


def test_company_needs_two_independent_verified_signal_types(db):
    company_id, _ = make_company(db)
    add_signal(db, company_id, source_type="engineering_blog")
    add_signal(db, company_id, source_type="engineering_blog")
    with db.connect() as conn:
        company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        signals = conn.execute("SELECT * FROM signals WHERE company_id=?", (company_id,)).fetchall()
        assert "fewer than two verified signals" not in company_errors(company, signals)
        assert "verified signals are not from independent source types" in company_errors(company, signals)


def test_company_icp_rejections(db):
    company_id, _ = make_company(db, sector="Education", employees=499, hq="CA")
    add_signal(db, company_id, source_type="engineering_blog")
    add_signal(db, company_id, source_type="job_posting")
    with db.connect() as conn:
        company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        signals = conn.execute("SELECT * FROM signals WHERE company_id=?", (company_id,)).fetchall()
        errors = company_errors(company, signals)
    assert "US headquarters is not verified" in errors
    assert "employee count is outside 500-10000" in errors
    assert "sector is outside the target list" in errors


def test_contact_requires_183_days_and_matching_title(db, qualified):
    _, contact_id = qualified
    with db.connect() as conn:
        contact = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
    assert contact_errors(contact, date(2027, 1, 4)) == []
    assert "role tenure is under 183 days" in contact_errors(contact, date(2024, 5, 1))
    with db.transaction() as conn:
        conn.execute("UPDATE contacts SET role_start_date=?,role_source_url=? WHERE id=?", ("2026-12-01", "not-a-url", contact_id))
        contact = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
    errors = contact_errors(contact, date(2027, 1, 4))
    assert "role start evidence URL is missing or invalid" in errors
    assert "role tenure is under 183 days" in errors


def test_daily_cap_company_cap_and_readiness(db):
    seed_demo(db, companies=21)
    with db.connect() as conn:
        selected = select_daily_contacts(conn, date(2027, 1, 4), include_demo=True)
    assert len(selected) == 100
    assert len({r["company_id"] for r in selected}) >= 20
    assert max(sum(1 for r in selected if r["company_id"] == cid) for cid in {r["company_id"] for r in selected}) <= 5
    assert readiness(selected)["ready"]


def test_campaign_cap_1500_and_at_least_300_companies(db):
    seed_demo(db, companies=301)
    with db.connect() as conn:
        selected = select_campaign_contacts(conn, date(2027, 1, 4), "new_campaign", include_demo=True)
    assert len(selected) == 1500
    assert len({r["company_id"] for r in selected}) >= 300
    assert readiness(selected, 1500, 300)["ready"]


def test_contact_and_company_cooldown_with_same_campaign_exception(db, qualified):
    company_id, contact_id = qualified
    with db.connect() as conn:
        contact = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
        conn.execute("INSERT INTO campaigns(id,name,start_date,status,created_at) VALUES ('old','Old','2027-01-01','review',?)", (utc_now(),))
        conn.execute("""INSERT INTO sequences(id,campaign_id,contact_id,company_id,root_subject,status,started_at,created_at)
            VALUES ('seq_old','old',?,?,'Subject','active',?,?)""", (contact_id, company_id, "2027-01-01T14:00:00+00:00", utc_now()))
        assert suppression_reason(conn, contact, datetime(2027, 1, 20, tzinfo=timezone.utc)) is not None
        assert suppression_reason(conn, contact, datetime(2027, 1, 20, tzinfo=timezone.utc), "old") is None
        assert suppression_reason(conn, contact, datetime(2027, 5, 1, tzinfo=timezone.utc)) is None


def test_permanent_suppression_blocks_eligibility(db, qualified):
    _, contact_id = qualified
    with db.connect() as conn:
        email = conn.execute("SELECT email FROM contacts WHERE id=?", (contact_id,)).fetchone()["email"]
        conn.execute("INSERT INTO suppressions(id,contact_id,email,reason,source,created_at) VALUES (?,?,?,?,?,?)",
                     (new_id("sup"), contact_id, email, "opt_out", "test", utc_now()))
        assert eligible_contacts(conn, date(2027, 1, 4)) == []
