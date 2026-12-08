"""Due email dispatch with approval, demo, stop-event, and provider gates."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.config import Settings
from app.db import Database
from app.providers.gmail import GmailProvider
from app.providers.outbox import OutboxProvider
from app.services.emailing import threading_headers
from app.services.rules import as_datetime
from app.services.schedule import ET, within_send_window


def send_due_steps(db: Database, settings: Settings, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    if not within_send_window(now):
        return {"sent": 0, "skipped_outside_window": 1, "failed": 0}
    provider = GmailProvider() if settings.outreach_live else OutboxProvider(Path(settings.export_dir) / "outbox")
    sent = failed = 0
    with db.connect() as conn:
        candidates = conn.execute("""SELECT e.*,s.contact_id,s.campaign_id,s.provider_thread_id,c.email,c.is_demo
            FROM email_steps e JOIN sequences s ON s.id=e.sequence_id JOIN contacts c ON c.id=s.contact_id
            WHERE e.status='approved' ORDER BY e.scheduled_for""").fetchall()
        due = [step for step in candidates if as_datetime(step["scheduled_for"]) <= as_datetime(now)][:100]
        dispatched_sequences = set()
        for step in due:
            if step["sequence_id"] in dispatched_sequences:
                continue
            try:
                last_sent = conn.execute("""SELECT sent_at FROM email_steps WHERE sequence_id=? AND status='sent'
                    ORDER BY step_number DESC LIMIT 1""", (step["sequence_id"],)).fetchone()
                if last_sent and last_sent["sent_at"] and as_datetime(last_sent["sent_at"]).astimezone(ET).date() >= as_datetime(now).astimezone(ET).date():
                    continue
                if step["is_demo"]:
                    raise RuntimeError("demo contact cannot be dispatched")
                if not conn.execute("SELECT 1 FROM suppressions WHERE email=?", (step["email"].lower(),)).fetchone():
                    pass
                else:
                    raise RuntimeError("contact is suppressed")
                if conn.execute("SELECT 1 FROM events WHERE contact_id=? AND event_type IN ('reply','opt_out','hard_bounce','complaint','manual_stop')", (step["contact_id"],)).fetchone():
                    raise RuntimeError("contact has a stop event")
                if settings.outreach_live and not conn.execute("SELECT 1 FROM approvals WHERE object_type='campaign' AND object_id=?", (step["campaign_id"],)).fetchone():
                    raise RuntimeError("live campaign approval is missing")
                previous = conn.execute("SELECT provider_message_id FROM email_steps WHERE sequence_id=? AND step_number<? AND status='sent' ORDER BY step_number", (step["sequence_id"], step["step_number"])).fetchall()
                in_reply_to, references = threading_headers(previous)
                if step["step_number"] > 1 and not in_reply_to:
                    raise RuntimeError("previous provider message ID is required for threading")
                result = provider.send(to=step["email"], sender=f"{settings.sender_name} <{settings.sender_email}>", subject=step["subject"], html=step["body_html"], in_reply_to=in_reply_to, references=references, thread_id=step["provider_thread_id"] or "")
                with db.transaction() as tx:
                    tx.execute("UPDATE email_steps SET status='sent',provider_message_id=?,in_reply_to=?,references_header=?,sent_at=? WHERE id=?", (result["provider_message_id"], in_reply_to, references, now.isoformat(), step["id"]))
                    tx.execute("UPDATE sequences SET provider_thread_id=COALESCE(provider_thread_id,?),status='active' WHERE id=?", (result["provider_thread_id"], step["sequence_id"]))
                sent += 1
                dispatched_sequences.add(step["sequence_id"])
            except Exception as exc:  # noqa: BLE001 - isolate and record each provider failure
                with db.transaction() as tx:
                    tx.execute("UPDATE email_steps SET status='failed',error=? WHERE id=?", (str(exc)[:1000], step["id"]))
                failed += 1
    return {"sent": sent, "failed": failed, "skipped_outside_window": 0}
