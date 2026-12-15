import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from job_match.adapters.jobs.base import JobSource, source_payload
from job_match.adapters.jobs.factory import source_fact_reader
from job_match.config.schema import Profile, Settings
from job_match.dedup.engine import DedupEngine
from job_match.dedup.fingerprint import compute_fingerprint
from job_match.domain.models import (
    Company,
    Eligibility,
    EligibilityResult,
    ExperienceRequirement,
    Job,
    RawPayload,
    RunSummary,
    ScoringBreakdown,
)
from job_match.eligibility import gate
from job_match.eligibility import remote as remote_rule
from job_match.experience import parser as exp_parser
from job_match.normalization.company import normalize_company
from job_match.normalization.countries import MARKETS, market_key
from job_match.normalization.location import block_location, department_of
from job_match.normalization.title import normalize_title
from job_match.persistence.db import Database
from job_match.persistence.repositories import (
    ApplicationRepository,
    CompanyRepository,
    JobDuplicateRepository,
    JobRepository,
    RawPayloadRepository,
    RunRepository,
)
from job_match.pipelines.closure import check_closed
from job_match.pipelines.health import board_of, run_health
from job_match.pipelines.outage import banner, detect_collection_outages
from job_match.scoring.engine import ScoringEngine
from job_match.scoring.native import NativeRuleScorer
from job_match.tracking.constants import TRACKED_STATUSES, job_key

logger = logging.getLogger(__name__)

# Stored jobs runs read for the outage guard's history (it keeps the last
# `outage_guard.history_runs` where the source was up; a few more cover down days).
HISTORY_RUNS = 30


