# Build prompt: Shakudo 20Q

## Mission

Build a production-ready web application named **20Q** for Shakudo's sales team. It must find evidence-based enterprise AI challenges, select technology leaders, prepare compliant outreach, create daily call work, and attribute meetings. The target is **20 booked meetings per quarter**. Treat this as a measured goal, not a guaranteed result.

## Confirmed volume

- Add 100 new contacts per business day during a three-week campaign.
- Use 15 business days per campaign before holiday adjustments.
- Add 1,500 unique contacts from at least 300 companies per campaign.
- Select at most five contacts per company per campaign.
- Send six emails per contact, two per week on different days and at different times.
- Schedule at most 9,000 emails before replies, opt-outs, bounces, or manual stops.
- Allow a contact into a new sequence only once in a rolling 90-day period.
- Allow a company into a new campaign only once in a rolling 90-day period. Allow five contacts from that company in the same campaign.
- Stop all remaining steps on reply, opt-out, hard bounce, complaint, or manual stop.

## ICP

Require sourced evidence for every condition:

- US headquarters.
- 500 to 10,000 employees from LinkedIn or Sales Navigator data supplied through an approved import or API.
- Sector is Financial Services, Hospitals and Health Care, Utilities, Transportation and Logistics, Manufacturing, Entertainment Providers, Retail, Oil Gas and Mining, or Real Estate and Rental.

Store source URL, source system, observed date, and confidence for headquarters, size, and sector.

## Challenge and signals

Find observable signals that the company builds or deploys enterprise web applications with AI coding models or agents such as Claude Code, Codex, Copilot-style agents, or similar tools.

Target these pains:

- AI-built applications lack a consistent path to production.
- AI workflows span separate tools, teams, clouds, or environments.
- Leaders need one central plane to deploy and review AI workflows.
- Agents lack shared context and create silos.
- Security teams need vulnerability scanning and review before deployment.
- Leaders need audit trails, access controls, model choice, cost controls, or human approval.

Map signals to the enterprise-ai-trigger-sourcebook. Useful challenges include productionization, deployment complexity, tool sprawl, inter-agent coordination, oversight, governance, and application security.

Evidence rules:

1. Every signal needs a direct source URL. Search-result URLs are not evidence.
2. Save an exact quote found in the fetched source bytes.
3. Save source type, publication date when known, observation date, and verification status.
4. Require two independent verified signals from different source types before qualification.
5. Generic industry trends and sector-only inferences do not qualify.
6. Never invent metrics, quotes, technologies, signals, or personal evidence.
7. Mark conflicts as contradicted and require human review.
8. Log sources attempted, succeeded, blocked, empty, and failed for each company.
9. Never bypass a WAF, bot check, login wall, or access control.
10. Never scrape LinkedIn.
11. Do not lead with Shadow AI, Model Governance and Risk, or Lack of Governance and Visibility.
12. Label uncalibrated scoring weights as estimates.

Useful sources include company engineering blogs, product news, job posts, filings, earnings calls, conference talks, trusted news, public repositories, trust centers, and first-party CRM notes or call transcripts.

## Contacts

Select at most five contacts per company. Require:

- C-suite, VP, Head, or Director seniority.
- IT, Data, AI, Transformation, Enablement, Center of Excellence, Applications, Security, or Software Engineering function.
- At least 183 days in the current role.
- A sourced current title and role start date.
- A verified business email before sending.
- A business phone when available for calling.

Rank by personal evidence, relevant function, seniority, company signal strength, and ownership. Use tiers A for direct personal evidence, B for second-degree evidence, and C for title and company evidence only. Never claim a C-tier contact personally experiences the challenge.

## Data model

Persist companies, contacts, role history, signals, evidence verification, technology findings, source coverage, Shakudo proof, campaigns, members, sequences, email steps, thread IDs, delivery events, suppressions, daily call batches, call outcomes, LinkedIn batches, meetings, attribution, integration runs, approvals, job runs, and audit events.

Use stable natural keys, uniqueness rules, raw provider IDs, idempotent jobs, and resumable runs.

## Clay

Use Clay for enrichment through explicit API, MCP, and CSV adapters.

- Discover the live schema before paid work.
- Run one pilot before a batch.
- Save task IDs before polling.
- Never resubmit paid work because local polling or parsing failed.
- Preserve original provider values and write enrichment separately.
- Stop on authentication, schema, credit, or malformed-response errors.
- Never pay twice for the same lookup.

Twenty can supply existing records, but an existing record is not proof of ICP fit or role tenure.

## Twenty CRM

Use Twenty for daily call lists and meeting synchronization.

- Discover live schema before writes.
- Default to dry run and require explicit approval for live writes.
- Use additive-only writes and never overwrite non-empty fields without separate approval.
- Write one canary, read it back, and inspect side effects before a batch.
- Keep an idempotency ledger.
- Check active workflows before importing people or changing emails.
- Report workflow backlog and storage risks for 1,500 contacts.
- Never write directly to the Twenty database.

