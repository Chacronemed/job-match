"""Build the dashboard's data snapshot from the database.

Everything the page shows comes from this one dict, so this module is the allow-list of what
leaves the DB: job descriptions, the profile's search keywords (`by_keyword`, `queries`), raw
payloads and anything personal never appear here. Two exceptions to "no description": the
"Pourquoi cette offre ?" panel's single sentence per finding, capped at `EVIDENCE_MAX` (ADR
0013), and `description_excerpt`, the description as plain text with its line breaks, capped at
`DESCRIPTION_MAX` (ADR 0014, widened by ADR 0015 so the Tri card shows it whole). Numbers are
copied, never recomputed from
today's config: a job's required years are the parser's own number or the gate's own words.
"""
from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from job_match.apply.forms import detect_ats
from job_match.config.schema import Settings
from job_match.domain.models import (
    STRETCH_NOTE_PREFIX,
    Eligibility,
    Job,
    LeadDetail,
    RunRecord,
)
from job_match.eligibility import remote as remote_rule
from job_match.funding.report import (
    JOBS_SHOWN,
    Careers,
    HiringSignal,
    company_careers,
    lead_signals,
)
from job_match.normalization.company import normalize_company
from job_match.normalization.countries import BE, country_of
from job_match.normalization.location import department_of
from job_match.normalization.text import normalize_text
from job_match.normalization.title import normalize_title
from job_match.notification.lead_filter import exclusion_reason, lead_sort_key
from job_match.persistence.db import Database
from job_match.persistence.repositories import JobRepository, LeadRepository, RunRepository
from job_match.pipelines.health import HISTORY_RUNS, source_health
from job_match.tracking.constants import TRACKED_STATUSES, job_key

RUN_PIPELINES: tuple[str, ...] = ("jobs", "jobs_reprocess")
RUN_LIMIT = 30

# Keys copied from a stored run summary. `by_keyword` and `queries` carry the profile's
# search keywords and are deliberately absent; `by_area`/`by_department` are noise here.
RUN_KEYS: tuple[str, ...] = (
    "fetched",
    "normalized",
    "rejected_by_reason",
    "duplicates",
    "self_links_dropped",
    "stale_links_dropped",
    "eligible",
    "strong",
    "stretch",
    "errors",
    "api_calls",
    "checked",
    "closed",
    "suspended",
    "outages",
    "archived",
    "archived_today",
    "by_source",
    "by_company",
    "workday_boards",
    "workday_blocked",
    "coverage",
    "by_market",
)

_STRETCH_YEARS_RE = re.compile(r"requires (\d+(?:\.\d+)?)y")
EVIDENCE_MAX = 240
# France Travail cuts its descriptions at 5000 characters, so this keeps them whole.
DESCRIPTION_MAX = 5000
_TAG_RE = re.compile(r"<[^>]*>")
# Tags that end a line in the source's markup; <li> starts a list item.
_BREAK_RE = re.compile(r"<\s*(br|/p|/div|/h[1-6]|/tr|/ul|/ol)\b[^>]*>", re.I)
_ITEM_RE = re.compile(r"<\s*li\b[^>]*>", re.I)


def safe_url(url: str | None) -> str | None:
    """Only http(s) links reach the page; anything else (javascript:, data:, '') is dropped."""
    if not url:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    return url


def required_years(job: Job) -> float | None:
    """The years the posting asks for, or None when no number was ever stated.

    The parser's explicit minimum first; for a STRETCH job the gate's own note
    ("stretch: requires 3y, you have 2") carries the seniority-keyword minimum that gated it.
    The gate is never re-run here: today's keyword map may differ from the one that decided.
    A breakdown scored since M22 carries the gate's number directly.
    """
    detail = job.scoring_breakdown.experience_detail if job.scoring_breakdown else {}
    if "required_years" in detail:
        return detail["required_years"]
    if job.experience and job.experience.min_years is not None:
        return job.experience.min_years
    if job.eligibility is Eligibility.STRETCH and job.scoring_breakdown:
        for line in job.scoring_breakdown.explanations:
            if line.startswith(STRETCH_NOTE_PREFIX):
                m = _STRETCH_YEARS_RE.search(line)
                if m:
                    return float(m.group(1))
    return None


