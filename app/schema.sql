PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT NOT NULL UNIQUE,
    sector TEXT NOT NULL,
    employee_count INTEGER NOT NULL,
    hq_country TEXT NOT NULL,
    hq_city TEXT,
    employee_source_url TEXT NOT NULL,
    sector_source_url TEXT NOT NULL,
    hq_source_url TEXT NOT NULL,
    linkedin_url TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    qualification_status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id),
    full_name TEXT NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    title TEXT NOT NULL,
    function TEXT NOT NULL,
    seniority TEXT NOT NULL,
    role_start_date TEXT NOT NULL,
    role_source_url TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    linkedin_url TEXT,
    tier TEXT NOT NULL DEFAULT 'C',
    is_demo INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company_id);

CREATE TABLE IF NOT EXISTS signals (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id),
    challenge_id INTEGER NOT NULL,
    challenge_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_url TEXT NOT NULL,
    quote TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    published_at TEXT,
    strength TEXT NOT NULL DEFAULT 'M',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_signals_company ON signals(company_id, status);

CREATE TABLE IF NOT EXISTS tech_findings (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id),
    technology TEXT NOT NULL,
    category TEXT NOT NULL,
    source_url TEXT NOT NULL,
    confidence REAL NOT NULL,
    first_line_safe INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proofs (
    id TEXT PRIMARY KEY,
    customer TEXT NOT NULL,
    sector TEXT NOT NULL,
    kpi TEXT NOT NULL,
    quote TEXT NOT NULL,
    source_url TEXT NOT NULL,
    use_case TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS solutions (
    id TEXT PRIMARY KEY,
    challenge_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    url TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaigns (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    start_date TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaign_members (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    company_id TEXT NOT NULL REFERENCES companies(id),
    status TEXT NOT NULL DEFAULT 'selected',
    created_at TEXT NOT NULL,
    PRIMARY KEY (campaign_id, contact_id)
);
CREATE INDEX IF NOT EXISTS idx_members_company ON campaign_members(campaign_id, company_id);

CREATE TABLE IF NOT EXISTS sequences (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    company_id TEXT NOT NULL REFERENCES companies(id),
    root_subject TEXT NOT NULL,
    provider_thread_id TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    started_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (campaign_id, contact_id)
);
CREATE INDEX IF NOT EXISTS idx_sequences_contact ON sequences(contact_id, started_at);
CREATE INDEX IF NOT EXISTS idx_sequences_company ON sequences(company_id, started_at);

CREATE TABLE IF NOT EXISTS email_steps (
    id TEXT PRIMARY KEY,
    sequence_id TEXT NOT NULL REFERENCES sequences(id),
    step_number INTEGER NOT NULL,
    subject TEXT NOT NULL,
    body_text TEXT NOT NULL,
    body_html TEXT NOT NULL,
    scheduled_for TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    provider_message_id TEXT,
    in_reply_to TEXT,
    references_header TEXT,
    sent_at TEXT,
    error TEXT,
    UNIQUE (sequence_id, step_number)
);
CREATE INDEX IF NOT EXISTS idx_steps_due ON email_steps(status, scheduled_for);

CREATE TABLE IF NOT EXISTS suppressions (
    id TEXT PRIMARY KEY,
    contact_id TEXT REFERENCES contacts(id),
    email TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    source TEXT NOT NULL,
    reengage_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_batches (
    id TEXT PRIMARY KEY,
    delivery_date TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    contact_count INTEGER NOT NULL DEFAULT 0,
    company_count INTEGER NOT NULL DEFAULT 0,
    csv_path TEXT,
    twenty_list_id TEXT,
    readiness_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_batch_items (
    batch_id TEXT NOT NULL REFERENCES daily_batches(id),
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    company_id TEXT NOT NULL REFERENCES companies(id),
    challenge_summary TEXT NOT NULL,
    solution_summary TEXT NOT NULL,
    call_status TEXT NOT NULL DEFAULT 'pending',
    call_notes TEXT,
    PRIMARY KEY (batch_id, contact_id)
);

CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY,
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    company_id TEXT NOT NULL REFERENCES companies(id),
    sequence_id TEXT REFERENCES sequences(id),
    scheduled_for TEXT NOT NULL,
    status TEXT NOT NULL,
    source TEXT NOT NULL,
    notes TEXT,
    twenty_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS linkedin_batches (
    id TEXT PRIMARY KEY,
    month TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (month, kind)
);

CREATE TABLE IF NOT EXISTS linkedin_items (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES linkedin_batches(id),
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared',
    external_id TEXT,
    error TEXT,
    UNIQUE (batch_id, contact_id)
);

CREATE TABLE IF NOT EXISTS job_runs (
    id TEXT PRIMARY KEY,
    job_name TEXT NOT NULL,
    scheduled_for TEXT NOT NULL,
    status TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (job_name, scheduled_for)
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    object_type TEXT NOT NULL,
    object_id TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    approved_at TEXT NOT NULL,
    notes TEXT,
    UNIQUE (object_type, object_id)
);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    contact_id TEXT REFERENCES contacts(id),
    email_step_id TEXT REFERENCES email_steps(id),
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_contact ON events(contact_id, event_type);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    object_type TEXT NOT NULL,
    object_id TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS coverage_records (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id),
    attempted INTEGER NOT NULL,
    succeeded INTEGER NOT NULL,
    blocked INTEGER NOT NULL,
    signals_found INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_coverage_company ON coverage_records(company_id, created_at);
