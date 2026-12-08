# Shakudo 20Q

20Q is an evidence-led sales operations application for Shakudo. It researches enterprise AI deployment challenges, verifies technology leaders, prepares six-step threaded outreach, creates daily call lists, manages LinkedIn work queues, and tracks meetings toward a 20-per-quarter goal.

## Current status

- Full local web application and SQLite schema.
- Confirmed volume: 100 new contacts per business day, 1,500 contacts and at least 300 companies per campaign.
- Full isolated demo: 300 companies, 1,500 contacts, 9,000 drafts, 100 daily calls, and 50 plus 50 LinkedIn items.
- Read-only Twenty pilot: 20 companies and 7 matching contacts. Zero are eligible until role tenure and company signals are verified.
- No live email, LinkedIn action, paid Clay call, or Twenty write has run.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
export $(grep -v '^#' .env | xargs)
./run.sh
```

Open `http://localhost:8787`. Health is at `/health`.

Run the worker in a second process:

```bash
export PYTHONPATH=.
.venv/bin/python -m app.worker
```

The worker is intentionally single-process. It uses database idempotency keys. Do not run two workers against one database.

## Demo

```bash
export DATABASE_PATH=data/demo.db
export EXPORT_DIR=exports/demo
.venv/bin/python -m app.seed --demo --companies 300 --campaign --database data/demo.db
./run.sh
```

Demo records use reserved `.example` domains. They are excluded from live selection and cannot be approved for outreach.

## Tests

```bash
export PYTHONPATH=.
.venv/bin/pytest
```

The suite covers ICP evidence, tenure, volume caps, 90-day suppression, US and Canadian holidays, six-step schedules, email validation, threading, stop events, full campaign creation, outbox dispatch, Twenty dry runs, web forms, and worker behavior.

## Live discovery

Twenty import is read-only:

```bash
export DATABASE_PATH=data/live.db
export TWENTY_CRM_TOKEN=...
.venv/bin/python -m app.seed --database data/live.db
.venv/bin/python - <<'PY'
from app.config import Settings
from app.db import Database
from app.providers.twenty import TwentyProvider
from app.services.twenty_import import import_candidates
s = Settings.from_env()
print(import_candidates(Database(s.database_path), TwentyProvider(s.twenty_base_url), 20, 5))
PY
```

Imported contacts remain ineligible until a sourced `role_start_date` is supplied. Companies remain unqualified until two independent verified signal types exist.

Public research requires `TAVILY_API_KEY`. Search results are discovery hints only. Evidence comes from direct source fetches. LinkedIn, SEC browser fetches, and search-aggregator evidence are blocked.

## Live launch gates

Live email requires both:

1. A recorded campaign approval by a named human.
2. `OUTREACH_LIVE=true` and a valid Gmail API token.

Twenty writes require `TWENTY_LIVE_WRITES=true`, schema and workflow review, a dry run, and a one-record canary with read-back verification. Meeting writes remain blocked until the opportunity relation canary is verified. Calendar event fields are calendar-synced.

Clay paid work requires OAuth, live tool discovery, one pilot, saved task checkpoints, and credit approval. LinkedIn requires an approved official or partner API. There is no browser automation or scraping path.

See `docs/RUNBOOK.md` for daily operations and `docs/BUILD_PROMPT.md` for the full specification.