def run_jobs(
    sources: JobSource | Iterable[JobSource],
    profile: Profile,
    settings: Settings,
    db: Database,
    aliases: dict[str, list[str]],
    *,
    dry_run: bool = False,
    vocabulary: tuple[str, ...] = (),
) -> RunSummary:
    """Fetch → normalize → experience gate → dedup → score → store.

    `sources` is one JobSource or a sequence of them. Sources are drained in order and
    share one dedup pass, so the same offer on France Travail and Jooble becomes a
    canonical row plus a duplicate link — whichever source was read first wins.

    Volume is capped by each source, per query. The pipeline never caps globally: a
    global cap starves every query after the first one.
    """
    started_at = datetime.now(UTC)
    source_list = _as_sources(sources)
    job_repo = JobRepository(db.conn)
    company_repo = CompanyRepository(db.conn)
    dup_repo = JobDuplicateRepository(db.conn)
    raw_repo = RawPayloadRepository(db.conn)

    dedup_engine = DedupEngine(settings)
    scoring_engine = ScoringEngine([NativeRuleScorer(aliases, vocabulary)])

    window = datetime.now(UTC) - timedelta(days=settings.dedup_window_days)

    fetched = 0
    rejected_jobs = 0
    rejected_by_reason: dict[str, int] = {}
    duplicates = 0
    eligible = 0
    strong = 0
    stretch = 0
    rqth = {"recruiter": 0, "end_client": 0}
    rejected_by_occupation: dict[str, int] = {}
    # Offers I kept or applied to: a rejection by today's rules never overwrites them.
    tracked = ApplicationRepository(db.conn).keys_with_status(TRACKED_STATUSES)
    protected = 0
    errors = 0
    raw_stored = 0
    by_source: dict[str, dict[str, int]] = {}
    # Sources whose company is configured, not parsed (ats): fetched / eligible per company.
    by_company: dict[str, dict[str, dict[str, int]]] = {}
    by_department: dict[str, int] = {}
    # Where each fetched offer is (ADR 0032): fetched / eligible / to verify per market.
    by_market: dict[str, dict[str, int]] = {}
    seen_ids: list[int] = []  # rows the search returned today: open by definition
    # Source health (pipelines/health.py): the sources whose fetch raised, the offers seen
    # for the first time per source, and per board {new, eligible} for the board sources.
    fetch_failed: set[str] = set()
    new_by_source: dict[str, int] = {}
    board_counts: dict[str, dict[str, dict[str, int]]] = {}
    # What "normal" looks like for each source (ADR 0027): read before this run is stored.
    history = RunRepository(db.conn).list_recent(("jobs",), limit=HISTORY_RUNS)

    for source in source_list:
        counts = by_source.setdefault(
            source.name, {"fetched": 0, "eligible": 0, "duplicates": 0, "calls": 0}
        )
        # A source that pays for each detail call (ats: Workday) is told what is stored
        # already, so it only reads the postings it has never seen.
        known_ids = job_repo.list_source_job_ids(source.name)
        if (set_known := getattr(source, "set_known_ids", None)) is not None:
            set_known(known_ids)
        # Drained item by item: a query that fails halfway (a timeout on the fourth keyword)
        # keeps what the earlier queries returned, and the failure is counted.
        items: list = []
        try:
            for item in source.fetch(since=None):
                items.append(item)
        except Exception as exc:
            # One dead source must not cost us the others.
            logger.warning(
                "%s: fetch failed after %d item(s): %s", source.name, len(items), exc
            )
            errors += 1
            fetch_failed.add(source.name)
        finally:
            counts["calls"] = getattr(source, "api_calls_count", 0)
        board_keys = {
            str(b.get("board")) for b in getattr(source, "board_health", None) or ()
        }
        per_board = board_counts.setdefault(source.name, {}) if board_keys else None

        for raw in items:
            try:
                job: Job = source.to_job(raw)
            except Exception as exc:
                logger.warning("%s: to_job failed: %s", source.name, exc)
                errors += 1
                continue

            fetched += 1
            counts["fetched"] += 1
            company_counts = None
            if getattr(source, "reports_by_company", False):
                company_counts = by_company.setdefault(source.name, {}).setdefault(
                    job.company or "?", {"fetched": 0, "eligible": 0}
                )
                company_counts["fetched"] += 1
            board_tally = None
            if per_board is not None:
                board = board_of(job.source_job_id, board_keys)
                if board is not None:
                    board_tally = per_board.setdefault(board, {"new": 0, "eligible": 0})
            if job.source_job_id not in known_ids:
                # Seen for the first time, whatever the gate then says; once per offer,
                # even when two keywords return it.
                known_ids.add(job.source_job_id)
                new_by_source[source.name] = new_by_source.get(source.name, 0) + 1
                if board_tally is not None:
                    board_tally["new"] += 1

            # Raw payload, as the source sent it: private DB only, never logged.
            if not dry_run:
                try:
                    if raw_repo.save_if_changed(_raw_payload(source.name, job, raw, started_at)):
                        raw_stored += 1
                except Exception as exc:
                    logger.warning(
                        "%s: raw payload not stored: %s", source.name, type(exc).__name__
                    )
                    errors += 1
            # Where the offer is, not where we searched: a national query reports
            # area "all". "?" means no single department (a region, or a place that
            # is not in fr_geo).
            offer_dept = department_of(job.location) or "?"
            by_department[offer_dept] = by_department.get(offer_dept, 0) + 1
            market_tally = by_market.setdefault(
                market_key(job.location), {"fetched": 0, "eligible": 0, "to_verify": 0})
            market_tally["fetched"] += 1

            # Experience: the source's own field first, then the text
            exp = exp_parser.parse_offer(job.description, job.declared_experience)
            job = replace(job, experience=exp)

            # Fingerprint (computed before gate so rejected jobs are also deduped on re-run)
            fp = compute_fingerprint(job)
            job = replace(job, fingerprint=fp)

            # Eligibility gate
            elig = gate.evaluate(job, exp, profile, settings, aliases)
            # DEBUG only: query keywords come from the private profile; CI logs stay aggregate.
            logger.debug(
                "job %s query=%r eligible=%s reasons=%s",
                job.source_job_id, job.search_query, elig.eligible,
                ",".join(str(r) for r in elig.reasons) or "-",
            )
            if not elig.eligible:
                kept = _protected_row(job, tracked, job_repo)
                if kept is not None:
                    # Kept or applied: its stored verdict stays, the offer is still open.
                    protected += 1
                    if kept.id is not None:
                        seen_ids.append(kept.id)
                    if kept.eligibility is Eligibility.STRETCH:
                        stretch += 1
                    else:
                        eligible += 1
                        counts["eligible"] += 1
                    continue
                rejection = ", ".join(str(r) for r in elig.reasons)
                job = replace(
                    job,
                    eligibility=Eligibility.REJECTED,
                    rejection_reason=rejection,
                    scoring_breakdown=_rejected_breakdown(elig, exp),
                )
                _count_rqth(elig, rqth)
                _count_occupation(elig, rejected_by_occupation)
                rejected_jobs += 1  # one per job, regardless of how many reasons
                for r in elig.reasons:
                    rejected_by_reason[str(r)] = rejected_by_reason.get(str(r), 0) + 1
                if not dry_run:
                    _save(job, company_repo, job_repo)
                continue

            # Stretch is a tier of eligible, not a rejection: same dedup, same scoring.
            tier = Eligibility.STRETCH if elig.stretch else Eligibility.ELIGIBLE

            # Dedup
            exact, fuzzy = _candidate_blocks(job, job_repo, window)
            dedup_result = dedup_engine.check(job, exact, fuzzy)

            if dedup_result.is_duplicate:
                duplicates += 1
                counts["duplicates"] += 1
                job = replace(job, eligibility=tier)
                if not dry_run:
                    saved = _save(job, company_repo, job_repo)
                    if saved.id is not None:
                        seen_ids.append(saved.id)
                    if saved.id is not None and dedup_result.canonical_id is not None:
                        canonical_id = _canonical_of(dup_repo, dedup_result.canonical_id)
                        if canonical_id != saved.id:
                            dup_repo.save_link(
                                canonical_id,
                                saved.id,
                                dedup_result.reason or "unknown",
                                dedup_result.similarity,
                            )
                continue

            # Score
            breakdown = scoring_engine.score(job, profile, settings, elig, exp)
            job = replace(
                job,
                eligibility=tier,
                score=breakdown.score,
                scoring_breakdown=breakdown,
            )

            if elig.stretch:
                stretch += 1  # counted on its own: never eligible, never strong
            else:
                eligible += 1
                counts["eligible"] += 1
                market_tally["eligible"] += 1
                if elig.remote == remote_rule.TO_VERIFY:
                    market_tally["to_verify"] += 1
                if company_counts is not None:
                    company_counts["eligible"] += 1
                if board_tally is not None:
                    board_tally["eligible"] += 1
                if breakdown.score is not None and breakdown.score >= settings.strong_threshold:
                    strong += 1

            if not dry_run:
                saved = _save(job, company_repo, job_repo)
                if saved.id is not None:
                    seen_ids.append(saved.id)

    # Outage guard (ADR 0027): a source that fetched nothing against its history, or whose
    # requests mostly failed, or one ATS board listing nothing after a full previous run, is
    # down today; its offers are not asked about and nothing of it is closed.
    by_board = _by_board(source_list)
    request_stats = {
        source.name: getattr(source, "request_stats", None) for source in source_list
    }
    outages = detect_collection_outages(
        by_source, request_stats, by_board, history, settings.outage_guard
    )
    for outage in outages:
        logger.warning("%s", banner(outage))

    # Closure check: what the search just returned is open, everything else still shown
    # is asked at its source. Check calls count as API calls of their source.
    now = datetime.now(UTC)
    if not dry_run:
        job_repo.mark_open(seen_ids, now)
    closure = check_closed(source_list, settings, db, now, dry_run=dry_run, outages=outages)
    errors += closure.errors
    outages = [*outages, *closure.outages]
    for name, counts in by_source.items():
        per = closure.by_source.get(name, {})
        counts["checked"] = per.get("checked", 0)
        counts["closed"] = per.get("closed", 0)
        counts["suspended"] = per.get("suspended", 0)
    raw_pruned = 0
    if not dry_run:
        cutoff = now - timedelta(days=settings.raw_payloads.retention_days)
        raw_pruned = raw_repo.prune(cutoff)
    for source in source_list:
        by_source[source.name]["calls"] = getattr(source, "api_calls_count", 0)

    # Auto-archived applications (ADR 0028): counted from the mirror for the run summary and
    # the Exécutions page; the archive itself is derived everywhere, never written.
    archived_apps = ApplicationRepository(db.conn).list_archived(now.date(), settings.archive)
    archived_today = sum(1 for a in archived_apps if a.new_today)

    api_calls = sum(c["calls"] for c in by_source.values())
    stats = tuple(
        stat
        for source in source_list
        for stat in getattr(source, "query_stats", ())
    )
    by_area: dict[str, int] = {}
    by_keyword: dict[str, int] = {}
    for stat in stats:
        by_area[stat.area] = by_area.get(stat.area, 0) + stat.fetched
        by_keyword[stat.query] = by_keyword.get(stat.query, 0) + stat.fetched

    # Read after the closure check: its probes count in each board's calls.
    workday_boards = [
        dict(entry) for source in source_list
        for entry in getattr(source, "board_statuses", ())
    ]

    # Read last: the closure check can still change a board's status (a call cap reached)
    # and adds its own outages.
    health = run_health(
        by_source,
        {source.name: getattr(source, "request_stats", None) for source in source_list},
        outages,
        fetch_failed=fetch_failed,
        notes={source.name: getattr(source, "health_note", None) for source in source_list},
        new=new_by_source,
        board_reports={
            source.name: list(getattr(source, "board_health", None) or ())
            for source in source_list
        },
        board_counts=board_counts,
    )

    summary = RunSummary(
        pipeline="jobs",
        fetched=fetched,
        normalized=fetched,
        rejected_jobs=rejected_jobs,
        rejected_by_reason=rejected_by_reason,
        duplicates=duplicates,
        eligible=eligible,
        strong=strong,
        stretch=stretch,
        rqth_recruiter=rqth["recruiter"],
        rqth_end_client=rqth["end_client"],
        rejected_by_occupation=rejected_by_occupation,
        protected=protected,
        checked=closure.checked,
        closed=closure.closed,
        suspended=closure.suspended,
        outages=[o.as_dict() for o in outages],
        health=health,
        archived=len(archived_apps),
        archived_today=archived_today,
        raw_stored=raw_stored,
        raw_pruned=raw_pruned,
        errors=errors,
        api_calls=api_calls,
        by_area=by_area,
        by_keyword=by_keyword,
        by_department=by_department,
        by_source=by_source,
        by_board=by_board,
        by_company=by_company,
        workday_boards=workday_boards,
        workday_blocked=sum(1 for b in workday_boards if b.get("status") == "blocked"),
        coverage=_coverage(source_list),
        by_market={m: by_market[m] for m in MARKETS if m in by_market},
        queries=len(stats),
    )

    if not dry_run:
        RunRepository(db.conn).save(summary, started_at, datetime.now(UTC))

    return summary


