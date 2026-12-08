from datetime import date, datetime, timezone

import pytest

from app.config import Settings
from app.db import utc_now
from app.services.emailing import (
    build_step,
    record_event,
    subject_words,
    threading_headers,
    validate_email,
    word_count,
)
from app.services.schedule import (
    is_business_day,
    meeting_cta,
    sequence_schedule,
    within_send_window,
)


def test_us_canada_holidays_and_weekends():
    assert not is_business_day(date(2027, 1, 1))
    assert not is_business_day(date(2027, 7, 1))
    assert not is_business_day(date(2027, 7, 5))
    assert not is_business_day(date(2027, 10, 11))
    assert not is_business_day(date(2027, 11, 25))
    assert not is_business_day(date(2027, 1, 2))
    assert is_business_day(date(2027, 1, 4))


def test_sequence_has_two_distinct_days_and_times_each_week():
    slots = sequence_schedule(date(2027, 1, 4), "contact-1")
    assert len(slots) == 6
    for week in range(3):
        pair = slots[week * 2:week * 2 + 2]
        assert len({s.date() for s in pair}) == 2
        assert len({s.time() for s in pair}) == 2
        assert all(is_business_day(s.date()) for s in pair)
        assert all(within_send_window(s) for s in pair)


def test_meeting_cta_send_day_rules():
    monday = datetime(2027, 1, 4, 10, tzinfo=timezone.utc)
    wednesday = datetime(2027, 1, 6, 10, tzinfo=timezone.utc)
    assert "Thursday or Friday after 11" in meeting_cta(monday)
    assert "next week" in meeting_cta(wednesday)


def test_all_six_emails_validate(db, qualified):
    company_id, contact_id = qualified
    settings = Settings.from_env()
    with db.connect() as conn:
        contact = conn.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
        company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        for step, slot in enumerate(sequence_schedule(date(2027, 1, 4), contact_id), 1):
            email = build_step(conn, "seq_test", step, contact, company, slot, settings)
            validate_email(email["subject"], email["body_text"], email["body_html"])
            assert subject_words(email["subject"]) <= 5
            assert 25 <= word_count(email["body_text"]) <= 100
            assert "Would" in email["body_text"]
            assert "https://" in email["body_text"]


def test_invalid_email_fails_loudly():
    with pytest.raises(ValueError):
        validate_email("Too many words in this subject", "short", "<html></html>")
    with pytest.raises(ValueError):
        validate_email("Valid subject", "This body has an em dash — and is too short", "<html></html>")


def test_threading_headers_use_all_prior_rfc_ids():
    rows = [{"provider_message_id": "<one@example.com>"}, {"provider_message_id": "<two@example.com>"}]
    reply, references = threading_headers(rows)
    assert reply == "<two@example.com>"
    assert references == "<one@example.com> <two@example.com>"


def test_reply_and_optout_stop_remaining_steps(db, qualified):
    _, contact_id = qualified
    with db.connect() as conn:
        conn.execute("INSERT INTO campaigns(id,name,start_date,status,created_at) VALUES ('cmp','Test','2027-01-04','review',?)", (utc_now(),))
        conn.execute("""INSERT INTO sequences(id,campaign_id,contact_id,company_id,root_subject,status,started_at,created_at)
            SELECT 'seq','cmp',id,company_id,'Subject','active',?,? FROM contacts WHERE id=?""", (utc_now(), utc_now(), contact_id))
        for step in (1, 2):
            conn.execute("""INSERT INTO email_steps(id,sequence_id,step_number,subject,body_text,body_html,scheduled_for,status)
                VALUES (?,?,?,?,?,?,?,'approved')""", (f"email_{step}", "seq", step, "Subject", "Body", "<html></html>", "2027-01-04T14:00:00+00:00"))
    record_event(db, contact_id, "reply")
    record_event(db, contact_id, "opt_out")
    steps = db.fetch_all("SELECT status FROM email_steps WHERE sequence_id='seq'")
    assert {s["status"] for s in steps} == {"stopped"}
    assert db.fetch_one("SELECT reason FROM suppressions WHERE contact_id=?", (contact_id,))["reason"] == "opt_out"


def test_friday_sequence_moves_to_next_full_week():
    slots = sequence_schedule(date(2027, 1, 8), "friday-contact")
    assert len(slots) == 6
    assert slots[0].date() >= date(2027, 1, 11)
    for week in range(3):
        pair = sorted(slots, key=lambda item: item.isocalendar().week)[week * 2:(week * 2) + 2]
        assert len({item.date() for item in pair}) == 2
        assert len({item.time() for item in pair}) == 2
