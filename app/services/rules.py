"""ICP, evidence, contact, suppression, and volume rules."""
from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

TARGET_SECTORS = {
    "Financial Services",
    "Hospitals and Health Care",
    "Utilities",
    "Transportation and Logistics",
    "Manufacturing",
    "Entertainment Providers",
    "Retail",
    "Oil, Gas, and Mining",
    "Real Estate and Rental",
}
DARK_LEAD_CHALLENGES = {11, 13, 14}
TIER_RANK = {"A": 0, "B": 1, "C": 2}
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
SENIORITY_PATTERNS = {
    "C-suite": re.compile(r"\b(chief|ceo|cio|cto|ciso|cdo|cao|coo|evp)\b", re.IGNORECASE),
    "VP": re.compile(r"\b(vice president|vp|svp|evp)\b", re.IGNORECASE),
    "Head": re.compile(r"\bhead\b", re.IGNORECASE),
    "Director": re.compile(r"\bdirector\b", re.IGNORECASE),
}
FUNCTION_PATTERNS = {
    "Security": re.compile(r"security|cyber|appsec|information security", re.IGNORECASE),
    "Data": re.compile(r"\bdata\b|analytics|business intelligence", re.IGNORECASE),
    "AI": re.compile(r"\bAI\b|artificial intelligence|machine learning|\bML\b", re.IGNORECASE),
    "Transformation": re.compile(r"transformation|enablement|center of excellence|\bCOE\b", re.IGNORECASE),
    "Applications": re.compile(r"applications|application development|enterprise apps", re.IGNORECASE),
    "Software Engineering": re.compile(r"software|engineering|developer|platform|architecture", re.IGNORECASE),
    "IT": re.compile(r"\bIT\b|information technology|technology|infrastructure", re.IGNORECASE),
}


def as_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value[:10])


def as_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def valid_url(value: str) -> bool:
    return isinstance(value, str) and value.startswith(("https://", "http://")) and " " not in value


def classify_title(title: str) -> tuple[str | None, str | None]:
    seniority = next((name for name, pattern in SENIORITY_PATTERNS.items() if pattern.search(title)), None)
    lowered = title.lower()
    chief_functions = {
        "chief information security officer": "Security",
        "chief information officer": "IT",
        "chief technology officer": "IT",
        "chief data officer": "Data",
        "chief analytics officer": "Data",
        "chief ai officer": "AI",
        "chief digital officer": "Transformation",
    }
    function = next((value for key, value in chief_functions.items() if key in lowered), None)
    function = function or next((name for name, pattern in FUNCTION_PATTERNS.items() if pattern.search(title)), None)
    return seniority, function


