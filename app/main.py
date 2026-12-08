"""20Q sales operations web application."""
from __future__ import annotations

import os
import tempfile
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import Settings
from app.db import Database, utc_now
from app.security import csrf_token, require_admin, valid_csrf
from app.seed import seed_reference
from app.services.batches import create_daily_batch, readiness_check, record_meeting
from app.services.emailing import record_event
from app.services.imports import import_companies, import_contacts, import_signals

settings = Settings.from_env()
if settings.app_env == "production" and len(settings.app_secret_key) < 32:
    import logging
    logging.getLogger("20q").warning("APP_SECRET_KEY is not configured; web administration is disabled")
db = Database(settings.database_path)
seed_reference(db)
app = FastAPI(title="Shakudo 20Q", version="1.0.0")
base = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=base / "static"), name="static")
templates = Jinja2Templates(directory=base / "templates")
IMPORTERS = {"companies": import_companies, "contacts": import_contacts, "signals": import_signals}


def render(request: Request, name: str, **context):
    context.update({"request": request, "csrf": csrf_token(settings.app_secret_key), "today": date.today().isoformat(), "live": settings.outreach_live})
    return templates.TemplateResponse(request, name, context)


def guard(request: Request):
    response = require_admin(request)
    if response:
        return response
    return None


def form_guard(request: Request, token: str):
    response = guard(request)
    if response:
        return response
    if not valid_csrf(settings.app_secret_key, token):
        return HTMLResponse("Invalid CSRF token", status_code=403)
    return None


@app.middleware("http")
async def production_auth(request: Request, call_next):
    open_paths = {"/health", "/static", "/optout"}
    if os.getenv("APP_ENV") == "production" and not any(request.url.path == p or request.url.path.startswith(p + "/") for p in open_paths):
        response = require_admin(request)
        if response:
            return response
    return await call_next(request)


@app.get("/health")
def health():
    db.fetch_one("SELECT 1")
    return {"status": "ok", "database": "reachable", "live_outreach": settings.outreach_live, "time": utc_now()}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    metrics = {
        "companies": db.fetch_one("SELECT COUNT(*) n FROM companies")["n"],
        "qualified": db.fetch_one("SELECT COUNT(*) n FROM companies WHERE qualification_status='qualified'")["n"],
        "contacts": db.fetch_one("SELECT COUNT(*) n FROM contacts")["n"],
        "sequences": db.fetch_one("SELECT COUNT(*) n FROM sequences")["n"],
        "emails": db.fetch_one("SELECT COUNT(*) n FROM email_steps")["n"],
        "calls": db.fetch_one("SELECT COUNT(*) n FROM daily_batch_items WHERE call_status='pending'")["n"],
    }
    quarter = f"{date.today().year}-01-01" if date.today().month <= 3 else f"{date.today().year}-{((date.today().month-1)//3)*3+1:02d}-01"
    metrics["meetings"] = db.fetch_one("SELECT COUNT(*) n FROM meetings WHERE status IN ('booked','held') AND scheduled_for>=?", (quarter,))["n"]
    batches = db.fetch_all("SELECT * FROM daily_batches ORDER BY delivery_date DESC LIMIT 5")
    meetings = db.fetch_all("""SELECT m.*,c.full_name,co.name company_name FROM meetings m JOIN contacts c ON c.id=m.contact_id JOIN companies co ON co.id=m.company_id ORDER BY m.scheduled_for DESC LIMIT 8""")
    jobs = db.fetch_all("SELECT * FROM job_runs ORDER BY created_at DESC LIMIT 8")
    return render(request, "dashboard.html", metrics=metrics, batches=batches, meetings=meetings, jobs=jobs, quarter=quarter)


@app.get("/calls", response_class=HTMLResponse)
def calls(request: Request, delivery: str | None = None):
    batch = db.fetch_one("SELECT * FROM daily_batches WHERE delivery_date=?", (delivery,)) if delivery else db.fetch_one("SELECT * FROM daily_batches ORDER BY delivery_date DESC LIMIT 1")
    items = []
    if batch:
        items = db.fetch_all("""SELECT bi.*,c.full_name,c.title,c.email,c.phone,c.role_start_date,c.role_source_url,c.linkedin_url,
            co.name company_name,co.domain,co.sector,co.employee_count,co.hq_country
            FROM daily_batch_items bi JOIN contacts c ON c.id=bi.contact_id JOIN companies co ON co.id=bi.company_id
            WHERE bi.batch_id=? ORDER BY co.name,c.full_name""", (batch["id"],))
    dates = db.fetch_all("SELECT id,delivery_date,contact_count,company_count,status FROM daily_batches ORDER BY delivery_date DESC")
    return render(request, "calls.html", batch=batch, items=items, dates=dates)


@app.get("/calls/{batch_id}/csv")
def call_csv(batch_id: str):
    batch = db.fetch_one("SELECT * FROM daily_batches WHERE id=?", (batch_id,))
    if not batch or not batch["csv_path"] or not Path(batch["csv_path"]).is_file():
        return JSONResponse({"error": "CSV not found"}, status_code=404)
    return FileResponse(batch["csv_path"], filename=f"20q-calls-{batch['delivery_date']}.csv")


