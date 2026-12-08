"""Single-process idempotent scheduler. Run with: python -m app.worker"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from datetime import time as dt_time

from app.config import Settings
from app.db import Database, new_id, utc_now
from app.providers.twenty import TwentyProvider
from app.services.batches import (
    create_daily_batch,
    create_linkedin_batches,
    publish_daily_batch,
    readiness_check,
)
from app.services.dispatch import send_due_steps
from app.services.schedule import (
    ET,
    is_business_day,
    next_business_day,
)


def record_job(db: Database, name: str, slot: str, status: str, details: dict) -> None:
    db.execute("INSERT OR REPLACE INTO job_runs(id,job_name,scheduled_for,status,details_json,created_at) VALUES (?,?,?,?,?,?)", (new_id("job"), name, slot, status, json.dumps(details), utc_now()))


def already_ran(db: Database, name: str, slot: str) -> bool:
    return bool(db.fetch_one("SELECT 1 FROM job_runs WHERE job_name=? AND scheduled_for=? AND status IN ('ready','completed')", (name, slot)))


def run_once(db: Database, settings: Settings, now: datetime | None = None) -> None:
    now = (now or datetime.now(ET)).astimezone(ET)
    today = now.date()
    if not is_business_day(today):
        return
    if now.time() >= dt_time(21, 0):
        delivery = next_business_day(today)
        slot = delivery.isoformat()
        if not already_ran(db, "daily_readiness", slot):
            report = readiness_check(db, delivery)
            if not report["ready"]:
                raise RuntimeError(f"21:00 readiness failed for {delivery}: {report['gaps']}")
    if dt_time(0, 30) <= now.time() < dt_time(6, 0):
        slot = today.isoformat()
        if not already_ran(db, "overnight_csv", slot):
            batch_id = create_daily_batch(db, settings, today)
            record_job(db, "overnight_csv", slot, "completed", {"batch_id": batch_id})
    if now.time() >= dt_time(6, 0):
        slot = today.isoformat()
        if not already_ran(db, "daily_delivery", slot):
            batch_id = create_daily_batch(db, settings, today)
            delivery = publish_daily_batch(db, TwentyProvider(settings.twenty_base_url, live=settings.twenty_live_writes), batch_id)
            record_job(db, "daily_delivery", slot, "completed", {"batch_id": batch_id, "twenty": delivery})
    first_business = today == next_business_day(today.replace(day=1) - timedelta(days=1))
    if first_business and now.time() >= dt_time(9, 0):
        slot = today.strftime("%Y-%m")
        if not already_ran(db, "monthly_linkedin", slot):
            ids = create_linkedin_batches(db, slot, today)
            record_job(db, "monthly_linkedin", slot, "completed", {"batches": ids, "external_action": "blocked_until_official_api"})
    if dt_time(8, 0) <= now.time() <= dt_time(20, 0):
        result = send_due_steps(db, settings, now)
        if result["failed"]:
            raise RuntimeError(f"email dispatch failures: {result}")


def main() -> None:
    settings = Settings.from_env()
    db = Database(settings.database_path)
    while True:
        run_once(db, settings)
        time.sleep(60)


if __name__ == "__main__":
    main()
