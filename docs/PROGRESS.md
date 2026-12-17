# PROGRESS

> Updated by Claude at the end of every session. Read this first when resuming.

## Current milestone
**Funding report** (2026-12-17, branch `feat/funding-report` from `main` ea03ce2, PR to
`main` reviewed by me; no workflow, no deploy; fabricated fixtures only; ADR 0033).
1. **CLI** `job-match funding-report [--since 30d|YYYY-MM-DD] [--format md|html] [--out PATH]`
   (`funding/report.py`): local DB + `companies.yaml` / `ats_boards.yaml` → `data/reports/
   funding-report-<date>.<ext>`, counts only on stdout. Summary (raises, one per company;
   verified total per currency; by round / sector / month), top `funding.report.top` (20) in
   the digest's order and filters, per lead: verified amount / round / investors, proof
   sentence, careers page / ATS, DevOps/Cloud and tech offers already collected, status
   « recrute DevOps » / « recrute tech » / « aucun signal »; « À contacter » = recrute tech.
   Unknown = « non communiqué ». No existing report or command covered this (checked CLI,
   docs, ADRs); the digest's ranking and filters are reused, not copied.
2. **Config** `funding.report` (since_days 30, top 20, `tech_hiring_terms`); `companies.yaml`
   `sector` now read (`TargetCompany.sector`), used when the event has none (always today).
   `LeadDetail.sector`, `FundingEventRepository.list_since`,
   `JobRepository.open_titles_by_company`; `lead_filter._sort_key` → `lead_sort_key`.
3. **Dashboard, Leads**: « Télécharger le rapport » (`assets/leadsreport.js`, pure, Node-tested):
   Markdown built in the page from `data.json`, which now carries per lead `signal`,
   `careers_url`, `ats`, `devops_jobs`, `devops_count`, `tech_count`, `tech_term`, `rank`,
   `excluded`, `sector`, plus `leads_report_top`. Blob download, CSP unchanged.
4. **Optional, off**: `GET /api/funding/report` serves `site/funding-report.md` (written by
   `job-match dashboard`) as is; 404 unless the var `FUNDING_REPORT_ROUTE` is `on`, then the
   ADR 0018 service token may read it. How to wire n8n's Monday email: `docs/n8n-funding-report.md`.
5. **Tests**: `tests/unit/funding/test_report.py`, `tests/unit/test_cli_funding_report.py`,
   `worker/test/funding-report.test.mjs`, dashboard data/render/CLI tests updated.
   Suite 2348 → 2370 passed (ruff clean). Local DB has no funding data: the real run gives an
   empty but well-formed report; check it on the private DB.

**Next step:** run `job-match funding-report` on the private DB snapshot and read the first
real report (signal quality, `tech_hiring_terms`); decide whether to turn the n8n route on.

### Previous milestone
**Coverage: Belgium, fully remote UK / Europe, more career-site feeds** (branch
`feat/coverage-be-uk` from `main` 1a32e81, 2026-12-15, ADR 0032; git exception for this
mission: commits per step, this branch pushed, a PR to `main`; fabricated fixtures only).
1. **Eligibility (commit c59f933).** `normalization/countries.py`: FR / BE / UK / EUROPE /
   OTHER from a location (Belgian table: country, regions, provinces, Brussels communes, main
   cities FR + NL; names shared with French towns need a second Belgian marker).
   `settings.yaml` → `geography.belgium` (opt-in: `[Belgique]`), `geography.remote_uk_europe`.
   `eligibility/remote.py`: an offer in the UK or Europe-wide must be fully remote; tied to
   the UK → `REMOTE_UK_ONLY`; open to France / EU / EMEA / anywhere / EOR → eligible `open`;
   silent → eligible `to_verify`. « Remote, US » is now rejected (it passed on « remote »).
   Experience FR / NL / EN (« 3 jaar ervaring », « 3+ years », « minimum 2 years », « tussen
   2 en 4 jaar »), contracts NL / EN (« vast contract », « onbepaalde duur », IR35, day rate).
2. **Dashboard (d96ecee).** Badge 🇫🇷 / 🇧🇪 / « Remote UK-EU » on Tri, Offres and the record,
   « À vérifier » next to it for a `to_verify` remote offer; `REMOTE_UK_ONLY` in Exécutions.