@app.post("/calls/{batch_id}/{contact_id}")
def update_call(request: Request, batch_id: str, contact_id: str, csrf: str = Form(...), status: str = Form(...), notes: str = Form("")):
    blocked = form_guard(request, csrf)
    if blocked:
        return blocked
    if status not in {"pending", "called", "follow_up", "meeting", "not_interested"}:
        return HTMLResponse("Invalid call status", status_code=400)
    db.execute("UPDATE daily_batch_items SET call_status=?,call_notes=? WHERE batch_id=? AND contact_id=?", (status, notes, batch_id, contact_id))
    db.audit("sales", "call_updated", "daily_batch", batch_id, {"contact_id": contact_id, "status": status})
    return RedirectResponse("/calls", status_code=303)


@app.get("/companies", response_class=HTMLResponse)
def companies(request: Request):
    rows = db.fetch_all("""SELECT co.*,COUNT(DISTINCT c.id) contacts,COUNT(DISTINCT s.id) signals FROM companies co
        LEFT JOIN contacts c ON c.company_id=co.id LEFT JOIN signals s ON s.company_id=co.id
        GROUP BY co.id ORDER BY co.is_demo,co.name LIMIT 500""")
    return render(request, "companies.html", companies=rows)


@app.get("/companies/{company_id}", response_class=HTMLResponse)
def company_detail(request: Request, company_id: str):
    company = db.fetch_one("SELECT * FROM companies WHERE id=?", (company_id,))
    if not company:
        return HTMLResponse("Company not found", status_code=404)
    signals = db.fetch_all("SELECT * FROM signals WHERE company_id=? ORDER BY observed_at DESC", (company_id,))
    contacts = db.fetch_all("SELECT * FROM contacts WHERE company_id=? ORDER BY full_name", (company_id,))
    tech = db.fetch_all("SELECT * FROM tech_findings WHERE company_id=?", (company_id,))
    coverage = db.fetch_all("SELECT * FROM coverage_records WHERE company_id=? ORDER BY created_at DESC LIMIT 10", (company_id,))
    return render(request, "company_detail.html", company=company, signals=signals, contacts=contacts, tech=tech, coverage=coverage)


@app.get("/contacts", response_class=HTMLResponse)
def contacts(request: Request):
    rows = db.fetch_all("""SELECT c.*,co.name company_name,co.sector FROM contacts c JOIN companies co ON co.id=c.company_id ORDER BY co.name,c.full_name LIMIT 1000""")
    return render(request, "contacts.html", contacts=rows)


@app.get("/sequences", response_class=HTMLResponse)
def sequences(request: Request):
    rows = db.fetch_all("""SELECT s.*,c.full_name,co.name company_name,cmp.name campaign_name,
        (SELECT COUNT(*) FROM email_steps e WHERE e.sequence_id=s.id) steps,
        (SELECT COUNT(*) FROM email_steps e WHERE e.sequence_id=s.id AND e.status='sent') sent
        FROM sequences s JOIN contacts c ON c.id=s.contact_id JOIN companies co ON co.id=s.company_id JOIN campaigns cmp ON cmp.id=s.campaign_id
        ORDER BY s.started_at DESC LIMIT 500""")
    campaigns = db.fetch_all("SELECT * FROM campaigns ORDER BY created_at DESC")
    return render(request, "sequences.html", sequences=rows, campaigns=campaigns)


@app.get("/sequences/{sequence_id}", response_class=HTMLResponse)
def sequence_detail(request: Request, sequence_id: str):
    sequence = db.fetch_one("""SELECT s.*,c.full_name,c.email,c.title,co.name company_name FROM sequences s JOIN contacts c ON c.id=s.contact_id JOIN companies co ON co.id=s.company_id WHERE s.id=?""", (sequence_id,))
    if not sequence:
        return HTMLResponse("Sequence not found", status_code=404)
    steps = db.fetch_all("SELECT * FROM email_steps WHERE sequence_id=? ORDER BY step_number", (sequence_id,))
    return render(request, "sequence_detail.html", sequence=sequence, steps=steps)


@app.get("/meetings", response_class=HTMLResponse)
def meetings(request: Request):
    rows = db.fetch_all("""SELECT m.*,c.full_name,c.title,co.name company_name,co.sector FROM meetings m JOIN contacts c ON c.id=m.contact_id JOIN companies co ON co.id=m.company_id ORDER BY m.scheduled_for DESC""")
    contacts = db.fetch_all("SELECT c.id,c.full_name,co.name company_name FROM contacts c JOIN companies co ON co.id=c.company_id ORDER BY co.name,c.full_name LIMIT 1500")
    return render(request, "meetings.html", meetings=rows, contacts=contacts)


