# 20Q operating runbook

## Daily schedule

All sales times use America/New_York.

| Time | Action | Failure behavior |
|---|---|---|
| 21:00 prior business day | Check 100 eligible contacts from at least 20 companies | Job fails and lists exact gaps |
| 00:30-06:00 | Build evidence-linked CSV | No unqualified filler |
| 06:00 | Publish dashboard and create Twenty list plan | Live write needs canary approval |
| 08:00-20:00 | Send due approved steps | One step per contact per day |
| First business day 09:00 | Prepare 50 connection and 50 separate InMail items | External action waits for approved API |

The worker skips Saturdays, Sundays, US federal holidays, and Canadian federal holidays, including observed days.

## Daily call workflow

1. Open `/calls`.
2. Select the delivery date.
3. Review the company, contact, role tenure evidence, and signal quote.
4. Open the company and solution links before calling.
5. Call the business phone.
6. Save the call outcome and notes.
7. Open `/meetings` to record a booked meeting with a timezone offset.
8. Review quarterly progress on `/`.

The CSV contains the same company, contact, challenge, evidence, and solution fields. Spreadsheet formula prefixes are escaped.

## Import order

1. Companies CSV.
2. Contacts CSV with sourced role start dates.
3. Signals CSV with direct source URLs and exact quotes.

Templates are in `data/import-templates`. A contact without 183 days of verified tenure is not eligible. A company without two independent verified source types is not qualified.

## Research review

Every research pass writes a coverage record. `insufficient` means the account cannot support a first-line claim from the missing source class. Review pending signals before marking them verified. Never use a search-results URL as evidence.

## Outreach review

Review all six steps in `/sequences` before campaign approval. The application enforces:

- Subject up to five words.
- Main body from 25 to 100 words.
- No em dash.
- Verified customer KPI and source link.
- Sector and role use case.
- CTA and send-day meeting rule.
- Signature, website, and opt-out links.
- Two emails per week on different days and times for three weeks.
- Threaded follow-ups using RFC message IDs.

Replies, opt-outs, hard bounces, complaints, and manual stops cancel remaining steps.

## Twenty canary

Before any live list write:

1. Read `/rest/metadata/objects` and `/rest/workflows`.
2. Confirm the token can read and create message lists and members.
3. Review company auto-creation, owner assignment, and use-case workflows.
4. Run the dry-run plan.
5. Create one list and one member.
6. Read the member back and verify list and person IDs.
7. Check workflow side effects before the remaining 99 members.

Do not write directly to the Twenty database. Do not overwrite non-empty fields.

## Meeting sync

Meetings are authoritative in 20Q during the pilot. Twenty produces a dry-run opportunity plan. Calendar event title, time, location, and conference link are calendar-synced fields. Do not assume direct calendar writes. Approve Google Calendar sync and a Twenty opportunity relation canary before enabling live meeting sync.

## Launch checklist

- Clay OAuth and one paid pilot approved.
- Role start dates verified for the first 100 contacts.
- Two independent verified signals for each of the first 20 companies.
- Daily readiness passes.
- Twenty list canary passes with no harmful workflow backlog.
- Gmail sender is `jackm@shakudo.io` and token is approved.
- US and Canadian outreach compliance is approved by the sales owner.
- Customer proof and sector use cases are reviewed. Every campaign sector needs verified same-sector customer proof.
- Campaign approval names the human approver.
- `OUTREACH_LIVE=true` is set only after all checks pass.

## Current blockers

- No Clay OAuth credential is configured.
- Twenty has no role start dates for imported contacts.
- The first live evidence pilot found no verified signals.
- No approved LinkedIn action API is configured.
- No Git remote or Shakudo deployment tool is available in this environment.
- Live Twenty meeting sync needs a verified canary and calendar decision.
- Financial Services, Utilities, Entertainment Providers, Oil, Gas, and Mining, and Real Estate and Rental need verified same-sector customer proof before live campaign approval.
