import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import Database, new_id, utc_now
from app.seed import seed_reference
from app.services.rules import classify_title, refresh_company_qualification


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    seed_reference(database)
    return database


def make_company(db, index=0, demo=False, sector="Retail", employees=1000, hq="US"):
    company_id = f"co_{index}_{new_id('x')}"
    domain = f"company-{index}-{new_id('d')}.example"
    with db.transaction() as conn:
        conn.execute("""INSERT INTO companies(id,name,domain,sector,employee_count,hq_country,hq_city,
            employee_source_url,sector_source_url,hq_source_url,linkedin_url,is_demo,qualification_status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'pending',?)""", (company_id, f"Company {index}", domain, sector,
            employees, hq, "New York", "https://example.com/employees", "https://example.com/sector",
            "https://example.com/hq", "https://example.com/company", int(demo), utc_now()))
    return company_id, domain


def add_signal(db, company_id, index=0, source_type="engineering_blog", status="verified", challenge=28):
    signal_id = new_id("sig")
    with db.transaction() as conn:
        conn.execute("""INSERT INTO signals(id,company_id,challenge_id,challenge_name,source_type,source_url,quote,
            observed_at,published_at,strength,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (signal_id, company_id,
            challenge, "Deployment Complexity" if challenge == 28 else "Inter-Agent Coordination Failure",
            source_type, f"https://example.com/signal-{signal_id}", "Exact fetched evidence quote.", utc_now(), None, "H", status, utc_now()))
        refresh_company_qualification(conn, company_id)
    return signal_id


def make_contact(db, company_id, index=0, demo=False, title="Director of Software Engineering", start="2024-01-01"):
    contact_id = f"ct_{index}_{new_id('x')}"
    seniority, function = classify_title(title)
    with db.transaction() as conn:
        conn.execute("""INSERT INTO contacts(id,company_id,full_name,first_name,last_name,title,function,seniority,
            role_start_date,role_source_url,email,phone,linkedin_url,tier,is_demo,status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',?)""", (contact_id, company_id, f"Leader {index}", f"First{index}",
            "Leader", title, function or "Unknown", seniority or "Unknown", start, "https://example.com/role",
            f"leader-{contact_id}@example.com", "+1-212-555-0100", "https://example.com/profile", "A", int(demo), utc_now()))
    return contact_id


@pytest.fixture
def qualified(db):
    company_id, _ = make_company(db)
    add_signal(db, company_id, 0, "engineering_blog")
    add_signal(db, company_id, 1, "job_posting", challenge=47)
    contact_id = make_contact(db, company_id)
    return company_id, contact_id