def section_of(job: Job, strong_threshold: int) -> str:
    """strong / eligible / stretch, the digest's split (a stretch job is never strong)."""
    if job.eligibility is Eligibility.STRETCH:
        return "stretch"
    if job.score is not None and job.score >= strong_threshold:
        return "strong"
    return "eligible"


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def posted_at(job: Job) -> datetime:
    """The posting date the source gave, else the day we first saw the offer."""
    return job.published_at or job.collected_at


def _evidence(text: str | None) -> str | None:
    if not text:
        return None
    return text if len(text) <= EVIDENCE_MAX else text[: EVIDENCE_MAX - 1] + "…"


def why_entry(job: Job) -> dict:
    """The "Pourquoi cette offre ?" panel: what was found, where, and what it weighed.

    Rows scored before M22 have no evidence and no basis: the panel says so rather than
    guessing (basis None).
    """
    bd = job.scoring_breakdown
    if bd is None:
        return {"skills": [], "unlisted": [], "lowered": [], "experience": None}
    detail = bd.experience_detail
    exp = job.experience
    return {
        "skills": [
            {"name": n, "weight": bd.weights.get(n), "snippet": _evidence(bd.evidence.get(n))}
            for n in bd.positive_matches
        ],
        "unlisted": [
            {"name": n, "snippet": _evidence(s)} for n, s in sorted(bd.unlisted.items())
        ],
        # Only negative skills lower a score; a missing preferred skill adds nothing and
        # takes nothing away (it stays in `missing`).
        "lowered": [
            {"name": n, "weight": bd.weights.get(n), "snippet": _evidence(bd.evidence.get(n))}
            for n in bd.negative_matches
        ],
        "experience": {
            "required_years": required_years(job),
            "basis": detail.get("basis"),
            "sentence": _evidence(detail.get("sentence")),
            "excludes_apprenticeship": bool(
                detail.get("excludes_apprenticeship", exp.excludes_apprenticeship if exp else False)
            ),
            # The salary signal: no required years found, a high minimum salary (a penalty).
            "probably_senior": bool(detail.get("probably_senior")),
            "salary_min": detail.get("salary_min"),
        },
    }


def description_excerpt(text: str | None) -> str:
    """The description as plain text the page can lay out: markup and entities removed, the
    line breaks kept (a block tag or a list item starts a new line), spaces collapsed inside a
    line, at most one blank line between paragraphs, cut at a word with "…" beyond
    `DESCRIPTION_MAX`. The page splits it into sections and lists itself (description.js) and
    sets every piece with textContent; this only keeps tags from showing up as text."""
    if not text:
        return ""
    raw = text.replace("\r\n", "\n").replace("\r", "\n")
    raw = _ITEM_RE.sub("\n- ", _BREAK_RE.sub("\n", raw))
    plain = html.unescape(_TAG_RE.sub(" ", raw))
    plain = _TAG_RE.sub(" ", plain)  # entities that decoded into tags
    out: list[str] = []
    for line in (" ".join(part.split()) for part in plain.split("\n")):
        if line or (out and out[-1]):
            out.append(line)
    plain = "\n".join(out).strip()
    if len(plain) <= DESCRIPTION_MAX:
        return plain
    cut = plain[: DESCRIPTION_MAX - 1]
    space = max(cut.rfind(" "), cut.rfind("\n"))
    if space > DESCRIPTION_MAX * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,;:.\n") + "…"


def group_key(job: Job) -> str | None:
    """Same employer + same normalized title: the page shows one row when such postings sit in
    several departments. No employer name, no group (two hidden employers are not one)."""
    company = normalize_company(job.company or "")
    if not company:
        return None
    return f"{company}|{normalize_title(job.title or '')}"