def company_errors(company: sqlite3.Row | dict[str, Any], signals: list[sqlite3.Row | dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if company["hq_country"].strip().lower() not in {"us", "usa", "united states", "united states of america"}:
        errors.append("US headquarters is not verified")
    if not 500 <= int(company["employee_count"]) <= 10000:
        errors.append("employee count is outside 500-10000")
    if company["sector"] not in TARGET_SECTORS:
        errors.append("sector is outside the target list")
    for field in ("employee_source_url", "sector_source_url", "hq_source_url"):
        if not valid_url(company[field]):
            errors.append(f"{field} is missing or invalid")
    verified = [s for s in signals if s["status"] == "verified"]
    if len(verified) < 2:
        errors.append("fewer than two verified signals")
    if len({s["source_type"] for s in verified}) < 2:
        errors.append("verified signals are not from independent source types")
    for signal in verified:
        if not valid_url(signal["source_url"]) or not signal["quote"].strip():
            errors.append("a verified signal lacks a direct URL or evidence quote")
            break
    return errors


def contact_errors(contact: sqlite3.Row | dict[str, Any], on_date: date | datetime | str) -> list[str]:
    errors: list[str] = []
    seniority, function = classify_title(contact["title"])
    if seniority is None or contact["seniority"] != seniority:
        errors.append("title does not match an allowed seniority")
    if function is None or contact["function"] != function:
        errors.append("title does not match an allowed technology function")
    if not EMAIL_RE.match(contact["email"] or ""):
        errors.append("business email is missing or invalid")
    if not valid_url(contact["role_source_url"]):
        errors.append("role start evidence URL is missing or invalid")
    try:
        tenure = (as_date(on_date) - as_date(contact["role_start_date"])).days
        if tenure < 183:
            errors.append("role tenure is under 183 days")
    except (TypeError, ValueError):
        errors.append("role start date is invalid")
    if contact["status"] != "active":
        errors.append("contact is not active")
    return errors


def refresh_company_qualification(conn: sqlite3.Connection, company_id: str) -> str:
    company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
    if company is None:
        raise ValueError(f"unknown company: {company_id}")
    signals = conn.execute("SELECT * FROM signals WHERE company_id=?", (company_id,)).fetchall()
    errors = company_errors(company, signals)
    status = "qualified" if not errors else "rejected"
    conn.execute("UPDATE companies SET qualification_status=? WHERE id=?", (status, company_id))
    return status


def suppression_reason(
    conn: sqlite3.Connection,
    contact: sqlite3.Row,
    on_date: date | datetime | str,
    campaign_id: str | None = None,
) -> str | None:
    now = as_datetime(on_date.isoformat() if isinstance(on_date, date) and not isinstance(on_date, datetime) else on_date)
    cutoff = now - timedelta(days=90)
    suppression = conn.execute("SELECT * FROM suppressions WHERE email=?", (contact["email"].lower(),)).fetchone()
    if suppression and (not suppression["reengage_at"] or as_datetime(suppression["reengage_at"]) > now):
        return f"suppressed: {suppression['reason']}"
    contact_params: list[Any] = [contact["id"], cutoff.isoformat()]
    contact_campaign_clause = ""
    if campaign_id:
        contact_campaign_clause = " AND campaign_id<>?"
        contact_params.append(campaign_id)
    recent_contact = conn.execute(
        f"SELECT started_at FROM sequences WHERE contact_id=? AND started_at>=?{contact_campaign_clause} ORDER BY started_at DESC LIMIT 1",
        tuple(contact_params),
    ).fetchone()
    if recent_contact:
        return "contact is inside the 90-day sequence cooldown"
    params: list[Any] = [contact["company_id"], cutoff.isoformat()]
    campaign_clause = ""
    if campaign_id:
        campaign_clause = " AND campaign_id<>?"
        params.append(campaign_id)
    recent_company = conn.execute(
        f"SELECT started_at FROM sequences WHERE company_id=? AND started_at>=?{campaign_clause} ORDER BY started_at DESC LIMIT 1",
        tuple(params),
    ).fetchone()
    if recent_company:
        return "company is inside the 90-day campaign cooldown"
    return None


def eligible_contacts(
    conn: sqlite3.Connection,
    on_date: date | datetime | str,
    campaign_id: str | None = None,
    include_demo: bool = False,
) -> list[sqlite3.Row]:
    demo_clause = "" if include_demo else " AND c.is_demo=0 AND co.is_demo=0"
    rows = conn.execute(
        f"""
        SELECT c.*, co.name AS company_name, co.domain, co.sector, co.employee_count,
               co.hq_country, co.qualification_status, co.is_demo AS company_is_demo
        FROM contacts c JOIN companies co ON co.id=c.company_id
        WHERE co.qualification_status='qualified'{demo_clause}
        ORDER BY co.name, c.full_name
        """
    ).fetchall()
    eligible: list[sqlite3.Row] = []
    for row in rows:
        if contact_errors(row, on_date):
            continue
        if suppression_reason(conn, row, on_date, campaign_id):
            continue
        eligible.append(row)
    return eligible


def select_daily_contacts(
    conn: sqlite3.Connection,
    on_date: date | datetime | str,
    campaign_id: str | None = None,
    include_demo: bool = False,
    limit: int = 100,
) -> list[sqlite3.Row]:
    if limit > 100:
        raise ValueError("daily contact limit cannot exceed 100")
    candidates = eligible_contacts(conn, on_date, campaign_id, include_demo)
    candidates.sort(key=lambda row: (TIER_RANK.get(row["tier"], 3), row["company_name"], row["full_name"]))
    selected: list[sqlite3.Row] = []
    per_company: dict[str, int] = defaultdict(int)
    for row in candidates:
        if per_company[row["company_id"]] >= 5:
            continue
        selected.append(row)
        per_company[row["company_id"]] += 1
        if len(selected) == limit:
            break
    return selected


def select_campaign_contacts(
    conn: sqlite3.Connection,
    on_date: date | datetime | str,
    campaign_id: str,
    include_demo: bool = False,
    limit: int = 1500,
) -> list[sqlite3.Row]:
    if limit > 1500:
        raise ValueError("campaign contact limit cannot exceed 1500")
    candidates = eligible_contacts(conn, on_date, campaign_id, include_demo)
    candidates.sort(key=lambda row: (TIER_RANK.get(row["tier"], 3), row["company_name"], row["full_name"]))
    selected: list[sqlite3.Row] = []
    per_company: dict[str, int] = defaultdict(int)
    for row in candidates:
        if per_company[row["company_id"]] >= 5:
            continue
        selected.append(row)
        per_company[row["company_id"]] += 1
        if len(selected) == limit:
            break
    return selected


def readiness(selected: list[sqlite3.Row], required_contacts: int = 100, required_companies: int = 20) -> dict[str, Any]:
    companies = {row["company_id"] for row in selected}
    gaps: list[str] = []
    if len(selected) < required_contacts:
        gaps.append(f"need {required_contacts - len(selected)} more eligible contacts")
    if len(companies) < required_companies:
        gaps.append(f"need {required_companies - len(companies)} more eligible companies")
    return {
        "ready": not gaps,
        "contact_count": len(selected),
        "company_count": len(companies),
        "required_contacts": required_contacts,
        "required_companies": required_companies,
        "gaps": gaps,
    }
