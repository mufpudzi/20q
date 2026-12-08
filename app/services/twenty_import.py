"""Read-only Twenty candidate import. Missing tenure remains blank and ineligible."""
from __future__ import annotations

from typing import Any

from app.db import Database, new_id, utc_now
from app.providers.twenty import TwentyProvider
from app.services.rules import classify_title, refresh_company_qualification

SECTORS = {
    "FINANCIAL_SERVICES": "Financial Services",
    "HOSPITAL_HEALTH_CARE": "Hospitals and Health Care",
    "MENTAL_HEALTH_CARE": "Hospitals and Health Care",
    "UTILITIES": "Utilities",
    "TRANSPORTATION_TRUCKING_RAILROAD": "Transportation and Logistics",
    "LOGISTICS_AND_SUPPLY_CHAIN": "Transportation and Logistics",
    "MANUFACTURING": "Manufacturing",
    "ELECTRICAL_ELECTRONIC_MANUFACTURING": "Manufacturing",
    "RAILROAD_MANUFACTURE": "Manufacturing",
    "ENTERTAINMENT": "Entertainment Providers",
    "RETAIL": "Retail",
    "OIL_ENERGY": "Oil, Gas, and Mining",
    "MINING_METALS": "Oil, Gas, and Mining",
    "REAL_ESTATE": "Real Estate and Rental",
    "COMMERCIAL_REAL_ESTATE": "Real Estate and Rental",
}


def link(value: Any) -> str:
    return (value or {}).get("primaryLinkUrl") or ""


def source(record: dict, field: str, fallback: str) -> str:
    return link(record.get(field)) or fallback


def import_candidates(db: Database, provider: TwentyProvider, company_limit: int = 20, contacts_per_company: int = 5) -> dict[str, Any]:
    if company_limit > 100 or contacts_per_company > 5:
        raise ValueError("pilot exceeds 100 companies or five contacts per company")
    companies: list[dict] = []
    cursor = ""
    while len(companies) < company_limit:
        params = {"limit": 200, "depth": 0, "order_by": "createdAt[DescNullsLast]"}
        if cursor:
            params["starting_after"] = cursor
        payload = provider.get("/rest/companies", params)
        batch = payload.get("data", {}).get("companies")
        if not isinstance(batch, list):
            raise TypeError("Twenty company response lacked data.companies")
        for record in batch:
            address = record.get("address") or {}
            if record.get("industry") not in SECTORS:
                continue
            if not 500 <= int(record.get("numberOfEmployees") or 0) <= 10000:
                continue
            if (address.get("addressCountry") or "").lower() not in {"us", "usa", "united states", "united states of america"}:
                continue
            if not link(record.get("domainName")):
                continue
            companies.append(record)
            if len(companies) == company_limit:
                break
        page = payload.get("pageInfo") or {}
        if len(companies) == company_limit or not page.get("hasNextPage"):
            break
        cursor = page.get("endCursor") or ""
        if not cursor:
            raise RuntimeError("Twenty paging hasNextPage without endCursor")
    contact_count = rejected_titles = 0
    with db.transaction() as conn:
        for record in companies:
            company_id = f"twenty_co_{record['id']}"
            fallback = f"{provider.base_url}/rest/companies/{record['id']}?depth=0"
            domain = link(record["domainName"]).lower().replace("https://", "").replace("http://", "").strip("/")
            address = record.get("address") or {}
            conn.execute("""INSERT INTO companies(id,name,domain,sector,employee_count,hq_country,hq_city,employee_source_url,sector_source_url,hq_source_url,linkedin_url,is_demo,qualification_status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,0,'pending',?) ON CONFLICT(domain) DO NOTHING""", (
                company_id, record["name"], domain, SECTORS[record["industry"]], record["numberOfEmployees"],
                address["addressCountry"], address.get("addressCity") or "", source(record, "employeesSourceUrl", fallback),
                link(record.get("linkedinLink")) or fallback, link(record.get("linkedinLink")) or fallback,
                link(record.get("linkedinLink")), utc_now(),
            ))
            stored = conn.execute("SELECT id FROM companies WHERE domain=?", (domain,)).fetchone()
            company_id = stored["id"]
            refresh_company_qualification(conn, company_id)
            people = provider.get("/rest/people", {"limit": 200, "depth": 0, "filter": f"companyId[eq]:{record['id']}"}).get("data", {}).get("people", [])
            added = 0
            for person in people:
                title = person.get("jobTitle") or ""
                seniority, function = classify_title(title)
                if not seniority or not function:
                    rejected_titles += 1
                    continue
                if added >= contacts_per_company:
                    break
                emails = person.get("emails") or {}
                email = (emails.get("primaryEmail") or "").lower()
                if not email:
                    continue
                name = person.get("name") or {}
                phones = person.get("phones") or {}
                phone = ""
                if phones.get("primaryPhoneNumber"):
                    phone = f"{phones.get('primaryPhoneCallingCode') or ''}{phones['primaryPhoneNumber']}"
                opted_out = bool(person.get("emailOptOut"))
                conn.execute("""INSERT INTO contacts(id,company_id,full_name,first_name,last_name,title,function,seniority,role_start_date,role_source_url,email,phone,linkedin_url,tier,is_demo,status,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?) ON CONFLICT(email) DO NOTHING""", (
                    f"twenty_ct_{person['id']}", company_id, f"{name.get('firstName') or ''} {name.get('lastName') or ''}".strip(),
                    name.get("firstName") or "", name.get("lastName") or "", title, function, seniority,
                    "", "", email, phone, link(person.get("linkedinLink")), "C", "opted_out" if opted_out else "active", utc_now(),
                ))
                if opted_out:
                    conn.execute("INSERT OR IGNORE INTO suppressions(id,contact_id,email,reason,source,created_at) VALUES (?,?,?,?,?,?)", (
                        new_id("sup"), f"twenty_ct_{person['id']}", email, "twenty_email_opt_out", "Twenty read-only import", utc_now(),
                    ))
                added += 1
                contact_count += 1
    return {
        "companies": len(companies), "contacts": contact_count, "rejected_titles": rejected_titles,
        "qualified_companies": 0, "eligible_contacts": 0,
        "gaps": ["every imported contact needs a sourced role_start_date", "every imported company needs two independent verified signals"],
        "twenty_writes": 0,
    }