def ai_hash(title: str | None, excerpt: str) -> str:
    """What the AI verdict is about (ADR 0016 §3): the normalized title and the plain
    description the Worker sends. A changed description gets a new verdict, a repost or a
    reprocess does not. The prompt version is kept apart, in the verdict row."""
    payload = normalize_text(title or "") + "\n" + excerpt
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def market_of(job: Job) -> tuple[str, str | None, str | None]:
    """(market, remote check, its sentence) for the dashboard's badge (ADR 0032).

    `REMOTE` for a job located in the UK or Europe-wide (the remote rule's verdict comes with
    it: `open`, or `to_verify` when the offer does not say whether France is fine), `BE` for
    a Belgian location, `FR` for everything else: the gate kept only those."""
    check = remote_rule.assess(job)
    if check is not None:
        return "REMOTE", check.verdict, check.evidence
    return ("BE" if country_of(job.location) == BE else "FR"), None, None


def job_entry(job: Job, strong_threshold: int, now: datetime) -> dict:
    bd = job.scoring_breakdown
    posted = posted_at(job)
    excerpt = description_excerpt(job.description)
    market, remote_check, remote_evidence = market_of(job)
    return {
        "id": job.id,
        # The tracking key in D1 (`source:source_job_id`), stable across DB rebuilds.
        "key": job_key(job.source, job.source_job_id),
        "group": group_key(job),
        "section": section_of(job, strong_threshold),
        "title": job.title,
        "company": job.company,
        "department": department_of(job.location),
        "location": job.location,
        # FR / BE / REMOTE (UK or Europe-wide, fully remote); `remote_check` is `to_verify`
        # when the offer does not say a France-based candidate is welcome (badge).
        "market": market,
        "remote_check": remote_check,
        "remote_evidence": _evidence(remote_evidence),
        "contract": job.contract_type.value,
        "source": job.source,
        # The ATS behind an `ats` offer (its id is `<ats>:<slug>:<id>`, ADR 0020).
        "ats": job.source_job_id.split(":", 1)[0] if job.source == "ats" else None,
        "score": job.score,
        "required_years": required_years(job),
        "experience_status": job.experience.status.value if job.experience else None,
        "probably_senior": bool(bd and bd.experience_detail.get("probably_senior")),
        "collected_at": _iso(job.collected_at),
        "published_at": _iso(job.published_at),
        "posted_at": posted.isoformat(),
        "age_days": max((now - posted).days, 0),  # as of generated_at; the page is a snapshot
        "url": safe_url(job.url),
        # The form `job-match apply` fills (greenhouse / lever / ashby), None: by hand.
        "apply_form": detect_ats(job.url) if safe_url(job.url) else None,
        # The source said the offer is gone (only a tracked one can be: the list hides them).
        "closed": False,
        "explanations": list(bd.explanations) if bd else [],
        "positive": list(bd.positive_matches) if bd else [],
        "negative": list(bd.negative_matches) if bd else [],
        "missing": list(bd.missing_preferences) if bd else [],
        "why": why_entry(job),
        "description_excerpt": excerpt,
        "ai_hash": ai_hash(job.title, excerpt),
    }


def lead_entry(
    lead: LeadDetail,
    signal: HiringSignal | None = None,
    rank: int | None = None,
    excluded: str | None = None,
    sector: str | None = None,
) -> dict:
    """A lead as the Leads view shows it. `signal`, `rank` (the digest's order, 1 first) and
    `excluded` (a digest filter's reason) feed the « Télécharger le rapport » button, which
    only formats them: nothing is recomputed in the page."""
    s = signal or HiringSignal()
    return {
        "id": lead.lead_id,
        "company": lead.company,
        "priority": lead.priority,
        "reason": lead.reason,
        "amount": lead.amount,
        "currency": lead.currency,
        "round": lead.round,
        "investors": list(lead.investors) if lead.investors else [],
        "hiring": lead.hiring,
        "country": lead.country,
        "source": lead.source,
        "published_at": _iso(lead.published_at),
        "created_at": _iso(lead.created_at),
        "article_url": safe_url(lead.article_url),
        "article_title": lead.article_title,
        "evidence": dict(lead.evidence),
        "open_jobs": lead.open_jobs,
        "sector": lead.sector or sector,  # else companies.yaml's own label
        "rank": rank,
        "excluded": excluded,
        "signal": s.status,
        "careers_url": s.careers_url,
        "ats": s.ats,
        "devops_jobs": [
            {"title": j.title, "url": safe_url(j.url)} for j in s.devops_jobs[:JOBS_SHOWN]
        ],
        "devops_count": len(s.devops_jobs),
        "tech_count": len(s.tech_jobs),
        "tech_term": s.article_term,
    }