def _coverage(sources: list) -> dict[str, dict[str, int]]:
    """Market → ATS → companies with a board, over the sources that read named boards."""
    out: dict[str, dict[str, int]] = {}
    for source in sources:
        for country, per_ats in (getattr(source, "coverage", None) or {}).items():
            mine = out.setdefault(country, {})
            for ats, n in per_ats.items():
                mine[ats] = mine.get(ats, 0) + n
    return out


def _by_board(sources: list) -> dict[str, dict[str, int]]:
    """source → "<ats>:<board id>" → postings fetched, for the sources made of named boards
    (`reports_by_company`): their query stats are one per board (query=board id, area=ATS)."""
    out: dict[str, dict[str, int]] = {}
    for source in sources:
        if not getattr(source, "reports_by_company", False):
            continue
        boards = out.setdefault(source.name, {})
        listed = getattr(source, "listed_by_board", None)
        if listed is not None:
            # What each board listed, not what was read in full: a board whose postings
            # were all filtered out or stored already is not an empty board, and a board
            # that was not read today (not its day, refused) is absent, not at 0.
            boards.update(listed)
            for stat in getattr(source, "query_stats", ()):
                boards.setdefault(f"{stat.area}:{stat.query}", 0)  # unreachable: 0
            continue
        for stat in getattr(source, "query_stats", ()):
            key = f"{stat.area}:{stat.query}"
            boards[key] = boards.get(key, 0) + stat.fetched
    return out