3. **Company list (2947691).** `config/companies.yaml`: 273 companies (FR 206, BE 40, UK 27),
   `country` and `ats_verified` per entry; boards carry `country` too (SmartRecruiters asked
   for `be` / `gb`, Workday for the market's country facet).
4. **Adapters (8a61242).** `ats` source: Teamtailor (RSS), Recruitee (Careers Site API),
   Workable (widget endpoint), Personio (XML), JSON-LD (sitemap + `JobPosting` block, 30 new
   pages per board and run). robots.txt read first for these (`adapters/robots.py`), its
   Crawl-delay obeyed. Personio / JSON-LD experience fields → `declared_experience`.
5. **discover-ats (87aeef3).** `job-match discover-ats [--only] [--country] [--all]
   [--limit] [--delay]`: careers page (robots.txt at every hop) → ATS by URL / script →
   public feed count → else JSON-LD → else the guessed ATS as a slug. One request / 2 s, no
   retry, 401 / 403 / 429 = `blocked`. Writes `config/ats_proposals.yaml` (status `proposed`,
   `ats_verified: false`, date, board line); no source reads it.
6. **Coverage (2a9f8b7).** Run summary `coverage` (market → ATS → companies with a board)
   and `by_market` (FR / BE / UK_EU / OTHER / UNKNOWN → fetched / eligible / to_verify): CLI,
   GitHub job summary, Exécutions.
7. **Real discovery run** (2026-12-15, network, 852 requests, one per 2 s): 225 companies
   checked (48 skipped: verified or already read). **36 proposed** (FR 16, BE 4, remote
   UK-EU 16: JSON-LD 11, Ashby 10, Greenhouse 7, SmartRecruiters 3, Workday 2, Lever,
   Teamtailor, Workable 1 each), 2 already read under another name, 44 blocked (careers page
   403 / 429, or robots.txt), 13 platform without public feed, 49 own site, 81 not found:
   **78 careers URLs answered 404** (the new entries' URLs need fixing).
   Report: `docs/diagnostics/2026-12-15-ats-discovery.md`.
8. **Careers URLs fixed** (branch `fix/careers-urls`, PR to `feat/coverage-be-uk`): 61 of
   the 78 dead `careers_url` replaced by a page seen in search results (or the official
   home page's own careers link), checked once each (robots.txt, 200, recruitment words).
   17 kept with a YAML comment saying why (robots.txt, 403, offer gone, nothing found).
   Discovery re-run on the 61: 17 proposed (Teamtailor 10), 9 platform without public
   feed, 35 own site. `careers-analytics.recruitee.com` is no longer taken for a board.
   Report: `docs/diagnostics/2026-12-15-careers-urls.md`.

**Nothing is read yet from the proposals**: boards are added by hand after a check.

### Earlier milestone (audit)
**Audit pass M0 → M2** (branch `chore/audit-m0-m2` from `main` 8197366, 2026-12-09, cloud
session, autonomous mode; reports in French under `docs/audit/`; nothing read from or written
to production, no workflow triggered, no deploy).
- **M0, audit (done):** `docs/audit/AUDIT.md` — ten confirmed P1 defects (D1–D10), twenty
  P2/P3 (E1–E20), hypotheses, AI cost table, stale docs, scope of M1 and M2.
- **M1, stabilisation (done):** D1–D10 fixed, each with a regression test
  (`docs/audit/M1_REPORT.md`).
  1. **D1** two date-aged tests (`test_golden_scores` uses the real clock for dedup's 30-day
     window; `test_cli_dashboard` builds the data at the seed's date).
  2. **D2/D3** Tri (`tri.js`): a held key decides one offer (`ev.repeat` ignored for ←/→/Z);
     no decision while the batch end screen is shown; an offer handled elsewhere since the
     queue was dealt (`rowStatus !== "to_review"`) is skipped, never overwritten.
  3. **D4** `run_jobs` keeps what a source returned before it failed (the failure is still
     counted in `errors`). **D5** `get_with_retry` retries every `httpx.TransportError`
     (dropped connection, DNS), not only timeouts; unit tests no longer sleep through backoff
     (autouse `_no_http_backoff`).
  4. **D6/D7** experience parser: a number glued to `/`, `.` or `,` of another number is not
     a year count ("3/5 ans", "150 ans"), "Bac+5/3 ans" reads 3, decimal comma ("2,5 ans"),
     ranges "3 ou 4 ans", "entre 3 et 5 ans" read their lower bound. **D8**
     `seniority_min_years` gains `sénior: 5`, `expérimentée: 3`.
  5. **D9** documents: a pass stopped by the credit pause (row `credit` without
     `http_status`) no longer restarts the six hours. **D10** inbox: the email sits between
     `<email>` tags it cannot close, the rule says it is data (`INBOX_PROMPT_VERSION = "2"`).
- **M2, source health (done, ADR 0031, `docs/audit/M2_REPORT.md`):**
  1. `HealthStatus` (ok / degraded / blocked / limited / unavailable / skipped / unknown) per
     source and per ATS board, computed by the pure `pipelines/health.py` from what the run
     already counts, stored as `health` in the run summary (no migration, no new table):
     `{source, board, label, status, reason, fetched, new, eligible, failed}`.
  2. Adapters: `AtsBoardSource.board_health` (a failed board is `unavailable` with its
     reason, not a board at 0: audit E1); France Travail counts a query refused on its first
     page (E2) and a refused token (E3) as failed requests, and says `blocked` / `limited`
     through `health_note`.
  3. `source_health` reads the last 30 collections: status at the latest one, last attempt,
     last success (`None` when the window has none). Runs stored before `health` are read
     from their counters (`unknown` where they cannot tell).
  4. Dashboard: `data["health"]`; Exécutions « Santé des sources » (one line per source, the
     boards needing a look in view, the others folded); a red banner on every view only when
     France Travail, or every career page read, is `unavailable` or `blocked`; the sidebar
     reads the latest collection (not a reprocess) and says a source down (E4). On phones the
     Tri column now takes a banner's height from the card, never from the action bar.
  5. GitHub job summary: « Santé des sources », one line per source, the boards down named.

**Stored offers are unchanged** until `job-match reprocess` is run (yours to run, it reads the
data repo). The Worker changes (D9, D10) and `tri.js` reach production at the next Daily run.

### Earlier milestone
**FT experience ignored, off-trade offers, « Azure DevOps » false match** (branch
`claude/pensive-curie-krms6t` from `main` 1ba15b6, 2026-12-01, cloud session; ADR 0030;
nothing replayed on prod data: the data repo was not readable from the session).
1. **Bug 1, France Travail experience.** Cause: `to_job` dropped `experienceLibelle` /
   `experienceExige` / `experienceCommentaire`; the parser only saw the description. Fix:
   three neutral `Job` fields filled by the adapter from structured data (migration 0014):
   `declared_experience`, `occupation_code` (ROME), `salary_min` (yearly, euros).
   `experience.parser.parse_offer(description, declared)` reads the declared line first
   ("8 An(s)", "6 Mois" = 0.5, "Expérience exigée de 3 An(s)", "Débutant accepté" = 0): a
   declared number wins over the text; "Débutant accepté" (the form's default) only stands
   when neither the text nor a seniority keyword asks for more; a declared field without a
   number is UNKNOWN. Basis `declared` (« champ expérience de l’annonce ») on the badge and in
   « Pourquoi ».
2. **Salary signal:** no required years anywhere and `salary_min >=
   experience.senior_salary_min` (52 000) -> `senior_salary_penalty` (-10), explanation line
   `Probably senior: minimum salary N EUR (-10)`, « probablement senior » on the badge, in
   the gate line and in the score ledger. Never a rejection.
3. **Bug 2, off-trade offers.** Cause (from the code, not measured): `motsCles` is full-text,
   the relevance gate passes on one skill word in the description or a target keyword in the
   title, and the title veto only knows the trades it lists (a core term such as
   « plateforme » even protects the title). Fix: `eligibility.rome_codes: [M18]`, a hard gate
   on the offer's ROME code, reason `ROME` (no code: never rejected), counted in
   `rejected_by_reason` and per code in `rejected_by_occupation` (CLI summary, job summary,
   Exécutions « hors métier (code ROME) »); `title_relevance.blocklist` (médecin, infirmi,
   gynécologue, pharmacien, aide-soignant…), reason `TITLE`, before the core terms.
4. **Bug 3, whole tool names.** `compound_tools` (settings.yaml: azure devops, azure
   pipelines / repos / boards, github actions, gitlab ci, gitlab runner, bitbucket pipelines):
   inside one, its words never match as skills (scorer, relevance gate, vocabulary); a real
   « DevOps » elsewhere still does; a skill or alias spelled like the tool still matches
   (`gitlab ci` stays an alias of gitlab; `azure devops` added to the vocabulary). Titles are
   not masked.
5. **Replay:** `job-match reprocess` reads the three fields back from the newest raw payload
   of each stored offer, applies the rules, and never writes an offer I kept or applied to
   (`TRACKED_STATUSES`: counted `protected`, listed by `--report`, local only, with the ROME
   rejections per search keyword). The daily collection protects the same offers. Summary:
   `newly_rejected` (per reason), `newly_admitted`, `backfilled`, `rejected_by_occupation`.
6. Tests (made-up data only, `tests/fixtures/ft_structured_offers.json`):
   `test_france_travail_facts.py`, `test_declared.py`, `test_occupation.py`,
   `test_compound_tools.py`, `test_compound_and_salary.py`, `test_jobs_source_facts.py`,
   dashboard `test_experience_badge.py`, browser `test_experience_pills.py`, loader / CLI /
   ops / Node additions. ruff clean; fast suite **1 967 passed, 3 skipped**; browser + worker
   **101 passed** (Playwright 1.63 with the container's Chromium).
**Next step (manual):** merge, then Daily run by hand with `reprocess_since` = today minus
45 days (scope `jobs`): the log prints how many offers leave (`newly rejected`, per reason),
come back, are protected, and the ROME rejections per code. Locally, on the restored
snapshot: `job-match reprocess --since DATE --dry-run --report --limit 0` first, to read the
protected offers and which keyword brings the off-trade ones.
**Open decisions:** `rome_codes` is `[M18]` only: IT offers filed elsewhere (I1401,
maintenance informatique) are rejected, add the prefix if the per-code count shows them; a
declared « 2 An(s) » wins over a text asking for more (`newly admitted` counts them): keep,
or take the larger of the two; « Expérience souhaitée de N An(s) » is read like « exigée »;
the title of « Développeur .NET / Azure DevOps » still reads « devops » and « azure » as
core terms (titles are not masked).
**Known:** a protected offer keeps its old badge (its row is not touched); offers whose raw
payload was pruned (older than 60 days) keep their text-only verdict; the salary signal only
exists for France Travail.

Before it: **Stuck documents, ATS false closures, « À postuler » sort** (branch `fix/docs-ats-sort` from
`main` 7874bc4, 2026-12-01; merged, PR #29).
1. **Documents « En cours… » for days.** Cause (D1 `document_runs`): since 2026-11-25 12:20 the
   Anthropic API answers **401** (key refused) on every pass: 877 runs `stopped http=401`, the
   row put back to `pending` each time, 27 rows « En cours » (the AI rerank is stopped too,
   `ai_runs`). Fix (`worker/src/documents.js`): no path leaves a row pending or running any
   more. 401/403 → every pending row `failed api_auth` (one call); credit or spend limit (402,
   or a 4xx with a billing message / `billing_error`) and the month's cap → `failed budget`,
   badge « Budget IA atteint », never retried alone (6 h pause kept); 429 → `rate_limited`,
   retried once; another 4xx → that row `api_client`; no master / no key → `no_master` /
   `not_configured`; an exception on a row → `internal_error`, the pass goes on; `running` >
   15 min → `failed timeout` (was: back to pending, a loop on a CPU 1102 kill). « Générer les
   manquants » (`includeFailed`, API and page) also asks again every offer whose latest
   version failed; the cron never does. The « Échec » tooltip says the reason in words
   (`T.docErrorText`).
2. **« Pages carrière (ATS) indisponible — 91 % fermées ».** Cause: with
   `search_keywords`, SmartRecruiters is listed with `q` (2 of Inetum's 336 French postings,
   15 of Devoteam's 345) and the listing called itself complete, so every stored offer the
   search did not return read as CLOSED (41 of 46). The guard withheld everything since
   11-22: nothing was closed wrongly, nothing to reopen; those offers stayed unverified.
   Fix (`ats.py`): a keyword search is never complete, an unlisted id gets its detail call
   (404 / `active: false` = closed). Skipped (frequency) or blocked Workday tenants were
   already NOT_ASKED; an unreachable board is UNKNOWN (test added).
3. **« À postuler » order:** « Récemment gardées » (default: reactivation, else « Garder »
   decision, else last change, to the second), « Score IA », « Entreprise »; select « Trier »
   on that segment only, remembered in `localStorage` `jm.appsSort` (`T.appsFilterKeys`
   `sort`, `T.keptAt`). Closes the earlier open decision on ties.
4. Also: the Worker API tests used fixed November dates against the real clock (red on
   12-01): now relative. ruff clean; `pytest -q -n auto` 1 887 passed; Node 351 pass.
**Next step (manual):** put a valid key (`wrangler secret put ANTHROPIC_API_KEY`), deploy; the
first pass turns the 27 stuck rows into « Échec » (clé refusée) if the key is still wrong,
then « Générer les manquants » asks them again.
**Open decision:** Talentsoft is never complete and has no probe: its offers stay unverified
(UNKNOWN) every run; a probe on the offer page would need an HTML fetch (ADR 0029 says RSS only).

Before it: **Workday called sparingly** (branch `feat/coverage-big-companies`, fast-forwarded to `main`
after PR #27 was merged; 2026-11-20, cloud session, new PR; git by Claude on this branch only).
Report: `docs/diagnostics/2026-11-20-workday-calls.md`; ADR 0020, amendment part 2.
1. **Rule:** Workday's « Security Check » (HTTP 429, HTML) is an anti-robot protection, never
   worked around; the project only calls less. Daily run 96: refused on 11 tenants of 11.
2. **Fewer calls** (`sources.ats` in settings.yaml): `search_keywords` (Workday one
   `searchText` per keyword + France facet, SmartRecruiters one `q` + `country=fr`);
   `title_prefilter: [workday]` (no detail call for a title outside core / near);
   `workday.max_calls_per_run: 15`, `frequency_days: 7` (board *i* read on day *i* mod 7,
   per-board override in ats_boards.yaml), `skip_known` (stored postings not read again);
   a security check stops the tenant at once, no retry. `adapters/jobs/workday.py` holds
   the pure parts.
3. **Statuses:** `RunSummary.workday_boards` + `workday_blocked` (ok / capped / skipped /
   blocked / error) in the CLI summary, the job summary and Exécutions. `OfferStatus.NOT_ASKED`
   (skipped, blocked, capped) is neither checked nor an error; `by_board` counts postings
   listed, a board not read is absent.
4. **Simulation** (`test_workday_budget.py`, fixture `workday_simulation.json`): 5 733 calls a
   week before, 145 after (125 the week after).
5. SmartRecruiters ids: `dailymotion` right but 0 posting on the public API; `cegid` right,
   one posting in Canada. Both kept, commented in ats_boards.yaml.
6. **Candidatures: two more filters** under the segments, « Entreprise » (the companies of
   the applications on screen) and « Date » (7 / 30 derniers jours, plus de 30 jours; an
   application's day = sent, else kept or reactivated, else last changed), for the Kanban and
   the table, in the hash (`co=`, `d=`), « Effacer » when one is set. The segments count what
   is left, so counts = rows. `T.appsNarrow`, `T.appsCompanies`, `T.appDay` (tracking.js,
   Node-tested), `renderNarrow` (board.js).
7. Tests: `test_workday_calls.py`, `test_workday_budget.py`, pipeline / closure / summary /
   loader / browser additions, `test_apps_filters.py` (company, date, reload, phone). ruff
   clean; fast suite **1 783 passed, 3 skipped**; browser + worker **98 passed**.
**Next step:** merge, Daily run, read the « Workday par board » block. Expect one or two
tenants a day, most of them « bloqué anti-robot » while the check is served.
**Open decisions:** the title filter on SmartRecruiters (−78 % detail calls, 1 of 8 Tri offers
lost: off); the Workday companies still blocked → email alerts via n8n, later, not coded;
the § 6 settings of the coverage report, still not applied.
**Known:** a Workday offer is found and checked for closure once a week at best; two runs the
same day read the same tenants twice; Cegid's own site could not be reached from here.

Before it: **Big-company coverage: Workday, Orange, Air France** (branch `feat/coverage-big-companies` from
`origin/main`, 2026-11-20, cloud session, PR opened; git done by Claude on this branch only, by
explicit exception). Report: `docs/diagnostics/2026-11-20-coverage.md` (French, on the
2026-11-20 snapshot, read outside the repo).
1. **Finding:** the run's `errors: 28` are 28 closure checks left unclear, all on Workday
   (Thales 11, Accenture 8, Airbus 7, Sanofi 1, Renault 1). Workday's 429 is Cloudflare's HTML
   « Security Check » page, no `Retry-After`, served to the Python client whatever the pace
   (curl 26/26 OK at 3 s, httpx 2/19 up to 5 s); it started on 2026-11-16 (717 → 10–112
   postings a run). The ten tenants' host / tenant / site were right. **Not circumvented.**
2. **Workday pacing** (`sources.ats.workday` in settings.yaml → `WorkdayConfig`): one queue
   for every tenant (1.5 s between two calls), retries in the adapter (`Retry-After` in
   seconds or HTTP date, else 5 s then 10 s), a tenant left alone for the run after 2 failed
   calls in a row or a `Retry-After` > 120 s (one warning, no more call, closure UNKNOWN, the
   other boards run). A board without a country facet is filtered on the French values of its
   `locations` facet (Euronext 38, Murex 11) instead of being skipped.
3. **Boards 57 → 61:** + Murex (Workday `murex/MurexCareerPage1`), Sopra Steria
   (`SopraSteria1`, 1 004 French postings) and Inetum (`Inetum2`, 357) on SmartRecruiters, not
   Workday, + Air France. `companies.yaml`: `ats_verified: true` for the 14 boards checked
   that day, nothing else flipped.
4. **Talentsoft** (ADR 0029, `adapters/jobs/talentsoft.py`): board type `talentsoft` in the
   `ats` source, the site's own offers RSS feed (20 newest, descriptions included), slug = the
   career site's host; an offer that left the feed is UNKNOWN, never CLOSED. Orange (Phenom:
   the search call needs a session token, the list is in the HTML) and SNCF Connect & Tech
   (site behind a Cloudflare block, ATS not identified): documented, nothing coded.
5. Tests: `test_ats_paged.py` (shared queue, `Retry-After`, backoff, tenant given up, others
   still run, French `locations`), `test_talentsoft.py` + made-up `talentsoft_feed.xml`,
   `test_http_retry_after.py`, loader and factory tests. Ten tests of `main` that failed since
   mid-November (fixed October dates out of the 30 / 45-day windows) are relative to today.
   ruff clean; fast suite **1 744 passed, 3 skipped**; browser + worker **93 passed**.
**Next step:** your review and merge, then the Daily run: read the Workday lines of the log
(« left alone for the rest of this run », « security check page ») and the per-company table
(Sopra Steria, Inetum, Murex, Air France). Expect few Workday postings while the check is
served.
**Open decisions (report § 6, nothing applied):** seniority keywords read in the title only
(93 fragile EXPERIENCE rejections, « expert » / « principal » in company blurbs); ignore
company-age numbers (« depuis 25 ans », 19); `stretch_years` 2 (+37) rather than 3 (+198,
≈ +107 in the Tri); multi-site locations naming France (68 rejected, 6 would pass); Workday:
keep as is, allow an HTTP/2 test, or drop the boards.
**Known:** an eligible Air France offer that left the feed counts as unclear (`errors`) at
each run until the 45-day cut-off. This container's browser tests ran with Playwright 1.63
(the preinstalled Chromium), not the 1.65 that `pip install .[dev]` resolves.

Before it: **Candidatures filters** (branch `feat/apps-filters` from `origin/main`, 2026-11-09, PR in draft).
1. « Expirée » joins the archived: `T.hiddenState` (tracking.js) = expired, else the ADR 0028
   archive state; `board.js archivedKeys` uses it, so expired applications leave the board, the
   table, the sidebar count and the subtitle, and show in « Afficher les archivées » with the
   « Expirée » badge, « offre expirée », their status menu, no « Postuler » / « Réactiver ».
   Derived from `closed`: an offer that comes back brings its application back.
2. Segments `#apps-filter` « À postuler (N) » [default] · « Envoyées » · « Entretiens » ·
   « Refus » · « Tout », in the hash as `f=` (default omitted), for the Kanban (its columns
   only) and the table. « À postuler » = AI score desc, then latest kept day
   (`T.appsFilterKeys`). Subtitle « N à postuler · N relances dues · N entretiens ».
3. Status cell = `.apps-status-stack` (flex column): badge, reason, menu never overlap.
4. A failed document on an expired offer: « Échec » + « Offre expirée », no « Regénérer »
   (archived row and record panel). The archived section opens as soon as it is shown.
5. Tests: `tests/unit/browser/test_apps_filters.py` (counts = rows, hash on reload, expired
   hidden/shown, bounding boxes, both themes, 390 px), Node `dashboard-tracking.test.mjs`;
   tests needing every column open `#candidatures?f=tout`. ruff clean, `pytest -q -n auto`
   1 802 passed.
**Next step:** review the PR on prod data (phone: five segments on one line at 390 px).
**Open decision:** « À postuler » ties sorted by latest kept first (oldest-first is the
alternative: closest to auto-archive).

Before it: **Impeccable design pass — fixes** (branch `design/impeccable-pass`, 2026-11-08, cloud session,
PR #25 in draft). The 2026-11-07 diagnostic (`docs/design/IMPECCABLE_AUDIT.md`) was validated
with four decisions: P1 then P2 view by view (P3 only in files already touched), eyebrows
removed, selected row = `--active` + focus ring, « Aujourd'hui » = the Tri's end screen.
1. P1: the Offres record follows the j/k cursor and X/S/A act on the shown offer (O10);
   handled rows keep AA scores in both themes (O1); without the tracking Candidatures says
   « suivi indisponible » and « — », never 0 (C1).
2. Shell: no eyebrow or slogan, no uppercase micro-labels, 11 px floor, no side stripe on the
   selected row; phone tab bar = Tri, Offres, Candidatures (due badge), « Plus » (G1–G6).
3. Views: Tri end screen « Aujourd'hui » from `triage.js todayAgenda` (Node-tested), last
   reason asked there, no 8 s timer, clamped titles; Offres one primary, true empty states,
   phone sort select, 44 px; Candidatures follow-up said once, gone offers named; Statistiques
   table under 5 events, « < 1 % »; Leads claim wraps; Exécutions codes in words.
4. Motion: transitions.dev token scale in `tokens.css`; no animation on keyboard actions;
   ledger sequence once per batch; interruptible drawer/toast/spring-back; reduced motion keeps
   fades (review-animations + animation-performance).
5. Tooling: `transitions-polish` removed; Chromium 1248 installed so the browser tests run;
   flaky waits fixed (bare-expression `wait_for_function` + CSP eval).
6. Checks: ruff clean; `pytest -q -n auto` 1 795 passed, 3 skipped (browser 87); Node 343
   pass; impeccable detect 0 eyebrow / 0 contrast / 0 overflow (`IMPECCABLE_AUDIT.md` §11).
**Next step:** review PR #25 visually (captures in `docs/design/screenshots/impeccable/after/`),
then merge; on prod, check the Tri end screen and the phone tab bar on the real data.
**Open decisions:** G4 (UTC times in Exécutions/sidebar vs local snapshot time); deferred P3:
L1, L2, L4 (`leads.js`), E4 (one line per run), O9 (virtualisation past ~500 offers).
**Known:** the CI installs its own Chromium; this container needed `playwright install
chromium` (1248) for the pip Playwright 1.64.

Before it: **Impeccable design pass — diagnostic** (same branch, 2026-11-07): tooling installed in
the project only, `PRODUCT.md`, the report and 62 captures; audit 15/20, critique 27/40, 45 issues.

Before it: **Source outage guard** (branch `fix/source-outage-guard` from `main`, 2026-11-06, ADR 0027,
PR in draft). Context: on 2026-11-06 France Travail was down (search → 0 offer, offer pages →
« n'existe pas »); taken at face value the run would have closed every stored FT offer and
expired my applications.
1. `pipelines/outage.py`: a source is down for the run when it fetched 0 against a 7-run mean
   ≥ 20, or > 50 % of its requests failed (`request_stats` on France Travail and ats), or the
   closure check says "gone" for > 30 % of ≥ 10 offers asked; one ATS board at 0 after ≥ 5 on
   the previous run (`by_board`, stored per run) is down alone. Thresholds:
   `settings.yaml` → `outage_guard` (test `test_outage_guard_thresholds_are_read_from_settings`).
2. `check_closed` skips the offers an outage covers and writes nothing for a source beyond the
   closure ratio (no application turns « Expirée » because of it); per-source counters
   `checked / closed / suspended` in `by_source`, `RunSummary.suspended` + `outages` stored in
   `runs`. A source that cannot be asked now stops only itself.
3. Visibility: GitHub job summary (per-source columns + « ⚠️ <source> indisponible — clôtures
   suspendues : raison »), Exécutions card (`.run-outage` + counters), digest « <source>
   indisponible aujourd'hui » instead of « 0 unnotified jobs », `ops check-sources` emails the
   outage once a day per source (same `send_text`).
4. **Repair:** `job-match ops reopen --since YYYY-MM-DD --source france_travail` (dry-run,
   lists the runs marked down or beyond the threshold and the offers they closed), then
   `… --apply` to clear `closed_at` / `last_checked_at`. Runs older than the ADR are judged on
   their total closure ratio. On prod: Daily run → Run workflow → `stage: reopen`,
   `reopen_since`, `reopen_source` (default france_travail), `reopen_apply` (false = dry run;
   true = write, push the snapshot, rebuild + deploy the site). The job summary shows the
   counts (`## Reopen`) and the stage table a `reopen` row. Branch merged with `main`
   (auto-archive, ADR 0028) on 2026-11-06: both features kept, migrations D1 0009 / SQLite
   0013 and ADR 0027 / 0028 distinct.
5. Tests: `tests/unit/pipelines/test_outage.py` (FT at 0 everywhere, 50 % gone, one Workday
   board at 0, normal 5 % run, reopen dry-run then apply), `test_ops.py` (alert once a day),
   digest, settings, adapters' `request_stats`, Playwright banner. Fast suite **1 685 passed,
   3 skipped**; browser + worker **68 passed**; ruff clean.
**Next step (after merge):** the first Daily run stores `by_board`; check the job summary's
new columns, then if the 2026-11-06 run closed FT offers: Daily run with `stage: reopen`,
`reopen_since: 2026-11-06` (dry run), read the `## Reopen` block, then again with
`reopen_apply: true`.
**Known:** the digest only announces a whole source down, not a single board.

Before it: **Auto-archive of stale applications** (branch `feat/auto-archive` from `main`, 2026-11-06,
ADR 0028, PR in draft). An « À candidater » application I never handled leaves my lists by
itself, nothing deleted.
1. Rule (`archive:` in settings.yaml, `kept_days: 15`, `published_days: 20`; the page's
   `tracking.js` `ARCHIVE` and the Worker's `worker/src/archive.js` repeat them, tests keep the
   three equal): kept > 15 days ago (the `good_fit` decision date, or `reactivated_at`) without
   « Envoyée », or offer published > 20 days ago (off once reactivated; unknown publication:
   kept rule only). No decision (status menu) → published rule only. « Expirée » wins.
2. « Archivée » is derived at display time, like « Expirée »: out of the Kanban, the table and
   the sidebar count; « Afficher les archivées » (`#candidatures?archived=1`) folds them under
   the view (grey badge, reason « gardée il y a 17 jours » / « publiée il y a 23 jours »,
   documents still downloadable, « Réactiver »); no « Postuler », no « Générer », no follow-up.
   Record panel: « Archivée · raison » + « Réactiver ».
3. « Réactiver »: `POST /api/applications/:key/reactivate` writes `reactivated_at` (D1 migration
   **0009**, Python mirror migration 0013, Daily export adds the column). Counter restarts.
4. Worker: cron auto-queue, « Générer les manquants » and pending rows skip archived
   applications (`error_code: archived`). Python: `ApplicationRepository.list_archived`,
   follow-ups exclude them, `RunSummary.archived / archived_today` → job summary « N
   candidatures archivées aujourd'hui » and the Exécutions card.
5. Tests: `tests/unit/tracking/test_archive.py` (16 j → oui, 14 j → non, publiée 21 j + gardée
   hier → oui, publication inconnue + 10 j → non, autres statuts jamais, réactivation, Expirée
   prime, miroir, résumé), `worker/test/archive.test.mjs` (both JS copies on one table),
   `documents.test.mjs`, `api.test.mjs`, `dashboard-tracking.test.mjs`, Playwright
   `tests/unit/browser/test_archive.py` (filtre + hash, badge, Réactiver, compteur sidebar,
   fiche, thèmes clair/sombre, 390 px). Fast suite **1 679 passed, 3 skipped**; browser +
   worker **71 passed**; Node **337 pass**; ruff clean.
**Next step (after merge):** the Daily run applies D1 migration 0009 (`reactivated_at`), then
deploy the site stage; check the Candidatures count and the « Afficher les archivées » toggle
on the real data. `docs/PROGRESS.md` conflicts with PR `fix/source-outage-guard` (ADR 0027):
resolve by keeping both sections.
**Known:** the Statistiques « Archivées » tile keeps its older meaning (tracked, no longer
listed); an application kept without a Tri decision has no kept day.

Before it: **Statistiques view** (branch `design/job-match-focus-inputs`, 2026-11-06, ADR 0026). Done
locally, not committed. New view `#statistiques` (sidebar, tab bar « Stats », G S),
`stats.js` (pure `JMStats.compute` + the view): cohort funnel on 30 / 90 days / Tout
(`?p=90`), rates, delays garder → envoyer and envoyer → 1re réponse, expirées / archivées
counted on their own, weekly SVG chart (gardées, envoyées, réponses, hover tooltip, table),
drop reasons, missing skills of the kept offers, per source and per company. Real data only,
undated events counted and shown as such. `track.decisionAt` keeps the verdict dates.
Lucide `chart-column` added. Fix: `gAt` started at 0, so a lone key in the first 900 ms
was read as « G + key » (`S` sent to Statistiques). Tests `tests/unit/browser/test_stats.py`
(9). Suite **1 734 passed**, ruff clean, Node 0 fail.
**Next step:** check it on the real data (`job-match dashboard --out site`), then merge with PR #21.

Before it: **Focus dashboard redesign** (branch `design/job-match-focus-inputs`, 2026-11-06, ADR 0025,
PR #21 in draft). **Done, pushed, not merged.** The art direction imposed by
`docs/design/JOB_MATCH_FOCUS.md` and the five mockups, on the same vanilla stack, CSP and
`window.JM` contracts: sidebar 232 px + 64 px top bar, page tops with counts from the data,
Offres as a split view (Focus rows + the record at 420 px, a row click selects, the first
offer selected quietly), Tri as one 745 px card (score first, quoted sentence, « Offre N sur
T »), Candidatures with the four real columns and a quiet due line, a full-screen record with
a back button on phones, 44 px targets, AA in both themes. `dashboard.css` deleted into
`app.css`. Captures before/after in `docs/design/screenshots/focus/`, report
`docs/design/FOCUS_DELIVERY.md` (gaps with the mockups and why), tests in
`tests/unit/browser/test_focus.py`. Suite **1 722 passed, 3 skipped**, ruff clean, Worker
313 pass.
**Next step:** review the PR on the real data (a `job-match dashboard --out site` build),
merge, deploy with the Daily run `site` stage; then decide the open points: single-choice
section tabs, a « Garder et préparer » that would also request the documents.

Before it: **Simpler apply + expired applications** (branch `ci/split-pipelines`, 2026-11-06, ADR 0024).
Done locally, not committed.
1. `job-match apply` with no key: numbered list (D1 `to_apply` × local jobs DB, open, form
   Greenhouse / Lever / Ashby, oldest first), I type a number (`apply/picker.py`).
2. Table: « Postuler » per « À candidater » row (supported form: copies
   `.venv\Scripts\job-match apply` + toast « n° X » from `T.applyList`; else opens the offer),
   « Pré-remplissage » / « Manuel » under the title; `apply_form` + `closed` in data.json.
3. Closure: a capped Workday / SmartRecruiters listing probes the unlisted posting (SR detail
   404 / `active:false`, Workday search on the req id); `list_to_check` adds every `to_apply`.
4. « Expirée » = `to_apply` + offer closed, derived (D1 unchanged): grey badge, last row, out
   of Kanban / due list / « Générer les manquants »; Worker queues nothing (`offer_gone`);
   no digest follow-up. Tests: `test_apply_button.py` (Playwright), `test_picker.py`, SR/WD
   probes (respx), Node `applyList`. Suite **1 714 passed**, ruff clean.
**Next step:** commit, Daily run, check Devoteam turns « Expirée » and the `closed` count.
**Note:** the row title already opened the record in tests (1440 and 390); an offer the page
no longer has now shows plain text instead of a dead button.

Before it: **CI / Daily run split** (branch `ci/split-pipelines`, 2026-11-05). No business change.
1. `daily.yml`: `workflow_dispatch` input `stage` (all | jobs | funding | site; the cron = all),
   job env `RUN_JOBS/RUN_FUNDING/RUN_SITE` guard each step. jobs = D1 migrations, tracking
   export, `job-match run`, check-sources; funding = `funding run`; both → VACUUM, digest, DB
   push. site = D1 migrations, setup-node + `npm ci --prefix worker` (only here now; the
   export uses npx wrangler on the runner's Node), build from the restored snapshot, deploy;
   site alone pushes nothing. Last step « Stage summary »: played / skipped per stage.
2. `ci.yml`: jobs `fast` (every push: ruff + `pytest -n auto -m "not browser and not worker"`),
   `changes` (PR + main: git diff on `src/job_match/dashboard/`, `worker/`,
   `tests/unit/browser/`, `.github/workflows/`), `browser-worker` (Playwright browsers cached
   by version, npm cache). Markers `browser` (by path, `tests/unit/conftest.py`) and `worker`
   (2 Node tests); `pytest-xdist` in `[dev]`, all tests pass in parallel.
3. Tests: `tests/unit/test_daily_workflow.py` evaluates every step's `if` per stage;
   `tests/unit/test_ci_workflow.py`. Suite **1 701 passed** (serial 115 s, `-n auto` ~30 s).
**Next step:** push, check the real durations, then ruleset of `main`: require `fast` and
`browser-worker` instead of `test` (a skipped `browser-worker` counts as passed).
**Known:** the Daily run is 95 % `job-match run` (1 401 s of 1 469 s on 2026-11-05, the paged
Workday / SmartRecruiters boards at 1 req/s): staging does not shorten `all`; `max_postings`
does. Four adapter tests sleep 7.2 s on real retry back-off (adzuna, jooble, 2× ats).

Before it: **M29: candidature assistée** (branch `feat/m29-assisted-apply`, 2026-11-05, ADR 0023).
**Done locally, not pushed** (the branch also carries M28 part 2, uncommitted, below).
Rule: the tool never presses Send / Submit, creates no account, solves no CAPTCHA.
1. **Answer kit** (prompt **v6**, same documents call and budget): `answers.motivation` and
   `answers.why_company` (≤ 600 chars, letter's anti-invention rules, `why_company` names the
   company, no availability / salary / notice: `answer_scope`); `max_tokens` 3 600. Computed
   items in `worker/src/kit.js` (pure, shared Worker / page / CLI): availability from the
   master, mobility, notice and fixed answers from **`private/apply.yaml`**
   (`config/apply.example.yaml`), pushed as `master/apply.json` by `cv push`, in the bundle
   as `apply`. Offer page: « Kit de réponses » with « Copier », « Candidature envoyée ».
2. **Salary:** `remuneration.mode: manuel` (default) never fills a salary field anywhere,
   highlights it and shows the zone's benchmark (`reperes`); the range is not even pushed.
   `fourchette`: my range in a text field, a select option only if exactly one is inside.
3. **`job-match apply <job_key> [--url U]`** (`src/job_match/apply/`): D1/R2 via wrangler,
   CV + letter PDF rendered locally (`scripts/apply-render.mjs`, same render.js) into
   `private/out/apply/`, headed Chromium on `private/browser-profile/`; Greenhouse / Lever /
   Ashby recognized by host, fields classified by `config/apply_questions.yaml`; sensitive,
   consent, unknown left empty + outlined + listed; CAPTCHA / sign-in: pause « à toi ».
   **`--sent [--follow-up-days 7]`**: `applied`, dates, `sent_documents_version`.
4. Tests: `tests/fixtures/apply/` (3 ATS forms + unsupported + CAPTCHA, `guard.js` records
   any press or submit), `tests/unit/browser/test_apply_forms.py`, `test_answer_kit.py`,
   `tests/unit/apply/`, `worker/test/kit.test.mjs`. Full suite: **1 682 passed**, ruff clean.
   **CI fix:** a record opened from `#…?fiche=` before `/api/applications` answered never got
   its documents nor kit (race with the view transition; red in CI only). `loadTracking` now
   refills the open record; `open_dashboard(hold_api=True)` + `page.release_api()` fix the order.
**Next step:** write `private/apply.yaml` (from the example), `job-match cv push`, merge +
deploy, « Regénérer » one kept offer (v6) and check its kit; then a first real
`job-match apply <key>` on a Greenhouse / Lever / Ashby offer (Chromium for the profile:
`.venv\Scripts\python -m playwright install chromium` once). **Fixed answers are bilingual**
(ADR 0023 amendment): `label_en` per answer in apply.yaml + `option_equivalents` in
`config/apply_questions.yaml` (oui/yes, non/no, permis B/driving licence B, CDI/permanent…),
case and accents ignored; tested on `tests/fixtures/apply/english.html`. **Open:** embedded
Greenhouse iframes, Workday / SmartRecruiters forms unsupported.

Before it: **M28 part 2: Workday + SmartRecruiters boards** (same branch, 2026-11-05, ADR 0020
amendment « part 2 »). **Done locally, not pushed.**
1. `ats_boards.yaml` 30 → **57 boards** (Greenhouse 10, Lever 14, Ashby 14, SmartRecruiters 9,
   Workday 10): + Datadog, Decathlon Technology, Shadow, Veepee, Lumapps, Scality, Ankorstore,
   Wescale; one `theodo` board for Theodo / Theodo Cloud / Padok. `companies.yaml`:
   Contentsquare once, « Sendinblue (Brevo) » → Brevo, 7 Workday URLs corrected, CMA CGM
   back to its own site (`cgm.wd3` is CompuGroup Medical).
2. Source `ats` reads Workday (France via the country facet, found by name) and
   SmartRecruiters (`country=fr`): capped listing (`max_postings`, default 100 per board),
   one detail call per posting, 1 req/s **per host**; capped listing → `check_offer` UNKNOWN
   for an unlisted id. Tests: `tests/unit/adapters/test_ats_paged.py` (respx).
3. Workday 422 discovery: **7 found** (Renault `alliancewd`, Air Liquide `airliquidehr`,
   Michelin `michelinhr`, Accenture `wd103`, Kyndryl `wd5`, Euronext `hrhub`, Equinix
   `wd1/External`), **9 not found** (TotalEnergies, Safran, Schneider, Capgemini, Worldline,
   Engie, Vinci Énergies, Alstom, Inetum: SuccessFactors / Taleo / own sites). A 422 answers
   for any unknown tenant too. `companies detect --only` now merges into the record.
4. Real dry run 2026-11-05 (57 boards, real profile, in-memory DB): **1 242 s, 1 169 calls**.
   Workday 716 French postings fetched → **20 eligible** (Accenture 9, Thales 6, Sanofi 3,
   Michelin 1, Renault 1; Airbus, Air Liquide, Equinix, Kyndryl 0); SmartRecruiters 358 →
   **25** (Octo 9, Ubisoft 8, Devoteam 6, Wavestone 2). Seven boards hit the 100 cap
   (Thales 2 000+ French, Airbus 976). **Known issue:** Euronext's Workday site has no
   country facet (only `locations`): skipped with a warning.
**Next step:** push + PR; on the first Daily run, check the run time (the paged boards add
~20 min at 1 req/s: lower `max_postings` per board if the job gets too long) and the
« Pages carrière par entreprise » table. Open: the 23 Lever 404 slugs of companies.yaml.

Before it: **M28: companies.yaml exploité, part 1 (source visibility + detection)** (branch
`feat/m28-companies` from `main` at PR #16, 2026-11-05, ADR 0020 amendment). **Done locally,
stopped before the Workday / SmartRecruiters adapters** (the report is to be reviewed first).
1. **Offres:** Source filter (`#f-source`, hash `src=`: France Travail / Adzuna / Jooble /
   « Pages carrière (ATS) », and under it one entry per ATS company, `ats:<company>`) and a
   Source column (the ATS name for an `ats` offer: `ats` field in data.json). **Exécutions:**
   « Pages carrière par entreprise (N) », fetched / eligible per company (`by_company` in the
   run summary, filled by the sources with `reports_by_company`, so `ats` only).
2. **Fix (prod bug since PR #16):** an `ats` key `ats:<ats>:<slug>:<id>` failed `JOB_KEY_RE`
   (second `:`, and > 64 chars with a Lever UUID): the Worker answered 400 to every status
   write and AI verdict on an ATS offer. Id part now `[A-Za-z0-9._:-]{1,128}` in
   `tracking/constants.py`, `worker/src/validate.js`, `ai.js`, `assets/triage.js`.
3. **`job-match companies detect [--only NAME] [--out PATH] [--report PATH]`**
   (`src/job_match/companies/`): ATS from the URL, else one GET of the careers page (links
   only), else name slugs; verified = 200 with ≥ 1 posting; 1 req/s per host. Live run
   2026-11-05: **44 verified** (Greenhouse 9, Lever 14, Ashby 8, SmartRecruiters 9, Workday 4),
   **21 custom**, **50 not found**, 533 requests; `ats_guess` right for 21/44. Results:
   `config/companies_detected.yaml` (read by no source).
**Next step:** your review of the report, then (on your go) the Workday and SmartRecruiters
adapters. **Open points from the report:** 16 Workday tenants answer **422** (tenant exists,
site name in companies.yaml wrong: e.g. Capgemini, Safran, Renault, TotalEnergies), worth a
site discovery before the adapter; 23 Lever slugs of companies.yaml answer 404 (company left
Lever); Contentsquare is listed twice in companies.yaml; Padok and Theodo Cloud share the
`theodo` board.
**Local note:** the Worker tests need `node --experimental-sqlite` on Node 22.11 (`node:sqlite`).

Before it: **Four-item pass** (branch `claude/intelligent-lovelace-wxyiss`, 2026-11-04, one commit per item,
one PR).** Done locally, CI to confirm on the PR.
1. **ATS public boards + career-ops hand-off** (ADR 0020, `docs/positioning.md`): source `ats`
   reads the Greenhouse / Lever / Ashby JSON boards of 30 verified French tech companies
   (`config/ats_boards.yaml`, `scripts/ats_probe.py`); live dry run 1 368 postings, 98 eligible
   with the example profile. `job-match export --top 3 --format career-ops [--append
   ../career-ops/data/pipeline.md]` writes the day's best matches in career-ops' inbox format.
2. **Performance** (ADR 0022): one daily run on a 3 000-job snapshot 5.50 s → 2.00 s, 7 464 →
   3 949 SQL statements (stored dedup blocks, migration 0012 with a one-time backfill on
   connect; one commit per posting; memoized normalizers; digest and duplicate indexes). Golden
   test `tests/unit/pipelines/test_golden_scores.py` keeps every score identical. Branch
   coverage of scoring + eligibility + dedup 100 %.
3. **Dashboard** (ADR 0021): JavaScript split by screen (`app.js` + `why/list/tri/board/leads/
   runs.js`), one row per offer with keyboard triage (j/k/x/s/a/Enter/Space/?), why ledger,
   light theme with AA on every text node, Candidatures and Leads touched lightly; before/after
   numbers and screenshots in the ADR and `docs/assets/dashboard/`.
4. **Ops**: the Daily run writes a job summary (fetched per source, rejected per gate, scored,
   emailed, run time), announces exceptions loudly, and `job-match ops check-sources` emails an
   alert when a source returns 0 results three runs in a row.
**Next step:** merge the PR; on the first Daily run after it, check the job summary and the
`ats` line (30 boards, a 404 board is a warning, `scripts/ats_probe.py` re-verifies); the
backfill of migration 0012 rewrites every stored row once (seconds).

Before it: **Download speed: the first CV in under 1.5 s** (same branch `fix/m26-client-render`,
2026-11-04, ADR 0019 amendment). **Done locally, deploys with the branch.** Before: 5.4–6.2 s
of CPU for one CV PDF (18 complete PDFs built by the layout search to keep one). After:
~125 ms for the first click once Candidatures has preloaded, ~37 ms for the second
(`tests/unit/browser/test_download_speed.py`, budgets 1 500 / 300 ms). See Done.

Before it: **Fix prod 1102 : le rendu PDF/DOCX quitte le Worker** (branch `fix/m26-client-render` from
`fix/m26-downloads`, 2026-11-04, ADR 0019 accepted). **Done locally, to deploy by the Daily run
only** (Next step). Prod: `GET /api/documents/<clé>/v1/cv.pdf` → Cloudflare 1102 (the Free
plan's 10 ms of CPU; a CV layout costs seconds). The browser now renders from
`GET /api/documents/<clé>/v<n>/content.json` with the same `render.js`; the Worker only
generates, validates and stores JSON; rows `running` for 15 min go back to pending, an
`api_error` failure is retried once; migration 0008. D1 prod read (lecture seule): 36 ready
without files, 15 running stuck, 29 failed = 23 validator + 6 `offer_gone` + 0 cut. See Done.
**Pre-merge pass (2026-11-04, same day):** `cpu.test.mjs` at 5 ms a call (mean of 20), CSP
`script-src` by sha256 hashes (no `'unsafe-inline'`), prompt **v5** after the analysis of the 14
prod rows (`headline_techs` ×7, `profile_chronology` ×7: both rules too strict, ADR 0017
amendment). **Next step, in order:** (1) merge, the Daily run deploys the Worker + site;
(2) Cloudflare → Workers & Pages → `job-match` → Metrics → « CPU time » P999 < 10 ms, no 1102;
(3) requeue the 14 rows (prod write, not done here: the v4 cron would replay the same refusals):
`npx --prefix worker wrangler d1 execute job-match --remote --command "UPDATE documents SET status = 'pending', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE status = 'failed' AND id IN (9,33,39,43,44,45,47,49,50,54,57,68,69,72)"`;
(4) after two cron passes: `SELECT status, error_code, COUNT(*) FROM documents GROUP BY 1, 2`
(expected: `ready`, or codes other than those two).

Before it: **M27: boîte de réception recruteurs + relances dues, côté Worker (n8n client)** (branch
`fix/m26-downloads`, 2026-11-02, ADR 0018 accepted). **Done locally, not deployed** (Next step:
migration 0007, deploy, the Access service token and its Service Auth policy, then the n8n
flows). An Access service token named `ACCESS_SERVICE_CN` may call `POST /api/inbox` and
`GET /api/followups/due` only; each email is classified by Haiku (strict JSON) against my
« Envoyée » applications, a sure interview or refusal (≥ 0,85) moves the application, the rest
waits in « Réponses à confirmer » on top of Candidatures (Valider / Corriger / Ignorer); the
email text is never stored nor logged. 2026-11-02 correction: the JWT's `common_name` is the
token's **Client ID** (`<hex>.access`), so `ACCESS_SERVICE_CN` is a Worker **secret**, not a
var. See Done.

Before it: **Tableau Candidatures: rendu à la demande, cron auto, génération immédiate** (branch
`fix/m26-downloads`, 2026-11-02, after the table pass below reached prod). **Done locally, to
deploy** (Next step): a « Prêt (v1) » row with no files in R2 is rendered on the first download
(ready = links, no lone badge), the cron queues every « À candidater » offer without documents
itself (5 a pass, within the budget), « Générer » / « Regénérer » run the pass for that offer at
once and the cell goes « En cours… » then shows the links without a reload (10 s polling, 2 min
at most), the Kanban chip no longer stays pressed over the table. See Done.

Before it: **Tableau Candidatures: génération à la demande, largeurs, téléchargement direct**
(branch `fix/m26-candidatures`, 2026-11-02). Deployed: « Générer » per row and « Générer les
manquants (N) » with count and cost before confirming (`POST /api/documents/missing`,
`documents_budget` in `GET /api/applications`), fixed column widths with no clipping at 1440
and 390, « Non communiquée » for a missing company, « ⬇ PDF » / « ⬇ DOCX » downloading in
place with the Worker's file name. See Done.

Before it: **Fix M26 in production: Candidatures vide + « Lancer maintenant »** (branch
`fix/m26-candidatures` from `main` at PR #8, 2026-11-01). **Deployed, prod OK.** Prod showed an empty Candidatures with `TypeError: statusSelect is not a function`:
`dashboard.js` is one scope, and part 4 named the card / row status menu `statusSelect`, the
same name as the Offres status filter `var statusSelect = byId("f-status")`; the `var`
assignment at boot replaced the hoisted function. Neither the Node tests (pure modules only)
nor `node --check` (a legal redeclaration) nor the part-4 browser check (not done on
Candidatures) caught it. Fixed, with two guards and the on-demand runs; see Done.

**M26: application documents** (branch `feat/m26-application-docs`, ADR 0017 accepted).
**All four parts done locally (2026-11-01), prompt v3 waiting for its real run:** parts 3
(ATS PDF/DOCX rendering in the Worker, downloads behind Access) and 4 (Candidatures as a
table) were built after the v2 review; the v3 generation of the two review offers, and the
rendered files, are to be checked by you with `docs-smoke` (Next step), then merged and
deployed. Parts 1 and 2 as reviewed: a private master CV
(`private/cv_master.yaml` + `contact.yaml`, gitignored, validated by `job-match cv validate`,
pushed to the private R2 bucket by `job-match cv push`), and a Worker cron every ten minutes
that turns each kept offer into a strict-JSON CV + cover letter through `claude-sonnet-5-5`,
validated against the master (no invented number, skill, employer, name or phrase), stored as
`content.json` in R2, with a monthly budget tracked per model in `ai_usage`. **Stop here:**
the two real generated documents are to be reviewed before part 3 (ATS PDF/DOCX rendering
and downloads) and part 4 (the applications table). The smoke run is yours to launch (Next
step): the AI binding needs the Access service token this shell does not have.

Before it: **M25: AI rerank** (branch `feat/m25-ai-rerank`, ADR 0016 accepted). **Done locally
(2026-10-25), not deployed:** a Worker cron (07:30 UTC) sends each new offer above the digest
threshold to the Claude API (Haiku 5.5), falls back to Workers AI, stores strict JSON verdicts
in D1, the dashboard orders the Tri by them, and `job-match ai-report` turns the week's
disagreements into a correction prompt. To do in production: deploy the Worker, apply D1
migration 0004, set the `ANTHROPIC_API_KEY` secret (Next step).

Before it: **M24: a score that tells offers apart** (merged). Done locally (2026-10-22); to do
in production: one reprocess (Next step).

Paused: **UI redesign phase 3: port prototype C view by view** (branch `feat/ui-redesign`, ADR 0015, DESIGN.md
2.0). Steps 1 and 1b done locally (2026-10-22): shell (sidebar, tab bar, palette Ctrl/⌘K, help,
record panel split at ≥ 1280 px, toast) + Tri, with the whole description on the card. Next:
step 2 Candidatures, then Offres, Leads, Exécutions,
one commit each. The views not ported yet run inside the new shell on `dashboard.css` (legacy,
tokens remapped).

Before it: **Milestone 22: "Pourquoi cette offre ?" panel + decision-based calibration** — **DONE locally**
(2026-10-21), not deployed. ADR 0013. Needs the M21 Cloudflare setup (Next step) before the
overrides reach production; then one manual `reprocess_since` run fills the evidence on the
production rows. Still pending: the M21 Cloudflare setup, the data-repo cleanup (ADR 0011), the
two Cloudflare secrets, M9 manual GitHub setup, `PROFILE_YAML` re-encoding, `SMTP_PORT` variable.

## Done
- **Download speed** (2026-11-04, ADR 0019 amendment, branch `fix/m26-client-render`):
  - **Measured** (Node, full-size CV): 5.4–6.2 s, 18 layouts × ~300 ms (font parse, per-word
    widths, `save()` re-subsetting); DOCX 20 ms; 1.3 MB of scripts + 830 KB of fonts.
  - `render.js`: the layout search measures without drawing (`Writer` with no document, widths
    memoized); only the winner is drawn: two `PDFDocument`s a CV. `pdfText` folds characters
    outside the subsets (accent dropped, else « ? », soft hyphen removed).
  - `scripts/build_pdf_fonts.py` (fontTools, run once, outputs committed):
    `worker/fonts/Inter-{Regular,Bold}-latin.ttf`, ~40 KB each, kerning only, **no GSUB**
    (with `subset: false` Inter's `calt` made « +33 » extract as « Ň33 »), embedded with
    `subset: false`. The site, the tests and `docs-smoke.mjs` use them.
  - `dashboard.js`: libraries (parallel) + module + fonts preloaded in `requestIdleCallback`
    when Candidatures opens; `content.json` on pointerenter / focus of a ⬇ link; bundle and
    rendered file kept per key + version (+ kind, format, day for the letter); failures not
    kept; the DOCX does not wait for the fonts; User Timing `jm:*` measures.
  - Tests: render (one drawn PDF, folding, font coverage = supported set, no GSUB, < 60 KB),
    Playwright speed test (budgets, same bytes on the 2nd click, one render, ToUnicode +
    FontFile2 ×2), browser conftest `page.file_calls` for the renderer files. 1527 passed.
  - **Coverage checked** (same day): the CV typography (’ ‘ “ ” « » – — … € œ Œ æ ç é è ê ë
    à â ä î ï ô ö ù û ü ÿ É È À Ç ° • · ×), the master, the contact sheet and the 375 companies /
    1 447 titles of data/jobs.sqlite: nothing missing, the subset unchanged.
    `tests/unit/documents/test_pdf_fonts.py`: the typography and the committed fonts = a fresh
    build, byte for byte (always); the private master, contact and offers (local only, skipped
    in CI: they are gitignored), failing with the characters and code points, never the text.
    `fonttools>=4.68` in the dev extra. 1532 passed.
- **Fix prod 1102: the browser renders the documents** (2026-11-04, ADR 0019, branch
  `fix/m26-client-render`):
  - **Cause:** `renderAll` in the Worker (every CV layout variant × 3 sizes × pdf-lib) needs
    seconds of CPU; Workers Free allows 10 ms a request, `wrangler dev` does not enforce it.
    The `*/10` cron was killed inside `renderReady` (rows left `running`), the first-download
    render too (1102 on « ⬇ PDF »).
  - **Prod D1, read-only (2026-11-04, 80 rows):** `ready` 36 (none with files, oldest
    2026-11-01), `running` 15 (stuck since 2026-11-02 13:23 UTC), `failed` 29: `headline_techs`
    7, `profile_chronology` 7, `offer_gone` 6, `unknown_name` 5, `invalid_json` /
    `invented_skill` / `too_long` / `unsourced_tool` 1 each. **23 from the validator (22 codes +
    `invalid_json`), 6 `offer_gone`, 0 `api_error`, 0 `render_error`:** the cut never made an
    « Échec », it left rows `running` or `ready` without files.
  - **Worker:** `renderReady`, `renderRow`, `loadSheets`, `fileRow`, `FILE_COLUMNS`,
    `downloadDocument`, `loadFonts` and `src/fonts.js` deleted; no import of `render.js`,
    pdf-lib, fflate or fontkit from `index.js` (they are devDependencies now; wrangler `rules`
    for `.ttf` gone). New `GET /api/documents/:key/v<n>/content.json` → `loadBundle`
    `{content, master, contact}` from R2, `no-store`, 404 when not ready or a sheet is missing;
    the file routes are gone (400 like any bad key). `runDocuments` starts with `requeueStuck`
    (`running` older than `STUCK_MINUTES` = 15 → pending) and `retryCutOff` (`failed` with
    `AUTO_RETRY_CODES` = [`api_error`] and `auto_retried = 0` → pending, `auto_retried = 1`;
    **migration 0008**); counters `requeued`, `auto_retried`. `listDocuments` / `listVersions`
    drop `files`. The `*_key` columns stay, unused (`docs-smoke` still fills them locally).
  - **Dashboard:** `write_site` → `write_renderer`: `worker/src/render.js` copied to
    `assets/render.js` with its three imports rewritten to the UMD globals
    (`browser_renderer`; the ESM builds import `pako`, which has no ESM build), browser builds
    to `vendor/` (`pdf-lib.min.js`, `fontkit.umd.min.js`, `fflate.js`, from
    `worker/node_modules`, found from the repo or the cwd for `pip install .`), the two Inter
    TTFs + licence to `fonts/`; a clear `FileNotFoundError` naming `npm ci --prefix worker`.
    CSP `script-src 'self'` + the sha256 of the 8 inline scripts (`render.script_hash`,
    template placeholders `__SCRIPTS__` / `__SCRIPT_HASHES__`). `tracking.js`: `documentLinks` → `{content,
    version}`, `client.content(key, version)`, `client.bytes(url)`. `dashboard.js`:
    `fileCell(links, kind, doc, label, key)` → `href="#"` links; `downloadDocument` fetches
    the bundle and `loadRenderer()` (the three scripts injected once, `import("./assets/
    render.js")` once, the fonts once), renders the one file (`renderDocument`: `cvModel` /
    `letterModel` → `renderCvPdf` / `renderLetterPdf` / `renderCvDocx` / `renderLetterDocx`),
    saves it through a blob link named by `fileName` (`CV_`, `Lettre_`, `Cover_letter_`);
    « Rendu… » + `aria-busy` while it runs, toast « Document non téléchargé (…) » on failure.
    « Échec » keeps the code in its tooltip (`docBadge`). LICENSES.md lists pdf-lib, fontkit,
    fflate, pako.
  - **Tests:** Node 287 (270 before, the five « files » tests gone: content route shape / 404 / 401 / `no-store` / nothing stored,
    stuck row requeued and a fresh one left, `api_error` retried once then left and a validator
    code never, static walk of the Worker's imports, `render.js` without Node API;
    `cpu.test.mjs`: every route of the `index.js` header + the documents pass under **5 ms of
    CPU a call**, mean of 20 calls after a warm-up (`process.cpuUsage`; Windows ticks by 15.6 ms,
    a single call read 0 / 16 / 31 ms), and the header must list every route called; `fakeD1.run`
    returns `meta.changes`). Python 1526 (`write_site` ships renderer / vendor / fonts and
    the page names them, `browser_renderer` refuses an unknown or a missing import,
    `write_renderer` names the npm install, no wrangler `rules`; browser: « ⬇ PDF » saves
    `CV_Mohamed_Chacrone_Initech.pdf` with `%PDF-` from a mocked `content.json`, exactly one
    content call + the 6 static files and **no `.pdf`/`.docx` request**, then « ⬇ DOCX » reuses
    everything (`PK`); the letter DOCX name; a 404 bundle → toast, link usable). `conftest`
    serves the written site's `.js`/`.ttf` and records them in `page.api_calls`. ruff clean.
  - **Pre-merge pass (2026-11-04):**
    - **CSP:** `render_index` emits the 8 `<script>` blocks itself and puts their sha256 in
      `script-src 'self' 'sha256-…' ×8`; `style-src 'unsafe-inline'` unchanged. Tests: the
      hashes equal the recomputed ones (test_render); browser: the board renders with 0 console
      errors, then an injected inline `<script>` leaves `window.__cspProbe` undefined and logs
      one « Content Security Policy » error.
    - **Prompt v5 (`documents.js`, ADR 0017 amendment):** `headlineCandidates(master, offer)`
      (master skill labels the offer names, deduplicated) is told to the model in the user
      message and bounds `headline_techs` to `min(5, candidates)…6`, each in the master, in the
      offer and once. Replay on the 7 offers still in the local base: 6 named fewer than 5
      master skills (1, 2, 3, 4, 4, 4, 6) — the 5-6 rule was unsatisfiable. `TIME_CONNECTOR` =
      `puis|ensuite|then|later` only (« après/avant » carry their sense: « alternance chez Atos,
      après un PFE chez Orange » is true, recent first), and a context word two experiences share
      (`stagiaire` twice in the real master) orders nothing (`orderTerms`). No invention gate
      touched. Tests: three-skill / one-skill / no-skill offers, « après » recent-first, two
      « Stagiaire » experiences, `buildUser` carries the list. Node 291, Python 1526, ruff clean.
- **M27: recruiter inbox + due follow-ups for n8n** (2026-11-02, ADR 0018):
  - **Auth (`auth.js principalOf`):** a JWT with `email` is me (every route); one with
    `common_name` equal to the Worker secret `ACCESS_SERVICE_CN` (the service token's Client
    ID, `<hex>.access`; `wrangler secret put`, never a var: wrangler.jsonc is public) is the
    machine, allowed on `POST /api/inbox` and `GET /api/followups/due` only (403 elsewhere),
    no same-origin check for it (no `Origin` from n8n, no CSRF). Any other `common_name`
    (the token's display name included), or the secret unset → 401.
  - **`worker/src/inbox.js`:** `handleInbox` (idempotent by `message_id` → 200 `duplicate`;
    text cut to 4 000 chars by `validateInboxMessage`, subject to 200, sender domain only;
    candidates = `applied` rows joined with `data.json` `jobs` + `tracked`; Haiku with
    `INBOX_SCHEMA` `{type, confidence, interview_at, application_key, reason}`, cached system
    block with the candidates; `validateInboxVerdict` refuses a key outside the list or a bad
    date; `confidence ≥ CONFIDENCE_THRESHOLD = 0.85` and `entretien`/`refus` with a key →
    `applyVerdict` (interview + `interview_at`, or rejected; `follow_up_at` cleared), item
    `applied`; otherwise `to_confirm`; AI failure / credit / cap / no candidates / no key →
    `to_confirm` with `ai_outcome`), `listFollowupsDue` (`applied` with `follow_up_at ≤ today`,
    oldest first, title/company/url or nulls), `listInbox` (`to_confirm` + 100 handled),
    `actOnInbox` (confirm / correct / ignore; 404, 409 handled, 400). No `console` call; the
    Worker logs `inbox <state> kind=<kind> ai=<outcome>`.
  - **Budget:** billed answers (200) counted in `ai_usage` under `claude-haiku-5-5`; own cap
    `AI_INBOX_DAILY_LIMIT` (50) counted on `inbox_items` rows with a billed outcome that day
    (`settings.yaml ai.inbox_daily_limit`, `ai.inbox_confidence`, `AiConfig`, pinned by
    `tests/unit/ai/test_worker_constants.py`).
  - **D1 migration 0007:** `inbox_items`, `applications.interview_at`. `PUT /api/applications`
    accepts `interview_at`; `GET /api/applications` returns it plus `inbox`. Not mirrored.
  - **Dashboard:** `#kb-inbox` block « Réponses à confirmer (N) » (`renderInbox`, `inboxItem`:
    kind badge `.inbox-kind.kind-*`, confidence « 62 % », date, subject, « domaine → offre ·
    entreprise » or « Candidature inconnue »; Valider off when entretien/refus has no key;
    Corriger reveals application select (sent first, `T.inboxTargets`), kind select, date,
    Enregistrer; Ignorer); the Worker's answer removes the item and replaces the card's
    application. Record panel: « Réponses reçues » (`T.inboxHistoryFor`), Suivi form
    « Entretien le »; card reads « Entretien le dd/mm ». `tracking.js`: `INBOX_KINDS`,
    `inboxKindText`, `confidenceText`, `inboxSummary`, `inboxHistoryFor`, `inboxTargets`,
    `client.inboxAct`, `blank()`/`validateRecord` with `interview_at`.
  - **Tests:** Node 270 (+34: `inbox.test.mjs` 29 — principal, service token on both routes
    without Origin, 403 elsewhere, wrong CN / unset var → 401, my login everywhere, sure
    interview/refusal applied, under threshold or other kind parked, exact threshold, no key,
    idempotence with one call, 4 000-char cut, invalid key/date billed and parked, cap,
    `ai_usage` row billed only, no candidates / no key, log traps + no `console.` in inbox.js,
    validation, PUT confirm/correct/ignore/404/409/400, service token and foreign origin 403 on
    PUT, followups due, `interview_at` round trip; 5 tracking helpers), browser 13 (+3: Valider
    moves the card Envoyée → Entretien and PUTs once; Corriger at 390 → select + kind →
    Enregistrer → exact PUT body, no horizontal scroll; Ignorer, then the record's history and
    the « Entretien le » field). 1521 Python, ruff clean.
- **Tableau Candidatures: render on demand, cron auto-queue, immediate « Générer »**
  (2026-11-02, branch `fix/m26-downloads`, ADR 0017 §8 amended):
  - **Prod bug:** rows « Prêt (v1) » with no links and an empty Lettre cell. Generation marks a
    row `ready` once `content.json` is in R2; rendering is a later batch (`renderReady`, 5 rows
    `ORDER BY id`) and the client only linked on `files: true`. A row whose render failed once
    (or never ran) stayed « Prêt » and held one of the five slots.
  - **Worker:** `renderRow(env, row, fonts, now, sheets)` extracted from `renderReady` (one
    row: content → `renderAll` → four `DOCS.put` → keys in the row, or `render_error`);
    `renderReady` orders `(error_code = 'render_error') ASC, id`; `fileRow(db, key, version)`
    replaces `fileKey`; `downloadDocument` renders the row on the first request when the wanted
    key is null (`loadFonts(env)`; `env.fonts` lets the Node tests pass the bytes), 503
    `document: render failed` when it cannot. `runDocuments(env, {keys})`: pending rows of
    those offers only, no auto-queue; without `keys` the pass first calls
    `requestMissingDocuments(..., {statuses: ["to_apply"], limit: BATCH_SIZE})`
    (`counters.queued`), only when `DOCS` and the key are set. `regenerateDocuments(env, key,
    ctx)` → 201 then `ctx.waitUntil(runDocumentsScheduled(env, {keys: [key]}))`.
    `requestMissingDocuments` gained `opts.statuses` / `opts.limit`.
  - **Dashboard:** `documentLinks` links every `ready` version (no `files` check); `docBadge`
    reads « En cours… » for pending/running (long form in the tooltip); `setAppsView(appsView,
    true)` at boot so the chips follow the remembered view (the Kanban chip stayed
    `aria-pressed="true"` from the markup); `watchDocuments(keys)`: `setTimeout` loop every
    10 s (`window.__jmWatchMs` overrides it for the browser tests), 12 ticks at most, refetches
    `/api/applications`, rebuilds `track.documents` + `track.budget` only, `renderApps()` on
    Candidatures, stops when no watched key is pending/running; called after « Générer »,
    « Regénérer » and « Générer les manquants ». Toast: « Génération lancée : les liens
    apparaissent ici dans une à deux minutes. »
  - **Tests:** Node +6 (render on first download once and stored, 503 + `render_error` kept,
    fresh rows before stuck ones, cron queues 5 `to_apply` a pass and not `applied`, nothing
    over budget and a `keys` pass queues nothing, regenerate through a fake `ctx` → ready +
    one `document_runs` row); client +2 (`documentLinks` with `files: false`, `inProgress`);
    browser +2 and 2 changed (ready v1 `files: False` → 4 links and no « Prêt » badge, download
    at `/v1/cv.pdf`; remembered table view → the right chip pressed; « Générer » → 201 →
    « En cours… » → second poll `ready` → 8 links without a reload, the watch stops: exactly
    three applications calls). `open_dashboard(api=callable)` answers per call and records
    every applications call in `page.api_calls`. 236 Node, 1517 Python, ruff clean.
- **Tableau Candidatures: generate on demand, widths, direct downloads** (2026-11-02, ADR 0017
  §8 amended):
  - **Worker:** `estimatePerDocument(db)` = the mean `cost_micro_usd` of the last 20 billed
    `documents` rows (ready or failed, `cost_micro_usd > 0`; `ai_usage` only holds daily
    sums), to the cent, or `DEFAULT_ESTIMATE_PER_DOCUMENT_USD = 0.08` with no history
    (mirrored in `settings.yaml documents.default_estimate_per_document_usd`,
    `DocumentsConfig`, pinned by `test_worker_constants`); `budgetStatus` → `documents_budget`
    `{monthly_usd, spent_usd, remaining_usd, estimate_usd}` in `GET /api/applications`; `requestMissingDocuments` behind
    `POST /api/documents/missing` (Access + same-origin, 405 otherwise): one pending v1 per
    application in `KEEP_STATUSES` with no documents row, oldest first, capped by
    `floor(remaining / estimate)`, answers `{requested, skipped_budget, remaining_usd,
    documents}`; idempotent; a failed row is left to its own « Regénérer ». No pass launched.
  - **Client (`tracking.js`):** `docBadge` short form (« Échec » + `title` = code, « — » with
    no row), `missingDocuments(apps, documents)` (same rule as the Worker), `budgetSummary`
    (« 7 documents · ≈ 0,42 $ (reste 58,10 $ ce mois) », « N au-delà du budget », « Budget
    mensuel épuisé »), `client.requestMissing`.
  - **Table (`dashboard.js`):** `requestDocuments(key, button, onDone)` shared by the record
    panel and the rows; `docsCell` = one `colspan=2` cell with « Générer » (no row) or
    « Regénérer » (failed) as `.btn-sm`, only for a kept status on a listed offer; ready rows
    keep two cells with « ⬇ PDF » / « ⬇ DOCX » (`a.doc-dl`, **no `download` attribute**:
    Chromium would name the file `cv.pdf` instead of the `Content-Disposition` name); a
    `kb-table-bar` with « Sans CV ni lettre : N » and « Générer les manquants (N) » → held
    toast « Générer N document(s) · ≈ X $ (reste Y $ ce mois) ? » Confirmer / Annuler
    (Escape = Annuler) → request, the returned pending rows merged, toast with « Actualiser ».
    Offre: ellipsis + full title in the tooltip; Entreprise: « Non communiquée » (`.apps-unknown`)
    when empty; every cell has a `data-label` for the 390 block layout (« CV · Lettre »).
  - **CSS:** `table.data.apps` is `fixed` with a colgroup (company 16 %, ai 72, status 196,
    doc 126 ×2, link 76, due 150 px); Statut / docs / Relance cells `overflow: visible`;
    44 px targets at ≤ 768 px.
  - **Browser tests (`tests/unit/browser`, +4):** `open_dashboard(..., routes={(method, path):
    (status, headers, body)})` records `page.api_calls`; `accept_downloads=True`. No clipped
    element (`scrollWidth > clientWidth`) under Statut / CV / Lettre / the bar at 1440 and
    390, no horizontal scroll, tooltip = title; « Non communiquée » (the inlined data's
    company blanked through a `JSON.parse` init script); « Générer les manquants (1) » →
    toast with « 1 document · ≈ 0,07 $ », Annuler sends nothing, Confirmer posts once and the
    row turns « En attente (v1) », the button reads (0) and is disabled; « ⬇ PDF » →
    `expect_download`, `suggested_filename == CV_Mohamed_Chacrone_Initech.pdf`, `%PDF-`
    magic, one tab. Screenshots at 1440 and 390 checked by me (table, toast).
  - **Tests:** 229 Node (+3 Worker, +3 client), 1515 Python (+4 browser), ruff clean.
  - **To check on your side:** `private/contact.yaml` must hold `first_name: Mohamed` and
    `last_name: Chacrone` and have been pushed (`job-match cv push`): the Worker names the file
    from `master/contact.json` at render time; the dashboard never sees the name.
- **Fix M26: Candidatures menu shadowed; run AI and documents on demand** (2026-11-01):
  - **Fix:** the menu is `statusMenu(key, j, status)`; the filter keeps `statusSelect`.
  - **Guard 1 (Node, `dashboard-ui.test.mjs`):** no name declared twice at the top level of
    the `dashboard.js` IIFE (`var` or `function`, two-space indent).
  - **Guard 2 (browser, `tests/unit/browser/`):** Python Playwright, Chromium, in CI
    (`playwright>=1.48` in the dev extra; ci.yml `python -m playwright install --with-deps
    chromium`; without `CI` a missing browser skips). No server: `page.route` serves the
    rendered page at `http://jm.test/` and a mocked `GET /api/applications` (one application
    per board status, one whose offer is gone, a ready and a failed document, one AI run);
    console errors and `pageerror` collected. Kanban: 4 columns, a card and a `select.kb-status`
    each, « J’ai postulé » once, « Relances dues (1) ». Tableau: 4 rows, 8 columns, 4 download
    links, 2 « Échec » badges, `view=table` in the hash, back to the Kanban. 0 errors in both.
    Re-introducing the clash fails both guards (checked, then reverted). Locally once:
    `.venv\Scripts\pip install -e .[dev]` then `.venv\Scripts\python -m playwright install chromium`.
  - **Isolation:** `safeNode(key, build, fallback)` wraps every card (`appCard`) and every row
    (`appRow`, extracted from `renderAppsTable`): a throw logs `candidatures: carte illisible`
    + the key + the exception (never the record) and renders `brokenCard` / `brokenRow`
    (`.kb-card-broken`, the status menu when it still works). `renderCurrent` catches a view
    failure and shows « Affichage interrompu : recharge la page. » in the panel. Browser test:
    `Intl.DateTimeFormat.prototype.format` made to throw on one sentinel date through
    `add_init_script` (the property is an accessor: the getter is wrapped) → 3 cards + 1 broken,
    3 rows + 1 broken, exactly 2 console errors, no uncaught exception.
  - **« Lancer maintenant »:** `POST /api/ai/run` and `POST /api/documents/run` (Access JWT and
    same-origin as every write; 405 otherwise) answer `202 {started, kind}` and hand
    `runScheduled` / `runDocumentsScheduled` to `ctx.waitUntil` (`handleApi(request, env, ctx)`);
    the pass writes its usual `ai_runs` / `document_runs` row. The documents route is matched
    before `/api/documents/:key`. No lock: the AI pass is cached per hash, the documents pass
    takes pending rows by id. Dashboard: `client.runAi()` / `runDocuments()`; two buttons in
    Exécutions (« Rerank IA » header, new « Documents » section), disabled until tracking is
    `ready`; a toast with « Actualiser » (reloads tracking) on 202, `failureText` otherwise.
  - **Tests:** 223 Node (+5), 1511 Python (+6, 4 in the browser), ruff clean.

- **M26 parts 1–2: application documents** (2026-11-01, ADR 0017; amends ADR 0016 §12,
  ARCHITECTURE §10 and CLAUDE.md rule 10):
  - **Part 1, Python.** `src/job_match/documents/`: `master.py` (dataclasses, YAML → sorted JSON),
    `validate.py` (canonical skills through `normalization.skills.canonical_skill`, forbidden
    phrases from `settings.yaml documents.forbidden_phrases`, no email/phone/URL/name in the
    master, ISO dates, unique IDs), `push.py` (`npx wrangler r2 object put`, temp files deleted,
    sizes only). CLI `job-match cv validate | push [--local]`; `$JOB_MATCH_PRIVATE_DIR`.
    `DocumentsConfig` in `config/schema.py`. The real master validates: 4 experiences, 5 projects,
    18 bullets, 22 skills, 0 errors; « sans régression » and « 63 dimensions » are out.
  - **Part 2, Worker.** `worker/src/documents.js`: strict `DOCUMENT_SCHEMA`, cached system block
    (instructions + master JSON, no contact field), offer in `<offre>` with the detected language,
    `validateDocument` (bullet IDs, numbers per bullet / per master, unknown capitalised names,
    skills from the master, phrases, lengths, counts, language), one retry with the errors, then
    `failed` with a readable code; `runDocuments` (five pending rows, decision and offer re-checked,
    budget from `ai_usage` per model, 402/429 → six-hour pause, other 4xx → stopped). Migration
    0005 (`documents`, `document_runs`, `applications.sent_documents_version`, `ai_usage` rebuilt
    with `model`). Routes `GET /api/documents/:key`, `POST /api/documents/:key/regenerate`;
    `PUT /api/applications` with `to_apply` creates the first pending row, `applied` records the
    sent version; `GET /api/applications` carries `documents`. Dashboard: « Documents » block in
    the record panel with the status and « Regénérer ». wrangler: cron `*/10 * * * *`, binding
    `DOCS` (bucket `job-match-docs`), var `AI_DOCUMENTS_MONTHLY_USD`. Mirror: `ai_usage.model`
    exported, SQLite migration 0011, `ai-report` prices Haiku and Sonnet separately.
    `scripts/docs-smoke.mjs`. Tests: 23 Node (documents), 17 Python (documents), pinned tests
    updated (crons, vars, mirror, workflow export). 191 Node + 1501 Python.
- **M25: AI rerank** (2026-10-25, ADR 0016 accepted, revised from the M24 draft: the Claude API
  first, Workers AI as the fallback, run from the Worker's cron rather than the daily run).
  - **Worker (`worker/src/ai.js`, no dependency):** `scheduled` at `30 7 * * *` and `30 9 * * *`
    (wrangler `triggers`; the second pass catches a late daily run, the cache makes it free),
    reads `data.json` and `ai-profile.json` through the assets binding (D1 holds no offer
    text), picks the listed offers with a Python score ≥ `thresholds.min_score` without a
    verdict for `(key, ai_hash, PROMPT_VERSION)`, best score first, the wrangler var
    `AI_DAILY_LIMIT = "100"` billed calls a day (HTTP 200 only, since 2026-11-01; `ai_usage` counters; `DAILY_LIMIT`
    in ai.js is the fallback). Every pass writes an `ai_runs` row (outcome, HTTP status,
    provider, counters); any 4xx that is not a quota (401, 404, 400 schema…) stops the run with
    `outcome = stopped` and the status alone, shown in red under « Rerank IA » in Exécutions.
    `AI_PROVIDER=workers_ai` (dev `--var`) forces the fallback for the smoke test.
  - **`scripts/ai-smoke.mjs`:** local `wrangler dev --test-scheduled --var AI_DAILY_LIMIT:3`,
    triggers `/__scheduled` (or `/cdn-cgi/local/scheduled`), real Claude and Workers AI calls
    (Workers AI is always remote in local dev, assets always local, D1 local), prints counters
    and codes only, rows in the local D1. `--fallback`, `--reset`. Not run by me (real API).
    - **Claude API:** plain `fetch`, `claude-haiku-5-5`, `anthropic-version: 2026-10-21`,
      `output_config.format` json_schema (strict, `additionalProperties: false`) +
      `effort: low`, one cached system block (barème + anonymous profile, sorted keys).
    - **Fallback:** 402, a 400 naming the credit, or 429 → Workers AI
      (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`, binding `AI`, json_schema) for the rest of
      the run; a 5xx or invalid JSON → one retry then the offer is skipped; a refusal is not
      retried. Without a key and a binding the cron counts an error and stops.
    - **D1 migration 0004:** `ai_verdicts` (unique on job_key + hash + prompt_version),
      `ai_usage`, `disagreements` (`gap` > 25 points, `off_topic_strong`).
    - `GET /api/applications` adds `ai_verdicts` (latest per offer, reasons parsed).
    - Logs: counters only (`eligible, candidates, cached, scored, invalid, refused,
      skipped_cap, fallback, errors, skipped_no_profile, disagreements`); `ai.js` has no
      `console` call, and a test spies on the log for the key, the offer and a reason.
  - **Python:** `ai/summary.py` (`skills_summary`: preferred skills with a fort/moyen band,
    negative skills, years, contract types, `mobility` france/departements; a trap profile
    proves nothing personal leaks), written by `write_site` to `site/ai-profile.json` only
    (never in the page nor in `data.json`; `job-match dashboard --no-ai-profile` skips it);
    `data.py ai_hash` = sha256(normalized title + description_excerpt); migration
    `0010_ai_mirror.sql` + `tracking import --ai-verdicts --ai-usage --disagreements`
    (validated row by row, `AiRepository.replace_all`); `settings.yaml ai:` block
    (`AiConfig`) kept equal to the Worker constants by `tests/unit/ai/test_worker_constants.py`;
    `daily.yml` « Export tracking » exports the three tables.
  - **`job-match ai-report [--since] [--out]`** (`ai/report.py`): 7 days of disagreements
    ranked (hors_sujet on a strong offer first, then the gap), my latest Tri verdict on each
    and whom it sides with, counts by kind and title family, the profile skills most present,
    usage and a cost upper bound, then a correction prompt for Claude Code (10 largest, the
    question about `title_relevance`, "do not apply"). Writes `data/ai-report-<date>.md`,
    local, never committed. Nothing is applied.
  - **Dashboard:** `triage.js aiOf` (a verdict counts only for the row's current hash),
    `rankScore` (AI score when it exists, Python otherwise) orders the Tri after the Nouveau
    rows; `hors_sujet` leaves the Tri and the sidebar count and stays in Offres behind the
    « Avis de l’IA » select (`ia=` in the hash, allow-listed); « IA 84 » badge on the card and
    in the Score cell (tinted by level); « Selon l’IA » block under the Relevé (card and
    record): score, level, reasons, red flags as warning pills. The Offres filter panel is a
    wrapping flex row now (the nine fields no longer clip the section chips at 1280/1440).
    DESIGN.md updated.
  - **Cost (ADR 0016):** about $0.0003 a call, $0.03 a day for 100 offers, about $0.90 a
    month; Workers AI fallback about 8 000 of the 10 000 free neurons for 100 offers.
  - **Verified** with playwright-cli at 1440 and 390 on the test seed, `/api/` mocked with
    three verdicts (fort 84, tenter 62, hors_sujet 18 on the strong offer): Tri 2/2 with the
    IA 84 card first, the badge and the « Selon l’IA » block, Offres `ia=hors_sujet` showing
    the one hidden offer with « IA 18 » in red, the record panel block, no horizontal
    overflow, 0 console errors. Screenshots stay in the session scratchpad.
  - **Tests:** 162 Node (25 new: request shape, cache by hash and prompt version, daily cap,
    402 / 400-credit / 429 fallback, Workers AI failing too, retries, refusals, disagreements,
    no profile, the log, triage order, aiBand), 1471 Python (summary anonymity, mirror
    validation, hash, profile file, workflow, constants, report), ruff clean.
- **Tri: counters and record panel on demand** (2026-10-24). DESIGN.md "Counters".
  - **Header:** `N / total restantes · lot X de Y` (`triage.js triProgress`). Both numbers shrink with each decision, and the bar fills with the batch.
  - **Sidebar:** the five counters come from `triage.js sidebarCounts`. `triage.test.mjs` checks the invariants: Tri ⊂ Offres, Tri + triaged ≥ digest = Offres ≥ digest, and one decision takes one offer out of the Tri.
  - **Record panel in the Tri:** it opens only on a click on the title or `↵`, a decision closes it, and there is no `fiche=` in the hash. It leaves out the description the card already shows.
  - Checked at 1440 and 390 with `/api/` mocked: 20/84 → 19/83 → 18/82, sidebar Tri 84 → 82, Candidatures +1 after Garder.
- **M24: scoring that tells offers apart** (2026-10-22). Diagnostic: docs/diagnostics/m24-scoring.md, on a prod copy and the D1 verdicts.
  - **Before:** 284 of the 586 eligible offers scored 50–54 (IQR 13). « Responsable / agent d'exploitation » (logistics, hospitality) were the most frequent titles, all at 50. They came in through the `exploitation` prefix in `target_title_keywords`.
  - **`scoring/title.py` + `title_relevance`** (settings.yaml):
    - core +20 (DevOps, SRE, cloud, platform, infra, Kubernetes…), and a core term protects the title, unless it also names a `core_overrides` role (commercial, sales, ingénieur d'affaires, business developer, product owner, chef de projet, account manager, recruteur): then it is other −15, never vetoed;
    - off_domain (trades) → veto at the gate, reason `TITLE` (recruitment, mechanics, hardware, data manager…);
    - off_domain_sectors (transport, marketing, logistique, hôtel, restauration…) → veto only without a core or near term;
    - near +10 (systems / network, IT operations, IT production);
    - other −15.
    - It replaces `title_bonus` when `core` is set.
  - **`normalization/sections.py`:** a preferred skill asked for under « Profil / Compétences… » counts ×1.5 (`scoring.profile_section_multiplier`), rounded half up.
  - **Thresholds:** `strong_threshold` 70 → 80 and `digest.min_score` 60 → 55. The Tri queue (`triage.js triageQueue`) starts at `digest.min_score`.
  - **The page:** `score.js` and `EXPLAIN_FR` read the new lines (« titre : métier visé +20 », « kubernetes (demandée au profil) »).
  - **Check of 40 random exclusions + the 52 that cite ≥ 3 profile skills:** two false negatives (Secure Transport, data engineer / marketing), fixed by the sector tier.
  - **After the reprocess on the copy:**
    - IQR 38 instead of 13; 756 offers vetoed for TITLE;
    - Tri (open, untriaged) 624 → 330 (−47 %): core 221 → 221, near 104 → 100, other 251 → 9, off-domain 48 → 0;
    - kept vs dropped offers 68.8 vs 49.3, instead of 65.2 vs 56.1; 7/7 kept offers ≥ 55;
    - the email digest goes up, 209 → about 300 eligible offers over the window, nearly all relevant (`min_score: 60` is the knob).
  - **`tracking import`** accepts a UTF-8 BOM (PowerShell's `>`).
  - **`scripts/diagnose_scoring.py`:** aggregates only.
  - **ADR 0016** (AI rerank, design only): Workers AI Llama 3.3 70B in JSON-schema mode, hash cache, daily cap and Python fallback, anonymous skills summary, a weekly disagreement report that turns into a Claude Code prompt I review. GitHub Models has been retired since 2026-07-30.
- **Redesign phase 3, step 1b: a Tri card worth reading** (2026-10-22). ADR 0015 §7.
  - **`data.py`:** `description_excerpt` carries the whole description, up to `DESCRIPTION_MAX = 5000`. Line breaks and list items are kept, the markup stripped, the key unchanged.
  - **Weight, on the local DB (154 offers):**
    - `data.json`: 593 KB → 1 010 KB (gzip: 77 → 200 KB);
    - `index.html`: 707 KB → 1 136 KB (gzip: 132 → 255 KB).
  - **`description.js` (pure):**
    - finds the usual sections (56 % of the local descriptions name them), the bullet lists and the paragraphs;
    - reads a salary only from an explicit line (66 offers);
    - renders through the safe `el` builder.
  - **Card:**
    - the facts block (Poste, Entreprise, Expérience demandée, Lieu, Contrat, Salaire if stated, Publiée);
    - the description in sections, with no truncation;
    - its content scrolls inside the card (↑ ↓ and Page ↑ ↓ too), and the bar stays fixed;
    - the card is as tall as its content, so there is no empty space at the bottom; the card behind takes the same box.
  - **Relevé:**
    - collapsible, closed by default, as one summary line (score, band, gap to forte);
    - its state kept in `localStorage` (try/catch);
    - inside it, a counter for the profile skills missing from the offer and the skills the offer names that the profile lacks.
  - **Reason banner:** « Dernière offre écartée : <titre> ».
  - **Record panel:** « Description de l’offre » uses the same layout.
  - **Tests:** the excerpt (lines, cap, XSS), plus `description.js` (sections, lists, salary, and hostile text that stays text through a recording `el`). The "never parse HTML" check now covers every script.
- **Redesign phase 3, step 1: shell + Tri** (2026-10-22). ADR 0015; DESIGN.md is rewritten as the single system.
  - **New assets:**
    - `tokens.css` (Radix slate/violet, dark only) and `app.css`;
    - `lucide.js` (43 icon nodes, built with `createElementNS`, generated by `scripts/build_lucide.py`);
    - `score.js` (« Relevé »: start, weights and total, read from the explanation lines; no start line when the score is capped);
    - `ui.js` (el, kbd, View Transitions, FLIP, drag physics with inertia, ledger, skeletons);
    - `palette.js` (Ctrl/⌘K + `?` help).
  - **`write_site`:** it copies `fonts/InterVariable-latin.woff2` and `LICENSES.md` (CSP `font-src 'self'`). The PWA icons are redrawn in violet-9.
  - **Shell:**
    - the sidebar uses real links; a phone tab bar with a Tri badge;
    - G+T/C/O/L/E; view changes through the View Transitions API;
    - the toast slides in, and sits at the top on phones;
    - theme toggle hidden, `theme-color` follows the theme.
  - **Record panel:**
    - split column at ≥ 1280 px, overlay with the page inert below;
    - `fiche=<key>` in the hash;
    - order: excerpt, ledger, Pourquoi (open), tracking.
  - **Tri:**
    - the card follows the finger and leaves at the release speed, or springs back; the next card rises; undo flies it back;
    - the ledger cascades and counts up as the card arrives;
    - the reason step sits above the buttons (1–4; the next decision skips it);
    - the title opens the record;
    - the card scrolls inside itself on phones.
  - **Kept as they were:** the retry queue, the pending overlay, `beforeunload`, the batches and undo.
  - **AUDIT:** 12 findings fixed (P1-5, P1-8, P1-9 in Tri, P2-6 to P2-10, P2-22, P3-6 to P3-8, P3-10), P2-26 partial, P1-6 deferred. Journey A went from 26 to 20 actions; journey S from 4–5 clicks to 0.
  - **Tests:** `test_render.py` rewritten for the shell (dark only, nav links, font + CSP + licences), plus `worker/test/dashboard-ui.test.mjs` (8 tests). Browser checks were made on fake data with a mocked `/api/`:
    - flick and keys, reasons, undo, spring-back;
    - split / overlay, inert, deep link;
    - palette, help, `G` `C`;
    - offline, then a second tab flushes the store;
    - reduced motion: 0 running animations.
- **UX audit + P1 fixes** (2026-10-21): `docs/design/AUDIT.md`. The views and 3 journeys were
  walked on fake data (1440 and 390, dark and light) and the findings ranked P1/P2/P3. Fixed:
  - **P1-1:** the follow-up question after "J'ai postulé" is asked in a held toast ("Relancer
    le 28/10 · Autre date · Non · Annuler"), focused, with Escape = Non. It was inside the
    moved card, off-screen. "Autre date" saves only on Enregistrer or Enter.
    - `showToast(text, actions, opts)` now takes several actions;
    - `applyChanges` / `setRecord` take an optional `ask`.
  - **P1-2:** the Offres search is word-based and accent-folded, any order, over title +
    company + every posting's location (`tracking.js` `fold` / `queryWords` / `matchesWords`).
    Placeholder: "ex. orbital kubernetes".
  - **P1-3:** after a drop, « Pourquoi écarter « titre » ? » plus the chips replace the Tri
    buttons (sticky on phones), and never show at batch end.
  - **P1-4:** the Tri card meta line shows "N ans requis" or "années non précisées".
  - **P2-11:** the pending banner counts offers (`triage.pendingOffers`), not calls.
  - **P2-16:** no `aria-live` on `.kpis`.
  - **Tests:** Node tests for the search (3) and `pendingOffers` (1); one render test. Journeys
    re-run (counts in AUDIT.md "Fix status").
  - **Open:** P1-5 to P1-7, and every P2/P3 except the two above.
- **M23 follow-up: guidelines pass + persistent pending queue** (2026-10-21):
  - **Pending actions survive a reload:**
    - `triage.retryQueue(send, onDrop, storage)` + `localStore("jm.pending.v1")`, every
      `localStorage` call in try/catch; a missing store, bad JSON or a full quota fall back to
      memory;
    - `validOp` keeps only save/decide/undecide with a valid key, status or label, and an id;
      at most 200 actions;
    - on load the pending saves are overlaid on the statuses and flushed; `beforeunload` warns
      while any are pending.
    - 5 Node tests cover persist/clear, partial flush, malformed entries, a throwing or full
      store, and the cap.
    - Browser: writes offline → 3 actions → reload (the warning fired) → still 3 pending, the
      swiped cards did not come back → online → D1 has them, the store is cleared, no warning.
  - **Web Interface Guidelines pass on Tri and Candidatures** (full rule list from
    vercel-labs, 1440 and 390, dark and light). Fixed:
    - focus moves to the next card when the focused card leaves;
    - an action during the fly-out finishes it first (interruptible; two fast presses = two
      cards);
    - `<kbd>` hints are `aria-hidden`;
    - the reason bar is announced and closes with Escape;
    - "Chargement du suivi…" with the buttons disabled while tracking loads;
    - progress uses `transform: scaleX`, with `aria-valuetext`;
    - kanban dates through `Intl.DateTimeFormat`;
    - specific prompt labels (Relancer le 28/10 · Autre date · Pas de relance);
    - `aria-label` on the Offre links; `name` on the menus and the date field;
    - errors say what to do next;
    - `text-wrap: balance/pretty` on titles; hover states on the cards;
    - no text selection during a drag;
    - safe-area bottom on the sticky controls and the toast;
    - `overscroll-behavior: none` for fine pointers only;
    - `min-width: 0` on flex children.
    - Kept on purpose:
      - sentence case, not Title Case (a French page);
      - "J'ai postulé" / "je maîtrise" in the first person (your wording);
      - no `inert` on a dragged card (it would drop its pointer capture);
      - the Tri position is not in the URL (session state);
      - no virtualization (columns well under 50 cards);
      - hover colour transitions stay (they are not motion).
- **M23 — Tri (swipe) + Candidatures + PWA** (2026-10-21, ADR 0014):
  - **Navigation:** Tri · Candidatures · Offres · Leads · Exécutions; the old `#today`, `#jobs`
    and `#runs` hashes are aliased. The Offres filters travel in the hash whatever the tab;
    phones get a sticky "Filtres (n)" bar.
  - **Tri:**
    - `assets/triage.js` (pure, Node-tested): `triageQueue` keeps to_review rows, the latest
      jobs run first, then collected_at descending, then score;
    - batches of 20, `topReasons`, `swipeRecord`, an undo stack of 5, and a retry queue
      (5xx/network retried, 4xx dropped);
    - Pointer Events swipe (30 % or a flick), ← → Z and Entrée keys, the buttons;
    - only the current and next cards are rendered; reduced motion is read live;
    - an `aria-live` region announces each action;
    - the reason bar (4 verdicts, `location` new) attaches to the swipe; undo also deletes its
      decisions.
  - **Candidatures:**
    - a kanban (to_apply, applied, interview, rejected): Pointer Events drag on fine pointers,
      a status menu everywhere;
    - "J'ai postulé" → applied + applied_at, then the prompt "Relance le +7 ? Oui · Changer ·
      Non";
    - due follow-ups on top;
    - `data.json` `tracked` holds applications whose offer is closed or old
      (`JobRepository.list_tracked`).
  - **Worker/D1:**
    - migration `0003_decision_location.sql` rebuilds `decisions` with `location`;
    - new route `DELETE /api/decisions/:id` (400 bad id, 404 unknown, 403 foreign origin);
    - `LABELS` updated in four places.
  - **data.json:** `description_excerpt` (tags and entities removed, 600 characters or less, cut
    at a word); a test checks that no dashboard script uses an HTML sink.
  - **PWA:**
    - `manifest.webmanifest` (standalone, `./#tri`), icons from `scripts/build_icons.py` (pure
      Python PNG), `crossorigin="use-credentials"` for Access, CSP `manifest-src`;
    - no service worker, so nothing caches data.json.
  - **Verified** with wrangler dev, a local D1 and the Access proxy, using playwright-cli at
    1440 and 390, dark and light:
    - → keep (to_apply + good_fit in D1);
    - ← drop + "Lieu" (location verdict);
    - Z Z undo (both records back, decisions deleted);
    - a mouse-drag swipe;
    - offline → "2 actions en attente" → Réessayer flushes;
    - 20 cards → "Lot terminé";
    - J'ai postulé + Oui → applied_at today, follow_up +7;
    - a drag to Entretien;
    - filters kept across Tri → Offres;
    - Filtres (2) at 390; the manifest loads; reduced motion swaps instantly;
    - 0 console errors (apart from the deliberate offline aborts), no overflow, 56px buttons.
    - Fixes from the screenshots: the next card peeks, reason chips lost the section dot, the
      kanban select is sized to its content, undo corrects the session counts. The scratch D1
      was emptied afterwards.
- **Dashboard refinements** (2026-10-21, post-M22):
  - **Aujourd'hui:** the rule was already "canonical, not closed, strong/eligible/stretch,
    to_review or to_apply, plus follow-ups due". The local build shows 154, not the 387 that was
    reported, which must come from another snapshot. Fixed: the tab counter counted a queued job
    with a follow-up due twice; `tracking.todayCount` counts each one once.
  - **French UI everywhere** (tabs, KPIs, columns, form, save states, banners, leads, runs,
    statuses, verdicts, validation, `fr-FR` dates, units with a non-breaking space). The scorer's
    explanation lines are translated for display only (`frExplanation`). A render test scans the
    markup and the scripts for English labels.
  - **Quick actions** on every row ("À candidater", "Ignorer"):
    - saved optimistically through `saveRecord`;
    - a toast "Offre ignorée · Annuler" for 5 s (held while hovered or focused);
    - Annuler puts the previous record back;
    - a refused save reverts and offers Réessayer.
  - **Details:** tracking form → meta line → postings (when grouped) → "Pourquoi cette offre ?"
    as a `<details>` closed by default, with counts in its summary. Each block shows chips; a
    click reveals the sentence. The weight reads "poids +3" with a tooltip.
  - **Grouping:** `data.py` `group` = normalized employer + normalized title; `tracking.groupJobs`
    merges a group across two or more departments into one row (best score in front,
    "N dép.", the most advanced status by `STATUS_RANK`). Each posting keeps its own status in
    the details. Ignorer applies to every posting, À candidater to the representative.
    The local data has 0 such groups; verified on a seeded copy (3 departments).
  - **Aliases:**
    - `gitlab: [gitlab ci, gitlab-ci, gitlabci, gitlab ci/cd]` and
      `elk: [elastic stack, kibana, logstash]`;
    - vocabulary: `gitlab ci` → `gitlab`, kibana/logstash removed, `elk` added;
    - a test fails when a vocabulary term is another term's alias;
    - the profile audit found one overlap: the profile lists both `gcp` and `google cloud`
      (+3 each), and the alias makes one "Google Cloud" mention count both. Not changed (the
      profile is private), to decide;
    - scores are unchanged (gitlab already matched inside "gitlab-ci"); only the "non trouvé"
      lists got cleaner.
  - **Closure check:** it exists (M20) and runs daily. The 30/09 offer was checked open on
    19/10. A live probe of the 10 oldest visible France Travail offers (10 calls) found 3
    closed, now marked; all 10 were already past the 45-day cut-off, which stays.
  - **Verified** with playwright-cli at 1440 and 390, dark and light:
    - counts unique;
    - Ignorer → toast → Annuler restores D1;
    - a forced 500 → "Non enregistré (le serveur a échoué) · Réessayer";
    - the panel starts closed, a chip opens its sentence, the "poids" tooltip;
    - a grouped row with 3 postings;
    - 0 English labels, 0 clipped numbers at 1280 and 1440, no overflow, 0 console errors.
    - Web Interface Guidelines applied: `touch-action: manipulation`, non-breaking spaces,
      scroll padding under the toast.
- **Fixed table columns + RQTH-specialised recruiters** (2026-10-21, post-M22):
  - **Dashboard:** at about 1800px the Score and Posted cells clipped ("8" for 87, "19 Oct 2…").
    - Cause: every `td` has `max-width: 0; overflow: hidden`, and `min-width` on table cells
      is ignored with the automatic layout.
    - The three job tables are now `data fixed` with a `<colgroup>`: fixed widths for dept,
      contract, score, years, status, date, age, due and link; Company 20 %; Title takes the
      rest.
    - Numeric and date cells use tabular figures.
    - Posted and follow-up dates are short (`fmtShortDate`, "19/10") with the full date as a
      tooltip; the details meta line shows "posted"/"collected" in full.
    - Title and Company carry a `title` tooltip.
    - playwright-cli at 1280, 1440, 1800 and 390: 0 clipped numeric cells out of 616, no
      horizontal overflow, 0 console errors. Not fixed (already there before this change):
      at 1280 the third section chip ("Stretch") is hidden under the Department select in
      the filter panel.
  - **`eligibility.rqth_recruiters`** (`settings.yaml`: Talents Handicap):
    - `reserved.rqth_recruiter` matches the company name (whole term, accent-insensitive:
      "Forums Talents Handicap"), or one sentence naming the recruiter together with
      "accompagn… recrut… handicap/RQTH". Merely citing the forum does not count.
    - `end_client` reads "L'entreprise X recherche|recrute" or "pour le compte de (notre
      client) X".
    - The gate adds `RESERVED_RQTH` plus the note "publié par Talents Handicap (recruteur
      spécialisé RQTH) — le poste peut exister en direct chez <client>". It is active only
      while `exclude_rqth_reserved` is on.
    - Rejected rows keep the note in a breakdown made only of explanations
      (`pipelines/jobs._rejected_breakdown`). `RunSummary.rqth_recruiter` /
      `rqth_end_client` hold counts only, and the CLI prints them.
  - **Measured before the change** (337 eligible/stretch): 117 jobs, made of 106 with the
    boilerplate sentence (83 eligible, 23 stretch) and 11 with the company name only;
    16 of them strong. Only one recruiter name was found (Talents Handicap); the end client was
    named in all 106 sentence matches.
  - **Local reprocess:**
    - RESERVED_RQTH 377 rows across the whole DB, 310 of them with the end client named;
    - eligible 231 → 142, stretch 106 → 78, strong 53 → 35;
    - dashboard 265 → 154 jobs.
  - 8 new tests; the full suite (1361) is green.
- **One D1 entry + RQTH-reserved gate** (2026-10-21, post-M22):
  - `wrangler.jsonc` has a single D1 entry: binding `DB`, `database_name` `job-match`, the
    real id, no `remote` key. `daily.yml`, README and ADR 0012 say `job-match`. The wrangler
    test checks the name, a non-placeholder UUID and the absence of `remote`.
  - **Measured first** (local DB, read-only, 337 eligible/stretch jobs):
    - 0 restrictive in eligible/stretch, and 0 in all 1670 rows; there is no RQTH or BOETH
      mention at all.
    - 122 inclusive only: Talents Handicap boilerplate 106, "ouvert(s) aux" 22,
      handi-accueillant 7, "accessibles aux" 1.
    - 15 more with other inclusive wording ("nous valorisons et encourageons les
      candidatures…", "référente handicap").
  - `eligibility/reserved.rqth_reserved` tests each sentence on its own
    (`normalization/skills.sentences`) against the restrictive patterns.
    - Negations do not count ("n'est pas réservé").
    - "uniquement aux bénéficiaires" counts only with a disability word in the same sentence.
  - `RejectionReason.RESERVED_RQTH`, applied by the gate when `settings.yaml`
    `eligibility.exclude_rqth_reserved: true` (`EligibilityConfig`, bool only, default off).
  - 33 tests, using real-looking restrictive, inclusive and guard sentences.
  - Local reprocess: no RESERVED_RQTH; eligible 231, strong 53, stretch 106, unchanged.
  - 1353 tests, ruff clean.
- **"Pourquoi cette offre ?" + calibration** (2026-10-21, M22, ADR 0013):
  - **Evidence in the breakdown JSON** (no migration; old rows load with empty defaults):
    - `normalization/skills.find_skill` and `snippet`: the sentence around a match, at most 160
      characters, with "…" when cut. "node.js" is never split, and a bullet marker is stripped.
    - `NativeRuleScorer(aliases, vocabulary)` records `evidence`, `weights` and `unlisted`
      (vocabulary skills that are not in the profile; they never change the score).
    - `ScoringBreakdown.experience_detail` is `{required_years, basis, sentence,
      excludes_apprenticeship}`.
      - `basis` (`ExperienceBasis`) is explicit / seniority / unknown / not_mentioned, decided by
        the gate (`_basis`).
      - The sentence comes from `ExperienceRequirement.sentence` (`parser.sentence_of`), or from
        `infer_seniority` for a keyword.
  - **Vocabulary:** `config/skill_vocabulary.yaml`, 60 terms, loaded by `load_skill_vocabulary`.
    Its aliases are in `aliases.yaml` (gitlab-ci, gitlabci, argo cd, postgres…).
  - **Skill overrides:**
    - D1: `worker/migrations/0002_skill_overrides.sql`.
    - Worker: `PUT` / `DELETE /api/skill-overrides/:skill` (lowercase, at most 40 characters,
      same auth and origin rules); `GET /api/applications` also returns `skill_overrides`.
    - `fakeD1` now applies every migration.
    - Mirror: migration `0009_skill_overrides_mirror.sql`; `tracking import --skill-overrides`
      skips names outside the vocabulary and writes `overrides_changed=true|false` to
      `$GITHUB_OUTPUT`.
    - `config/loader.apply_skill_overrides` adds them as preferred skills with
      `scoring.override_weight: 2`. Called by `run` and `reprocess` (`cli._with_skill_overrides`);
      only the count is printed.
  - **`daily.yml`:**
    - Set up Node, Apply D1 migrations and Export tracking (3 exports) now run right after
      Restore DB, before the jobs pipeline.
    - New step "Reprocess for skill overrides", only when `overrides_changed == 'true'`:
      `reprocess --since <today − max_age_days> --limit 0`.
  - **Dashboard:**
    - `data.py` adds `why` per job: skills, unlisted, lowered, experience, each sentence capped
      at 240 characters.
    - `dashboard.js` `whyPanel`, five blocks: Compétences détectées (plus "absentes, sans effet
      sur le score"), Non trouvé dans ton profil with "je maîtrise" / Annuler, Expérience with
      a confidence badge, Ce qui a baissé le score, and Ton avis (the verdict pills moved here,
      with their own save state).
    - "Toutes les explications" is folded.
    - `failureText` is shared, so a verdict save now gives the friendly 401/5xx message too.
    - `tracking.js` adds `client.overrideSkill`. DESIGN.md has four new components.
  - **`job-match calibrate [--since]`** (`calibration/report.py`,
    `ApplicationRepository.list_latest_decisions`):
    - reports the precision of strong, the score distribution per label (10-point bands), rule
      lift on off_topic, and the unlisted skills on missing_skill jobs;
    - suggests (threshold at recall ≥ 0.5, lower a preferred weight at lift ≥ 2, add a skill
      named on ≥ 3 missing_skill jobs) only from 10 verdicts on, and never writes config;
    - local only.
  - **Local reprocess (1670 jobs):**
    - 337 scored. Basis: explicit 94, not_mentioned 183, seniority 48, unknown 12.
    - 138 jobs carry unlisted skills (gitlab ci 41, java 34, kafka 18, openshift 18…).
    - Scores are unchanged by construction.
  - **Verified:**
    - `wrangler dev` with a local D1 (scratch config holding only the `DB` binding) behind
      `dev-access-proxy.mjs`, driven by playwright-cli at 1440 and 390, dark and light:
      - "je maîtrise" → D1 row;
      - forced 500 on Annuler → revert + Retry → deleted;
      - verdict stored with `score_at_decision` 92;
      - a `<img onerror>` / `<script>` snippet shown as text, `__xss` unset;
      - 44 px targets on mobile, no horizontal overflow, 0 console errors apart from the forced
        500.
    - Local D1 export → import printed `(changed)` and `overrides_changed=true`, and the
      reprocess gave datadog +2 on 9 jobs. The mirror was then reset to empty and reprocessed.
  - Tests:
    - 73 Node tests;
    - Python tests: evidence/basis/overrides/vocabulary (18), mirror overrides (9), why
      (4), calibrate (6), workflow, enums (the skill pattern agrees across D1, Worker and
      Python; the vocabulary passes it).
    - ruff clean. 1 test fails, unrelated to M22 (Known issues).
- **Application tracking** (2026-10-20, M21, ADR 0012; M20 was the closure check):
  - **D1** (`worker/migrations/0001_tracking.sql`):
    - `applications(job_key PK, status, applied_at, follow_up_at, note ≤ 2000, cv_url,
      updated_at)`;
    - `decisions(id, job_key, label, score_at_decision, created_at)`;
    - `job_key` = `source:source_job_id` (`tracking.constants.job_key`; `data.py` adds `key`).
  - **Worker** (`worker/src/`, no deps; `wrangler.jsonc`: `main`, `run_worker_first: ["/api/*"]`,
    D1 binding `DB`):
    - routes: `GET /api/applications` (+ latest verdict per job), `PUT
      /api/applications/:key` (upsert), `POST /api/decisions`;
    - every call verifies the Access JWT (RS256, JWKS cached 1 h with at most one refetch a
      minute for an unknown kid, `aud`, `iss`, `exp`/`nbf` ± 60 s); missing → 401, keys
      unreachable → 503, secrets unset → 500;
    - same-origin only (writes need `Origin`), JSON with a body ≤ 8 KB, no CORS headers;
    - validation: unknown fields, enums, real dates, `https:` CV links without credentials;
      errors never echo input.
  - **Dashboard** (`assets/tracking.js` pure logic + `dashboard.js`; CSP `connect-src 'self'`):
    - "Aujourd'hui" is the default tab: KPI strip, "Relances du jour", then the queue of
      untracked/to_review/to_apply jobs, to_apply first;
    - Jobs tab: Status column (sortable) and filter (`st=` in the hash);
    - the details form is optimistic, reverts on failure, offers Retry and shows field errors;
    - the note saves after 800 ms or on blur; `beforeunload` warns while a save is pending;
    - a banner appears when opened from a file or when the API fails. DESIGN.md has the new
      components.
  - **Mirror and digest:**
    - migration `0008_tracking_mirror.sql`;
    - `tracking/mirror.py` validates every row like the Worker and replaces both tables in one
      transaction; a malformed export writes nothing;
    - `job-match tracking import` prints counts only;
    - `list_unnotified` leaves out jobs whose status is not to_review/to_apply;
      `ApplicationRepository.list_followups_due` (not rejected/ignored, oldest first, offer
      joined when still stored);
    - the digest opens with "Relances du jour" (no note, no CV link), sends even when it only
      has follow-ups, never marks them, and counts them in the subject.
  - **`daily.yml`:**
    - "Set up Node" moved up;
    - "Apply D1 migrations" and "Export tracking" run after the pipelines and before the
      VACUUM, both `continue-on-error`;
    - the export goes to a `umask 077` temp dir that is removed on exit and never printed.
  - **Tests:**
    - `worker/test/*.test.mjs`: 68 Node tests, a fake D1 over `node:sqlite` running the real
      migration, a real RSA key; run by `tests/unit/test_worker_js.py`, and `ci.yml` installs
      Node 22;
    - Python tests: mirror, enums agreeing across SQL/Worker/JS/Python, digest exclusion and
      follow-ups, workflow order, wrangler config.
    - 1280 tests, ruff clean.
  - **Verified locally:**
    - `wrangler dev` with a local D1 behind `scripts/dev-access-proxy.mjs` (signs a JWT, serves
      the JWKS, injects the header; `.dev.vars` is gitignored);
    - API without a JWT or with a forged one → 401, foreign Origin → 403, `http:` CV → 400;
    - playwright-cli at 1440 and 390, dark and light: save → "Saved", forced 500 → error,
      revert and Retry, a `<img onerror>` note shown as text, 0 console errors, no overflow;
    - layout fixes from the screenshots: min widths on status/score/date, link-ink "To
      apply", "Ignored" struck through instead of tertiary ink, 44 px targets on mobile.
- **Compressed single-commit DB snapshot** (2026-10-20, ADR 0011): the data repo had a
  27.3 MB `jobs.sqlite`, 26 commits, 9.2 MB packed. `job_match.persistence.snapshot`
  restore (gunzip, legacy plain file read once) / publish (deterministic gzip, skip if
  identical, rotate to `jobs.prev.sqlite.gz`, parentless commit force-pushed to `main`,
  `::error::` + exit 1 and no push over 90 MB). `daily.yml` Restore/Push steps call it; the
  VACUUM step is unchanged and runs before. Local DB: 11.7 MB → 2.6 MB gz (4.5×, 0.4 s).
  Tests use a real bare repo in tmp_path. **One-time cleanup pending** (manual, see the
  session notes / ADR 0011): delete and recreate `job-match-data` after the first new run,
  or wait for GitHub GC.
- **Raw payloads stored** (2026-10-20): `raw_payloads` existed since 0001 but nothing wrote it.
  - `run_jobs` stores each fetched item right after `to_job` (not in dry run), as canonical
    JSON (sorted keys, compact, `default=str`), via `RawPayloadRepository.save_if_changed`:
    skipped when identical to the latest row for that offer. `save` now returns whether a row
    was inserted (one copy per item per run), so `raw_stored` counts real rows.
  - `adapters/jobs/base.source_payload` drops the adapters' own `_jm_*` annotations first:
    with `_jm_query` kept, an offer returned by "devops" and "devsecops" differed every run.
  - `prune(now - raw_payloads.retention_days)` after the closure check (`settings.yaml`
    `raw_payloads.retention_days: 60`, `RawPayloadsConfig`, positive int). No VACUUM.
  - `RunSummary.raw_stored` / `raw_pruned` in `summary_json` and the CLI summary; not in the
    dashboard `RUN_KEYS`. Payloads are never logged (only counts and the exception type).
  - Local DB: 8.3 MB (0 raw rows) → 12.6 MB after real runs; 582 offers stored at 4.3 KB avg
    (2.5 MB); an immediate rerun stored 0. Projection: ~0.8 MB/day of new offers, ~50 MB at
    60 days (more if offers change often). Lower `retention_days` if the DB push gets slow.
  - README "Lessons from production": the "Un anglais" → 1 an row. 1211 tests, ruff clean.
- **Experience parser fix** (2026-10-20, post-M20): job 171 ("Minimum 5 ans … (hors stage et
  alternance)") was ELIGIBLE because `_PLAIN_RE` read "**Un an**glais" as 1 year and the
  smallest-minimum rule beat 5. The France Travail structured experience field is not used at
  all (the adapter never maps it, and FT raw payloads are not stored).
  - Shared `_UNIT` with a trailing `\b`; "années" counts after a qualifier, or in the plain
    form only before "d'expérience" ("deux années consécutives" is not a requirement).
  - An explicit minimum ("minimum/au moins N", "N+") wins over a smaller plain or range mention.
  - `ExperienceRequirement.excludes_apprenticeship` ("hors stage", "hors alternance", "hors
    stage et alternance") → migration `0007` column, explanation note
    `EXCLUDES_APPRENTICESHIP_NOTE`. Eligibility is unchanged by the flag.
  - Local reprocess: 22 jobs changed status (14 ELIGIBLE→REJECTED, 3 STRETCH→REJECTED,
    5 ELIGIBLE→STRETCH); rows ELIGIBLE 240→221, STRETCH 101→103. Flag: 0 ELIGIBLE, 3 STRETCH,
    6 REJECTED. 1190 tests, ruff clean.
- **Offer closure check** (2026-10-19, M20):
  - **Measured first** (`scripts/ft_closed_probe.py`, 1 token + 9 detail calls, then 10 through
    the adapter): `GET /partenaire/offresdemploi/v2/offres/{id}` answers **204 No Content** for
    a withdrawn offer and 200 with the full offer otherwise; no status field, only
    `dateCreation`/`dateActualisation`. 6 of the 10 oldest visible local offers were gone.
  - Migration `0006_job_closure.sql`: `jobs.closed_at`, `jobs.last_checked_at` (nullable ISO
    UTC, not on the `Job` model, never written by `save`, like `notified_at`).
  - `adapters/jobs/base.OfferStatus` (OPEN / CLOSED / UNKNOWN); `check_offer` is an optional
    `JobSource` method. `FranceTravailSource.check_offer`: same token and throttle as the
    search, counts in `api_calls`; 200 → OPEN, 204/404 → CLOSED, anything else (400/401/403,
    429/5xx after retries, timeout, transport error) → UNKNOWN with a warning; a token failure
    propagates.
  - `pipelines/closure.check_closed` runs inside `run_jobs` after collection: rows the search
    returned are `mark_open` (no call); `JobRepository.list_to_check` picks canonical
    ELIGIBLE/STRETCH rows not closed, inside the age cut-off, not checked in 24 h
    (`RECHECK_AFTER`), never-checked first; CLOSED → `mark_closed`, OPEN → `mark_checked`,
    UNKNOWN → untouched and counted in `errors`; an exception from a source stops the check
    after one warning. `dry_run` writes nothing. `RunSummary.checked` / `closed`, stored in
    `summary_json`, printed by `_print_summary` (jobs run only), shown on the Runs tab.
  - `list_unnotified` / `list_canonical_scored` take keyword-only `now` + `max_age_days`: always
    `closed_at IS NULL`, and with both `COALESCE(published_at, collected_at) >= cutoff`. Lead
    `open_jobs` ignores closed jobs. `settings.yaml` `jobs.max_age_days: 45` (`JobsConfig`,
    positive int).
  - Dashboard: `posted_at` (= published_at or collected_at) and `age_days` per job; columns
    "Posted" (sort desc) and "Age" (sort asc) replace "Collected"; date filters are "Posted
    from/to"; details row shows the collected date and says when the source gave no posting
    date; `RUN_KEYS` += checked/closed.
  - **Local run** (real API, local DB): 15 search + 104 check calls, **39 closed (37 %)**, 0
    unclear; 21 more hidden by age alone; dashboard 286 → 265 visible jobs (43 strong, 152
    eligible, 70 stretch), ages 0–41 days; digest dry run 115 jobs. Playwright at 1440 and
    390: headers, both sort directions on Age and Posted, `from=` filter, 9-column details
    row, runs tab "checked at source 104 · closed 39", no horizontal overflow, 0 console
    errors.
  - 52 new tests (1175 total), ruff clean.
- **Private web dashboard** (2026-10-19, M19):
  - `dashboard/data.py` is the allow-list of what leaves the DB: canonical ELIGIBLE/STRETCH
    jobs (`JobRepository.list_canonical_scored`, notified or not), every lead
    (`LeadRepository.list_details`, shares the SQL of `list_unnotified_details`), the last 30
    `jobs`/`jobs_reprocess` runs (`RunRepository.list_recent` → new `RunRecord` read model).
    No description, no `search_query`, no `by_keyword`/`queries` (profile keywords), no
    profile loaded at all. Links kept only with an http(s) scheme. `required_years` =
    `experience.min_years`, else the stretch note's number, else null; the gate is never
    re-run. Funnel `rejected` = fetched − duplicates − eligible − stretch (unique rejected
    jobs are not stored; the per-reason map is labelled "may fail several gates").
  - `dashboard/render.py` + `assets/index.template.html|dashboard.css|dashboard.js`:
    one file, CSS/JS inlined, data in a `<script type="application/json">` block with every
    `<` as `<`, DOM built with `textContent`, CSP meta (`default-src 'none'`, inline
    only), `noindex`. Works from `file://` (checked with Python Playwright). Tabs, KPI strip,
    search / section chips / department / min score / dates, sort on every column, details
    row with explanations and skill pills, leads with evidence sentences, CSS-bar funnel per
    run. Filter state lives in the hash (`#jobs?q=…&hide=…&min=…&sort=…`), validated
    against allow-lists. Dark first (DESIGN.md tokens), light via the inverse tokens
    (`prefers-color-scheme` + toggle in `localStorage`), 390px card layout, reduced motion.
  - `wrangler.jsonc` (name `job-match`, `assets.directory ./site`, no `main`); `daily.yml`
    steps "Build dashboard" / "Set up Node" / "Deploy dashboard" after the DB push, all
    `continue-on-error` and `if: always() && steps.wal.outcome == 'success'`; wrangler's
    stdout (the Worker URL) discarded. `/site/`, `.wrangler/`, `.taste-skill/` gitignored.
  - `docs/design/DESIGN.md` adapted (job-match, no Linear wording, `semantic-stretch`,
    Light Mode and Dashboard Components sections). README "Dashboard" section (no URL),
    ARCHITECTURE §13 rows 13–19, ADR 0009.
  - Verified in Playwright at 1440 and 390, dark and light, every tab; search, chips,
    department, min score, dates, every sort both ways, click/Enter expand; 0 console
    errors; no horizontal overflow at 390. web-design-guidelines review applied
    (theme-color, h1/h2, input names, touch-action, URL state, select colours).
    Deviation kept on purpose: sentence case on labels (DESIGN.md), no list
    virtualisation (125 rows).
  - 36 new tests (1123 total), ruff clean. Local snapshot: 125 jobs (26 strong, 57
    eligible, 42 stretch), 0 leads (the local DB has none), 7 runs.
  - **CI fix (2026-10-19):** the three dashboard test files imported
    `tests.unit.dashboard._seed`, which only resolves under `python -m pytest` (cwd on
    `sys.path`); CI's plain `pytest -q` failed at collection. The seed is now the
    `seed_dashboard` factory fixture in `tests/unit/conftest.py` (returns a `DashboardSeed`
    with ids and constants) plus `dashboard_data` in `tests/unit/dashboard/conftest.py`; no
    test imports the `tests` package. CLAUDE.md now names the CI commands
    (`.venv\Scripts\ruff check .`, `.venv\Scripts\pytest -q`). Polish: `<html lang="fr">`
    (date inputs show dd/mm/yyyy), contract values uppercase.
- **Experience stretch tier** (2026-10-18, M18):
  - **Measured first** (local DB, read-only, 533 jobs, candidate 2 years): 145 jobs rejected
    *only* on EXPERIENCE. Required years: exactly 3 → 25 (21 would score ≥ 60, 13 strong);
    4 → 8; 5+ → 68; seniority keyword with no number → 44 (18 at the "confirmé" level).
  - `settings.yaml` `experience.stretch_years: 1` (`ExperienceConfig`; 0 = off). Gate:
    `candidate < required <= candidate + stretch_years` → `EligibilityResult.stretch=True`,
    no reason; `required_years` is the explicit number, else the seniority-keyword minimum.
    Above the band: EXPERIENCE as before. A job in the band that fails another gate is
    rejected, not stretch.
  - `Eligibility.STRETCH`, third value of the same column. Run and reprocess store it,
    dedup and score it like an eligible job, and count `RunSummary.stretch` on its own
    (never in `eligible` or `strong`). The scoring engine puts the gate's words first in the
    explanations: `stretch: requires 3y, you have 2`.
  - Digest: `DigestData.stretch`, section "À tenter (stretch)" after Other Eligible, by score,
    same `min_score`, each card carrying the stretch line. Subtitle and email subject count it.
    `list_unnotified` / `reset_notified_since` read both tiers; `list_eligible` (top strong
    titles) and the leads' open-jobs count stay on ELIGIBLE.
  - **Reprocess on the local DB:** see the counts in the session log line below.
  - ADR 0008 (the user asked for 0007; that number was taken by the location gate).
    26 new tests (1087 total), ruff clean. Also updated the committed-settings test: Jooble
    was switched off in `sources.enabled` after M17's probe.
- **Three fixes from the production log** (2026-10-18, M17):
  - **France Travail pagination never worked.** The adapter sent the page as an HTTP `Range`
    header; the API ignores it (even out of window, no 400) and answers page 1 every time.
    Measured on the largest keyword: 7 pages, 1050 "fetched", **150 distinct**. The page is
    the `range` **query parameter** (`range=150-299` answers `offres 150-299/3836`). Fixed,
    with a regression test. Every national run so far saw only the newest-by-relevance 150
    offers per keyword; the upsert hid the repeats, so the DB did not balloon.
  - **Newest first + publication window:** `sort=1` on every query, `publieeDepuis` from
    `sources.france_travail.published_since_days` (3; the loader accepts only 1, 3, 7, 14,
    31). Dry run, France Travail only, same day:

    | run | calls | fetched | distinct | eligible | strong | truncation warnings |
    |---|---|---|---|---|---|---|
    | before (header paging, no window) | 25 | 3275 | ~575 | 491 | 149 | 3 |
    | after (query paging, 3-day window) | 13 | 1236 | 1236 | 188 | 58 | 0 |

    The "before" eligible count is inflated by the same 150 offers scored 7 times. A range of
    3000-3149 was also served, so the documented 1050 ceiling may be gone; the clamp and the
    truncation WARNING stay as a guard.
  - **Jooble city + radius, measured** (`scripts/jooble_city_probe.py`, 6 calls, real
    pipeline, dry run): Lyon, Lyon r50, Occitanie, Toulouse r50, Nantes r50 all returned
    `totalCount=0`, 0 eligible (the Auvergne-Rhône-Alpes line printed but was lost to an
    output-encoding quirk; the production log already had it at 0). `JoobleSource` gained an
    optional `radius_km` (settings `sources.jooble.radius_km`, dormant, tested).
    `settings.yaml` regions unchanged. See Open decisions.
  - **`SMTP_PORT` is a repository variable** (`vars.SMTP_PORT` in daily.yml): a secret's value
    is masked everywhere in the log, so "465" hid every count equal to it. An unset variable
    expands to "", and `EmailNotifier.from_env` now reads "" as the 465 default instead of
    crashing on `int("")`.
  - 24 new tests (1061 total), ruff clean.
- **Positive French location gate + Jooble per region** (2026-10-18, M16):
  - **Measured first** (`scripts/jooble_location_probe.py`, 4 calls): jooble.org with an
    empty location = 18 669 offers, **0% French** on page 1 (46/50 US); `location="France"` =
    16 offers, 100% French but only the ones whose location literally says "France";
    fr.jooble.org answers 403. No national query exists, so `sources.regions` is now the 13
    metropolitan regions, the factory always passes them (the `[""]` substitution is gone),
    and `jooble.max_calls_per_run: 26` = 2 pages per region.
  - **Gate:** `location_allowed(location, profile, *, source)`. National scope: France Travail
    is kept unless a 99 prefix or a foreign marker; every other source needs
    `french_location(...) is True` (a commune, department, region or district name, a postal
    code, or "France"); unknown is rejected. Restricted scope unchanged, except a clearly
    foreign location is rejected there too.
  - **Official communes list** replaces the 170-city hand table: `scripts/build_fr_communes.py`
    (geo.api.gouv.fr, communes + municipal arrondissements, untrusted-data filtering) writes
    `src/job_match/normalization/fr_communes.tsv` (35 013 rows, 540 KB, package data, lazy
    load). `fr_geo.py` keeps regions, every multi-word department name, a 12-entry
    `EXTRA_PLACES` for business districts that are not communes (La Défense, Sophia
    Antipolis…), the foreign markers (now with US states, "usa", "uk"…) and `US_STATE_CODES`.
  - `location._scan`: one n-gram, longest-first, span-consuming lookup over all names
    (Porto-Vecchio is not Portugal, Haute-Savoie is not Savoie, "Y" only as the whole
    string), plus postal codes. US "City, ST" detected on the raw string, end-anchored.
    `departments_for` is empty for a foreign location. 2 000 lookups in 30 ms.
  - `normalize_text` spells out ligatures (œ → oe): NFKD does not, and 110 communes were
    being dropped. Fingerprints containing a ligature change; reprocess absorbs it.
  - `job-match reprocess` tallies and prints `by_department` (the "?" bucket).
  - **Reprocess on the local DB** (533 France Travail rows, all "NN - City"): nothing
    changed — 0 LOCATION, 85 eligible / 28 strong, no "?" bucket, 0 links added/removed. The
    US rows are in the production DB: trigger "Daily run" with `reprocess_since`.
  - ADR 0007; ADR 0005 point 5 marked superseded. 89 new tests (1037 total), ruff clean.
- **Dedup when the employer is hidden** (2026-10-16, M15):
  - **The bug:** the digest sent "Ingénieur DevOps — Rennes" twice. Measured on the local DB:
    jobs 155 and 160 shared a normalized title and a department, their descriptions were 98.6%
    similar, both were eligible and canonical. One had an employer name, the other did not, and
    the fuzzy block is `company_normalized` — `""` and `"acme"` are different blocks, so the pair
    was never compared. The `""` block was also too wide: all 107 employer-hidden postings of the
    window in one block, with no location constraint at all.
  - With no employer name the block is **the normalized title plus the department**, any company
    (`JobRepository.list_by_title_department`); the descriptions decide as before. A posting that
    *does* have an employer also looks at the employer-hidden postings with the same title and
    department, so the fix does not depend on arrival order. Two named employers are never
    compared on title and department alone.
  - `normalization.block_location` is the key: `department_of(location)`, falling back to the
    normalized text ("France", "Télétravail", an unlisted town). Source-independent — France
    Travail's "35 - Rennes" and Jooble's "Rennes, France" both give "35".
  - **The company block takes the same key** (`list_by_company(company, location_key, since)`): one
    employer hiring in two departments is two offers. It used to ignore the location, which hid a
    THALES posting in Lambersart (59) behind the same employer's in Vélizy (78).
    `same_block_location` is the tolerance: two real department codes are two places, but a key
    that is not a department code means "cannot tell" and matches anything, so a Jooble row saying
    only "France" still meets its France Travail twin. Unknown never splits a block, as it never
    rejects a job.
  - **The replay also removes links the current rules no longer make** (`_sync_dedup`,
    `JobDuplicateRepository.delete_link`), and relinks to the right canonical in the same pass.
    Keeping them would be the original bug upside down: a job hidden by a rule that no longer
    exists. `RunSummary.stale_links_dropped` counts them, next to `self_links_dropped`.
  - `pipelines/jobs._candidate_blocks` / `_usable_candidates`: one place decides who a posting is
    compared against, used by the run and by the reprocess replay. A **rejected** row is never a
    candidate (`list_unnotified` hides every duplicate, so an eligible job behind a rejected
    canonical would be lost), and a match against a row that is itself a duplicate links to that
    group's canonical instead of starting a chain.
  - **`job-match reprocess` now replays dedup** (it used to skip it, which made this fix invisible
    on data already collected). Collection order, window measured from each job's own
    `collected_at`, candidates strictly earlier in `(collected_at, id)` so the older posting stays
    canonical, ids only in the log. `RunSummary.duplicates` = new links found,
    `RunSummary.self_links_dropped` = corrupt self-links removed.
  - Reprocess on the real DB (533 jobs), in two passes: the hidden-employer block **added 2**
    links (160 → 155, and 200 → 155 which the original run missed because both arrived in one
    run); the department-aware company block then **removed 2** (200 and 217, THALES in Lambersart
    and Rennes, hidden behind the Vélizy posting). Digest pool 83 → 81 → 83, and both surviving
    links are inside one department. The remaining same-title/same-department pair in the pool is
    two named employers whose descriptions are 57% similar: two different offers, correctly kept.
  - ADR 0006. 43 new tests (946 total), ruff clean.
- **National search scope** (2026-10-16, M14):
  - One profile key replaces two lists: `location_scope: france` (or a department list) drives
    the France Travail queries, the Jooble location, and the location gate. Parsed in
    `config/loader._parse_location_scope` into `FTSearch.departments`, where empty already
    meant "no department filter"; `FTSearch.national` names the condition. The old
    `ft_search.departments` key still loads (deprecated alias), `filters.locations` is gone
    from the profile.
  - France Travail: no `departement` param nationally, one paginated query per keyword, and
    the API window is now enforced in the adapter — `Range` start <= 1000, end <= 1149, so
    1050 offers over 7 pages. Truncation logs a WARNING with reachable vs available; an HTTP
    400 on a page ends that query instead of the run.
  - Jooble: `regions=["France"]` when national (chosen in the source factory), so the whole
    call budget goes into pages rather than regions.
  - Gate: `location.french_location()` is tri-state (in France / abroad / cannot tell) and only
    "abroad" rejects. Backed by `fr_geo.FRENCH_DEPARTMENTS` (France Travail files offers abroad
    under the fake department 99) and a short `FOREIGN_PLACES` marker list, checked before city
    names so "Lille, Belgique" is Belgium. The location check now runs on every job.
  - `RunSummary.by_department`, parsed from each offer's own location, with the top 10 in the
    run summary: with one national query `by_area` is just "all".
  - ADR 0005. 123 new tests (903 total), ruff clean.
- **Empty-digest bug + relevance title veto** (2026-10-16):
  - **Root cause of "112 eligible, 1 job emailed":** running the jobs pipeline twice in one
    day. `JobRepository.save` upserts on (source, source_job_id), so the second run re-read
    each posting, matched its *own* fingerprint, saved over its own row, and then wrote a
    `job_duplicates` row with `canonical_job_id == duplicate_job_id`. `list_unnotified`
    excludes duplicates, so every job vanished from the digest, and the dedup branch skips
    scoring so their scores were blanked too. The local DB had 85 such self-links.
  - Fix: `pipelines/jobs._other_postings` drops the job's own stored row from both dedup
    candidate lists. Keyed on (source, source_job_id), so the same offer on another source
    is still a duplicate. 10 consecutive runs now leave one visible, scored job.
  - `JobDuplicateRepository.delete_self_links()` cleans rows left by the old behaviour.
  - **Title veto** (`gate.title_is_a_dev_role`): a `dev_titles` word in the title means the
    job is a developer role whatever its description says, unless the title also names a
    `role_titles` term. Runs before and overrides the skill match. Whole-word, accent-
    insensitive matching (`skills.title_term`), so ".net" never matches "network" and "dev"
    never matches "devops". `cloud` is deliberately not a role_title — only "cloud engineer"
    and "ingénieur cloud" — so "Développeur Cloud" stays rejected.
    Both lists in `config/settings.yaml` under `relevance:`, nothing hard-coded.
  - `job-match reprocess [--since YYYY-MM-DD] [--limit N] [--dry-run]` +
    `pipelines/jobs.reprocess_jobs`: re-applies the gate and scorer to stored jobs, no API
    calls, `notified_at` never touched. Drops self-links first. (Since M15 it also replays
    dedup.)
    `JobRepository.list_all(since)` added.
  - Reprocess on the real DB (533 jobs): 85 self-links dropped, 448 rejected
    (EXPERIENCE 286, NOT_RELEVANT 194, CONTRACT 154), **85 eligible / 28 strong**,
    digest-visible went 0 → 70 (40 at or above `digest.min_score` 60). The veto rejects 41
    of the 533 titles; 2 dev-worded titles survive on an explicit role_title
    ("Ingénieur Développeur DevOps Kubernetes").
  - `daily.yml` can now clean the production DB: the `reprocess_since` date drives
    `job-match reprocess` (new step, before the digest and the WAL checkpoint) and/or the
    funding reprocess, selected by a new `reprocess_scope` choice input (jobs / funding /
    both, default jobs). The step runs `--limit 0`, so only aggregate counts reach the
    public Actions log, and `continue-on-error` keeps a failed cleanup from costing the
    digest or the DB push.
  - **Jooble keyword semantics measured before optimizing** (`scripts/jooble_probe.py`,
    4 real calls, Île-de-France, page 1): "devops" 21 offers, "kubernetes" 3,
    "devops kubernetes sre" exactly their union of 21 ids, "devops OR sre OR kubernetes" the
    same 21. Jooble ORs the words and ranks by relevance; it does not AND them, and a literal
    "OR" is just another token. Coverage of the single-keyword sets: 100%.
  - Adapter now sends **one combined query per region** (7 keywords × 7 regions = 49 calls
    — 7) and spends the freed budget on **pagination**: each page is one call, at most
    `max_calls_per_run // len(regions)` pages per region, so page 1 of every region is always
    affordable. `max_results` now defaults to None (the budget is the only ceiling);
    `--limit N` still caps a region and shrinks `ResultOnPage`.
  - 70 new tests (780 total), ruff clean.
- **Milestone 13** (2026-10-16):
  - `adapters/jobs/jooble.py` (`JoobleSource`, POST per keyword × region) and
    `adapters/jobs/adzuna.py` (`AdzunaSource`, one `what_or` GET per region — all keywords OR'd).
    No keyword × department fan-out: their free quotas are a few hundred calls a day.
  - `adapters/jobs/factory.py` — `build_sources(profile, settings, limit=)` + `REQUIRED_ENV`.
    Enabled source without credentials → one WARNING, run continues; empty list → exit 1.
  - `config/settings.yaml` `sources:` block — `enabled: [france_travail, jooble]` (adzuna off
    until the plan is paid), `regions`, `jooble.max_calls_per_run: 15`, `adzuna: 20`.
    `SourcesConfig`/`SourceLimits` in schema; any key other than `enabled`/`regions` is a
    per-source limit, so a 4th source needs no schema change.
  - `normalization/fr_geo.py` (regions → departments, ~170 cities, department names) +
    `location.departments_for()`: resolves `"92 - Nanterre"`, `"Nanterre"`,
    `"Nanterre, Hauts-de-Seine"` and `"Île-de-France"`. Empty result = unknown → job kept.
    Longest name wins (Boulogne-Billancourt 92 vs Boulogne-sur-Mer 62).
  - `normalization/contract.py` — `parse_contract_type(*texts)` (FR/EN). "Full-time" is working
    time, not a contract, and stays UNKNOWN.
  - Gate: contract `UNKNOWN` no longer rejects (same rule as unknown experience/location); a
    *stated* contract outside the filter still does. Location gate uses `departments_for`.
  - `pipelines/jobs.py` — `run_jobs(sources, ...)` takes one source or a sequence, drains them
    in order through one dedup pass, and reports `by_source` (fetched/eligible/duplicates/calls).
    A source whose `fetch` raises costs one error, not the run.
  - Dedup blocks on the company alone (`JobRepository.list_by_company`): the same offer on
    Jooble carries UNKNOWN contract, so the old `(company, contract_type)` block never
    compared them. First source in `enabled` order wins the canonical row.
  - `cli.py` — `_quiet_http_logs()` keeps `httpx`/`httpcore` above INFO. Jooble puts its API key
    in the URL *path* and Adzuna in the query string, and httpx logs full URLs at INFO straight
    into the public Actions log. Adapters log their own line with the URL redacted (`<key>`).
    Summary prints a per-source block; `QueryStat.department` → `area`,
    `RunSummary.by_department` → `by_area` (a region is not a department).
  - `.env.example` + `daily.yml` env: `JOOBLE_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`.
    README sources line + diagram. `docs/adr/0004-multi-source-ingestion.md`.
  - 124 new tests (710 total), all HTTP mocked with respx, ruff clean.
  - Verified locally: jooble-only without a key → one WARNING + exit 1; committed config →
    jooble skipped, France Travail ran (503 fetched, 111 eligible, 29 strong, 98 calls);
    no httpx URL line reaches stdout.
- Project brief written (`docs/PROJECT_BRIEF.md`, `CLAUDE.md`)
- `docs/ARCHITECTURE.md` (brief §25, 14 sections).
- **Milestone 12** (2026-10-05):
  - Link Lead ↔ Company ↔ Job via the shared `companies.id` (both pipelines upsert through `normalize_company`).
    Computed at digest time, no stored flag (it would go stale as new events arrive).
  - `domain/models.py` — read models `CompanyFunding`, `LeadDetail`
  - `FundingEventRepository.latest_by_company(ids, since)` (publication date, else collection date);
    `LeadRepository.list_unnotified_details(jobs_since)` (high first, newest first, `open_jobs` = eligible canonical
    jobs of the company within `dedup_window_days`), `mark_notified`, `reset_notified_since`
  - `notification/assemble.py` — `build_digest(db, settings, now) -> DigestBatch` (data + job/lead ids to mark)
  - `notification/digest.py` — job cards show "Company funding: Raised 11 M€ series a (date)" linked to the article;
    new "Funding Leads" section (HIGH · hiring badge, amount/round, investors, hiring, open jobs, up to 3
    evidence sentences, article link), HTML-escaped; text version too. Subject adds ", N funding leads"
  - `job-match digest`: leads-only digests are sent; jobs and leads marked only after a successful send;
    `--resend-since` resets leads too. Notifier log no longer prints the recipient address
  - `config`: `funding.job_link_days: 180`
  - `daily.yml`: "Run funding pipeline" (`job-match funding run`, no secrets, `continue-on-error`) after the jobs
    run and before the WAL checkpoint and digest
  - 25 new tests (482 total) incl. a workflow step-order guard, ruff clean
- **Milestone 11** (2026-10-04):
  - `funding/extractor.py` — `extract_funding(title, text) -> FundingExtraction`: sentence split, funding sentence
    (strong noun phrase, or verb + accepted amount), guards (past perfect, VC fund close, revenue/valuation/total/debt
    clauses), amount+currency (FR/EN forms, written numbers), round, investors (explicit cues only), hiring phrase,
    explicit location, company heuristic (capitalised run before the verb). Evidence sentence per field.
  - `funding/leads.py` — `build_lead`: priority `high` iff hiring signal; reason `funding 10 M€ series a; hiring: …`
  - `migrations/0004_funding_extraction.sql` — `articles.processed_at`, `funding_events.evidence_json`, `leads.priority`,
    unique indexes `(article_id, company_id)` and `leads(funding_event_id)`
  - `FundingEventRepository` (upsert in place), `LeadRepository` (upsert keeps status/notified_at, `has_recent`),
    `ArticleRepository.mark_processed/list_unprocessed/list_collected_since`
  - `pipelines/funding.py` — `_process_article` shared by `run_funding` and new `reprocess_funding`; extraction
    runs in the same pass as the fetch, full text never stored; lead dedup per company (`funding.lead_dedup_days`)
  - CLI `job-match funding reprocess [--since YYYY-MM-DD] [--limit N] [--dry-run]`; summary adds funding / events /
    leads / by-source lines
  - `normalization/numbers.py` — `WORD_NUMBERS` shared with the experience parser
  - `docs/adr/0003-rule-based-funding-extraction.md`
  - 95 new tests (456 total, 50-case FR/EN extractor matrix incl. negatives), ruff clean
- **Milestone 10** (2026-10-04):
  - Live probe: `https://www.maddyness.com/feed/` (10 entries, served as text/html, parses fine) and
    `https://www.frenchweb.fr/feed` (100 entries). Trafilatura extracts both cleanly.
  - `adapters/funding/base.py` — `FundingSource` Protocol, `ArticleRef`, `FeedError`
  - `adapters/funding/rss.py` — `RssFundingSource` (feedparser; missing date → None; entry without link skipped;
    bozo + 0 entries → `FeedError`); `maddyness.py`, `frenchweb.py` set `name` + `FEED_URL`
  - `adapters/http.py` — `User-Agent` header (`DEFAULT_USER_AGENT`), `follow_redirects` param
  - `funding/article.py` — `ArticleFetcher` (throttle, trafilatura, None on any failure), `make_extract`
  - `normalization/url.py` — `normalize_article_url` (dedup key)
  - `migrations/0003_add_article_extract.sql`; `Article.extract/.id`; `RunSummary.feeds`
  - `persistence/repositories.py` — `ArticleRepository` (exists / save INSERT OR IGNORE / get_by_url / list_recent / count)
  - `config`: `FundingConfig(requests_per_second, extract_max_chars, sources)` under `settings.funding`
  - `pipelines/funding.py` — `run_funding`: feeds → normalize URL → skip seen (no refetch) → fetch+extract →
    store extract; per-feed and per-article error isolation; `--limit`, `--dry-run`
  - CLI: `job-match funding run [--limit N] [--dry-run]` (dry run = in-memory DB, prints feeds/found/new/skipped/errors)
  - `docs/adr/0002-article-ingestion-extract-only.md`
  - Fixtures: `rss_maddyness.xml`, `rss_invalid.xml`, `article_sample.html`. 46 new tests (361 total), ruff clean
- **Milestone 6b** (2026-10-01):
  - `src/job_match/pipelines/jobs.py` — `run_jobs()`: fetch → exp parse → fingerprint → gate → dedup → score → store; `--dry-run` skips writes; `--limit` caps iteration
  - `src/job_match/cli.py` — `job-match run [--limit N] [--dry-run]` with argparse, loads config, opens DB, prints RunSummary
  - `src/job_match/config/loader.py` — added `load_aliases(path)`
  - 13 new tests (229 total), ruff clean
  - `docs/ARCHITECTURE.md §13` — added M6b row, updated MVP line
- **Milestone 6** (2026-10-01):
  - `src/job_match/normalization/` — `text.py`, `company.py`, `title.py`, `location.py`, `url.py`
    (NFKD folding, dotted-acronym collapse, legal-suffix strip, H/F noise, tracking-param strip)
  - `src/job_match/dedup/fingerprint.py` — `compute_fingerprint`: sha256 of normalized company|title|location|contract|desc[:500]
  - `src/job_match/dedup/engine.py` — `DedupEngine`: exact fingerprint check, then RapidFuzz fuzzy
    blocking on (company_normalized, contract_type); thresholds from Settings
  - `migrations/0002_add_company_normalized.sql` — adds `company_normalized` column + index to `jobs`
  - `repositories.py` updated: `company_normalized` stored on save; `get_by_fingerprint`,
    `list_by_block` added to `JobRepository`; new `JobDuplicateRepository` (save_link, get_canonical_id, list_duplicates_of)
  - 60 new tests (211 total), ruff clean
- **Milestone 5** (2026-10-01):
  - `migrations/0001_init.sql` — full schema: `sources`, `raw_payloads`, `companies`, `jobs`, `job_duplicates`, `job_scores`, `articles`, `funding_events`, `leads`, `runs`
  - `src/job_match/persistence/db.py` — `Database`: WAL mode, foreign keys ON, numbered migration runner (`schema_version` bootstrap, idempotent)
  - `src/job_match/persistence/repositories.py` — `CompanyRepository` (upsert by normalized_name), `RawPayloadRepository`, `JobRepository` (upsert by source+source_job_id, `get`, `list_eligible`, `list_rejected`), `JobScoreRepository`, `RunRepository`; full serialisation/deserialisation of `ScoringBreakdown` and `ExperienceRequirement`
  - 24 new tests (151 total), ruff clean
- **Milestone 4** (2026-10-01):
  - `src/job_match/scoring/base.py` — `Scorer` Protocol (`runtime_checkable`)
  - `src/job_match/scoring/native.py` — `NativeRuleScorer(aliases)`: whole-word/phrase matching via `(?<!\w)…(?!\w)`, alias expansion, title-keyword bonus, score clamped 0–100, full `ScoreResult` with `explanations`
  - `src/job_match/scoring/engine.py` — `ScoringEngine`: runs scorers safely (exception → `available=False`), native is primary rank, divergence + `needs_review` computed when ≥2 scorers
  - `src/job_match/config/schema.py` + `config/settings.yaml` — added `base_score=50`, `title_bonus=10` to `Settings`; `loader.py` updated accordingly
  - 26 new tests (127 total), ruff clean
- **Milestone 3** (2026-10-01):
  - `src/job_match/experience/parser.py` — `parse(text) → ExperienceRequirement`; regex table (FR+EN), written-number map, smallest-minimum rule, false-positive guard (company founding year), ambiguous→UNKNOWN, nothing→NOT_MENTIONED
  - `src/job_match/eligibility/gate.py` — `evaluate(job, requirement, profile) → EligibilityResult`; hard gate: experience, contract, location; UNKNOWN/NOT_MENTIONED stay eligible; "remote" in location always passes
  - 55 new tests (101 total), ruff clean
  - Position-tracking prevents `_PLAIN_RE` from double-capturing numbers inside max phrases ("up to 2 years")
- **Milestone 2** (2026-10-01):
  - `src/job_match/adapters/http.py` — `HttpClient` with retry/backoff (429+Retry-After, 5xx, timeout)
  - `src/job_match/adapters/jobs/base.py` — `JobSource` Protocol, `RawItem` TypeAlias
  - `src/job_match/adapters/jobs/france_travail.py` — `FranceTravailSource`: OAuth2, pagination, `to_job`
  - 3 JSON fixtures, 20 new tests (46 total), ruff clean
  - Contract-type map in adapter; `workplace_type=UNKNOWN` (FT v2 has no clean field)
  - `experience=None` (parser is M3); `max_results` is constructor param for testability
- **Milestone 1** (2026-10-01):
  - `.gitattributes` (`* text=auto eol=lf`)
  - `.gitignore`, `.env.example`
  - `pyproject.toml` (hatchling, `src/` layout, Python 3.12, ruff + pytest config)
  - `config/profile.example.yaml` (fake DevOps profile), `config/aliases.yaml`, `config/settings.yaml`
  - `src/job_match/domain/models.py` — all enums (`StrEnum`) and dataclasses (`frozen=True, slots=True`)
  - `src/job_match/config/schema.py` — `Profile`, `Settings`, `ConfigError`
  - `src/job_match/config/loader.py` — `load_profile`, `load_profile_from_env`, `load_settings`
  - `src/job_match/cli.py` — stub entry point
  - 26 tests green, `ruff check .` clean

## Next step
- **Coverage BE / UK (you):** review the PR from `feat/coverage-be-uk`, merge. Then read
  `config/ats_proposals.yaml`: for each `proposed` entry, check the board is the company's
  own and lists offers for its market, paste its `board` line into `config/ats_boards.yaml`
  and set `ats_verified: true` in `companies.yaml`. Set `geography.belgium` to the regions
  or cities you want (default `[Belgique]`). `job-match reprocess` applies the new parsing
  and the « Remote, US » fix to the stored offers.
- **Audit pass M0 → M2 (you):** read `docs/audit/SUMMARY.md`, review the PR from
  `chore/audit-m0-m2`, merge, then launch the Daily run (it deploys the Worker and the site;
  no D1 migration in this pass). After it: Exécutions shows « Santé des sources » with real
  statuses from that run on; `job-match reprocess` applies the parser fixes (D6–D8) to the
  stored offers. Then decide the proposals of the audit (E5–E20, the two experience rules).
- **M27 in production (you):**
  1. In Cloudflare Zero Trust → Access → Service Auth, create a service token; copy its
     **Client ID** (`<hex>.access`) into `npx wrangler secret put ACCESS_SERVICE_CN`, and the
     Client ID + Secret into n8n's credential; add a **Service Auth** policy on the dashboard
     Access application allowing that token.
  2. `npx wrangler d1 migrations apply job-match` (0007), `npx wrangler deploy`.
  3. Check: `curl -H "CF-Access-Client-Id: …" -H "CF-Access-Client-Secret: …"
     https://<host>/api/followups/due` → 200 `{today, due}`; the same on `/api/applications`
     → 403; `POST /api/inbox` with a JSON `{message_id, from, subject, date, text}` → 201.
  4. n8n: an IMAP/Gmail trigger → HTTP Request `POST /api/inbox` (the two CF-Access headers,
     `message_id` = the Message-ID header); a daily cron → `GET /api/followups/due` → your
     reminder. The dashboard's « Réponses à confirmer » block fills from the first unsure email.
- **Deploy `fix/m26-client-render` by the Daily run only** (merge, then the 07:00 UTC run or
  a `workflow_dispatch`): it applies migrations 0007 + 0008, runs `npm ci --prefix worker`,
  builds the site (now with `assets/render.js`, `vendor/`, the TTFs) and deploys. Then on prod
  Candidatures → Tableau: « ⬇ PDF » on a « Prêt » row reads « Rendu… » one to three seconds
  (first click: 1.3 MB of scripts) and saves `CV_Mohamed_Chacrone_<Entreprise>.pdf`; a toast
  « Document non téléchargé (…) » means `content.json` answered 404 (master or contact sheet
  missing in R2: `job-match cv push`). The first `*/10` pass requeues the 15 stuck rows
  (`document_runs.counters.requeued`), five generated a pass within the budget; the 36 ready
  versions download at once. Check `wrangler tail` shows no 1102 on `/api/documents/`. The
  Exécutions « Lancer maintenant » for documents runs the same pass. Then the M26 round 4
  below (`docs-smoke --render-only` still renders locally with the same `render.js`).
- **M26 review, round 4 (you):** costs at list price, two attempts each time: v1 $0.069 /
  $0.076, v2 $0.074 / $0.084, v3 $0.078 / $0.081 (first-attempt codes: `unsourced_tool` ×2;
  `unknown_name` ×2 + `unsourced_tool` ×2). Prompt v4 (availability as a full sentence, once
  in the conclusion; true chronology in the Profil; conclusion without facts; proven skills
  first; targeted retry of the refused items only) is done; the v3 PDF and DOCX were rendered
  locally and sit in `private/out/` (`*_v3_cv.pdf`, `*_v3_letter.pdf`, DOCX likewise). From
  your own terminal, with the Access service token in the env as for `ai-smoke`, after
  `npm ci --prefix worker` once: `node scripts/docs-smoke.mjs`. It queues v4 for the two
  same offers (`--keys` to choose), runs the cron once, prints per document the first-attempt
  codes, the attempts, the dollars and the CV's pages / fill / size, and copies the JSON, the
  PDFs and the DOCX into `private/out/`. `--render-only` re-copies (and renders when missing,
  or always with `--force`) the latest ready version of each offer without any generation;
  `--reset` empties the local rows. The v3 CVs were re-rendered here with the dense layout
  (`*_v3_cv.pdf`) but their content predates prompt v4: no skill groups nor headline techs of
  their own, so the renderer falls back to the master's 8 full groups, which is more than one
  page holds (the smoke prints `CUT at the bottom`: the Langues line is cut). With v4 the model
  picks at most 7 groups and the items for the offer; the test with a CV of the original's
  volume lands on one page at 90 % or more. If a v4 CV is still cut, the levers are the group
  count in the prompt or `SIZES` in render.js.
- **M26 in production (after the review):** the bucket `job-match-docs` exists and holds the
  master and the contact sheet (`cv push` done 2026-11-01). The next daily run after the merge
  applies migrations 0005–0006, installs the Worker's npm dependencies and deploys the Worker
  with the third cron, the `DOCS` binding, the font and the var. The mirror export already
  selects `ai_usage.model`. Then "Garder" an offer and check the files appear within ten
  minutes in the Candidatures table.
- **M25 smoke test (before merging), to run yourself:** put `ANTHROPIC_API_KEY=…` in
  `.dev.vars`, then `npx wrangler@4 d1 migrations apply job-match --local`,
  `job-match dashboard --out site` (with config/profile.yaml), then
  `node scripts/ai-smoke.mjs` (expect `new verdicts {"anthropic":3}`, `outcome ok`) and
  `node scripts/ai-smoke.mjs --fallback` (expect `{"workers_ai":3}`). `--reset` empties the
  local AI tables.
  - 2026-11-01: the Windows failure (`d1 execute failed`) was Node's `shell: true` splitting the
    `--command` SQL; the script now passes SQL through `--file` and prints wrangler's
    stderr/stdout on failure, plus the last `wrangler dev` lines when the scheduled route
    does not answer. `--reset` verified. The real runs are still blocked here: the AI binding
    makes `wrangler dev` open a remote proxy session, and `job-match.entchacrone.workers.dev`
    is behind Access, so in a non-interactive shell wrangler stops with "no Access Service
    Token credentials". Either run it from your own terminal (wrangler may open the Access
    login) or create an Access service token and set `CLOUDFLARE_ACCESS_CLIENT_ID` /
    `CLOUDFLARE_ACCESS_CLIENT_SECRET` in the shell env (not in `.dev.vars`).
- **M25 in production (one-time):**
  1. `npx wrangler@4 secret put ANTHROPIC_API_KEY` (done, per the brief); the cap is the
     wrangler var `AI_DAILY_LIMIT`; check the Workers AI binding is allowed on the account.
  2. The next daily run applies D1 migration 0004 and deploys the Worker with the cron and
     the `AI` binding; `site/ai-profile.json` is written from `PROFILE_YAML`.
  3. At 07:30 and 09:30 UTC the cron logs `ai rerank ok {...}` (Workers → Logs): expect
     `candidates` ≈ `scored`, `fallback 0`, `invalid` low. Then the Tri shows « IA » badges and
     Exécutions lists the pass under « Rerank IA » (a red « Arrêté · HTTP n » means a bad key,
     an unknown model or a refused schema: nothing was sent after it).
  4. After a week: restore the DB locally, `job-match ai-report`, read
     `data/ai-report-<date>.md`, hand the prompt to Claude Code if the disagreements make sense.
  - If the daily run overruns 30 minutes, the cron judges the previous snapshot: move the cron
    later in `wrangler.jsonc` (and the test in `tests/unit/ai/test_worker_constants.py`).
- **M24 in production:** run "Daily run" once with `reprocess_since=2026-09-07` and `reprocess_scope=jobs`.
  - The reprocess must show `TITLE` in the rejection reasons and `strong` around 90. The Tri should hold about 330 offers to sort.
  - After about 30 new Tri verdicts, rerun `scripts/diagnose_scoring.py` and `job-match calibrate` on a fresh copy (docs/diagnostics/m24-scoring.md, last section).
- **M22 in production:** after the M21 Cloudflare setup, trigger "Daily run" once with
  `reprocess_since` = today minus 45 days and `reprocess_scope` = `jobs`, so the visible rows get
  their evidence. Then open a job's details: the panel should show sentences and a confidence
  badge, not "non recalculé". After about 10 verdicts, run `job-match calibrate` locally on a
  restored DB.
- **Cloudflare setup for M21 (one-time, before the next daily run uses it):**
  1. **Done:** the D1 database is `job-match` (`wrangler.jsonc`, binding `DB`, real id, no
     `remote` key). Apply its migrations once:
     `npx wrangler@4 d1 migrations apply job-match --remote` (check first with
     `npx wrangler@4 d1 migrations list job-match --remote`).
  2. API token (`CLOUDFLARE_API_TOKEN`): add **Account → D1 → Edit** next to **Workers Scripts
     → Edit**.
  3. Zero Trust → Access → Applications → the `job-match` app → copy the **Application Audience
     (AUD) Tag**. The team domain is `https://<team>.cloudflareaccess.com` (Settings → Custom
     Pages shows the team name). Then run `npx wrangler@4 secret put CF_ACCESS_AUD` and
     `npx wrangler@4 secret put CF_ACCESS_TEAM_DOMAIN`. They are secrets, so deploys keep them.
  4. Check that the Access application covers the whole hostname, `/api/*` included, with no
     Bypass policy. Without a JWT the API answers 401 by design.
  5. The first daily run applies the D1 migration and exports empty tables. Then open the
     dashboard and change one status: the next digest's log line should read `Tracking
     mirror: 1 applications…`.
- **Watch the first production closure check:** the Actions log should carry
  `closure check: checked=N closed=M unclear=0` and the summary's `checked:` / `closed:`
  lines. The first run checks every visible row (none has `last_checked_at`), so expect
  `api_calls` to jump by a few hundred once; from then on roughly one call per visible job
  not returned by the day's search. If `unclear` is ever non-zero, look at the WARNING line
  above it (HTTP status or exception name). If a visible offer is wrongly hidden, check
  whether the API answered 404 for a live id: then drop 404 from `check_offer`'s CLOSED set.
- **Wire the dashboard deploy:** check in the Cloudflare dashboard that Workers → `job-match`
  has Access enabled on its workers.dev and preview URLs (a first deploy without it would be
  public until Access is switched on). Then add two repository secrets:
  `CLOUDFLARE_ACCOUNT_ID` (Workers overview, right column) and `CLOUDFLARE_API_TOKEN` (My
  Profile → API Tokens → Create → "Edit Cloudflare Workers" template, scoped to the account).
  Until they exist the deploy step fails quietly (`continue-on-error`). The log must show
  "Dashboard deployed" and never a URL; if wrangler ever needs the Node step first, it is
  already there. First real check: the Leads tab (the local DB has no leads).
- **Clean the production DB with the stretch tier:** trigger "Daily run" with
  `reprocess_since` = the first collection date and `reprocess_scope` = `jobs`; the log's
  `stretch:` line should be non-zero and the next digest should carry the "À tenter" section.
  Then judge the section on real cards: if the stretch jobs are worth the read, consider
  `stretch_years: 2` (8 more jobs locally, all above the threshold); if not, set it to 0.
- **Create the `SMTP_PORT` repository variable:** job-match repo → Settings → Secrets and
  variables → Actions → **Variables** tab → New repository variable, name `SMTP_PORT`, value
  `465` (or `587` for STARTTLS). Then delete the `SMTP_PORT` *secret*. Until the variable
  exists the digest uses 465.
- **Decide on Jooble** (Open decisions): one control call with `Île-de-France` (it returned 21
  offers on 2026-10-16) tells whether the key was throttled on 2026-10-18 or whether cities
  really match nothing. If cities match nothing, Jooble is 4 non-empty regions per run.
- Watch the first windowed France Travail run: `fetched` per keyword should equal `available`
  and the log should carry no `truncated by the API window` line. If a keyword's 3-day volume
  ever exceeds 1050, the WARNING says so; `published_since_days: 1` is the lever.
- After a gap longer than 3 days (a failed run, a paused schedule), raise
  `published_since_days` to 7 for one run, or the missed offers are never fetched.
- **Clean the production DB of the US rows:** trigger "Daily run" with `reprocess_since` =
  the first Jooble collection date and `reprocess_scope` = `jobs`. The log's reason breakdown
  should now show `LOCATION`, and the per-department block should have no "?" bucket worth
  mentioning. Then check the next digest for any US/foreign card.
- Watch the first per-region Jooble run: `by_area` has 13 rows now, 2 pages each; if one
  region hits `available` far above what 2 pages return, raise `jooble.max_calls_per_run`.
- If a real French job is rejected on LOCATION, look at its location string: a business park
  or a lieu-dit goes into `fr_geo.EXTRA_PLACES`; never loosen the gate.
- Watch the next digest: it should no longer carry the same offer twice. If a twin shows up, the
  pair to look at is two *named* employers in one department (the cross-company path needs a hidden
  employer on one side) or two titles that normalize differently. The opposite symptom — one offer
  per department for the same ad — is deliberate now.
- **Re-encode the `PROFILE_YAML` secret** from the updated `config/profile.yaml`, or CI keeps
  searching the old 14 departments (the deprecated `departments` alias still loads):
  `base64 -w0 config/profile.yaml`.
- Clean the production DB: trigger "Daily run" manually with `reprocess_since` = the first
  collection date to re-check (e.g. 2026-10-11) and `reprocess_scope` = `jobs`. Then re-check
  the digest: it should carry ~40 jobs, not 1.
- **Pending from M13:** run the Jooble-only check (`sources.enabled: [jooble]`,
  `job-match run --limit 10 --dry-run`) and review how many jobs land with UNKNOWN contract
  (location formats are covered by the communes list now).
- Add `JOOBLE_API_KEY` as a GitHub secret before the next daily run, or Jooble stays skipped in CI.
- Complete the M9 manual GitHub setup and trigger the first daily run; review the first digest's leads and
  evidence sentences (precision check before M11b).
- **Milestone 14:** optional web application (only if needed).
- Manual setup still required (see session log 2026-10-02 M9 entry).

## Deferred
- **Milestone 7 (DEFERRED, experimental/optional):** job-match-scorer adapter. Off by default;
  not required for MVP. Skip until M9+ is stable.
- Score calibration: base_score 0, strong_threshold 60 may suit better — revisit after ~100 live runs.

## Decisions (resolved in M0, see ARCHITECTURE)
- **The repo is PUBLIC.** Nothing personal is committed or logged. Logs contain aggregate counts only.
- SQLite persistence: a **separate private repo** (`job-match-data`) pushed by the workflow with a deploy key
  (`DATA_REPO_DEPLOY_KEY`). The ADR is to be written in M9.
- `config/profile.example.yaml` is committed. The real `config/profile.yaml` (and `config/resume.md`) is
  gitignored and comes from the `PROFILE_YAML` secret (base64) in CI.
- Scoring: the native scorer is the only one required for the MVP and is the primary rank. There is no averaging.
  JMS is a second opinion, and a divergence at or above the threshold sets `needs_review`.
- job-match-scorer (M7) is **EXPERIMENTAL / optional** and disabled by default.
- career-ops is manual only. The optional exporter writes to `jds/` and the `data/pipeline.md` Pending section.

## M9 — Manual GitHub setup (one-time)

### 1. Create the private data repo

On github.com, create a new **private** repository named `job-match-data` under your account
(`Chacronemed/job-match-data`). Initialize it with a README so it has a `main` branch.

### 2. Generate a deploy key

Run on your local machine (not in the project directory):
```
ssh-keygen -t ed25519 -f ~/.ssh/job_match_data_deploy -N "" -C "job-match-data deploy key"
```
This creates:
- `~/.ssh/job_match_data_deploy` — private key (keep secret)
- `~/.ssh/job_match_data_deploy.pub` — public key (safe to share)

### 3. Add the deploy key to `job-match-data`

Go to: `github.com/Chacronemed/job-match-data` → Settings → Deploy keys → Add deploy key.
- Title: `job-match daily workflow`
- Key: paste the contents of `~/.ssh/job_match_data_deploy.pub`
- **Check "Allow write access"**

### 4. Add secrets to `job-match` (the public repo)

Go to: `github.com/Chacronemed/job-match` → Settings → Secrets and variables → Actions → New repository secret.

Add each of the following:

| Secret name | Value |
|-------------|-------|
| `FT_CLIENT_ID` | Your France Travail API client ID |
| `FT_CLIENT_SECRET` | Your France Travail API client secret |
| `SMTP_HOST` | e.g. `smtp.gmail.com` |
| `SMTP_USER` | Your Gmail address |
| `SMTP_PASSWORD` | Gmail App Password (not your Google password) |
| `DIGEST_TO` | Email address to send the digest to |
| `PROFILE_YAML` | `base64 -w0 config/profile.yaml` — run this locally and paste the output |
| `DATA_REPO_DEPLOY_KEY` | Contents of `~/.ssh/job_match_data_deploy` (the private key, full including header/footer lines) |
| `JOOBLE_API_KEY` | Jooble API key (jooble.org/api/keys) — optional; without it Jooble is skipped |
| `ADZUNA_APP_ID` | Adzuna app id — optional, and Adzuna is off in `sources.enabled` anyway |
| `ADZUNA_APP_KEY` | Adzuna app key — optional, same |

And one repository **variable** (same page, "Variables" tab), not a secret, because a secret's
value is masked in the log and `465` would hide every count equal to it:

| Variable name | Value |
|-------------|-------|
| `SMTP_PORT` | `465` (SSL) or `587` (STARTTLS); unset = 465 |

**Gmail App Password:** Google Account → Security → 2-Step Verification → App passwords → create one named "job-match".

### 5. First run

Trigger manually: `github.com/Chacronemed/job-match` → Actions → "Daily run" → Run workflow.
Watch the logs — they show only aggregate counts (fetched/eligible/strong), never personal data.

---

## Open decisions
- **Le Forem open data (ADR 0032):** authorized (CC BY-SA 4.0) but without the offer text:
  worth a source only if a title + contract + experience field is enough. Not coded.
- **Recruitee after 2027-02-10:** boards will answer 401 without the employer's token;
  drop them or ask the employers. Nothing to do before.
- **Experience, two rules that reject the most (audit 2026-12-09, top improvement 1):**
  seniority keywords are read anywhere in the description, and a bare "N ans" is read as
  required experience; both override « Débutant accepté ». Options in
  `docs/audit/AUDIT.md`; nothing changed in M1.
- **Keep Jooble?** (2026-10-18) The per-region run returned 0 for 9/13 regions, and the city +
  radius probe returned 0 for Lyon (with and without radius 50), Toulouse and Nantes:
  0 eligible per call. Jooble's `location` looks like an exact match on the posting's own
  location string. Either drop Jooble from `sources.enabled`, keep only the regions that
  return offers, or try the literal strings Jooble postings carry ("Paris, France"?). A
  control call on `Île-de-France` first, to rule out a throttled key.
- ~~Hiring window~~ **Resolved 2026-10-05:** strict window + narrow exception for single-topic
  articles (sentence must refer back to the raise or the company). Measured 1 → 10 high-priority leads.
- ~~Lead ranking~~ **Resolved 2026-10-05:** hiring first, then pre-seed/seed/series A/B, then most recent
  (publication date). Amount is not a ranking criterion.
- **M11b: roundup articles:** one event per strict deal line (`^- <Company> lève|boucle|raises <explicit amount>`),
  only after M11 precision is validated on real data.
- Exact France Travail search parameters (ROME codes, departments), to settle in M2
- Numeric thresholds (strong match, divergence, fuzzy T1/T2), to calibrate in M4 and M6 on real data
- Score calibration (after first real run): scale is compressed (50–70 on samples). Options: normalize score = earned/max possible points, base_score 0, strong_threshold 60, more negative skills. Calibrate on ~50 real France Travail jobs.
- ~~**M9 — WAL flush before data-repo push:**~~ **Resolved in M9.** `PRAGMA wal_checkpoint(TRUNCATE)` + `VACUUM` run in daily.yml before DB push. `*.sqlite-wal` and `*.sqlite-shm` added to `.gitignore`.

## Known issues
- **Funding report (ADR 0033):** a company counts as one raise per window, so two real raises
  of the same company within a long `--since` (e.g. 365d) count once. The sector is almost
  always « non communiqué » (the extractor never fills it; only companies of `companies.yaml`
  have one). The browser download covers every displayed lead, not the 30-day window. The
  served `funding-report.md` is as old as the last dashboard build.
- **Coverage BE / UK (ADR 0032):** the remote rule's patterns are EN + FR only; a Dutch
  « alleen in het VK » is not read. JSON-LD boards re-read a sitemap page that has no
  `JobPosting` each run (set `path_filter` when a sitemap mixes pages). `discover-ats`
  cannot see an ATS loaded only by JavaScript (one GET). 17 `careers_url` of
  `companies.yaml` still answer 404 (comment on the line says why). The Edenred proposal
  (`wd3.myworkdaysite.com/…`) is refused by the loader: the Workday adapter reads only
  `*.myworkdayjobs.com`. Recruitee sites on their own domain (Teamleader, Isabel Group,
  Getlink) are reported « sans flux public »: the adapter reads `<slug>.recruitee.com` only.
  Big JSON-LD sites (Accor 6 412 pages, L'Oréal 1 461) read 30 new pages a run, newest
  first, mostly off-topic: activate them only with a `path_filter`. Teamtailor's `remoteStatus` was seen
  as `hybrid` only; `fully` / `remote` / `none` / `onsite` are assumed.
- `tests/unit/test_worker_js.py::test_worker_and_dashboard_tracking_node_tests_pass` failed
  once under `pytest -n auto` load (354/355 Node tests), passed alone and on the next full
  run: flaky, not touched by this branch.
- **Source health (ADR 0031):** board dates are approximate until the first Daily run that
  stores `health` (older runs stored a failed board as 0: `unknown`). `IMPORTANT_SOURCES` is
  a constant in `pipelines/health.py`. A failed board does not raise the run's `errors`.
- **Audit 2026-12-09:** E5–E20 of `docs/audit/AUDIT.md` are open (P2/P3, proposals). After
  D5 a dead host costs up to ~7 s of retries per request (ATS boards, `companies detect`,
  RSS). After a France Travail failure mid-run the later keywords are not queried: the run
  keeps the earlier ones and counts one error. Plurals (« seniors », « confirmés ») are not
  seniority keywords. Three points are unverified without a real call: the inbox JSON schema
  keywords, the Worker's runtime limits, CPU time in the real Worker.
- **Documents (ADR 0019):** the 29 prod « Échec » rows are validator codes (23) and
  `offer_gone` (6): none is retried automatically; « Regénérer » per row after a look at the
  code in the tooltip. The first download of a session loads 1.3 MB of scripts. The
  `cpu.test.mjs` budget (200 ms, Node) detects a render, not the Worker's 10 ms.
- **Inbox (M27):** until the secret `ACCESS_SERVICE_CN` is set, every service token is refused
  (401) and n8n cannot post. Haiku's `confidence` is trusted as is; the 0.85 threshold is the
  knob. `interview_at` is not in the SQLite mirror.
- The browser tests cover Candidatures and the Exécutions buttons only; Tri, Offres, Leads and
  the record panel are still checked by hand (docs/design/AUDIT.md).
- 2026-11-01: `test_jobs.py` used a fixed `_NOW` (2026-10-01) that aged out of the 30-day dedup
  window measured from the real clock (fixed: `_NOW` is now relative). Other test files still
  carry fixed October 2026 dates (`tests/unit/conftest.py`, repositories, funding, leads); they
  pass today, but any that go through a `datetime.now()` window will age the same way.
- **AI rerank:** the SQLite mirror of the verdicts is a day behind (the export runs before the
  pipeline); only `ai-report` reads it, the dashboard reads D1 live. `ai.js` trusts the
  `ai_hash` field of `data.json` (it does not recompute it). The Claude 400 "credit" detection
  is a message match; a 402 is the documented code.
- Closure check covers France Travail only; Jooble/Adzuna rows are never asked and rely on
  `jobs.max_age_days`. A job whose check keeps answering UNKNOWN stays visible and is asked
  again daily until the age cut-off hides it (counted in `errors`). 404 is read as closed
  without having been observed. The local DB now holds today's fetch (533 → 1587 rows).
- Dashboard: an ELIGIBLE job gated by a seniority keyword alone shows "—" for required years
  (only the parser's number or the stretch note is stored; the gate is never re-run). The
  Leads tab's "open jobs" counts ELIGIBLE only, like the digest. `playwright-cli` blocks
  `file:` URLs: serve `site/` with `python -m http.server` to look at it in that tool.
- A stretch job is decided by the parsed minimum or the seniority keyword map. "confirmé" = 3
  comes from `seniority_min_years`; a posting that says "confirmé" and means 5 lands in the
  stretch tier. The map is the fix, never the gate.
- Rows already notified before M18 are not re-sent when they move from REJECTED to STRETCH
  (they were never notified, so they will be sent once, in the stretch section, after the
  production reprocess).
- The title veto keeps a dev title that also names a role_title: "Développeur FullStack -
  Java/Angular/DevOps" survives the veto by design (it was rejected on CONTRACT anyway).
  Tighten `role_titles` if those turn out to be noise.
- `job-match run` twice in a day is now safe, but the second run still re-scores every job
  and rewrites its row. Harmless, just wasted work.
- Under the national scope a Jooble/Adzuna location the communes list cannot read ("", a
  lieu-dit, a business park not in `EXTRA_PLACES`) is **rejected** on LOCATION. That is the
  intended trade; the fix for a real French place is one `EXTRA_PLACES` line.
- A commune name shared by several departments ("Saint-Denis", "Sainte-Marie") resolves to no
  single department: the job passes the gate, but lands in the "?" bucket and its dedup block
  falls back to the location text.
- `fr_communes.tsv` is a snapshot (2026-10-18); communes merge every January. Rebuild with
  `scripts/build_fr_communes.py` when a merged town shows up rejected.
- Contract `UNKNOWN` now passes the gate, so Jooble/Adzuna jobs with no contract field reach
  scoring. If that proves noisy, add a scoring penalty — not a gate rejection.
- Cross-source dedup is fuzzy on title+description within one company. A reposting agency that
  renames the company still yields two canonical rows (same limitation as before).
- A national France Travail query is clamped at 1050 offers (`range` start <= 1000, end <= 1149,
  150 per page, per the docs). A keyword with more offers than that in its window is truncated,
  with a WARNING per query. On 2026-10-18 the API served `range=3000-3149`, so the ceiling may be
  gone; the clamp stays until measured again.
- France Travail offers older than `published_since_days` are never fetched. A gap longer than
  the window (failed runs, paused schedule) loses them unless the window is raised for one run.
- `JoobleSource.radius_km` is dormant: every city probed returned 0 with or without it.
- `FOREIGN_PLACES` is a marker list: an unlisted foreign city from France Travail (no 99
  prefix) resolves to unknown and is kept. From Jooble/Adzuna it is rejected anyway.
- A French employer whose location field names a foreign HQ is rejected on LOCATION.
- Jooble pagination depth is `max_calls_per_run // len(regions)` pages: 13 regions, 26 calls
  = 2 pages = 100 offers per region. Raise `sources.jooble.max_calls_per_run` rather than
  trimming regions if depth matters. Overseas regions are not queried on Jooble.
- The Jooble probe measured one region on one day. If a region's union of keywords ever exceeds
  what the budget can page through, the relevance ranking decides what we lose, not us.
- Jooble returns a snippet, not the full description: the experience parser and the scorer see
  less text for those jobs than for France Travail ones.
- Existing funding events also lack the stricter hiring/country extraction until reprocessed: trigger
  "Daily run" manually with `reprocess_since` (the DB lives in the private data repo).
- Existing funding events have no `country` until `job-match funding reprocess --since <date>` is run.
- Job ↔ funding matching is exact on the normalized company name. FT employer names that differ beyond case,
  accents and legal suffixes (e.g. a holding name) will not match. Fuzzy company matching is not done.
- Cross-source funding dedup is per company via the 30-day lead window only: the same raise covered by Maddyness
  and FrenchWeb yields two events and one lead.
- Funding extractor: company heuristic precision is unmeasured until live data (`funding_no_company` counter).
  Lowercase brand names and "X et Y lèvent" are not recognised by design.
- `funding reprocess` retries articles whose fetch fails on every run (`processed_at` stays NULL) while the
  URL is in the DB. Acceptable for a manual command.
- Maddyness RSS has full `content:encoded` in the feed; we ignore it and fetch the page for a single code path.
  Revisit if article fetches become a cost.
- Funding dry run uses an in-memory DB (same convention as `job-match run --dry-run`), so every article counts as new.
- job-match-scorer: English-only tokenizer (strips accents), no JSON output, young repo (2 commits)
- France Travail API credentials (`FT_CLIENT_ID`/`FT_CLIENT_SECRET`) are needed before M2 can run live. The tests
  use fixtures.

## Session log

- **2026-12-17 — funding report** (branch `feat/funding-report`, ADR 0033): `job-match funding-report`
  (md / html), Leads « Télécharger le rapport », optional `/api/funding/report` (off) for n8n.
  Suite 2348 → 2370 passed.
- **2026-12-15 — coverage BE / UK** (branch `feat/coverage-be-uk`, ADR 0032): Belgian
  locations, remote UK / Europe rule, FR / NL / EN parsing, market badge, 273 target
  companies, five board types, `discover-ats`, coverage in the run summary.
  Suite 2265 → 2347 passed.
- **2026-12-15 — careers URLs** (branch `fix/careers-urls`): 61 of 78 dead careers URLs
  fixed and checked, discovery re-run (17 proposed). Suite 2347 → 2348 passed.
- **2026-12-09 — audit pass M0 → M2** (autonomous, branch `chore/audit-m0-m2`): audit
  (`docs/audit/AUDIT.md`), ten P1 fixes with regression tests, source health (ADR 0031).
  Fast suite 1965 + 2 failing → 2026 passed; browser + worker 101 → 111 passed.
- **2026-11-04 — four-item pass** (ATS boards + career-ops export, dashboard redesign and split,
  performance with a golden test, ops summary and alert). ADRs 0020–0022, `docs/positioning.md`,
  `docs/assets/dashboard/`. Measured: run 5.50 → 2.00 s; Offres 14 → 21 rows at 1440×900,
  dismiss 1 click → 1 key, « candidature envoyée » 3 clicks → 1 key, why 2 clicks → 1 key.
- 2026-11-04: download speed (ADR 0019 amendment): measure-only layout search, Latin Inter
  subsets without GSUB embedded whole, preload on Candidatures, hover prefetch, session cache.
  First CV PDF ~125 ms after preload, second ~37 ms (was 5.4–6.2 s). 1527 Python passed.
- 2026-10-25: M25 AI rerank (ADR 0016 accepted). Worker cron → Claude Haiku 5.5 (strict JSON,
  cached system block) → Workers AI fallback → D1 verdicts/usage/disagreements/runs, anonymous
  profile summary as a separate site file, SQLite mirror + `ai-report`, Tri ordered by the AI
  score with `hors_sujet` out and an « Avis de l’IA » filter in Offres, « Rerank IA » in
  Exécutions. Second cron 09:30, `AI_DAILY_LIMIT` as a var, non-quota 4xx stop the run,
  `scripts/ai-smoke.mjs`. Verified at 1440/390 with a mocked `/api/`. 167 Node + 1484 Python
  tests, ruff clean.
- 2026-10-20 (3): Application tracking (M21). D1 + Worker API with Access JWT checks,
  "Aujourd'hui" view, details form, D1 → jobs DB mirror, digest exclusion and "Relances du
  jour". Verified with wrangler dev + a local Access proxy + playwright-cli. ADR 0012.
- 2026-10-19 (3): Offer closure check (M20). Measured the detail endpoint (204 = closed),
  added `closed_at`/`last_checked_at`, `check_offer` on the France Travail adapter, the
  post-collection `check_closed` step (24 h interval, unknown never closes), the
  `jobs.max_age_days` cut-off in digest and dashboard, Posted/Age columns, checked/closed in
  the run summary. Local run: 104 checked, 39 closed. ADR 0010. 1175 tests passing.
- 2026-10-19 (2): CI collection fix. Dashboard seed helpers became conftest fixtures (no
  `tests` package imports), local test command aligned with `ci.yml` (`.venv\Scripts\pytest -q`),
  `lang="fr"` and uppercase contracts on the dashboard. 1123 tests passing under plain `pytest`.
- 2026-10-19: Private web dashboard (M19). Static generator (`job-match dashboard`), allow-listed
  data, XSS-safe embedding, three tabs with filters/sort/details and a run funnel, DESIGN.md
  tokens in dark and light, Cloudflare Worker static-assets deploy after the DB push in
  `daily.yml`, ADR 0009. Verified with playwright-cli at 1440/390 in both themes and from
  `file://`. 1123 tests passing.
- 2026-10-18 (3): Experience stretch tier (M18). Measured 145 EXPERIENCE-only rejections on
  the local DB (25 at exactly +1 year, 21 of them scoring ≥ 60), then built the tier:
  `experience.stretch_years`, `Eligibility.STRETCH`, stretch line in the explanations, digest
  section "À tenter", separate counts in run and reprocess. Local reprocess: 533 read, EXPERIENCE rejections 286 to 197, eligible 85, strong 28, stretch 43 (25 explicit + 18 "confirme"), 1 new duplicate link; digest preview: 31 stretch cards above 60.
  ADR 0008. 1087 tests passing.
- 2026-10-18 (2): Production log fixes. Found that France Travail pagination never worked
  (`Range` header ignored; `range` query param fixed it: 150 → 738 distinct on one keyword).
  Added `sort=1` and `publieeDepuis` from settings (3 days): 25 → 13 calls, 0 truncation.
  Jooble city + radius probe: 0 everywhere, decision left open. `SMTP_PORT` to a repository
  variable, empty port = default. 1061 tests passing.
- 2026-10-18: US jobs in the digest. Measured Jooble (empty location = worldwide, 0% French;
  "France" = 16 offers; fr.jooble.org 403) and switched to one query per French region.
  Gate now needs a positively French location from Jooble/Adzuna, backed by the official
  communes list shipped as package data (35k rows), an n-gram scanner, US "City, ST"
  detection, and ligature folding in `normalize_text`. Reprocess prints the "?" bucket.
  ADR 0007. 1037 tests passing.
- 2026-10-16: Dedup blocks. Title + department block when the employer is hidden, the department
  in the company block too (`same_block_location` keeps an unreadable location comparable),
  rejected rows excluded as canonicals, and a dedup replay inside `job-match reprocess` that adds
  and removes links (+2 then -2 on the real DB, digest pool 83 -> 81 -> 83). ADR 0006. 946 tests
  passing.
- 2026-10-16: National search. `location_scope: france` as the single geography setting,
  France Travail paginated nationwide inside its 1050-offer API window (truncation warned,
  HTTP 400 non-fatal), Jooble querying "France" once, a tri-state French/foreign/unknown
  gate, and `by_department` in the run summary. ADR 0005. 903 tests passing.
- 2026-09-30: brief created. M0 architecture written, with user-requested changes: M1/M2 swapped, private data
  repo, example profile, JMS experimental.
- 2026-10-01: M1 complete. Project skeleton, domain model, config loader, 26 tests green.
- 2026-10-01: M2 complete. France Travail adapter: OAuth2, pagination, retry/backoff, 20 new tests (46 total).
- 2026-10-01: M3 complete. Experience parser + eligibility gate, 55 new tests (101 total).
- 2026-10-01: M4 complete. Native scoring engine: `NativeRuleScorer`, `ScoringEngine`, 26 new tests (127 total).
- 2026-10-01: M5 complete. SQLite persistence: migration runner, 5 repositories, 24 new tests (151 total).
- 2026-10-01: M6 complete. Normalization module, fingerprint, DedupEngine, migration 0002, 60 new tests (211 total).
- 2026-10-01: M6b complete. `pipelines/jobs.py`, CLI `job-match run`, `load_aliases`, 13 new tests (229 total).
- 2026-10-02: Post-M6b fixes. FT adapter: per-keyword queries, throttle (3 req/s), api_calls counter.
  Seniority keyword gate (`infer_seniority_min`). `rejected_jobs` unique-count invariant. 261 tests.
  Live run (--limit 50 --dry-run): 3 strong (ALENTA 87, EKIMETRICS 77, Nextep HR 72).
- 2026-10-02: M8 complete. Email digest: `notification/digest.py` (HTML + plain-text, HTML-escaped),
  `notification/email_notifier.py` (SMTP_SSL/STARTTLS, Gmail app password), `notification/service.py`
  (NotificationService Protocol). `job-match digest [--dry-run]` CLI. `list_unnotified`/`mark_notified`
  added to `JobRepository`. 285 tests passing.
- 2026-10-02: M9 complete. `.github/workflows/ci.yml` (push/PR: lint + test).
  `.github/workflows/daily.yml` (cron 07:00 UTC + workflow_dispatch; restore profile + DB from secrets,
  run pipeline, WAL checkpoint + VACUUM, send digest, push DB to private repo; digest is continue-on-error;
  push gated on wal.outcome == success). `docs/adr/0001-sqlite-persistence-private-data-repo.md`.
  `.gitignore` updated with `*.sqlite-wal`, `*.sqlite-shm`. Ruff clean, 285 tests.
  Manual GitHub setup required — see instructions below.
- 2026-10-02: Post-M6b fixes. FT adapter: one request per (keyword × dept), throttle (3 req/s),
  api_calls in RunSummary. Seniority keyword rule (`infer_seniority_min`, configurable in settings.yaml).
  Gate: explicit year always wins over seniority keyword. RunSummary: `rejected_jobs` = unique jobs count.
  CLI: prints loaded profile + experience_years, reason breakdown labeled "may sum > jobs".
  `scripts/diagnose.py` added. 261 tests passing.
  Live run (--limit 50 --dry-run): 50 fetched, 44 rejected, 3 eligible, 3 strong.
  Strong matches: ALENTA 87 (eligible because description says "au moins 2 ans", overrides seniority keywords),
  EKIMETRICS 77, Nextep HR 72.
- 2026-10-04: M10 complete. RSS ingestion: Maddyness + FrenchWeb adapters, `ArticleFetcher`, URL dedup,
  migration 0003, `job-match funding run`, ADR 0002. 361 tests passing.
- 2026-10-04: M11 complete. Rule-based funding extractor with evidence, FundingEvent/Company/Lead, lead dedup,
  migration 0004, `job-match funding reprocess`, ADR 0003. 456 tests passing. One event per article (M11b deferred).
- 2026-10-05: Test added: "InBolt"/"Inbolt" share one company and one lead.
- 2026-10-05: M12 complete. Lead ↔ Company ↔ Job link at digest time, Funding Leads digest section, leads
  marked after send, funding run in `daily.yml`. 482 tests passing.
- 2026-10-05: Quality fixes from the first real digest. Jobs: relevance gate (`NOT_RELEVANT`, keywords in
  settings.yaml), `digest.min_score: 60`, `jobs.search_query` stored + shown in the digest (DEBUG log only).
  Funding: hiring needs a verb/plan and sits in the anchor window; briefs scoped to the company paragraph;
  explicit `country`. Digest: `funding.lead_filters` (countries, min_amount_eur, exclude_sectors),
  `digest.max_leads: 10`, priority then amount, overflow rolls over. Migration 0005. 537 tests passing.
  Replay on today's frozen live data: jobs emailed 102 → 25, leads emailed 26 → 10 (3 country-filtered,
  13 roll over), high-priority leads 14 → 1 (see open decision on the hiring window).
- 2026-10-16: Measured Jooble's keyword semantics (OR + relevance ranking, union coverage
  100%) with a 4-call probe, then collapsed the adapter to one combined query per region and
  spent the freed budget on pagination (pages count as calls). 780 tests passing.
- 2026-10-16: Daily workflow can clean the production DB: `reprocess_since` + new
  `reprocess_scope` inputs drive `job-match reprocess` before the digest, counts only in the
  log (`--limit 0`). 772 tests passing.
- 2026-10-16: Location gate fixed to accept the departments we query (`ft_search.departments` as
  the single source of truth, unparseable location kept); FT per-query keyword moved to DEBUG and
  the per-keyword summary block off stdout (public Actions log). 586 tests.
- 2026-10-16: Diagnosed the empty digest (self-referential duplicate links from running the
  pipeline twice in a day), fixed the cause and added cleanup; added the dev-title relevance
  veto and `job-match reprocess`. Reprocess on the real DB: 85 eligible, 28 strong,
  digest-visible 0 → 70. 765 tests passing.
- 2026-10-16: M13 complete (bar the Jooble live run). Jooble + Adzuna adapters, source factory,
  `sources` config, `fr_geo.py`, contract parser, multi-source pipeline with cross-source dedup
  and `by_source`, httpx URL logging silenced, ADR 0004. 710 tests passing.
- 2026-10-05: Follow-ups. Single-topic hiring exception (tie-back to raise/company), lead ranking
  hiring → early round → recency, keyword `production` replaced by `ingénieur de production informatique`
  (`exploitation` kept), `daily.yml` workflow_dispatch input `reprocess_since` (runs before the digest,
  input passed via env). 549 tests passing.
- 2026-11-01: M26 parts 1–2 (ADR 0017). Private master CV + contact sheet, `job-match cv
  validate | push` (wrangler R2), Worker cron every 10 min generating strict-JSON CV + letter
  with `claude-sonnet-5-5`, anti-invention validator with one retry, monthly budget per model
  in `ai_usage` (D1 migration 0005, mirror 0011), routes and « Regénérer » button,
  `scripts/docs-smoke.mjs`. Also: `job_match.clock` (test-only `JOB_MATCH_FAKE_NOW`), the +90-day
  re-run of the suite, the rerank cap counting billed calls only, `ai-smoke.mjs` on Windows.
  191 Node + 1501 Python tests.
- 2026-11-01 (later): M26 v3 + parts 3–4. Prompt v3 with `wrong_tense`, `availability_missing`,
  `profile_address`, skill catalog ids, `first_errors`; master updated (`available_from`,
  catalog, 7 countries) and pushed to the new bucket; `render.js` (pdf-lib + Inter, OOXML +
  fflate), `renderReady`, download routes, Kanban/Tableau toggle and table; npm ci in CI.
  210 Node + 1503 Python tests.
- 2026-11-01 (later still): prompt v4 (`availability_misplaced`, `profile_chronology`,
  `conclusion_facts`, `skills_order`, targeted retry with `RETRY_SCHEMA` + `mergeRetry`),
  `docs-smoke --render-only` and the PDF/DOCX copies; v3 files rendered locally. 215 Node +
  1503 Python tests.
- 2026-11-01 (evening): dense one-page CV. All relevant bullets (MAX_BULLETS 18,
  `too_few_bullets`), skill groups from the master (`skill_groups`, 7 max, `skills_order`),
  `headline_techs` title line, bold by the template (`emphasize`: offer terms + key numbers),
  Certifications unrendered, Engagement section, fill-to-one-page layout with measured fill
  (`renderCvPdfInfo`), `docs-smoke --force`. 218 Node + 1505 Python tests.
- 2026-11-04: fix prod 1102 (ADR 0019). The browser renders the PDF/DOCX from
  `GET /api/documents/:key/v<n>/content.json` with the Worker's `render.js` shipped as an asset
  (UMD vendor builds, Inter TTFs); the Worker renders nothing (routes, cron batch, fonts.js and
  the wrangler rule removed); stuck `running` rows requeued after 15 min, `api_error` retried
  once (migration 0008); CPU budget test per route. 287 Node + 1525 Python tests.