def run_entry(run: RunRecord) -> dict:
    s = run.summary
    entry: dict = {
        "id": run.id,
        "pipeline": run.pipeline,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
    }
    for key in RUN_KEYS:
        mapping = key in ("rejected_by_reason", "by_source", "by_company", "coverage",
                          "by_market")
        default: object = [] if key in ("outages", "workday_boards") else (
            {} if mapping else 0)
        entry[key] = s.get(key, default)
    # Unique rejected jobs are not stored (the per-reason map may count a job twice),
    # but the funnel is exact: everything fetched is rejected, a duplicate, eligible or stretch.
    entry["rejected"] = max(
        entry["fetched"] - entry["duplicates"] - entry["eligible"] - entry["stretch"], 0
    )
    return entry


def lead_entries(
    db: Database,
    leads: list[LeadDetail],
    settings: Settings,
    careers: dict[str, Careers] | None,
    now: datetime,
) -> list[dict]:
    signals = lead_signals(db.conn, leads, settings, careers or {}, now)
    excluded = {lead.lead_id: exclusion_reason(lead, settings.funding.lead_filters)
                for lead in leads}
    kept = sorted((lead for lead in leads if not excluded[lead.lead_id]), key=lead_sort_key)
    rank = {lead.lead_id: i for i, lead in enumerate(kept, 1)}
    out = []
    for lead in leads:
        known = company_careers(careers or {}, lead.company)
        out.append(lead_entry(lead, signals.get(lead.lead_id), rank.get(lead.lead_id),
                              excluded[lead.lead_id], known.sector if known else None))
    return out


def build_dashboard_data(
    db: Database, settings: Settings, now: datetime, careers: dict[str, Careers] | None = None
) -> dict:
    """`careers` (funding/report.careers_index of config/) names each lead's careers page and
    ATS; without it a lead still gets its offers-based signal."""
    # Closed offers and postings older than jobs.max_age_days never reach the page.
    jobs = JobRepository(db.conn).list_canonical_scored(
        now=now, max_age_days=settings.jobs.max_age_days
    )
    jobs_since = now - timedelta(days=settings.dedup_window_days)
    leads = LeadRepository(db.conn).list_details(jobs_since)
    runs = RunRepository(db.conn).list_recent(RUN_PIPELINES, limit=RUN_LIMIT)
    # Source health reads collections only: a reprocess reads no source.
    collections = RunRepository(db.conn).list_recent(("jobs",), limit=HISTORY_RUNS)
    listed = {j.id for j in jobs}
    repo = JobRepository(db.conn)
    tracked = [j for j in repo.list_tracked(TRACKED_STATUSES) if j.id not in listed]
    closed = repo.closed_ids([j.id for j in tracked if j.id is not None])
    return {
        "generated_at": now.isoformat(),
        "thresholds": {
            "strong": settings.strong_threshold,
            "min_score": settings.digest.min_score,
        },
        "jobs": [job_entry(j, settings.strong_threshold, now) for j in jobs],
        # Offers behind a Candidatures card that the job list no longer shows (closed or old).
        "tracked": [
            {**job_entry(j, settings.strong_threshold, now), "closed": j.id in closed}
            for j in tracked
        ],
        "leads": lead_entries(db, leads, settings, careers, now),
        "leads_report_top": settings.funding.report.top,
        "runs": [run_entry(r) for r in runs],
        # Per source and per board: status at the latest collection, last attempt, last
        # success (pipelines/health.py). Aggregates and public board ids only.
        "health": source_health(collections),
    }