def _rejected_breakdown(
    elig: EligibilityResult, exp: ExperienceRequirement
) -> ScoringBreakdown | None:
    """A rejected job keeps the gate's notes (e.g. the end client of an RQTH recruiter's
    offer) in its breakdown; with no note it has none, as before."""
    if not elig.notes:
        return None
    return ScoringBreakdown(eligible=False, experience=exp.status, explanations=elig.notes)


def _count_rqth(elig: EligibilityResult, counts: dict[str, int]) -> None:
    if elig.rqth_recruiter:
        counts["recruiter"] += 1
        if elig.end_client:
            counts["end_client"] += 1


def _count_occupation(elig: EligibilityResult, counts: dict[str, int]) -> None:
    if elig.occupation_code:
        counts[elig.occupation_code] = counts.get(elig.occupation_code, 0) + 1


def _protected_row(job: Job, tracked: set[str], job_repo: JobRepository) -> Job | None:
    """The stored row of an offer I kept or applied to, when it is eligible or stretch: the
    row a rejection by the current rules must leave alone. None otherwise (not tracked, not
    stored yet, or already rejected)."""
    if job_key(job.source, job.source_job_id) not in tracked:
        return None
    stored = job_repo.get_by_key(job.source, job.source_job_id)
    if stored is None or stored.eligibility not in (Eligibility.ELIGIBLE, Eligibility.STRETCH):
        return None
    return stored


