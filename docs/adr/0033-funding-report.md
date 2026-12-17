# ADR 0033: the funding report, computed once in Python

**Status:** accepted, 2026-12-17

## Context

The Funding pipeline stores events and leads (ADR 0003) and the digest and the Leads view show
them one by one. What was missing is a periodic view: how much was raised, in which rounds, and
which funded companies are worth a spontaneous application. Three consumers: me in a terminal,
me in the dashboard, and possibly an n8n flow emailing it on Mondays. The Worker has a 10 ms CPU
budget and the dashboard a strict CSP.

## Decision

1. **One computation, in Python** (`funding/report.py`): `job-match funding-report [--since 30d]
   [--format md|html]` writes into `data/reports/` (gitignored), prints counts only. Raises are
   counted once per company in the window (two feeds often cover the same raise). The top uses
   the digest's order and filters (`lead_sort_key`, `exclusion_reason`), not a new ranking.
2. **Verified or « non communiqué ».** Amount, round and investors are shown only when the
   extractor kept the sentence that says them. A missing currency is said, never assumed euros.
3. **Hiring signal from what is stored, never inferred.** « recrute DevOps »: an open,
   canonical offer of the same `companies.id` with a `title_relevance` core title (any
   eligibility: an offer rejected for its experience still says the company hires). « recrute
   tech »: a near / developer title, or a word of `funding.report.tech_hiring_terms` in the
   article's hiring sentence. A careers page or a known ATS (`companies.yaml`, `ats_boards.yaml`;
   proposals are never read) is shown, not counted as a signal. « À contacter » = « recrute
   tech ». A lead is linked to offers, never turned into one.
4. **The page only formats.** `build_dashboard_data` adds to each lead its signal, careers page,
   ATS, the digest's rank and filter; `leadsreport.js` turns the displayed leads into Markdown
   and saves it from a Blob. No request, CSP unchanged.
5. **The Worker serves a file.** `job-match dashboard` also writes `site/funding-report.md`;
   `GET /api/funding/report` returns it as is, **off unless** the var `FUNDING_REPORT_ROUTE` is
   `on`; then the ADR 0018 service token may read it too (it stays refused elsewhere).

Alternatives: computing the report in the Worker from `data.json` (CPU budget, a second
implementation of the rules); a new email in the daily job (one more secret path, and n8n
already sends mail); a full-text sector classifier (the extractor has no sector; `companies.yaml`'s
own label is used when the company is there, else « non communiqué »).

## Consequences

- Two formatters exist (Python Markdown/HTML, the page's Markdown) over the same decided
  fields; both are tested on fabricated data (`tests/unit/funding/test_report.py`,
  `worker/test/funding-report.test.mjs`).
- The served report is as old as the last dashboard build.
- Enabling n8n needs a `vars` entry and a deploy, documented in `docs/n8n-funding-report.md`.