Use Twenty message lists for the first daily call-list implementation. The current token cannot read tasks. Store meetings locally until Google Calendar and Twenty synchronization are approved and verified.

Each call item must show company, contact, title, phone, challenge, evidence links, use case, and Shakudo solution.

## Email

Each of the six emails must:

- Have 25 to 100 words in the main body, excluding signature and legal footer.
- Have a subject of at most five words that names the evidenced challenge.
- Contain no em dash.
- Use short, spaced paragraphs.
- Personalize contact, company, role, sector, signal, and challenge.
- Include a visible hyperlink.
- Use verified customer proof and KPIs only.
- Include a role-relevant and sector-relevant use case.
- Ask to learn how Shakudo solves the problem for a similar customer.
- Suggest Thursday or Friday after 11:00 Eastern when sent Monday or Tuesday, with alternatives.
- Offer next-week availability when sent Wednesday through Friday.
- Include the approved sender signature and https://www.shakudo.io/.
- Include an opt-out link and sender details.

Thread all five follow-ups under the first email. Preserve provider thread ID and set In-Reply-To and References. Prefix Re: only after the first email.

Use deterministic varied business days and times from 08:00 to 20:00 America/New_York. Record the scheduling reason. Optimize from reliable replies and meetings, not unreliable open tracking.

Require both a recorded human batch approval and OUTREACH_LIVE=true. Without both, write only to the local outbox. Never switch sender or provider silently.

## Business-day jobs

Skip weekends, US federal holidays, Canadian federal holidays, and observed holidays.

- 21:00 on the prior business day: prove the next list can contain 100 eligible contacts from at least 20 companies with all required fields.
- 00:00 to 06:00: build the daily CSV.
- 06:00: publish the CSV, create the Twenty list, and update the dashboard.
- Check approved due email steps at short intervals during allowed hours.
- Monthly: prepare 50 connection requests and a separate 50 InMail requests.

A failed readiness check must show exact gaps. Never fill a list with unqualified records.

## LinkedIn

Prepare two disjoint monthly sets:

- 50 strongest-signal contacts for connection requests with role and signal personalization.
- A separate 50 for InMail asking whether they build AI enterprise web applications and how they deploy them.

Use only a supplied official LinkedIn or approved partner API. Never automate a browser. Without a supported API, prepare queues and mark external action blocked.

## Dashboard and analytics

Provide linked pages for the executive funnel, daily calls, companies, signals, tech stacks, contacts, tenure, suppressions, sequences, threads, replies, meetings, LinkedIn queues, readiness, approvals, and errors.

Track companies researched and qualified, contacts verified and sequenced, calls, emails by state, replies, opt-outs, meetings booked and held, and conversion by sector, challenge, signal, tier, and campaign. Show progress toward 20 booked meetings per quarter. Prefer replies, calls, and meetings over open rates.

## Security and compliance

Keep secrets in environment variables or a secret manager. Never log tokens. Protect state-changing routes with authentication and CSRF protection in production. Validate CSVs and URLs. Parameterize queries. Escape HTML. Rate-limit providers and honor retries. Keep audit logs. Require sales-owner confirmation of applicable US and Canadian outreach compliance before live sending.

## Delivery

Use a small maintainable architecture: Python, FastAPI, Jinja, SQLite, server-rendered HTML, separate provider adapters, and one scheduler with database idempotency locks.

Deliver source code, schema, this prompt, .env.example, CSV templates, local outbox, tests, clearly marked demo data excluded from live sending, runbook, health endpoint, and deployment configuration when platform access exists.

## Acceptance tests

Prove these behaviors:

1. Two independent verified signal types are required.
2. Size, HQ, and sector rules reject poor fit.
3. Less than 183 days in role is rejected.
4. Five contacts per company is the campaign maximum.
5. A daily batch has at most 100 contacts and at least 20 companies.
6. A campaign has at most 1,500 contacts and 9,000 steps.
7. Rolling 90-day contact and company suppression works.
8. No sends occur on weekends or US/Canadian federal holidays.
9. Six steps have two per week on different days and times.
10. Subjects have at most five words and bodies 25 to 100 words.
11. Emails have no em dash and include links, CTA, signature, and opt-out.
12. Follow-ups preserve thread headers.
13. Replies and opt-outs stop future steps.
14. Unapproved or disabled sending cannot call a live provider.
15. Monthly LinkedIn sets contain 50 plus 50 contacts without overlap.
16. Meeting attribution and quarterly totals are correct.
17. Missing provider credentials fail loudly.
18. Demo records cannot reach a live provider.
19. CSV exports include company, contact, challenge, evidence, and solution.
20. Every call row links to evidence and solution.

Do not claim a live launch until provider checks, a canary, compliance approval, and user approval are complete.