def _with_source_facts(
    job: Job,
    raw_repo: RawPayloadRepository,
    readers: dict[str, Callable[[dict], dict] | None],
) -> tuple[Job, bool]:
    """A stored job with its source fields (declared experience, occupation code, salary)
    read back from its newest raw payload, for rows collected before those columns existed.
    (job, True) when something was filled; a job that has one already is left as it is."""
    if (
        job.declared_experience is not None
        or job.occupation_code is not None
        or job.salary_min is not None
    ):
        return job, False
    if job.source not in readers:
        readers[job.source] = source_fact_reader(job.source)
    reader = readers[job.source]
    if reader is None:
        return job, False
    payload = raw_repo.latest(job.source, job.source_job_id)
    if payload is None:
        return job, False
    try:
        facts = reader(json.loads(payload))
    except (ValueError, TypeError):
        return job, False
    if not any(v is not None for v in facts.values()):
        return job, False
    return replace(job, **facts), True


def reprocess_jobs(
    profile: Profile,
    settings: Settings,
    db: Database,
    aliases: dict[str, list[str]],
    *,
    since: datetime | None = None,
    dry_run: bool = False,
    vocabulary: tuple[str, ...] = (),
) -> RunSummary:
    """Re-apply the gate and the scorer to jobs already in the DB. No network calls.

    For when the rules change — a new relevance veto, a new threshold — and the question
    is what the current rules say about the data we already have. The source fields added
    since an offer was collected (declared experience, occupation code, salary) are read back
    from its raw payload first. An offer I kept or applied to that the current rules reject
    is left exactly as stored and only reported (`protected`, `protected_jobs`). Dedup is
    replayed in
    collection order: a pair the original run could not see is linked now (the employer was
    hidden on one side, or the two postings arrived in the same run), and a stored link the
    current rules no longer make is removed, which frees the job for the digest. Self-links
    left by older runs are dropped first, for the same reason.

    `notified_at` is never touched, so a job already emailed is not emailed twice.
    """
    started_at = datetime.now(UTC)
    job_repo = JobRepository(db.conn)
    company_repo = CompanyRepository(db.conn)
    dup_repo = JobDuplicateRepository(db.conn)
    raw_repo = RawPayloadRepository(db.conn)
    scoring_engine = ScoringEngine([NativeRuleScorer(aliases, vocabulary)])
    dedup_engine = DedupEngine(settings)
    tracked = ApplicationRepository(db.conn).keys_with_status(TRACKED_STATUSES)
    fact_readers: dict[str, Callable[[dict], dict] | None] = {}

    self_links = 0
    if not dry_run:
        self_links = dup_repo.delete_self_links()
        if self_links:
            logger.info("dropped %d self-referential duplicate links", self_links)

    already_duplicates = dup_repo.duplicate_ids()

    fetched = 0
    rejected_jobs = 0
    rejected_by_reason: dict[str, int] = {}
    eligible = 0
    strong = 0
    stretch = 0
    rqth = {"recruiter": 0, "end_client": 0}
    rejected_by_occupation: dict[str, int] = {}
    rome_by_query: dict[str, int] = {}
    protected_jobs: list[dict] = []
    newly_rejected = 0
    newly_rejected_by_reason: dict[str, int] = {}
    newly_admitted = 0
    backfilled = 0
    errors = 0
    new_links = 0
    removed_links = 0
    by_department: dict[str, int] = {}

    for stored in job_repo.list_all(since):
        fetched += 1
        offer_dept = department_of(stored.location) or "?"
        by_department[offer_dept] = by_department.get(offer_dept, 0) + 1
        try:
            stored, filled = _with_source_facts(stored, raw_repo, fact_readers)
            backfilled += filled
            exp = exp_parser.parse_offer(stored.description, stored.declared_experience)
            job = replace(stored, experience=exp, fingerprint=compute_fingerprint(stored))

            elig = gate.evaluate(job, exp, profile, settings, aliases)
            was_shown = stored.eligibility in (Eligibility.ELIGIBLE, Eligibility.STRETCH)
            if (
                not elig.eligible
                and was_shown
                and job_key(stored.source, stored.source_job_id) in tracked
            ):
                # Kept or applied: reported, never touched (not even its source fields).
                protected_jobs.append({
                    "key": job_key(stored.source, stored.source_job_id),
                    "title": stored.title,
                    "company": stored.company,
                    "reasons": [str(r) for r in elig.reasons],
                })
                if stored.eligibility is Eligibility.STRETCH:
                    stretch += 1
                else:
                    eligible += 1
                    if stored.score is not None and stored.score >= settings.strong_threshold:
                        strong += 1
                continue
            if not elig.eligible:
                rejection = ", ".join(str(r) for r in elig.reasons)
                job = replace(
                    job,
                    eligibility=Eligibility.REJECTED,
                    rejection_reason=rejection,
                    score=None,
                    scoring_breakdown=_rejected_breakdown(elig, exp),
                )
                _count_rqth(elig, rqth)
                _count_occupation(elig, rejected_by_occupation)
                if elig.occupation_code:
                    query = stored.search_query or "?"
                    rome_by_query[query] = rome_by_query.get(query, 0) + 1
                rejected_jobs += 1
                for r in elig.reasons:
                    rejected_by_reason[str(r)] = rejected_by_reason.get(str(r), 0) + 1
                if was_shown:
                    newly_rejected += 1
                    for r in elig.reasons:
                        newly_rejected_by_reason[str(r)] = (
                            newly_rejected_by_reason.get(str(r), 0) + 1
                        )
            else:
                breakdown = scoring_engine.score(job, profile, settings, elig, exp)
                job = replace(
                    job,
                    eligibility=Eligibility.STRETCH if elig.stretch else Eligibility.ELIGIBLE,
                    rejection_reason=None,
                    score=breakdown.score,
                    scoring_breakdown=breakdown,
                )
                if stored.eligibility is Eligibility.REJECTED:
                    newly_admitted += 1
                if elig.stretch:
                    stretch += 1
                else:
                    eligible += 1
                    if (
                        breakdown.score is not None
                        and breakdown.score >= settings.strong_threshold
                    ):
                        strong += 1

            if not dry_run:
                _save(job, company_repo, job_repo)

            if elig.eligible and job.id is not None:
                written, removed = _sync_dedup(
                    job,
                    job_repo,
                    dup_repo,
                    dedup_engine,
                    settings,
                    linked_to=(
                        dup_repo.get_canonical_id(job.id)
                        if job.id in already_duplicates
                        else None
                    ),
                    dry_run=dry_run,
                )
                new_links += written
                removed_links += removed
        except Exception as exc:
            logger.warning("reprocess failed for %s: %s", stored.source_job_id, exc)
            errors += 1

    summary = RunSummary(
        pipeline="jobs_reprocess",
        fetched=fetched,
        normalized=fetched,
        rejected_jobs=rejected_jobs,
        rejected_by_reason=rejected_by_reason,
        duplicates=new_links,
        self_links_dropped=self_links,
        stale_links_dropped=removed_links,
        eligible=eligible,
        strong=strong,
        stretch=stretch,
        rqth_recruiter=rqth["recruiter"],
        rqth_end_client=rqth["end_client"],
        rejected_by_occupation=rejected_by_occupation,
        rome_by_query=rome_by_query,
        protected=len(protected_jobs),
        protected_jobs=protected_jobs,
        newly_rejected=newly_rejected,
        newly_rejected_by_reason=newly_rejected_by_reason,
        newly_admitted=newly_admitted,
        backfilled=backfilled,
        errors=errors,
        by_department=by_department,
    )
    if not dry_run:
        RunRepository(db.conn).save(summary, started_at, datetime.now(UTC))
    return summary


