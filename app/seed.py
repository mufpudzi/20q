"""Verified proof library, solution map, and clearly isolated demo data."""
from __future__ import annotations

import argparse
from datetime import date

from app.config import Settings
from app.db import Database, new_id, utc_now
from app.services.batches import (
    create_daily_batch,
    create_linkedin_batches,
    record_meeting,
)
from app.services.campaigns import create_campaign
from app.services.rules import classify_title, refresh_company_qualification

PROOFS = [
    ("Loblaw Digital", "Retail", "220K+ employees served by AI built in-house", "Shakudo's platform allows our teams to focus on solving real problems rather than reinventing core plumbing.", "https://www.shakudo.io/customers/loblaw-digital", "Centralize AI applications and replace siloed toolchains with governed deployment and shared context."),
    ("Gallo", "Manufacturing", "4x faster engineering delivery and a four-week deployment tail reduced to hours", "My ability to ship code is faster than the ability to deploy it. Infrastructure is now the bottleneck.", "https://www.shakudo.io/case-studies/shakudo-case-study-gallo.pdf", "Remove infrastructure handoffs from AI application deployment."),
    ("CentralReach", "Hospitals and Health Care", "60% less time to build an individualized treatment plan, from 40 hours to 16", "16 hours down from 40.", "https://www.shakudo.io/customers/centralreach", "Move care and administrative AI tools through a governed production path."),
    ("FlexiVan", "Transportation and Logistics", "120K+ smart chassis tracked in real time", "AI used to be experimental at FlexiVan. It is no longer experimental. It is operational.", "https://www.shakudo.io/customers/flexivan", "Operationalize fleet and supply-chain AI with shared data and deployment context."),
]
SOLUTIONS = [
    (27, "Governed AI production", "One central path to deploy, observe, and operate AI applications and agents.", "https://www.shakudo.io/lp/ai-agent-platform"),
    (28, "Central AI deployment", "Standardize releases across environments with shared deployment context.", "https://www.shakudo.io/lp/ai-agent-platform"),
    (34, "Shared AI control plane", "Replace fragmented AI tools with one governed platform and shared workspace.", "https://www.shakudo.io/lp/multiplayer-ai"),
    (47, "Connected agent workflows", "Share context across agents and teams instead of rebuilding silos.", "https://www.shakudo.io/lp/multiplayer-ai"),
    (50, "Human review at scale", "Apply policy, audit trails, and human approval before AI releases.", "https://www.shakudo.io/lp/ai-governance"),
    (8, "Secure AI application delivery", "Scan application dependencies and govern releases before deployment.", "https://www.shakudo.io/integrations/trivy"),
    (10, "Central model controls", "Control model access, usage, and audit evidence from one gateway.", "https://www.shakudo.io/lp/ai-governance"),
    (12, "AI governance controls", "Apply consistent policy and review across AI workflows.", "https://www.shakudo.io/lp/ai-governance"),
]
SECTORS = ["Financial Services", "Hospitals and Health Care", "Utilities", "Transportation and Logistics", "Manufacturing", "Entertainment Providers", "Retail", "Oil, Gas, and Mining", "Real Estate and Rental"]
TITLES = ["Chief Information Officer", "VP of Data and AI", "Head of Digital Transformation", "Director of Application Security", "Director of Software Engineering"]


def seed_reference(db: Database) -> None:
    db.init()
    with db.transaction() as conn:
        for customer, sector, kpi, quote, url, use_case in PROOFS:
            exists = conn.execute("SELECT id FROM proofs WHERE customer=?", (customer,)).fetchone()
            if not exists:
                conn.execute("INSERT INTO proofs(id,customer,sector,kpi,quote,source_url,use_case,verified) VALUES (?,?,?,?,?,?,?,1)", (new_id("proof"), customer, sector, kpi, quote, url, use_case))
        for challenge_id, title, description, url in SOLUTIONS:
            if not conn.execute("SELECT id FROM solutions WHERE challenge_id=?", (challenge_id,)).fetchone():
                conn.execute("INSERT INTO solutions(id,challenge_id,title,description,url) VALUES (?,?,?,?,?)", (new_id("sol"), challenge_id, title, description, url))


