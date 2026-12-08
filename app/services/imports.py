"""Validated Clay and generic CSV imports. Unknown columns are preserved in audit metadata."""
from __future__ import annotations

import csv
from pathlib import Path

from app.db import Database, new_id, utc_now
from app.services.rules import classify_title, refresh_company_qualification

MAX_ROWS = 10000


def rows(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("CSV header is missing")
        result = list(reader)
    if len(result) > MAX_ROWS:
        raise ValueError(f"CSV exceeds {MAX_ROWS} rows")
    if not result:
        raise ValueError("CSV has no data rows")
    return result


def required(row: dict[str, str], fields: tuple[str, ...]) -> None:
    missing = [field for field in fields if not (row.get(field) or "").strip()]
    if missing:
        raise ValueError(f"missing required values: {', '.join(missing)}")


def import_companies(db: Database, path: str | Path, is_demo: bool = False) -> int:
    data = rows(path)
    with db.transaction() as conn:
        for row in data:
            required(row, ("name", "domain", "sector", "employee_count", "hq_country", "employee_source_url", "sector_source_url", "hq_source_url"))
            conn.execute("""INSERT INTO companies(id,name,domain,sector,employee_count,hq_country,hq_city,employee_source_url,sector_source_url,hq_source_url,linkedin_url,is_demo,qualification_status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'pending',?) ON CONFLICT(domain) DO NOTHING""", (new_id("co"), row["name"].strip(), row["domain"].strip().lower(), row["sector"].strip(), int(row["employee_count"]), row["hq_country"].strip(), row.get("hq_city", ""), row["employee_source_url"], row["sector_source_url"], row["hq_source_url"], row.get("linkedin_url", ""), int(is_demo), utc_now()))
            company = conn.execute("SELECT id FROM companies WHERE domain=?", (row["domain"].strip().lower(),)).fetchone()
            refresh_company_qualification(conn, company["id"])
    return len(data)


def import_contacts(db: Database, path: str | Path, is_demo: bool = False) -> int:
    data = rows(path)
    with db.transaction() as conn:
        for row in data:
            required(row, ("company_domain", "full_name", "first_name", "last_name", "title", "role_start_date", "role_source_url", "email"))
            company = conn.execute("SELECT id FROM companies WHERE domain=?", (row["company_domain"].strip().lower(),)).fetchone()
            if not company:
                raise ValueError(f"company not found: {row['company_domain']}")
            seniority, function = classify_title(row["title"])
            conn.execute("""INSERT INTO contacts(id,company_id,full_name,first_name,last_name,title,function,seniority,role_start_date,role_source_url,email,phone,linkedin_url,tier,is_demo,status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'active', ?) ON CONFLICT(email) DO NOTHING""", (new_id("ct"), company["id"], row["full_name"], row["first_name"], row["last_name"], row["title"], function or "Unknown", seniority or "Unknown", row["role_start_date"], row["role_source_url"], row["email"].lower(), row.get("phone", ""), row.get("linkedin_url", ""), row.get("tier", "C"), int(is_demo), utc_now()))
    return len(data)


def import_signals(db: Database, path: str | Path) -> int:
    data = rows(path)
    with db.transaction() as conn:
        for row in data:
            required(row, ("company_domain", "challenge_id", "challenge_name", "source_type", "source_url", "quote", "observed_at", "status"))
            company = conn.execute("SELECT id FROM companies WHERE domain=?", (row["company_domain"].strip().lower(),)).fetchone()
            if not company:
                raise ValueError(f"company not found: {row['company_domain']}")
            status = row["status"]
            if status not in {"pending", "verified", "contradicted", "rejected"}:
                raise ValueError(f"invalid signal status: {status}")
            conn.execute("INSERT INTO signals(id,company_id,challenge_id,challenge_name,source_type,source_url,quote,observed_at,published_at,strength,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (new_id("sig"), company["id"], int(row["challenge_id"]), row["challenge_name"], row["source_type"], row["source_url"], row["quote"], row["observed_at"], row.get("published_at") or None, row.get("strength", "M"), status, utc_now()))
            refresh_company_qualification(conn, company["id"])
    return len(data)