def _candidate_blocks(
    job: Job,
    job_repo: JobRepository,
    window: datetime,
    *,
    before: tuple[datetime, int] | None = None,
) -> tuple[list[Job], list[Job]]:
    """The (exact, fuzzy) blocks one posting is compared against.

    With an employer name: its company block in the same place -- one employer hiring in two
    departments is two offers -- plus the employer-hidden postings sharing its title and
    department, so whichever of the two arrives second can still find the other. The block is
    not keyed on the contract type: the same offer on another source often has UNKNOWN
    contract.

    With no employer name (France Travail hides some employers): the title and department
    block instead, any company. The company block cannot do that job, because every hidden
    employer shares the same empty name: it compares all of them to each other and ignores
    the location entirely.

    `before` keeps only postings strictly older than `(collected_at, id)`, so a replay over
    stored rows cannot turn a later posting into the canonical one.
    """
    title_n = normalize_title(job.title)
    location_key = block_location(job.location)
    company_n = normalize_company(job.company)

    if company_n:
        fuzzy = job_repo.list_by_company(company_n, location_key, window)
        fuzzy += job_repo.list_by_title_department(
            title_n, location_key, window, hidden_employer_only=True
        )
    else:
        fuzzy = job_repo.list_by_title_department(title_n, location_key, window)

    exact = job_repo.get_by_fingerprint(job.fingerprint or "")
    return _usable_candidates(job, exact, before), _usable_candidates(job, fuzzy, before)


