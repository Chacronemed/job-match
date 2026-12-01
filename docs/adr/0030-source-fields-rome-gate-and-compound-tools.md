# ADR 0030: Source fields before the text, a ROME gate, whole tool names

**Status:** accepted, 2026-12-01

## Context

Three wrong results reached the Tri:

1. A France Travail offer whose "Profil souhaité" block says "Expérience 8 An(s)" was shown as
   "Années non précisées" and scored 89. The adapter mapped the title, the description and the
   contract, and dropped `experienceLibelle`, `experienceExige` and `experienceCommentaire`; the
   experience parser only ever saw the description, which named no number. ARCHITECTURE § 7 had
   planned to read that field "as a neutral hint"; it was never coded.
2. Offers of another trade (médecin généraliste, gynécologue). France Travail's `motsCles` is a
   full-text search, so a keyword such as "plateforme", "réseau" or "exploitation" returns any
   trade. The relevance gate then passes on one preferred skill anywhere in the description
   (aliases and "je maîtrise" overrides included) or on a target keyword at the start of a
   title word, and the title veto only knows the trades listed in `title_relevance.off_domain`:
   a title naming none of them is "other" (a penalty), and a title naming a core term
   ("Médecin coordonnateur de plateforme") is even protected.
3. "Azure DevOps" validated the preferred skill "devops" and triggered the negative skill
   "azure": skills match as whole words, and both are words of that tool's name.

## Decision

**Source fields.** Three neutral fields on `Job`, filled by the adapter from structured data
only and stored in their own columns (migration 0014): `declared_experience` (the source's
experience line as worded), `occupation_code` (France Travail: the ROME code) and `salary_min`
(yearly gross minimum in euros, from a yearly or monthly amount; an hourly rate, a comment or
an implausible amount is null). `adapters/jobs/france_travail.source_facts(raw)` builds them, so
`job-match reprocess` can read them back from a stored raw payload.

**Experience.** `experience.parser.parse_offer(description, declared)`:

- a declared number of years or months wins over the text, in both directions;
- "Débutant accepté" is the form's default value: it stands (0 year) only when the text gives
  no number, and the gate believes a seniority keyword asking for more over it;
- a declared field without a number ("Expérience exigée") leaves the text's reading, or
  `UNKNOWN` when the text says nothing. No number is invented.

The gate's basis is `declared` ("champ expérience de l'annonce" on the page), so the badge and
the "Pourquoi" panel show the years and where they came from.

**Salary signal.** No required years anywhere (declared field, text, seniority keyword; a
declared "Débutant accepté" alone counts as none) and `salary_min >=
experience.senior_salary_min` (52 000): the scorer applies `senior_salary_penalty` (-10) with
its own explanation line, the page says "probablement senior". Never a rejection: experience
stays a gate on years, and a salary is not a number of years.

**ROME gate.** `eligibility.rome_codes` lists the allowed code prefixes (`[M18]`, the
"Systèmes d'information et de télécommunication" family). An offer whose source gives a code
outside them is rejected with `RejectionReason.ROME`; an offer with no code (every source but
France Travail) is never rejected by this gate. The run summary counts the reason and the
rejections per code (`rejected_by_occupation`), which is how the list gets tuned.

**Title blocklist.** `title_relevance.blocklist` (médecin, infirmi, gynécologue, pharmacien,
aide-soignant…) is checked before the title families: vetoed with `TITLE` even next to a core
term. It is the net for the sources without a ROME code.

**Whole tool names.** `compound_tools` in settings.yaml lists tool names made of other
skills' names. `normalization/skills.compound_spans` finds them once per text; `find_term`
skips an occurrence that is a strict part of one. So "devops" and "azure" do not match inside
"Azure DevOps", a real "DevOps" elsewhere in the text still does, and a skill or an alias
spelled like the whole tool ("azure devops" in the vocabulary, "gitlab ci" as an alias of
gitlab) matches as before. Titles are not masked: "Ingénieur Azure DevOps" is a DevOps title.

**Replay.** `reprocess_jobs` reads the three fields back from the newest raw payload of each
stored offer that lacks them, then applies the current rules. An offer I kept or applied to
(`TRACKED_STATUSES`) that the rules now reject is not written at all: it is counted
(`protected`) and listed by `job-match reprocess --report`. The daily collection applies the
same protection to an offer it fetches again. The summary also counts the offers that leave
(`newly_rejected`, per reason) and come back (`newly_admitted`).

## Alternatives

- Appending the experience line to the description: one parser path, but the text and the
  field could no longer be told apart, and the stored description would not be the source's.
- Reading the raw payload at gate time instead of new columns: no migration, but the gate
  would depend on a table pruned after 60 days.
- Searching France Travail by ROME code instead of keywords: the profile's keywords find
  offers filed under neighbouring codes inside M18; the code is a better filter than a query.
- Deriving the compound tools from every multi-word alias: "google cloud" would stop counting
  as "cloud". An explicit list changes only what it names.
- A salary rejection threshold: a salary is a hint, and FT salaries are often mistyped.

## Consequences

- An offer can come back: a declared "2 An(s)" above a text asking for 6 years is 2 years.
- Offers filed outside M18 are lost even when they are IT jobs (I1401, maintenance
  informatique): the per-code count in the run summary shows them, the list is one line.
- Raw payloads older than `raw_payloads.retention_days` are gone: those offers keep their
  text-only verdict (they are also past `jobs.max_age_days`, so not shown).
- The salary signal only exists for France Travail; Adzuna's `salary_min` is often predicted
  and is not read.