@app.post("/meetings")
def new_meeting(request: Request, csrf: str = Form(...), contact_id: str = Form(...), scheduled_for: str = Form(...), status: str = Form("booked"), source: str = Form("20Q"), notes: str = Form("")):
    blocked = form_guard(request, csrf)
    if blocked:
        return blocked
    parsed = datetime.fromisoformat(scheduled_for)
    if parsed.tzinfo is None:
        return HTMLResponse("Meeting time must include a timezone offset", status_code=400)
    record_meeting(db, contact_id, scheduled_for, status, source, notes)
    return RedirectResponse("/meetings", status_code=303)


@app.get("/linkedin", response_class=HTMLResponse)
def linkedin(request: Request):
    batches = db.fetch_all("SELECT * FROM linkedin_batches ORDER BY month DESC,kind")
    items = db.fetch_all("""SELECT li.*,lb.month,lb.kind,c.full_name,c.title,c.linkedin_url,co.name company_name FROM linkedin_items li
        JOIN linkedin_batches lb ON lb.id=li.batch_id JOIN contacts c ON c.id=li.contact_id JOIN companies co ON co.id=c.company_id ORDER BY lb.month DESC,lb.kind,co.name LIMIT 200""")
    return render(request, "linkedin.html", batches=batches, items=items)


@app.get("/readiness", response_class=HTMLResponse)
def readiness_page(request: Request, error: str | None = None):
    jobs = db.fetch_all("SELECT * FROM job_runs ORDER BY created_at DESC LIMIT 30")
    checks = [
        {"name": "Database", "status": "ready", "detail": str(db.path)},
        {"name": "Live outreach", "status": "blocked" if not settings.outreach_live else "enabled", "detail": "OUTREACH_LIVE is false by default"},
        {"name": "Gmail", "status": "ready" if os.getenv("GMAIL_ACCESS_TOKEN") else "blocked", "detail": "Requires Gmail API token and campaign approval"},
        {"name": "Clay", "status": "ready" if os.getenv("CLAY_ACCESS_TOKEN") else "blocked", "detail": "Requires OAuth, schema discovery, pilot, and credit approval"},
        {"name": "Twenty writes", "status": "enabled" if settings.twenty_live_writes else "dry_run", "detail": "Requires live flag, canary, schema, and workflow review"},
        {"name": "LinkedIn", "status": "ready" if os.getenv("LINKEDIN_ACCESS_TOKEN") else "blocked", "detail": "Official or approved partner API only"},
    ]
    return render(request, "readiness.html", checks=checks, jobs=jobs, error=error)


@app.post("/readiness/{delivery}")
def run_readiness(request: Request, delivery: str, csrf: str = Form(...), demo: str = Form("")):
    blocked = form_guard(request, csrf)
    if blocked:
        return blocked
    report = readiness_check(db, date.fromisoformat(delivery), include_demo=demo == "1")
    return render(request, "readiness_result.html", report=report)


@app.post("/batches/{delivery}")
def run_batch(request: Request, delivery: str, csrf: str = Form(...), demo: str = Form("")):
    blocked = form_guard(request, csrf)
    if blocked:
        return blocked
    create_daily_batch(db, settings, date.fromisoformat(delivery), include_demo=demo == "1")
    return RedirectResponse(f"/calls?delivery={delivery}", status_code=303)


@app.get("/imports", response_class=HTMLResponse)
def imports_page(request: Request):
    return render(request, "imports.html")


@app.post("/imports/{kind}")
async def import_csv(request: Request, kind: str, csrf: str = Form(...), file: UploadFile = File(...), demo: str = Form("")):  # noqa: B008 - FastAPI injection API
    blocked = form_guard(request, csrf)
    if blocked:
        return blocked
    if kind not in IMPORTERS:
        return HTMLResponse("Unknown import type", status_code=400)
    if not file.filename.lower().endswith(".csv"):
        return HTMLResponse("CSV file required", status_code=400)
    content = await file.read(12_000_001)
    if len(content) > 12_000_000:
        return HTMLResponse("CSV exceeds 12 MB", status_code=413)
    with tempfile.NamedTemporaryFile(suffix=".csv") as handle:
        handle.write(content)
        handle.flush()
        count = IMPORTERS[kind](db, handle.name, is_demo=demo == "1") if kind != "signals" else IMPORTERS[kind](db, handle.name)
    db.audit("sales", "csv_imported", kind, file.filename, {"rows": count, "demo": demo == "1"})
    return RedirectResponse(f"/{kind}", status_code=303)


@app.get("/optout/{contact_id}", response_class=HTMLResponse)
def optout_page(request: Request, contact_id: str):
    contact = db.fetch_one("SELECT id,email FROM contacts WHERE id=?", (contact_id,))
    if not contact:
        return HTMLResponse("Contact not found", status_code=404)
    return render(request, "optout.html", contact=contact)


@app.post("/optout/{contact_id}")
def optout(request: Request, contact_id: str, csrf: str = Form(...)):
    if not valid_csrf(settings.app_secret_key, csrf):
        return HTMLResponse("Invalid CSRF token", status_code=403)
    record_event(db, contact_id, "opt_out", payload={"source": "web"})
    return render(request, "optout_confirmed.html")