def _usable_candidates(
    job: Job, candidates: list[Job], before: tuple[datetime, int] | None
) -> list[Job]:
    """Candidates worth comparing: not the job itself, not rejected, not listed twice.

    A rejected posting must never become a canonical: `list_unnotified` hides every
    duplicate, so an eligible job linked to a rejected one would vanish from the digest
    instead of being deduped.
    """
    seen: set[tuple[str, str]] = set()
    usable: list[Job] = []
    for c in _other_postings(job, candidates):
        if c.eligibility is Eligibility.REJECTED:
            continue
        if before is not None and (c.collected_at, c.id or 0) >= before:
            continue
        key = (c.source, c.source_job_id)
        if key in seen:
            continue
        seen.add(key)
        usable.append(c)
    return usable


def _canonical_of(dup_repo: JobDuplicateRepository, job_id: int) -> int:
    """The head of a duplicate group: linking to a duplicate would build a chain."""
    return dup_repo.get_canonical_id(job_id) or job_id


def _sync_dedup(
    job: Job,
    job_repo: JobRepository,
    dup_repo: JobDuplicateRepository,
    dedup_engine: DedupEngine,
    settings: Settings,
    *,
    linked_to: int | None,
    dry_run: bool,
) -> tuple[int, int]:
    """Make one stored job's duplicate link agree with the current rules.

    Returns (links written, links removed). A link the rules no longer make is removed, not
    kept: it hides an eligible job from the digest, which is the whole reason the digest was
    wrong in the first place. `linked_to` is the canonical already recorded for this job, if
    any.

    The window is measured from the job's own collection date, not from today, so the replay
    asks what the current rules would have said when the posting arrived.
    """
    window = job.collected_at - timedelta(days=settings.dedup_window_days)
    exact, fuzzy = _candidate_blocks(
        job, job_repo, window, before=(job.collected_at, job.id or 0)
    )
    result = dedup_engine.check(job, exact, fuzzy)

    canonical_id: int | None = None
    if result.is_duplicate and result.canonical_id is not None:
        canonical_id = _canonical_of(dup_repo, result.canonical_id)
        if canonical_id == job.id:
            canonical_id = None

    if linked_to == canonical_id:
        return 0, 0

    # ids only: the daily workflow runs reprocess in a public Actions log.
    written = removed = 0
    if linked_to is not None and (dry_run or dup_repo.delete_link(linked_to, job.id)):
        removed = 1
        logger.info("reprocess: job %d is no longer a duplicate of %d", job.id, linked_to)
    if canonical_id is not None and (
        dry_run
        or dup_repo.save_link(
            canonical_id, job.id, result.reason or "unknown", result.similarity
        )
    ):
        written = 1
        logger.info(
            "reprocess: job %d is a duplicate of %d (%s)", job.id, canonical_id, result.reason
        )
    return written, removed


