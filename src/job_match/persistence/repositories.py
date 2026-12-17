import json
import sqlite3
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

from job_match.config.schema import ArchiveConfig
from job_match.domain.models import (
    ArchivedApplication,
    Article,
    Company,
    CompanyFunding,
    ContractType,
    Eligibility,
    ExperienceRequirement,
    ExperienceStatus,
    FollowUp,
    FundingEvent,
    FundingEventDetail,
    Job,
    Lead,
    LeadDetail,
    OpenJobTitle,
    RawPayload,
    RunRecord,
    RunSummary,
    ScoreResult,
    ScoringBreakdown,
    WorkplaceType,
)
from job_match.normalization.company import normalize_company
from job_match.normalization.location import department_of, is_french_department
from job_match.normalization.title import normalize_title
from job_match.tracking.archive import archive_state
from job_match.tracking.constants import ACTIVE_STATUSES, NO_FOLLOW_UP_STATUSES

# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------

def _dt(val: str | None) -> datetime | None:
    return datetime.fromisoformat(val) if val else None


def _score_result_to_dict(sr: ScoreResult) -> dict:
    return {
        "engine": sr.engine,
        "available": sr.available,
        "score": sr.score,
        "positive_matches": list(sr.positive_matches),
        "negative_matches": list(sr.negative_matches),
        "missing_preferences": list(sr.missing_preferences),
        "explanations": list(sr.explanations),
        "raw": sr.raw,
        "evidence": sr.evidence,
        "weights": sr.weights,
        "unlisted": sr.unlisted,
    }


def _score_result_from_dict(d: dict) -> ScoreResult:
    return ScoreResult(
        engine=d["engine"],
        available=d["available"],
        score=d.get("score"),
        positive_matches=tuple(d.get("positive_matches", [])),
        negative_matches=tuple(d.get("negative_matches", [])),
        missing_preferences=tuple(d.get("missing_preferences", [])),
        explanations=tuple(d.get("explanations", [])),
        raw=d.get("raw", {}),
        evidence=d.get("evidence", {}),
        weights=d.get("weights", {}),
        unlisted=d.get("unlisted", {}),
    )


def _breakdown_to_json(bd: ScoringBreakdown) -> str:
    return json.dumps(
        {
            "eligible": bd.eligible,
            "experience": str(bd.experience),
            "score": bd.score,
            "positive_matches": list(bd.positive_matches),
            "negative_matches": list(bd.negative_matches),
            "missing_preferences": list(bd.missing_preferences),
            "explanations": list(bd.explanations),
            "engines": {k: _score_result_to_dict(v) for k, v in bd.engines.items()},
            "divergence": bd.divergence,
            "needs_review": bd.needs_review,
            "evidence": bd.evidence,
            "weights": bd.weights,
            "unlisted": bd.unlisted,
            "experience_detail": bd.experience_detail,
        }
    )


def _breakdown_from_json(text: str) -> ScoringBreakdown:
    d = json.loads(text)
    return ScoringBreakdown(
        eligible=d["eligible"],
        experience=ExperienceStatus(d["experience"]),
        score=d.get("score"),
        positive_matches=tuple(d.get("positive_matches", [])),
        negative_matches=tuple(d.get("negative_matches", [])),
        missing_preferences=tuple(d.get("missing_preferences", [])),
        explanations=tuple(d.get("explanations", [])),
        engines={k: _score_result_from_dict(v) for k, v in d.get("engines", {}).items()},
        divergence=d.get("divergence"),
        needs_review=d.get("needs_review", False),
        evidence=d.get("evidence", {}),
        weights=d.get("weights", {}),
        unlisted=d.get("unlisted", {}),
        experience_detail=d.get("experience_detail", {}),
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _ensure_source(
    conn: sqlite3.Connection, source_id: str, kind: str = "job", known: set[str] | None = None
) -> None:
    """Register `source_id` once. `known`, a set the caller keeps for its connection, turns
    the INSERT into a set lookup after the first row (a run saved 1 936 of them for 466
    postings). A module-level cache would outlive the connection."""
    if known is not None and source_id in known:
        return
    conn.execute(
        "INSERT OR IGNORE INTO sources(id, kind, name) VALUES (?, ?, ?)",
        (source_id, kind, source_id),
    )
    if known is not None:
        known.add(source_id)


def backfill_blocks(conn: sqlite3.Connection) -> int:
    """`title_normalized` and `location_dept` for rows saved before migration 0012.

    Runs on every connect and costs one query when there is nothing to do; the first run
    after the migration rewrites every row once (a few seconds for a few thousand jobs)."""
    rows = conn.execute(
        "SELECT id, title, location FROM jobs WHERE title_normalized IS NULL"
    ).fetchall()
    if not rows:
        return 0
    conn.executemany(
        "UPDATE jobs SET title_normalized = ?, location_dept = ? WHERE id = ?",
        [(normalize_title(r["title"]), department_of(r["location"]), r["id"]) for r in rows],
    )
    conn.commit()
    return len(rows)


def _visible_where(now: datetime | None, max_age_days: int | None) -> tuple[str, list]:
    """SQL fragment (prefixed with AND) hiding closed jobs and, when both arguments are
    given, jobs whose posting date — collection date when unknown — is older than the cut-off."""
    where = " AND j.closed_at IS NULL"
    params: list = []
    if now is not None and max_age_days is not None:
        where += " AND COALESCE(j.published_at, j.collected_at) >= ?"
        params.append((now - timedelta(days=max_age_days)).isoformat())
    return where, params


def _sql_list(values: tuple[str, ...]) -> str:
    """('a', 'b') -> "'a', 'b'" for constant enums only, never for input."""
    return ", ".join(f"'{v}'" for v in values)


# A job I already handled (applied, interview, rejected, ignored) in the D1 mirror.
_HANDLED_WHERE = f"""
  AND NOT EXISTS (
      SELECT 1 FROM applications a
      WHERE a.job_key = j.source_id || ':' || j.source_job_id
        AND a.status NOT IN ({_sql_list(ACTIVE_STATUSES)})
  )"""


def _row_to_job(row: sqlite3.Row) -> Job:
    exp: ExperienceRequirement | None = None
    if row["experience_status"] is not None:
        exp = ExperienceRequirement(
            status=ExperienceStatus(row["experience_status"]),
            min_years=row["experience_min"],
            max_years=row["experience_max"],
            evidence=row["experience_evidence"],
            excludes_apprenticeship=bool(row["experience_excludes_apprenticeship"]),
        )

    bd: ScoringBreakdown | None = None
    if row["scoring_breakdown"] is not None:
        bd = _breakdown_from_json(row["scoring_breakdown"])

    return Job(
        id=row["id"],
        source=row["source_id"],
        source_job_id=row["source_job_id"],
        title=row["title"],
        company=row["company"],
        company_id=row["company_id"],
        location=row["location"],
        workplace_type=WorkplaceType(row["workplace_type"]),
        contract_type=ContractType(row["contract_type"]),
        description=row["description"],
        url=row["url"],
        published_at=_dt(row["published_at"]),
        collected_at=datetime.fromisoformat(row["collected_at"]),
        fingerprint=row["fingerprint"],
        experience=exp,
        eligibility=Eligibility(row["eligibility"]) if row["eligibility"] else None,
        rejection_reason=row["rejection_reason"],
        score=row["score"],
        scoring_breakdown=bd,
        search_query=row["search_query"],
        declared_experience=row["declared_experience"],
        occupation_code=row["occupation_code"],
        salary_min=row["salary_min"],
    )


# ---------------------------------------------------------------------------
# Repositories
# ---------------------------------------------------------------------------

class CompanyRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert(self, company: Company) -> Company:
        self._conn.execute(
            "INSERT OR IGNORE INTO companies(name, normalized_name, website, location)"
            " VALUES (?, ?, ?, ?)",
            (company.name, company.normalized_name, company.website, company.location),
        )
        row = self._conn.execute(
            "SELECT id, name, normalized_name, website, location"
            " FROM companies WHERE normalized_name = ?",
            (company.normalized_name,),
        ).fetchone()
        return Company(
            id=row["id"],
            name=row["name"],
            normalized_name=row["normalized_name"],
            website=row["website"],
            location=row["location"],
        )

    def get_by_normalized(self, normalized_name: str) -> Company | None:
        row = self._conn.execute(
            "SELECT id, name, normalized_name, website, location"
            " FROM companies WHERE normalized_name = ?",
            (normalized_name,),
        ).fetchone()
        if row is None:
            return None
        return Company(
            id=row["id"],
            name=row["name"],
            normalized_name=row["normalized_name"],
            website=row["website"],
            location=row["location"],
        )


class RawPayloadRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._known_sources: set[str] = set()

    def save(self, payload: RawPayload) -> bool:
        """False when the item already has a row at this fetched_at (one copy per run)."""
        _ensure_source(self._conn, payload.source, known=self._known_sources)
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO raw_payloads"
            "(source_id, source_item_id, fetched_at, payload_json)"
            " VALUES (?, ?, ?, ?)",
            (
                payload.source,
                payload.source_id,
                payload.fetched_at.isoformat(),
                payload.payload_json,
            ),
        )
        return cur.rowcount > 0

    def save_if_changed(self, payload: RawPayload) -> bool:
        """Store the payload unless it equals the latest one stored for the same item.

        A daily run refetches most offers (the publication window spans days), so storing
        every fetch would multiply the table for no new information."""
        row = self._conn.execute(
            "SELECT payload_json FROM raw_payloads WHERE source_id = ? AND source_item_id = ?"
            " ORDER BY fetched_at DESC LIMIT 1",
            (payload.source, payload.source_id),
        ).fetchone()
        if row is not None and row["payload_json"] == payload.payload_json:
            return False
        return self.save(payload)

    def latest(self, source: str, source_item_id: str) -> str | None:
        """The newest stored payload of one item, as JSON text; None when none is kept."""
        row = self._conn.execute(
            "SELECT payload_json FROM raw_payloads WHERE source_id = ? AND source_item_id = ?"
            " ORDER BY fetched_at DESC LIMIT 1",
            (source, source_item_id),
        ).fetchone()
        return row["payload_json"] if row else None

    def prune(self, older_than: datetime) -> int:
        """Delete payloads fetched before `older_than`. No VACUUM: SQLite reuses the freed
        pages for the next inserts, so the file settles at its steady-state size."""
        cur = self._conn.execute(
            "DELETE FROM raw_payloads WHERE fetched_at < ?", (older_than.isoformat(),)
        )
        self._conn.commit()
        return cur.rowcount


class JobRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._known_sources: set[str] = set()

    def save(self, job: Job) -> Job:
        _ensure_source(self._conn, job.source, "job", known=self._known_sources)

        bd_json = _breakdown_to_json(job.scoring_breakdown) if job.scoring_breakdown else None
        needs_review = int(job.scoring_breakdown.needs_review) if job.scoring_breakdown else 0
        company_n = normalize_company(job.company)

        row = self._conn.execute(
            """
            INSERT INTO jobs(
                source_id, source_job_id, title, company, company_normalized, company_id,
                location, workplace_type, contract_type, description, url,
                published_at, collected_at, fingerprint,
                experience_min, experience_max, experience_status, experience_evidence,
                experience_excludes_apprenticeship,
                eligibility, rejection_reason, score, scoring_breakdown, needs_review,
                search_query, title_normalized, location_dept,
                declared_experience, occupation_code, salary_min
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(source_id, source_job_id) DO UPDATE SET
                title              = excluded.title,
                company            = excluded.company,
                company_normalized = excluded.company_normalized,
                company_id         = excluded.company_id,
                location           = excluded.location,
                workplace_type     = excluded.workplace_type,
                contract_type      = excluded.contract_type,
                description        = excluded.description,
                url                = excluded.url,
                published_at       = excluded.published_at,
                collected_at       = excluded.collected_at,
                fingerprint        = excluded.fingerprint,
                experience_min     = excluded.experience_min,
                experience_max     = excluded.experience_max,
                experience_status  = excluded.experience_status,
                experience_evidence= excluded.experience_evidence,
                experience_excludes_apprenticeship = excluded.experience_excludes_apprenticeship,
                eligibility        = excluded.eligibility,
                rejection_reason   = excluded.rejection_reason,
                score              = excluded.score,
                scoring_breakdown  = excluded.scoring_breakdown,
                needs_review       = excluded.needs_review,
                search_query       = COALESCE(excluded.search_query, jobs.search_query),
                title_normalized   = excluded.title_normalized,
                location_dept      = excluded.location_dept,
                declared_experience = excluded.declared_experience,
                occupation_code    = excluded.occupation_code,
                salary_min         = excluded.salary_min
            RETURNING id
            """,
            (
                job.source,
                job.source_job_id,
                job.title,
                job.company,
                company_n,
                job.company_id,
                job.location,
                str(job.workplace_type),
                str(job.contract_type),
                job.description,
                job.url,
                job.published_at.isoformat() if job.published_at else None,
                job.collected_at.isoformat(),
                job.fingerprint,
                job.experience.min_years if job.experience else None,
                job.experience.max_years if job.experience else None,
                str(job.experience.status) if job.experience else None,
                job.experience.evidence if job.experience else None,
                int(job.experience.excludes_apprenticeship) if job.experience else 0,
                str(job.eligibility) if job.eligibility else None,
                job.rejection_reason,
                job.score,
                bd_json,
                needs_review,
                job.search_query,
                normalize_title(job.title),
                department_of(job.location),
                job.declared_experience,
                job.occupation_code,
                job.salary_min,
            ),
        ).fetchone()
        self._conn.commit()
        return replace(job, id=row["id"])

    def get(self, job_id: int) -> Job | None:
        row = self._conn.execute(
            "SELECT * FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        return _row_to_job(row) if row else None

    def get_by_key(self, source: str, source_job_id: str) -> Job | None:
        row = self._conn.execute(
            "SELECT * FROM jobs WHERE source_id = ? AND source_job_id = ?",
            (source, source_job_id),
        ).fetchone()
        return _row_to_job(row) if row else None

    def list_eligible(self, min_score: int | None = None) -> list[Job]:
        if min_score is not None:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE eligibility = 'ELIGIBLE' AND score >= ?"
                " ORDER BY score DESC",
                (min_score,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE eligibility = 'ELIGIBLE' ORDER BY score DESC"
            ).fetchall()
        return [_row_to_job(r) for r in rows]

    def list_rejected(self) -> list[Job]:
        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE eligibility = 'REJECTED' ORDER BY collected_at DESC"
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    def list_all(self, since: datetime | None = None) -> list[Job]:
        """Every stored job, oldest first. For reprocessing with changed rules."""
        if since is None:
            rows = self._conn.execute(
                "SELECT * FROM jobs ORDER BY collected_at"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE collected_at >= ? ORDER BY collected_at",
                (since.isoformat(),),
            ).fetchall()
        return [_row_to_job(r) for r in rows]

    def get_by_fingerprint(self, fingerprint: str) -> list[Job]:
        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE fingerprint = ?", (fingerprint,)
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    def list_unnotified(
        self,
        strong_threshold: int | None = None,
        *,
        now: datetime | None = None,
        max_age_days: int | None = None,
    ) -> list[Job]:
        """Return canonical eligible jobs not yet notified, strong first then by score.

        A job the source said is closed is never listed, nor one I already handled (its
        tracked status is not to_review/to_apply). With `now` and `max_age_days`, a job
        whose posting date (collection date when unknown) is older than the cut-off is
        hidden too; without them there is no age cut-off.
        """
        where, params = _visible_where(now, max_age_days)
        rows = self._conn.execute(
            f"""
            SELECT j.*
            FROM jobs j
            LEFT JOIN job_duplicates d ON d.duplicate_job_id = j.id
            WHERE j.eligibility IN ('ELIGIBLE', 'STRETCH')
              AND j.notified_at IS NULL
              AND d.duplicate_job_id IS NULL
              {where}{_HANDLED_WHERE}
            ORDER BY j.score DESC, j.collected_at DESC
            """,
            params,
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    def list_canonical_scored(
        self, *, now: datetime | None = None, max_age_days: int | None = None
    ) -> list[Job]:
        """Every canonical ELIGIBLE or STRETCH job, notified or not, best score first.

        The dashboard's view: the same rows `list_unnotified` sees, without the digest's
        notified filter. Duplicates, rejected and closed jobs are never listed; the age
        cut-off works as in `list_unnotified`.
        """
        where, params = _visible_where(now, max_age_days)
        rows = self._conn.execute(
            f"""
            SELECT j.*
            FROM jobs j
            LEFT JOIN job_duplicates d ON d.duplicate_job_id = j.id
            WHERE j.eligibility IN ('ELIGIBLE', 'STRETCH')
              AND d.duplicate_job_id IS NULL
              {where}
            ORDER BY j.score DESC, j.collected_at DESC
            """,
            params,
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    def list_tracked(self, statuses: tuple[str, ...]) -> list[Job]:
        """Jobs I have acted on (mirrored `applications` row with one of `statuses`), closed
        or past the age cut-off included: an application outlives its offer."""
        placeholders = ",".join("?" * len(statuses))
        rows = self._conn.execute(
            f"""
            SELECT j.*
            FROM jobs j
            JOIN applications a ON a.job_key = j.source_id || ':' || j.source_job_id
            WHERE a.status IN ({placeholders})
            ORDER BY a.updated_at DESC
            """,
            statuses,
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    def closed_ids(self, job_ids: list[int]) -> set[int]:
        """The ids among `job_ids` the source said are gone."""
        if not job_ids:
            return set()
        marks = ",".join("?" * len(job_ids))
        rows = self._conn.execute(
            f"SELECT id FROM jobs WHERE closed_at IS NOT NULL AND id IN ({marks})", job_ids
        ).fetchall()
        return {r["id"] for r in rows}

    def open_titles_by_company(
        self, company_ids: list[int], since: datetime
    ) -> list[OpenJobTitle]:
        """Open, canonical jobs of these companies collected since `since`, whatever their
        eligibility (an offer rejected for its experience still says the company hires)."""
        ids = sorted({i for i in company_ids if i is not None})
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        rows = self._conn.execute(
            f"""
            SELECT j.company_id, j.title, j.url FROM jobs j
              LEFT JOIN job_duplicates d ON d.duplicate_job_id = j.id
             WHERE j.company_id IN ({marks})
               AND d.duplicate_job_id IS NULL
               AND j.closed_at IS NULL
               AND j.collected_at >= ?
             ORDER BY j.collected_at DESC, j.id DESC
            """,
            (*ids, since.isoformat()),
        ).fetchall()
        return [OpenJobTitle(r["company_id"], r["title"] or "", r["url"]) for r in rows]

    # -- closure check (M20) ------------------------------------------------

    def list_source_job_ids(self, source: str) -> set[str]:
        """Every `source_job_id` stored for `source`, whatever became of the job: what a
        source that pays per detail call does not need to read again."""
        rows = self._conn.execute(
            "SELECT source_job_id FROM jobs WHERE source_id = ?", (source,)
        ).fetchall()
        return {str(row[0]) for row in rows}

    def list_to_check(
        self, now: datetime, max_age_days: int, *, recheck_after: timedelta
    ) -> list[tuple[int, str, str]]:
        """`(id, source, source_job_id)` of every visible job worth asking the source about.

        Visible means canonical, ELIGIBLE or STRETCH, not closed, and not already hidden by
        the age cut-off (no call is spent on a job nobody will see). A job I kept « À
        candidater » (mirrored `applications`) is asked about too, past the cut-off and
        whatever its eligibility: its closure turns the application « Expirée ». A job
        checked less than `recheck_after` ago is skipped. Never-checked jobs come first, so
        a run that stops early still reaches the ones nobody asked about yet.
        """
        age = ""
        params: list = []
        if now is not None and max_age_days is not None:
            age = " AND COALESCE(j.published_at, j.collected_at) >= ?"
            params.append((now - timedelta(days=max_age_days)).isoformat())
        rows = self._conn.execute(
            f"""
            SELECT j.id, j.source_id, j.source_job_id
            FROM jobs j
            LEFT JOIN job_duplicates d ON d.duplicate_job_id = j.id
            WHERE j.closed_at IS NULL
              AND (
                  (j.eligibility IN ('ELIGIBLE', 'STRETCH')
                   AND d.duplicate_job_id IS NULL{age})
                  OR EXISTS (SELECT 1 FROM applications a
                             WHERE a.job_key = j.source_id || ':' || j.source_job_id
                               AND a.status = 'to_apply')
              )
              AND (j.last_checked_at IS NULL OR j.last_checked_at < ?)
            ORDER BY j.last_checked_at IS NOT NULL, j.last_checked_at, j.id
            """,
            [*params, (now - recheck_after).isoformat()],
        ).fetchall()
        return [(r["id"], r["source_id"], r["source_job_id"]) for r in rows]

    def mark_checked(self, job_ids: list[int], checked_at: datetime) -> None:
        """The source said the offer is still open."""
        self._set_lifecycle(job_ids, "last_checked_at = ?", [checked_at.isoformat()])

    def mark_closed(self, job_ids: list[int], closed_at: datetime) -> None:
        """The source said the offer is gone. Nothing is deleted."""
        self._set_lifecycle(
            job_ids, "closed_at = ?, last_checked_at = ?",
            [closed_at.isoformat(), closed_at.isoformat()],
        )

    def mark_open(self, job_ids: list[int], seen_at: datetime) -> None:
        """The search just returned the offer: open by definition, no call needed."""
        self._set_lifecycle(
            job_ids, "closed_at = NULL, last_checked_at = ?", [seen_at.isoformat()]
        )

    def list_closed_between(
        self, source: str, start: datetime, end: datetime
    ) -> list[tuple[int, str]]:
        """`(id, source_job_id)` of the source's jobs marked closed inside [start, end]:
        what one run closed, for `ops reopen` (ADR 0027)."""
        rows = self._conn.execute(
            """
            SELECT id, source_job_id FROM jobs
            WHERE source_id = ? AND closed_at IS NOT NULL AND closed_at >= ? AND closed_at <= ?
            ORDER BY closed_at, id
            """,
            (source, start.isoformat(), end.isoformat()),
        ).fetchall()
        return [(r["id"], r["source_job_id"]) for r in rows]

    def reopen(self, job_ids: list[int]) -> None:
        """Undo a closure the guard should have withheld: the offer shows again and is asked
        about on the next run (`last_checked_at` cleared). Nothing else changes."""
        self._set_lifecycle(job_ids, "closed_at = NULL, last_checked_at = NULL", [])

    def _set_lifecycle(self, job_ids: list[int], assignment: str, values: list) -> None:
        if not job_ids:
            return
        placeholders = ",".join("?" * len(job_ids))
        self._conn.execute(
            f"UPDATE jobs SET {assignment} WHERE id IN ({placeholders})",
            [*values, *job_ids],
        )
        self._conn.commit()

    def mark_notified(self, job_ids: list[int], notified_at: datetime) -> None:
        if not job_ids:
            return
        placeholders = ",".join("?" * len(job_ids))
        self._conn.execute(
            f"UPDATE jobs SET notified_at = ? WHERE id IN ({placeholders})",
            [notified_at.isoformat(), *job_ids],
        )
        self._conn.commit()

    def reset_notified_since(self, since: date) -> int:
        """Reset notified_at to NULL for eligible canonical jobs notified on or after `since`.

        Returns the number of rows updated.
        """
        since_iso = since.isoformat()  # "YYYY-MM-DD" — ISO sort order makes >= work on TEXT
        cursor = self._conn.execute(
            """
            UPDATE jobs
            SET notified_at = NULL
            WHERE eligibility IN ('ELIGIBLE', 'STRETCH')
              AND notified_at >= ?
              AND id NOT IN (SELECT duplicate_job_id FROM job_duplicates)
            """,
            (since_iso,),
        )
        self._conn.commit()
        return cursor.rowcount

    def list_by_company(
        self, company_normalized: str, location_key: str, since: datetime
    ) -> list[Job]:
        """Dedup block: one company in one place, whatever the contract type.

        Not (company, contract_type): the same offer on Jooble usually carries no contract
        type, so a contract-keyed block would never compare it to the France Travail row.

        The place is part of the block because one employer hiring in two departments is two
        offers, however identical the two ads read. `same_block_location` keeps a posting
        whose location names no department comparable with everything else.
        """
        return self._block(
            "company_normalized = ? AND collected_at >= ?",
            [company_normalized, since.isoformat()],
            location_key,
        )

    def list_by_block(
        self,
        company_normalized: str,
        contract_type: ContractType,
        since: datetime,
    ) -> list[Job]:
        """Narrower block, kept for callers that know the contract type is reliable."""
        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE company_normalized = ? AND contract_type = ?"
            " AND collected_at >= ?",
            (company_normalized, str(contract_type), since.isoformat()),
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    def list_by_title_department(
        self,
        title_normalized: str,
        location_key: str,
        since: datetime,
        *,
        hidden_employer_only: bool = False,
    ) -> list[Job]:
        """Dedup block for postings France Travail publishes without an employer name.

        Same normalized title, same department, any company: the company block cannot work
        when the employer is hidden, because every hidden employer shares the empty string.
        `hidden_employer_only` keeps just the nameless rows, for a posting that does have a
        company and only needs to find its hidden twin.
        """
        where = "collected_at >= ?"
        if hidden_employer_only:
            where += " AND COALESCE(company_normalized, '') = ''"
        return self._block(
            where, [since.isoformat()], location_key, title_normalized=title_normalized
        )

    def _block(
        self,
        where: str,
        params: list,
        location_key: str,
        *,
        title_normalized: str | None = None,
    ) -> list[Job]:
        """Rows matching `where`, in one place (and under one title), all in SQL.

        The place rule is `same_block_location`: a department only blocks with itself and
        with the rows whose place names no single department (`location_dept IS NULL`); a key
        that is no department blocks with everything. The keys are stored at save time
        (migration 0012) and backfilled once for older rows."""
        if is_french_department(location_key):
            where += " AND (location_dept = ? OR location_dept IS NULL)"
            params = [*params, location_key]
        if title_normalized is not None:
            where += " AND title_normalized = ?"
            params = [*params, title_normalized]
        rows = self._conn.execute(
            f"SELECT {self._light_columns()} FROM jobs WHERE {where}", params
        ).fetchall()
        return [_row_to_job(r) for r in rows]

    _light: str | None = None

    def _light_columns(self) -> str:
        """Every column but the scoring breakdown, read as NULL: dedup compares titles,
        descriptions and fingerprints, never a breakdown, and parsing one JSON per candidate
        was most of a block's cost."""
        if self._light is None:
            names = [r[1] for r in self._conn.execute("PRAGMA table_info(jobs)").fetchall()]
            self._light = ", ".join(
                "NULL AS scoring_breakdown" if n == "scoring_breakdown" else n for n in names
            )
        return self._light


class JobScoreRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def save(self, job_id: int, result: ScoreResult, scored_at: datetime | None = None) -> None:
        ts = (scored_at or datetime.now(UTC)).isoformat()
        self._conn.execute(
            """
            INSERT INTO job_scores(job_id, engine, available, score, result_json, scored_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id, engine) DO UPDATE SET
                available   = excluded.available,
                score       = excluded.score,
                result_json = excluded.result_json,
                scored_at   = excluded.scored_at
            """,
            (
                job_id,
                result.engine,
                int(result.available),
                result.score,
                json.dumps(_score_result_to_dict(result)),
                ts,
            ),
        )
        self._conn.commit()


class JobDuplicateRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def save_link(
        self,
        canonical_id: int,
        duplicate_id: int,
        reason: str,
        similarity: float | None = None,
    ) -> bool:
        """Record one canonical/duplicate pair. True when the link is new.

        The insert ignores an existing pair, so the return value is what lets a reprocess
        report how many duplicates it actually found.
        """
        cursor = self._conn.execute(
            "INSERT OR IGNORE INTO job_duplicates"
            "(canonical_job_id, duplicate_job_id, reason, similarity, detected_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (canonical_id, duplicate_id, reason, similarity, datetime.now(UTC).isoformat()),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def delete_link(self, canonical_id: int, duplicate_id: int) -> bool:
        """Remove one canonical/duplicate pair. True when a row was removed.

        Used by the reprocess replay when the current rules no longer justify a link, so a
        job the old rules hid comes back to the digest.
        """
        cursor = self._conn.execute(
            "DELETE FROM job_duplicates WHERE canonical_job_id = ? AND duplicate_job_id = ?",
            (canonical_id, duplicate_id),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def delete_self_links(self) -> int:
        """Remove rows where a job is recorded as its own duplicate.

        Those are corrupt, not dedup history: they came from re-running a day twice
        before `_other_postings` existed, and the digest's canonical filter treats the
        affected jobs as duplicates forever. Returns the number of rows removed.
        """
        cursor = self._conn.execute(
            "DELETE FROM job_duplicates WHERE canonical_job_id = duplicate_job_id"
        )
        self._conn.commit()
        return cursor.rowcount

    def duplicate_ids(self) -> set[int]:
        """Every job already recorded as someone else's duplicate."""
        return {
            row["duplicate_job_id"]
            for row in self._conn.execute("SELECT duplicate_job_id FROM job_duplicates")
        }

    def get_canonical_id(self, job_id: int) -> int | None:
        row = self._conn.execute(
            "SELECT canonical_job_id FROM job_duplicates WHERE duplicate_job_id = ?",
            (job_id,),
        ).fetchone()
        return row["canonical_job_id"] if row else None

    def list_duplicates_of(self, canonical_id: int) -> list[int]:
        rows = self._conn.execute(
            "SELECT duplicate_job_id FROM job_duplicates WHERE canonical_job_id = ?",
            (canonical_id,),
        ).fetchall()
        return [r["duplicate_job_id"] for r in rows]


class RunRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list_recent(self, pipelines: tuple[str, ...], limit: int = 30) -> list[RunRecord]:
        """The last `limit` runs of the given pipelines, newest first."""
        if not pipelines:
            return []
        placeholders = ",".join("?" * len(pipelines))
        rows = self._conn.execute(
            f"""
            SELECT id, pipeline, started_at, finished_at, summary_json
            FROM runs
            WHERE pipeline IN ({placeholders})
            ORDER BY started_at DESC, id DESC
            LIMIT ?
            """,
            (*pipelines, limit),
        ).fetchall()
        return [
            RunRecord(
                id=r["id"],
                pipeline=r["pipeline"],
                started_at=_dt(r["started_at"]),  # type: ignore[arg-type]
                finished_at=_dt(r["finished_at"]),
                summary=json.loads(r["summary_json"]) if r["summary_json"] else {},
            )
            for r in rows
        ]

    def save(
        self,
        summary: RunSummary,
        started_at: datetime,
        finished_at: datetime | None = None,
    ) -> int:
        cur = self._conn.execute(
            "INSERT INTO runs(pipeline, started_at, finished_at, summary_json) VALUES (?, ?, ?, ?)",
            (
                summary.pipeline,
                started_at.isoformat(),
                finished_at.isoformat() if finished_at else None,
                json.dumps(
                    {
                        "fetched": summary.fetched,
                        "normalized": summary.normalized,
                        "rejected_by_reason": summary.rejected_by_reason,
                        "rejected_by_occupation": summary.rejected_by_occupation,
                        "protected": summary.protected,
                        "newly_rejected": summary.newly_rejected,
                        "newly_rejected_by_reason": summary.newly_rejected_by_reason,
                        "newly_admitted": summary.newly_admitted,
                        "backfilled": summary.backfilled,
                        "duplicates": summary.duplicates,
                        "self_links_dropped": summary.self_links_dropped,
                        "stale_links_dropped": summary.stale_links_dropped,
                        "eligible": summary.eligible,
                        "strong": summary.strong,
                        "stretch": summary.stretch,
                        "checked": summary.checked,
                        "closed": summary.closed,
                        "suspended": summary.suspended,
                        "outages": summary.outages,
                        "health": summary.health,
                        "archived": summary.archived,
                        "archived_today": summary.archived_today,
                        "raw_stored": summary.raw_stored,
                        "raw_pruned": summary.raw_pruned,
                        "articles": summary.articles,
                        "leads": summary.leads,
                        "errors": summary.errors,
                        "api_calls": summary.api_calls,
                        "feeds": summary.feeds,
                        "funding_articles": summary.funding_articles,
                        "funding_events": summary.funding_events,
                        "funding_no_company": summary.funding_no_company,
                        "leads_deduped": summary.leads_deduped,
                        "by_source": summary.by_source,
                        "by_board": summary.by_board,
                        "by_company": summary.by_company,
                        "workday_boards": summary.workday_boards,
                        "workday_blocked": summary.workday_blocked,
                        "coverage": summary.coverage,
                        "by_market": summary.by_market,
                        "queries": summary.queries,
                        "by_area": summary.by_area,
                        "by_department": summary.by_department,
                        "by_keyword": summary.by_keyword,
                    }
                ),
            ),
        )
        self._conn.commit()
        return cur.lastrowid  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Articles (funding pipeline)
# ---------------------------------------------------------------------------

def _row_to_article(row: sqlite3.Row) -> Article:
    return Article(
        id=row["id"],
        source=row["source_id"],
        url=row["url"],
        title=row["title"],
        collected_at=_dt(row["collected_at"]),  # type: ignore[arg-type]
        published_at=_dt(row["published_at"]),
        extract=row["extract"],
        is_funding=bool(row["is_funding"]),
        processed_at=_dt(row["processed_at"]),
    )


class ArticleRepository:
    """Articles are keyed by normalized URL. Only a short extract is stored."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def exists(self, url: str) -> bool:
        row = self._conn.execute("SELECT 1 FROM articles WHERE url = ?", (url,)).fetchone()
        return row is not None

    def get_by_url(self, url: str) -> Article | None:
        row = self._conn.execute("SELECT * FROM articles WHERE url = ?", (url,)).fetchone()
        return _row_to_article(row) if row else None

    def get(self, article_id: int) -> Article | None:
        row = self._conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        return _row_to_article(row) if row else None

    def save(self, article: Article) -> Article:
        """Insert a new article. An existing URL is left untouched (first seen wins)."""
        _ensure_source(self._conn, article.source, "funding")
        self._conn.execute(
            """
            INSERT OR IGNORE INTO articles
                (source_id, url, title, published_at, collected_at, extract,
                 is_funding, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                article.source,
                article.url,
                article.title,
                article.published_at.isoformat() if article.published_at else None,
                article.collected_at.isoformat(),
                article.extract,
                int(article.is_funding),
                article.processed_at.isoformat() if article.processed_at else None,
            ),
        )
        self._conn.commit()
        return self.get_by_url(article.url)  # type: ignore[return-value]

    def mark_processed(self, article_id: int, is_funding: bool, processed_at: datetime) -> None:
        self._conn.execute(
            "UPDATE articles SET is_funding = ?, processed_at = ? WHERE id = ?",
            (int(is_funding), processed_at.isoformat(), article_id),
        )
        self._conn.commit()

    def list_unprocessed(self, limit: int | None = None) -> list[Article]:
        sql = "SELECT * FROM articles WHERE processed_at IS NULL ORDER BY collected_at, id"
        params: tuple = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (limit,)
        return [_row_to_article(r) for r in self._conn.execute(sql, params).fetchall()]

    def list_collected_since(self, since: date, limit: int | None = None) -> list[Article]:
        sql = "SELECT * FROM articles WHERE collected_at >= ? ORDER BY collected_at, id"
        params: tuple = (since.isoformat(),)
        if limit is not None:
            sql += " LIMIT ?"
            params = (since.isoformat(), limit)
        return [_row_to_article(r) for r in self._conn.execute(sql, params).fetchall()]

    def list_recent(self, limit: int = 50) -> list[Article]:
        rows = self._conn.execute(
            "SELECT * FROM articles ORDER BY collected_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row_to_article(r) for r in rows]

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]


# ---------------------------------------------------------------------------
# Funding events / leads
# ---------------------------------------------------------------------------

_EVENT_SELECT = """
    SELECT fe.*, a.source_id AS a_source, a.url AS a_url
    FROM funding_events fe
    LEFT JOIN articles a ON a.id = fe.article_id
"""


def _row_to_event(row: sqlite3.Row) -> FundingEvent:
    investors = json.loads(row["investors_json"]) if row["investors_json"] else None
    evidence = json.loads(row["evidence_json"]) if row["evidence_json"] else {}
    return FundingEvent(
        id=row["id"],
        company_id=row["company_id"],
        article_id=row["article_id"],
        source=row["a_source"] or "",
        article_url=row["a_url"] or "",
        collected_at=_dt(row["collected_at"]),  # type: ignore[arg-type]
        amount=row["amount"],
        currency=row["currency"],
        round=row["round"],
        date=row["event_date"],
        investors=tuple(investors) if investors is not None else None,
        sector=row["sector"],
        location=row["location"],
        recruiting_signal=row["recruiting_signal"],
        evidence=evidence,
        country=row["country"],
    )


class FundingEventRepository:
    """One event per (article, company). Re-extraction updates the row in place."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert(self, event: FundingEvent) -> FundingEvent:
        self._conn.execute(
            """
            INSERT INTO funding_events
                (company_id, article_id, amount, currency, round, event_date, investors_json,
                 sector, location, recruiting_signal, evidence_json, collected_at, country)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(article_id, company_id) DO UPDATE SET
                amount = excluded.amount,
                currency = excluded.currency,
                round = excluded.round,
                event_date = excluded.event_date,
                investors_json = excluded.investors_json,
                sector = excluded.sector,
                location = excluded.location,
                recruiting_signal = excluded.recruiting_signal,
                evidence_json = excluded.evidence_json,
                collected_at = excluded.collected_at,
                country = excluded.country
            """,
            (
                event.company_id,
                event.article_id,
                event.amount,
                event.currency,
                event.round,
                event.date,
                json.dumps(list(event.investors)) if event.investors is not None else None,
                event.sector,
                event.location,
                event.recruiting_signal,
                json.dumps(event.evidence, ensure_ascii=False) if event.evidence else None,
                event.collected_at.isoformat(),
                event.country,
            ),
        )
        self._conn.commit()
        row = self._conn.execute(
            _EVENT_SELECT + " WHERE fe.article_id IS ? AND fe.company_id = ?",
            (event.article_id, event.company_id),
        ).fetchone()
        return _row_to_event(row)

    def get(self, event_id: int) -> FundingEvent | None:
        row = self._conn.execute(_EVENT_SELECT + " WHERE fe.id = ?", (event_id,)).fetchone()
        return _row_to_event(row) if row else None

    def list_for_article(self, article_id: int) -> list[FundingEvent]:
        rows = self._conn.execute(
            _EVENT_SELECT + " WHERE fe.article_id = ? ORDER BY fe.id", (article_id,)
        ).fetchall()
        return [_row_to_event(r) for r in rows]

    def delete_for_article_except(self, article_id: int, keep_ids: list[int]) -> int:
        """Remove stale events (and their leads) for an article after re-extraction."""
        placeholders = ",".join("?" for _ in keep_ids) or "NULL"
        params: tuple = (article_id, *keep_ids)
        self._conn.execute(
            "DELETE FROM leads WHERE funding_event_id IN "
            f"(SELECT id FROM funding_events WHERE article_id = ? AND id NOT IN ({placeholders}))",
            params,
        )
        cur = self._conn.execute(
            f"DELETE FROM funding_events WHERE article_id = ? AND id NOT IN ({placeholders})",
            params,
        )
        self._conn.commit()
        return cur.rowcount

    def latest_by_company(
        self, company_ids: list[int], since: date
    ) -> dict[int, CompanyFunding]:
        """Most recent funding event per company dated on/after `since`.

        The date is the publication date when known, else the collection date.
        """
        ids = sorted({i for i in company_ids if i is not None})
        if not ids:
            return {}
        placeholders = ",".join("?" * len(ids))
        rows = self._conn.execute(
            f"""
            SELECT fe.id, fe.company_id, c.name AS company, fe.amount, fe.currency, fe.round,
                   COALESCE(fe.event_date, substr(fe.collected_at, 1, 10)) AS d,
                   a.url AS a_url, a.title AS a_title
            FROM funding_events fe
            JOIN companies c ON c.id = fe.company_id
            LEFT JOIN articles a ON a.id = fe.article_id
            WHERE fe.company_id IN ({placeholders})
              AND COALESCE(fe.event_date, substr(fe.collected_at, 1, 10)) >= ?
            ORDER BY d DESC, fe.id DESC
            """,
            (*ids, since.isoformat()),
        ).fetchall()
        out: dict[int, CompanyFunding] = {}
        for r in rows:
            if r["company_id"] in out:
                continue
            out[r["company_id"]] = CompanyFunding(
                company_id=r["company_id"],
                company=r["company"],
                article_url=r["a_url"] or "",
                article_title=r["a_title"] or "",
                amount=r["amount"],
                currency=r["currency"],
                round=r["round"],
                date=r["d"],
            )
        return out

    def list_since(self, since: date) -> list[FundingEventDetail]:
        """Every funding event dated on/after `since` (event date, else the article's
        publication date, else the collection date), oldest first."""
        rows = self._conn.execute(
            """
            SELECT * FROM (
              SELECT fe.id, fe.company_id, c.name AS company, fe.amount, fe.currency,
                     fe.round, fe.sector, fe.evidence_json,
                     COALESCE(fe.event_date, substr(a.published_at, 1, 10),
                              substr(fe.collected_at, 1, 10)) AS d
                FROM funding_events fe
                JOIN companies c ON c.id = fe.company_id
                LEFT JOIN articles a ON a.id = fe.article_id
            ) WHERE d >= ?
            ORDER BY d, id
            """,
            (since.isoformat(),),
        ).fetchall()
        return [
            FundingEventDetail(
                event_id=r["id"],
                company_id=r["company_id"],
                company=r["company"],
                date=r["d"][:10],
                amount=r["amount"],
                currency=r["currency"],
                round=r["round"],
                sector=r["sector"],
                evidence=json.loads(r["evidence_json"]) if r["evidence_json"] else {},
            )
            for r in rows
        ]

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM funding_events").fetchone()[0]


def _row_to_lead(row: sqlite3.Row) -> Lead:
    return Lead(
        id=row["id"],
        company_id=row["company_id"],
        funding_event_id=row["funding_event_id"],
        reason=row["reason"],
        created_at=_dt(row["created_at"]),  # type: ignore[arg-type]
        status=row["status"],
        notified_at=_dt(row["notified_at"]),
        priority=row["priority"],
    )


class LeadRepository:
    """One lead per funding event. Re-extraction only refreshes reason/priority."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def upsert(self, lead: Lead) -> Lead:
        self._conn.execute(
            """
            INSERT INTO leads (company_id, funding_event_id, reason, status, created_at,
                               notified_at, priority)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(funding_event_id) DO UPDATE SET
                reason = excluded.reason,
                priority = excluded.priority
            """,
            (
                lead.company_id,
                lead.funding_event_id,
                lead.reason,
                lead.status,
                lead.created_at.isoformat(),
                lead.notified_at.isoformat() if lead.notified_at else None,
                lead.priority,
            ),
        )
        self._conn.commit()
        row = self._conn.execute(
            "SELECT * FROM leads WHERE funding_event_id = ?", (lead.funding_event_id,)
        ).fetchone()
        return _row_to_lead(row)

    def get(self, lead_id: int) -> Lead | None:
        row = self._conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return _row_to_lead(row) if row else None

    def get_for_event(self, funding_event_id: int) -> Lead | None:
        row = self._conn.execute(
            "SELECT * FROM leads WHERE funding_event_id = ?", (funding_event_id,)
        ).fetchone()
        return _row_to_lead(row) if row else None

    def has_recent(
        self, company_id: int, since: datetime, exclude_event_id: int | None = None
    ) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM leads WHERE company_id = ? AND created_at >= ?"
            " AND (funding_event_id IS NULL OR funding_event_id IS NOT ?) LIMIT 1",
            (company_id, since.isoformat(), exclude_event_id),
        ).fetchone()
        return row is not None

    def list_all(self) -> list[Lead]:
        rows = self._conn.execute("SELECT * FROM leads ORDER BY created_at, id").fetchall()
        return [_row_to_lead(r) for r in rows]

    def list_unnotified_details(self, jobs_since: datetime) -> list[LeadDetail]:
        """Unnotified leads for the digest: high priority first, then newest first.

        `open_jobs` counts eligible, canonical jobs of the same company collected since
        `jobs_since`. The link is the shared `companies.id`; a Lead never becomes a Job.
        """
        return self._details("l.notified_at IS NULL", jobs_since)

    def list_details(self, jobs_since: datetime) -> list[LeadDetail]:
        """Every lead, notified or not, in the digest's order (the dashboard's view)."""
        return self._details("1 = 1", jobs_since)

    def _details(self, where: str, jobs_since: datetime) -> list[LeadDetail]:
        rows = self._conn.execute(
            f"""
            SELECT l.id AS lead_id, l.company_id, c.name AS company, l.priority, l.reason,
                   l.created_at, a.source_id AS source, a.url AS a_url, a.title AS a_title,
                   a.published_at, fe.amount, fe.currency, fe.round, fe.investors_json,
                   fe.recruiting_signal, fe.evidence_json, fe.country, fe.sector,
                   (SELECT COUNT(*) FROM jobs j
                      LEFT JOIN job_duplicates d ON d.duplicate_job_id = j.id
                     WHERE j.company_id = l.company_id
                       AND j.eligibility = 'ELIGIBLE'
                       AND d.duplicate_job_id IS NULL
                       AND j.closed_at IS NULL
                       AND j.collected_at >= ?) AS open_jobs
            FROM leads l
            JOIN companies c ON c.id = l.company_id
            LEFT JOIN funding_events fe ON fe.id = l.funding_event_id
            LEFT JOIN articles a ON a.id = fe.article_id
            WHERE {where}
            ORDER BY CASE l.priority WHEN 'high' THEN 0 ELSE 1 END,
                     l.created_at DESC, l.id DESC
            """,
            (jobs_since.isoformat(),),
        ).fetchall()
        out: list[LeadDetail] = []
        for r in rows:
            investors = json.loads(r["investors_json"]) if r["investors_json"] else None
            out.append(
                LeadDetail(
                    lead_id=r["lead_id"],
                    company_id=r["company_id"],
                    company=r["company"],
                    priority=r["priority"],
                    reason=r["reason"],
                    created_at=_dt(r["created_at"]),  # type: ignore[arg-type]
                    source=r["source"] or "",
                    article_url=r["a_url"] or "",
                    article_title=r["a_title"] or "",
                    published_at=_dt(r["published_at"]),
                    amount=r["amount"],
                    currency=r["currency"],
                    round=r["round"],
                    investors=tuple(investors) if investors is not None else None,
                    hiring=r["recruiting_signal"],
                    evidence=json.loads(r["evidence_json"]) if r["evidence_json"] else {},
                    open_jobs=r["open_jobs"],
                    country=r["country"],
                    sector=r["sector"],
                )
            )
        return out

    def mark_notified(self, lead_ids: list[int], notified_at: datetime) -> None:
        if not lead_ids:
            return
        placeholders = ",".join("?" * len(lead_ids))
        self._conn.execute(
            f"UPDATE leads SET notified_at = ? WHERE id IN ({placeholders})",
            [notified_at.isoformat(), *lead_ids],
        )
        self._conn.commit()

    def reset_notified_since(self, since: date) -> int:
        cur = self._conn.execute(
            "UPDATE leads SET notified_at = NULL WHERE notified_at >= ?", (since.isoformat(),)
        )
        self._conn.commit()
        return cur.rowcount

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]


class ApplicationRepository:
    """The read-only mirror of the D1 tracking tables (D1 is the source of truth)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def replace_all(
        self,
        applications: list[dict],
        decisions: list[dict],
        skill_overrides: list[dict] | None = None,
    ) -> None:
        """Swap the tables for the given rows in one transaction (validated by the caller).

        `skill_overrides=None` leaves that table as it is.
        """
        with self._conn:
            if skill_overrides is not None:
                self._conn.execute("DELETE FROM skill_overrides")
                self._conn.executemany(
                    "INSERT INTO skill_overrides(skill, created_at) VALUES (:skill, :created_at)",
                    skill_overrides,
                )
            self._conn.execute("DELETE FROM applications")
            self._conn.execute("DELETE FROM decisions")
            self._conn.executemany(
                "INSERT INTO applications(job_key, status, applied_at, follow_up_at, note,"
                " cv_url, updated_at, reactivated_at) VALUES (:job_key, :status, :applied_at,"
                " :follow_up_at, :note, :cv_url, :updated_at, :reactivated_at)",
                [{"reactivated_at": None, **row} for row in applications],
            )
            self._conn.executemany(
                "INSERT INTO decisions(id, job_key, label, score_at_decision, created_at)"
                " VALUES (:id, :job_key, :label, :score_at_decision, :created_at)",
                decisions,
            )

    def list_latest_decisions(
        self, since: date | None = None
    ) -> list[tuple[str, int | None, ScoringBreakdown | None]]:
        """(label, score_at_decision, stored breakdown) for each job's latest verdict.

        The breakdown is None when the offer is no longer stored. `since` filters on the
        verdict's date.
        """
        rows = self._conn.execute(
            """
            SELECT d.label, d.score_at_decision, j.scoring_breakdown
            FROM decisions d
            LEFT JOIN jobs j ON j.source_id || ':' || j.source_job_id = d.job_key
            WHERE d.id IN (SELECT MAX(id) FROM decisions GROUP BY job_key)
              AND d.created_at >= ?
            ORDER BY d.id
            """,
            ((since or date.min).isoformat(),),
        ).fetchall()
        return [
            (
                r["label"],
                r["score_at_decision"],
                _breakdown_from_json(r["scoring_breakdown"]) if r["scoring_breakdown"] else None,
            )
            for r in rows
        ]

    def keys_with_status(self, statuses: tuple[str, ...]) -> set[str]:
        """The job keys (`source:source_job_id`) of the applications in one of `statuses`."""
        marks = ",".join("?" * len(statuses))
        rows = self._conn.execute(
            f"SELECT job_key FROM applications WHERE status IN ({marks})", statuses
        ).fetchall()
        return {r["job_key"] for r in rows}

    def list_skill_overrides(self) -> list[str]:
        """Skills marked "je maîtrise" on the dashboard, by name."""
        rows = self._conn.execute("SELECT skill FROM skill_overrides ORDER BY skill").fetchall()
        return [r["skill"] for r in rows]

    def count(self) -> tuple[int, int]:
        apps = self._conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
        decs = self._conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
        return apps, decs

    # One row per « À candidater » application with what the archive rule reads (ADR 0028):
    # the latest decision, the reactivation, the offer's publication date and closure.
    _TO_APPLY_SQL = """
        SELECT a.job_key, a.status, a.updated_at, a.reactivated_at, a.follow_up_at,
               d.label AS decision_label, d.created_at AS decision_created_at,
               j.published_at, j.closed_at, j.title, j.company, j.url
        FROM applications a
        LEFT JOIN decisions d ON d.id = (SELECT MAX(id) FROM decisions WHERE job_key = a.job_key)
        LEFT JOIN jobs j ON j.source_id || ':' || j.source_job_id = a.job_key
        WHERE a.status = 'to_apply'
        ORDER BY a.job_key
    """

    def list_archived(self, today: date, config: ArchiveConfig) -> list[ArchivedApplication]:
        """The « À candidater » applications archived as of `today` (ADR 0028), with the reason,
        and whether they became archived today (not archived as of yesterday)."""
        out: list[ArchivedApplication] = []
        for r in self._conn.execute(self._TO_APPLY_SQL).fetchall():
            state = self._archive_state(r, today, config)
            if state is None:
                continue
            before = self._archive_state(r, today - timedelta(days=1), config)
            out.append(ArchivedApplication(
                job_key=r["job_key"], reason=state.reason, days=state.days, text=state.text,
                new_today=before is None, title=r["title"], company=r["company"],
            ))
        return out

    @staticmethod
    def _archive_state(row: sqlite3.Row, today: date, config: ArchiveConfig):
        return archive_state(
            status=row["status"], reactivated_at=row["reactivated_at"],
            decision_label=row["decision_label"], decision_created_at=row["decision_created_at"],
            updated_at=row["updated_at"], published_at=row["published_at"],
            closed=row["closed_at"] is not None, today=today, config=config,
        )

    def list_followups_due(
        self, today: date, archive: ArchiveConfig | None = None
    ) -> list[FollowUp]:
        """Follow-ups due today or overdue, oldest first, unless the application is closed
        (rejected/ignored), expired (kept « À candidater », the offer closed) or, with
        `archive`, auto-archived (ADR 0028). The offer is joined when it is still stored,
        closed or not."""
        archived: set[str] = set()
        if archive is not None:
            archived = {a.job_key for a in self.list_archived(today, archive)}
        rows = self._conn.execute(
            f"""
            SELECT a.job_key, a.status, a.follow_up_at, j.title, j.company, j.url
            FROM applications a
            LEFT JOIN jobs j ON j.source_id || ':' || j.source_job_id = a.job_key
            WHERE a.follow_up_at IS NOT NULL
              AND a.follow_up_at <= ?
              AND a.status NOT IN ({_sql_list(NO_FOLLOW_UP_STATUSES)})
              -- « Expirée »: kept, the offer closed
              AND NOT (a.status = 'to_apply' AND j.closed_at IS NOT NULL)
            ORDER BY a.follow_up_at, a.job_key
            """,
            (today.isoformat(),),
        ).fetchall()
        return [
            FollowUp(
                job_key=r["job_key"],
                status=r["status"],
                follow_up_at=date.fromisoformat(r["follow_up_at"]),
                title=r["title"],
                company=r["company"],
                url=r["url"],
            )
            for r in rows
            if r["job_key"] not in archived
        ]


@dataclass(frozen=True, slots=True)
class Disagreement:
    """One row of the mirrored `disagreements`, joined to what the report needs: the offer
    (when still stored), the model's reasons and my latest Tri verdict on it."""

    job_key: str
    kind: str
    python_score: int
    python_section: str
    ai_score: int
    ai_level: str
    created_at: str
    title: str | None
    company: str | None
    positive: tuple[str, ...]
    reasons: tuple[str, ...]
    red_flags: tuple[str, ...]
    decision: str | None


@dataclass(frozen=True, slots=True)
class AiRun:
    """One cron pass of the AI rerank, as mirrored from D1 `ai_runs`."""

    id: int
    started_at: str
    outcome: str
    http_status: int | None
    provider: str | None
    counters: dict


def _json_strings(text: str | None) -> tuple[str, ...]:
    try:
        value = json.loads(text or "[]")
    except json.JSONDecodeError:
        return ()
    return tuple(v for v in value if isinstance(v, str)) if isinstance(value, list) else ()


class AiRepository:
    """The read-only mirror of the D1 AI rerank tables (ADR 0016). D1 is the source of
    truth; `job-match tracking import` replaces these rows, `job-match ai-report` reads them."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def replace_all(
        self, verdicts: list[dict], usage: list[dict], disagreements: list[dict],
        runs: list[dict] = (),
    ) -> None:
        """Swap the four tables for the given rows in one transaction (caller validates)."""
        with self._conn:
            self._conn.execute("DELETE FROM ai_verdicts")
            self._conn.execute("DELETE FROM ai_usage")
            self._conn.execute("DELETE FROM disagreements")
            self._conn.execute("DELETE FROM ai_runs")
            self._conn.executemany(
                "INSERT INTO ai_runs(id, started_at, finished_at, outcome, http_status,"
                " provider, counters) VALUES (:id, :started_at, :finished_at, :outcome,"
                " :http_status, :provider, :counters)",
                list(runs),
            )
            self._conn.executemany(
                "INSERT INTO ai_verdicts(id, job_key, hash, provider, model, prompt_version, score,"
                " level, reasons, red_flags, created_at) VALUES (:id, :job_key, :hash, :provider,"
                " :model, :prompt_version, :score, :level, :reasons, :red_flags, :created_at)",
                verdicts,
            )
            self._conn.executemany(
                "INSERT INTO ai_usage(day, provider, model, calls, tokens_in, tokens_out)"
                " VALUES (:day, :provider, :model, :calls, :tokens_in, :tokens_out)",
                usage,
            )
            self._conn.executemany(
                "INSERT INTO disagreements(id, job_key, hash, python_score, python_section,"
                " ai_score, ai_level, kind, created_at) VALUES (:id, :job_key, :hash,"
                " :python_score, :python_section, :ai_score, :ai_level, :kind, :created_at)",
                disagreements,
            )

    def count(self) -> tuple[int, int, int, int]:
        n = lambda t: self._conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
        return n("ai_verdicts"), n("ai_usage"), n("disagreements"), n("ai_runs")

    def list_runs(self, since: date) -> list[AiRun]:
        """The cron passes on or after `since`, newest first."""
        rows = self._conn.execute(
            "SELECT id, started_at, outcome, http_status, provider, counters FROM ai_runs"
            " WHERE started_at >= ? ORDER BY id DESC",
            (since.isoformat(),),
        ).fetchall()
        out = []
        for r in rows:
            try:
                counters = json.loads(r["counters"])
            except json.JSONDecodeError:
                counters = {}
            out.append(AiRun(
                id=r["id"], started_at=r["started_at"], outcome=r["outcome"],
                http_status=r["http_status"], provider=r["provider"],
                counters=counters if isinstance(counters, dict) else {},
            ))
        return out

    def list_disagreements(self, since: date) -> list[Disagreement]:
        """Disagreements recorded on or after `since`, newest first."""
        rows = self._conn.execute(
            """
            SELECT g.job_key, g.kind, g.python_score, g.python_section, g.ai_score, g.ai_level,
                   g.created_at, j.title, j.company, j.scoring_breakdown,
                   v.reasons, v.red_flags,
                   (SELECT d.label FROM decisions d WHERE d.job_key = g.job_key
                    ORDER BY d.id DESC LIMIT 1) AS decision
            FROM disagreements g
            LEFT JOIN jobs j ON j.source_id || ':' || j.source_job_id = g.job_key
            LEFT JOIN ai_verdicts v ON v.job_key = g.job_key AND v.hash = g.hash
            WHERE g.created_at >= ?
            ORDER BY g.id DESC
            """,
            (since.isoformat(),),
        ).fetchall()
        out = []
        for r in rows:
            bd = _breakdown_from_json(r["scoring_breakdown"]) if r["scoring_breakdown"] else None
            out.append(Disagreement(
                job_key=r["job_key"], kind=r["kind"], python_score=r["python_score"],
                python_section=r["python_section"], ai_score=r["ai_score"],
                ai_level=r["ai_level"], created_at=r["created_at"],
                title=r["title"], company=r["company"],
                positive=tuple(bd.positive_matches) if bd else (),
                reasons=_json_strings(r["reasons"]), red_flags=_json_strings(r["red_flags"]),
                decision=r["decision"],
            ))
        return out

    def usage_since(self, since: date) -> dict[str, dict[str, int]]:
        """Per provider and model (`"anthropic/claude-haiku-5-5"`): calls and tokens on or
        after `since`, for the report's cost line."""
        rows = self._conn.execute(
            "SELECT provider, model, SUM(calls) AS calls, SUM(tokens_in) AS tokens_in,"
            " SUM(tokens_out) AS tokens_out FROM ai_usage WHERE day >= ?"
            " GROUP BY provider, model ORDER BY provider, model",
            (since.isoformat(),),
        ).fetchall()
        return {
            f"{r['provider']}/{r['model']}": {
                "calls": r["calls"], "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"],
            }
            for r in rows
        }
