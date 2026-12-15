# ADR 0032: Belgium, fully remote UK / Europe, and more career-site feeds

**Status:** accepted, 2026-12-15

## Context

Most offers came from France Travail and a few dozen company boards (ADR 0020). The goal is
many more relevant offers straight from employers' career sites, on three markets:

- **France**, as before;
- **Belgium** (Brussels, Wallonia, Flanders), offers written in French, Dutch or English;
- **100 % remote UK / Europe**, when a candidate living in France may apply.

Three things were missing: the gate rejected every place outside France, the experience and
contract parsers read French only, and the only way to add a board was to guess its ATS by hand.
Many employers in these markets use ATS this project did not read (Teamtailor, Recruitee,
Workable, Personio) or no ATS at all.

## Decision

1. **A market per company and per board.** `config/companies.yaml` and `config/ats_boards.yaml`
   carry `country: FR | BE | UK` (FR by default). The market tells SmartRecruiters and Workday
   which country to list (`be`, `gb`) and feeds the run summary's coverage.
2. **Belgium is opt-in, in `settings.yaml`.** `geography.belgium` lists what is accepted: the
   country (`Belgique`), a region (`Bruxelles`, `Wallonie`, `Flandre`) or cities. A Belgian
   place is read from a table (`normalization/countries.py`): country, regions, provinces, the
   19 Brussels communes, the main cities in French and Dutch. Names shared with French towns
   (`Mons`, `Halle`, `Spa`) count only beside another Belgian marker. A place abroad that is
   neither Belgian nor remote UK / Europe is rejected, which closes an old hole: « Remote, US »
   used to pass on the word « remote ».
3. **The remote UK / Europe rule** (`eligibility/remote.py`) runs only for an offer located in
   the UK or Europe-wide (`geography.remote_uk_europe`, on by default):
   - not fully remote (hybrid, on site, an office named) → rejected `LOCATION`;
   - fully remote but tied to the UK (right to work in the UK, must live in the UK, UK
     residents only, UK work visa) → rejected **`REMOTE_UK_ONLY`**, with the sentence;
   - fully remote and open (EMEA, Europe, EU, anywhere, France named, employer of record,
     European time zones) → eligible, `remote = open`;
   - fully remote and silent on where the candidate may live → eligible, **`to_verify`**: the
     dashboard shows « À vérifier » next to the market badge. Never a silent rejection.
4. **Parsing in three languages.** Experience: « 3 ans », « 3 jaar ervaring », « 3+ years »,
   « minimum 2 years », « tussen 2 en 4 jaar »; vague wording (« ruime ervaring », « solid
   experience ») stays `UNKNOWN`. Contracts: CDI also reads « contrat à durée indéterminée »,
   « vast contract », « onbepaalde duur », « permanent »; contractor / freelance / IR35 /
   day rate are rejected by the contract filter as before. « Full-time » is working time, not
   a contract: it stays `UNKNOWN` and passes.
5. **Five more board types**, in the `ats` source, each a public feed the career site itself
   publishes or documents, read with the same normalization, gates, dedup and scoring:

   | ATS | Endpoint | Why this one |
   |---|---|---|
   | Teamtailor | `https://<host>/jobs.rss` (paged by 100) | documented RSS for syndication |
   | Recruitee | `https://<x>.recruitee.com/api/offers/` | the Careers Site API |
   | Workable | `apply.workable.com/api/v1/widget/accounts/<x>?details=true` | documented public endpoint |
   | Personio | `https://<x>.jobs.personio.de/xml?language=fr\|en` | documented XML feed |
   | JSON-LD | the host's sitemap, then each offer page's `JobPosting` block | sites with no feed |

   Personio's `yearsOfExperience` and JSON-LD's `monthsOfExperience` become the offer's declared
   experience, like France Travail's field.
6. **JSON-LD amends ADR 0020's « no HTML page is fetched ».** An offer page is fetched only
   for its `<script type="application/ld+json">` block of type `JobPosting`, the markup the
   site publishes for search engines; nothing else of the page is read or kept. The sitemap is
   the listing (a page it drops is closed), a page is read once (its id is the hash of its
   URL), at most `max_postings` new pages per board and run (30 by default), the newest first,
   at the site's `Crawl-delay` (a site asking for more than 60 s is not read).
7. **robots.txt first** (`adapters/robots.py`) for the new board types and for
   `discover-ats`: a disallowed URL is never fetched; an unreadable robots.txt (403, 5xx,
   network error) means no fetch; no file (404) means allowed. The JSON APIs of ADR 0020 are
   read as before.
8. **`job-match discover-ats` proposes, never activates.** For each company not verified and
   not already read, the careers page is read once (robots.txt asked at every redirect hop),
   the ATS found by URL or script pattern, then its public feed asked how many offers it lists;
   failing that, the site's JSON-LD. One request every 2 s whatever the host, no retry; a 401,
   403 or 429 is reported `blocked`, never worked around. The answers go to
   `config/ats_proposals.yaml` (`proposed`, `ats_verified: false`, the date, the board line to
   paste); no source reads that file.
9. **Coverage in the run summary**: companies with a board per market and ATS, and fetched /
   eligible / to-verify offers per market (by each offer's own location), in the CLI summary,
   the GitHub job summary and the dashboard's Exécutions view.

## Sources set aside

- **LinkedIn**, and any page behind a login or an anti-robot check: excluded by rule.
- **DigitalRecruiters' feed**: tokenized per employer (`/export/job-ads/{token}`); its career
  sites' own API is undocumented. Its offer pages carry JSON-LD: read that way when the site's
  robots.txt allows it.
- **VDAB** (Flanders): the API is for registered partners (client id, terms to sign).
- **Actiris** (Brussels): no public API or open data; private use only.
- **Le Forem** (Wallonia): open data on ODWB (CC BY-SA 4.0), but without the offer text, so
  neither the experience gate nor the scoring could read it. Documented, not coded.
- **Recruitee after 10 February 2027**: the API will require an `X-Careers-Sites-Token`
  created by the employer. A board then answers 401 and is shown unavailable with that reason;
  no token is looked for.
- **Workday**: unchanged (ADR 0020 amendment): its edge blocks this client; nothing is retried.

## Alternatives

- One generic HTML crawler: scraping, excluded by ADR 0020; brittle.
- An aggregator API (Adzuna, Jooble for BE / UK): reposts without the employer's text, and
  the remote-from-France question needs the employer's own wording.
- Keep Belgium in the private profile: it is a market choice, not personal data; settings.yaml
  is simpler and testable.

## Consequences

- More boards, each one GET a run (Teamtailor one per hundred jobs, JSON-LD one per new page).
- A company must be checked by hand before its board is read; the proposals file is the queue.
- The remote rule's patterns are English and French; a new wording seen on a real offer is a
  test plus a pattern in `eligibility/remote.py`.