def seed_demo(db: Database, companies: int = 300, build_campaign: bool = False, delivery: date = date(2027, 1, 4)) -> None:
    seed_reference(db)
    settings = Settings.from_env()
    with db.transaction() as conn:
        for index in range(companies):
            company_id = f"demo_co_{index:04d}"
            if conn.execute("SELECT id FROM companies WHERE id=?", (company_id,)).fetchone():
                continue
            sector = SECTORS[index % len(SECTORS)]
            name = f"Demo {sector.split(' ')[0]} {index + 1:03d}"
            domain = f"demo-{index + 1:03d}.example"
            conn.execute("""INSERT INTO companies(id,name,domain,sector,employee_count,hq_country,hq_city,employee_source_url,sector_source_url,hq_source_url,linkedin_url,is_demo,qualification_status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,1,'pending',?)""", (company_id, name, domain, sector, 500 + (index % 20) * 475, "US", "New York", f"https://example.com/{index}/employees", f"https://example.com/{index}/sector", f"https://example.com/{index}/hq", f"https://example.com/{index}/linkedin", utc_now()))
            for signal_index, (challenge_id, challenge, source_type) in enumerate(((28, "Deployment Complexity", "engineering_blog"), (47, "Inter-Agent Coordination Failure", "job_posting"))):
                conn.execute("""INSERT INTO signals(id,company_id,challenge_id,challenge_name,source_type,source_url,quote,observed_at,strength,status,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,'verified',?)""", (f"demo_sig_{index}_{signal_index}", company_id, challenge_id, challenge, source_type, f"https://example.com/{index}/signal-{signal_index}", f"DEMO evidence for {challenge.lower()} at {name}.", utc_now(), "H" if signal_index == 0 else "M", utc_now()))
            conn.execute("INSERT INTO tech_findings(id,company_id,technology,category,source_url,confidence,first_line_safe,status,created_at) VALUES (?,?,?,?,?,?,?,?,?)", (new_id("tech"), company_id, "Kubernetes", "deployment", f"https://example.com/{index}/tech", .9, 1, "confirmed", utc_now()))
            for contact_index, title in enumerate(TITLES):
                seniority, function = classify_title(title)
                contact_id = f"demo_ct_{index:04d}_{contact_index}"
                first = f"Demo{index * 5 + contact_index + 1}"
                conn.execute("""INSERT INTO contacts(id,company_id,full_name,first_name,last_name,title,function,seniority,role_start_date,role_source_url,email,phone,linkedin_url,tier,is_demo,status,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'active',?)""", (contact_id, company_id, f"{first} Leader", first, "Leader", title, function, seniority, "2024-01-01", f"https://example.com/{index}/role-{contact_index}", f"contact-{index}-{contact_index}@demo-{index + 1:03d}.example", f"+1-212-555-{index * 5 + contact_index:04d}", f"https://example.com/profile-{index}-{contact_index}", "A" if contact_index == 0 else "C", utc_now()))
            refresh_company_qualification(conn, company_id)
    if build_campaign:
        create_linkedin_batches(db, "2027-01", delivery, include_demo=True)
        campaign_id = create_campaign(db, settings, "DEMO 20Q Q1", delivery, include_demo=True)
        create_daily_batch(db, settings, delivery, campaign_id, include_demo=True)
        for offset, contact_id in enumerate(("demo_ct_0000_0", "demo_ct_0001_0", "demo_ct_0002_0")):
            record_meeting(db, contact_id, f"2027-01-{15 + offset}T15:00:00-05:00", "booked" if offset else "held", "demo", "Demo meeting for dashboard verification")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--companies", type=int, default=300)
    parser.add_argument("--campaign", action="store_true")
    parser.add_argument("--database", default=None)
    args = parser.parse_args()
    db = Database(args.database)
    if args.demo:
        seed_demo(db, args.companies, args.campaign)
    else:
        seed_reference(db)
    print(f"initialized {db.path}; demo={args.demo}; campaign={args.campaign}")


if __name__ == "__main__":
    main()
