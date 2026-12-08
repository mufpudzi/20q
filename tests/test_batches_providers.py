import csv
from datetime import date

import pytest

from app.config import Settings
from app.providers.clay import ClayMCPProvider
from app.providers.gmail import GmailProvider
from app.providers.linkedin import OfficialLinkedInProvider
from app.providers.outbox import OutboxProvider
from app.providers.twenty import TwentyProvider
from app.seed import seed_demo
from app.services.batches import (
    create_daily_batch,
    create_linkedin_batches,
    readiness_check,
)


def test_daily_readiness_and_csv_evidence(db, tmp_path):
    seed_demo(db, companies=20)
    settings = Settings.from_env()
    object.__setattr__(settings, "export_dir", tmp_path)
    report = readiness_check(db, date(2027, 1, 4), include_demo=True)
    assert report["ready"] and report["contact_count"] == 100 and report["company_count"] == 20
    batch_id = create_daily_batch(db, settings, date(2027, 1, 4), include_demo=True)
    batch = db.fetch_one("SELECT * FROM daily_batches WHERE id=?", (batch_id,))
    with open(batch["csv_path"], encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 100
    required = {"company", "contact", "challenge", "primary_signal_url", "role_source_url", "shakudo_solution", "solution_url"}
    assert required.issubset(rows[0])
    assert all(row["demo"] == "true" for row in rows)


def test_unready_daily_list_fails_loudly(db):
    with pytest.raises(ValueError, match="daily list is not ready"):
        create_daily_batch(db, Settings.from_env(), date(2027, 1, 4))


def test_daily_list_skips_non_business_day(db):
    with pytest.raises(ValueError, match="not a business day"):
        readiness_check(db, date(2027, 1, 2), include_demo=True)


def test_linkedin_sets_are_50_plus_50_and_disjoint(db):
    seed_demo(db, companies=20)
    connection, inmail = create_linkedin_batches(db, "2027-01", date(2027, 1, 4), include_demo=True)
    c = db.fetch_all("SELECT contact_id FROM linkedin_items WHERE batch_id=?", (connection,))
    i = db.fetch_all("SELECT contact_id FROM linkedin_items WHERE batch_id=?", (inmail,))
    assert len(c) == len(i) == 50
    assert {r["contact_id"] for r in c}.isdisjoint({r["contact_id"] for r in i})


def test_missing_provider_credentials_fail_loudly(monkeypatch):
    for name in ("GMAIL_ACCESS_TOKEN", "TWENTY_CRM_TOKEN", "CLAY_MCP_URL", "CLAY_ACCESS_TOKEN", "LINKEDIN_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError): GmailProvider()
    with pytest.raises(RuntimeError): TwentyProvider("http://localhost")
    with pytest.raises(RuntimeError): ClayMCPProvider()
    with pytest.raises(RuntimeError): OfficialLinkedInProvider()


def test_outbox_cannot_run_in_live_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("OUTREACH_LIVE", "true")
    with pytest.raises(RuntimeError, match="cannot be used"):
        OutboxProvider(tmp_path).send(to="a@example.com", sender="Jack <jack@example.com>", subject="Test", html="<p>Test</p>")


def test_twenty_defaults_to_dry_run(monkeypatch):
    monkeypatch.setenv("TWENTY_CRM_TOKEN", "not-a-real-token")
    provider = TwentyProvider("http://localhost", live=False)
    result = provider.create_call_list("2027-01-04", ["person-1"])
    assert result["status"] == "dry_run"
    assert result["plan"]["members"][0]["personId"] == "person-1"