def _other_postings(job: Job, candidates: list[Job]) -> list[Job]:
    """Dedup candidates minus the job's own stored row.

    `JobRepository.save` upserts on (source, source_job_id), so re-running a day twice
    re-reads the same posting. Without this, the row matched its own fingerprint, was
    saved over itself and then linked as a duplicate of itself — which the digest's
    canonical filter excludes, silently hiding every job.
    """
    return [
        c for c in candidates
        if not (c.source == job.source and c.source_job_id == job.source_job_id)
    ]


def _as_sources(sources) -> list:
    """Accept one source or a sequence of them — a single source is the common case."""
    if hasattr(sources, "fetch"):
        return [sources]
    return list(sources)


def _save(job: Job, company_repo: CompanyRepository, job_repo: JobRepository) -> Job:
    company = company_repo.upsert(
        Company(name=job.company, normalized_name=normalize_company(job.company))
    )
    return job_repo.save(replace(job, company_id=company.id))


def _raw_payload(source: str, job: Job, raw: dict, fetched_at: datetime) -> RawPayload:
    # Canonical JSON (sorted keys, compact) so an unchanged offer compares equal across runs;
    # default=str keeps a non-JSON value (a datetime) from costing us the whole payload.
    payload_json = json.dumps(
        source_payload(raw), ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return RawPayload(
        source=source, source_id=job.source_job_id, fetched_at=fetched_at,
        payload_json=payload_json,
    )
