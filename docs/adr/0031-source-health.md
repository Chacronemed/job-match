# ADR 0031: Source health, read from what the run already counts

**Status:** accepted, 2026-12-09

## Context

The run summary says how many offers each source fetched, and the outage guard (ADR 0027) says
when a whole source looks down. Nothing says, per source and per ATS board, whether it answered,
when it last did, and how many of its offers were new. The audit of 2026-12-09 found four holes
behind that (E1 to E4 in `docs/audit/AUDIT.md`):

- an ATS board that fails (503, 404, unreadable body) is stored as a board at 0, like an empty one;
- a France Travail query refused on its first page (HTTP 400) is logged as a refused range and
  counted as a successful empty query;
- a refused token (401 / 403) is not counted as a failed request, against ADR 0027;
- the sidebar's « Dernière collecte réussie » reads the newest run, a reprocess included, and
  ignores a source read as down.

## Decision

1. **One status per source and per board, per run**, from `HealthStatus`
   (`adapters/jobs/base.py`): `ok`, `degraded`, `blocked`, `limited`, `unavailable`, `skipped`,
   `unknown`. On the page: OK, Dégradé, Bloqué, Limité, Indisponible, Sauté, Inconnu.
2. **Nothing new is measured.** `pipelines/health.py` is pure and reads what exists: `by_source`,
   the adapters' `request_stats`, the outage guard's verdicts, the Workday tenant statuses. Two
   optional adapter attributes are added, read with `getattr` like the others:
   `health_note` (access refused, quota reached: what a ratio cannot name) and `board_health`
   (one entry per board with its status and reason).
3. **Rules, first match wins, for a source:** access refused with nothing fetched is `blocked`;
   a whole-source outage is `unavailable`; a fetch that raised before any offer is
   `unavailable`; a quota answer is `limited`; every board read failed is `unavailable`; some
   boards failed or were read in part is `degraded`; a fetch stopped halfway or some failed
   requests is `degraded`; otherwise `ok`. An empty answer without a failure is `ok`.
4. **Stored in the run summary** as `health` (`runs.summary_json`, no migration, no new table):
   `{source, board, label, status, reason, fetched, new, eligible, failed}`. `new` is an offer
   whose `source_job_id` was not stored before the run, counted once.
5. **Last attempt and last success are derived**, not stored: `source_health` reads the last 30
   collections. Success means the source answered (`ok`, `limited`, `degraded`). No success in
   the window is `None`, shown as such. A run stored before `health` existed is read from its
   counters and says `unknown` where they cannot tell.
6. **`by_board` keeps storing a failed board as 0.** The outage guard relies on it to suspend
   the closures of a board that listed plenty the day before. The status, not the count, now
   tells the two apart.
7. **A failed board does not raise the run's `errors`.** A board that stays 404 would turn
   every day's run amber; its status and the « Santé des sources » block carry it.
8. **Banner only for an important source down** (`IMPORTANT_SOURCES`: France Travail, or the
   career pages as a whole when every board read failed), status `unavailable` or `blocked` at
   the latest collection. One board down is a line in Exécutions.

## Alternatives

- A `source_health` table updated at each run: a second place to keep in step with the runs
  table, and a migration, for what thirty stored summaries already answer.
- Raising `errors` per failed board: simple, and noisy every day for one dead board.
- Removing failed boards from `by_board`: cleaner data, but the guard's board rule would stop
  firing on a board that goes from 40 postings to unreachable.

## Consequences

- Each stored run grows by about 120 bytes per board (some 7 KB with sixty boards).
- Dates before the first run that stores `health` are approximate for boards: a failed board
  was stored as 0 and reads `unknown`.
- `IMPORTANT_SOURCES` is a constant. Move it to `config/settings.yaml` if a third source
  becomes one the Tri depends on.
- The counting fixes change the outage guard's inputs in one direction only: more failures
  are seen (a refused token, a refused query). A dead France Travail key now also trips the
  failed-request rule of ADR 0027, not only the « 0 against its history » one.
