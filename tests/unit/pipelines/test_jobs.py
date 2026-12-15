"""Integration tests for pipelines/jobs.py using in-memory SQLite and a fake source."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from job_match.adapters.jobs.base import QueryStat
from job_match.config.schema import (
    Candidate,
    ExperienceConfig,
    Filters,
    FTSearch,
    Profile,
    Settings,
    Skills,
    SkillWeight,
)
from job_match.domain.models import ContractType, Eligibility, Job, WorkplaceType
from job_match.persistence.db import Database
from job_match.persistence.repositories import JobRepository
from job_match.pipelines.jobs import run_jobs

MIGRATIONS = Path(__file__).parent.parent.parent.parent / "src" / "job_match" / "migrations"
# Relative to the real clock: run_jobs measures the dedup window from datetime.now(UTC), so a fixed
# date would fall out of the 30-day window and silently disable the cross-source dedup tests.
_NOW = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _profile(experience_years: float = 3.0) -> Profile:
    return Profile(
        candidate=Candidate(experience_years=experience_years),
        skills=Skills(
            preferred=[SkillWeight(name="kubernetes", weight=25)],
            negative=[],
        ),
        filters=Filters(contract_types=[ContractType.CDI], locations=[]),
        ft_search=FTSearch(rome_codes=[], keywords=["devops"], departments=[]),
    )


def _settings() -> Settings:
    return Settings(
        strong_threshold=70,
        base_score=50,
        title_bonus=0,
        dedup_window_days=30,
        fuzzy_title_threshold=0.85,
        fuzzy_desc_threshold=0.80,
    )


def _job(source_job_id: str, **overrides) -> Job:
    defaults = dict(
        source="france_travail",
        source_job_id=source_job_id,
        title="DevOps Engineer",
        company="Acme Corp",
        location="Paris",
        workplace_type=WorkplaceType.HYBRID,
        contract_type=ContractType.CDI,
        description="We need a DevOps engineer with Kubernetes skills.",
        url=f"https://example.com/jobs/{source_job_id}",
        collected_at=_NOW,
    )
    return Job(**{**defaults, **overrides})


class FakeSource:
    """A fake JobSource for testing — raw items are pre-built Job objects."""

    name = "france_travail"

    def __init__(self, jobs: list[Job]) -> None:
        self._jobs = jobs

    def fetch(self, since):
        return iter(self._jobs)

    def to_job(self, raw: Job) -> Job:
        return raw


class BrokenSource(FakeSource):
    """First item always raises in to_job."""

    def to_job(self, raw: Job) -> Job:
        if raw == self._jobs[0]:
            raise ValueError("malformed item")
        return raw


@pytest.fixture
def db():
    with Database(migrations_dir=MIGRATIONS) as d:
        yield d


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_eligible_job_is_stored_and_counted(db):
    job = _job("FT-001")
    summary = run_jobs(FakeSource([job]), _profile(), _settings(), db, aliases={})
    assert summary.fetched == 1
    assert summary.eligible == 1
    assert summary.duplicates == 0
    assert not summary.rejected_by_reason


def test_strong_job_counted(db):
    job = _job("FT-001")  # description contains "kubernetes" → score 75 ≥ 70
    summary = run_jobs(FakeSource([job]), _profile(), _settings(), db, aliases={})
    assert summary.strong == 1


def test_not_strong_job_counted_eligible_not_strong(db):
    job = _job("FT-001", description="Looking for a cloud engineer. No specific stack.")
    summary = run_jobs(FakeSource([job]), _profile(), _settings(), db, aliases={})
    assert summary.eligible == 1
    assert summary.strong == 0


def test_rejected_by_experience(db):
    # "5 ans" in description → min_years=5 > candidate's 3
    job = _job("FT-001", description="Poste DevOps. Minimum 5 ans d'expérience requis.")
    summary = run_jobs(FakeSource([job]), _profile(experience_years=3.0), _settings(), db, {})
    assert summary.eligible == 0
    assert summary.rejected_by_reason.get("EXPERIENCE", 0) == 1


def test_rejected_by_contract(db):
    job = _job("FT-001", contract_type=ContractType.CDD)  # profile filters CDI only
    summary = run_jobs(FakeSource([job]), _profile(), _settings(), db, {})
    assert summary.rejected_by_reason.get("CONTRACT", 0) == 1


def test_duplicate_exact_fingerprint_counted(db):
    j1 = _job("FT-001")
    j2 = _job("FT-002")  # same content, different source_job_id → same fingerprint
    # Both share the same company/title/location/contract/description
    summary = run_jobs(FakeSource([j1, j2]), _profile(), _settings(), db, {})
    assert summary.fetched == 2
    assert summary.eligible == 1
    assert summary.duplicates == 1


def test_duplicate_link_stored(db):
    j1 = _job("FT-001")
    j2 = _job("FT-002")
    run_jobs(FakeSource([j1, j2]), _profile(), _settings(), db, {})
    # Exactly one row in job_duplicates
    count = db.conn.execute("SELECT COUNT(*) FROM job_duplicates").fetchone()[0]
    assert count == 1
    row = db.conn.execute("SELECT reason, similarity FROM job_duplicates").fetchone()
    assert row["reason"] == "exact_fingerprint"
    assert row["similarity"] == 1.0


def test_dry_run_writes_nothing(db):
    job = _job("FT-001")
    summary = run_jobs(FakeSource([job]), _profile(), _settings(), db, {}, dry_run=True)
    assert summary.eligible == 1
    assert job_repo_count(db) == 0


def test_dry_run_still_counts_correctly(db):
    j1 = _job("FT-001")
    j2 = _job("FT-002", description="Minimum 5 ans d'expérience DevOps.")
    summary = run_jobs(
        FakeSource([j1, j2]), _profile(experience_years=3.0), _settings(), db, {},
        dry_run=True,
    )
    assert summary.fetched == 2
    assert summary.eligible == 1
    assert summary.rejected_by_reason.get("EXPERIENCE", 0) == 1


def test_no_global_cap_every_fetched_item_is_processed(db):
    """The pipeline never caps: a global cap starved every query after the first.

    Volume is capped by the source, per (keyword, department) query.
    """
    jobs = [_job(f"FT-{i:03}", url=f"https://example.com/jobs/{i}") for i in range(10)]
    summary = run_jobs(FakeSource(jobs), _profile(), _settings(), db, {})
    assert summary.fetched == 10


def test_to_job_error_counted_as_error(db):
    jobs = [_job("FT-001"), _job("FT-002", url="https://example.com/jobs/FT-002")]
    source = BrokenSource(jobs)
    summary = run_jobs(source, _profile(), _settings(), db, {})
    assert summary.errors == 1
    assert summary.fetched == 1  # only the second item succeeds


def test_run_summary_pipeline_field(db):
    summary = run_jobs(FakeSource([]), _profile(), _settings(), db, {})
    assert summary.pipeline == "jobs"


def test_aliases_expand_in_scoring(db):
    # "k8s" in description should match "kubernetes" via aliases
    job = _job("FT-001", description="We need a DevOps engineer with k8s skills.")
    aliases = {"kubernetes": ["k8s", "kube"]}
    summary = run_jobs(FakeSource([job]), _profile(), _settings(), db, aliases)
    assert summary.strong == 1  # k8s → kubernetes +25 → score 75 ≥ 70


def test_summary_invariant_rejected_unique_count(db):
    """rejected_jobs + eligible + duplicates == fetched (errors are excluded from fetched)."""
    j1 = _job("FT-001")
    j2 = _job("FT-002")   # same content as j1 → duplicate
    j3 = _job("FT-003", description="Minimum 5 ans d'expérience DevOps.")  # EXPERIENCE
    j4 = _job("FT-004", contract_type=ContractType.CDD)                    # CONTRACT
    j5 = _job("FT-005", description="Minimum 5 ans.", contract_type=ContractType.CDD)  # BOTH
    # BrokenSource raises on the first item (FT-000) → error, not counted in fetched
    source = BrokenSource([_job("FT-000"), j1, j2, j3, j4, j5])
    summary = run_jobs(source, _profile(experience_years=3.0), _settings(), db, {})

    # Core invariant
    assert summary.rejected_jobs + summary.eligible + summary.duplicates == summary.fetched

    # Exact counts
    assert summary.errors == 1         # FT-000 → to_job error
    assert summary.fetched == 5        # j1..j5 all converted successfully
    assert summary.rejected_jobs == 3  # j3, j4, j5 — unique jobs rejected
    assert summary.eligible == 1       # j1
    assert summary.duplicates == 1     # j2

    # j5 is rejected for two reasons → sum_by_reason > rejected_jobs
    assert summary.rejected_by_reason["EXPERIENCE"] == 2   # j3, j5
    assert summary.rejected_by_reason["CONTRACT"] == 2     # j4, j5
    total_by_reason = sum(summary.rejected_by_reason.values())
    assert total_by_reason > summary.rejected_jobs  # 4 > 3


def job_repo_count(db: Database) -> int:
    return db.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


# ---------------------------------------------------------------------------
# observability: runs table + per-query aggregates
# ---------------------------------------------------------------------------

class StatSource(FakeSource):
    """A fake source that exposes per-query stats, like the real adapter."""

    def __init__(self, jobs, stats) -> None:
        super().__init__(jobs)
        self.query_stats = tuple(stats)
        self.api_calls_count = len(self.query_stats)


def test_summary_aggregates_fetched_per_department_and_keyword(db):
    jobs = [_job(f"FT-{i:03}", url=f"https://example.com/jobs/{i}") for i in range(3)]
    stats = [
        QueryStat("devops", "75", 2, 40),
        QueryStat("devops", "92", 1, 1),
        QueryStat("sre", "75", 0, 0),
    ]
    summary = run_jobs(StatSource(jobs, stats), _profile(), _settings(), db, {})

    assert summary.queries == 3
    assert summary.by_area == {"75": 2, "92": 1}
    assert summary.by_keyword == {"devops": 3, "sre": 0}


def test_run_is_recorded_in_the_runs_table(db):
    stats = [QueryStat("devops", "75", 1, 1)]
    run_jobs(StatSource([_job("FT-001")], stats), _profile(), _settings(), db, {})

    rows = db.conn.execute(
        "SELECT pipeline, started_at, finished_at, summary_json FROM runs"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["pipeline"] == "jobs"
    assert rows[0]["started_at"] and rows[0]["finished_at"]

    payload = json.loads(rows[0]["summary_json"])
    assert payload["fetched"] == 1
    assert payload["eligible"] == 1
    assert payload["queries"] == 1
    assert payload["by_area"] == {"75": 1}
    assert payload["by_keyword"] == {"devops": 1}


def test_dry_run_records_no_run(db):
    run_jobs(FakeSource([_job("FT-001")]), _profile(), _settings(), db, {}, dry_run=True)
    assert db.conn.execute("SELECT COUNT(*) AS n FROM runs").fetchone()["n"] == 0


# ---------------------------------------------------------------------------
# Multi-source runs
# ---------------------------------------------------------------------------

class NamedSource(FakeSource):
    """A fake source with its own name and call count."""

    def __init__(self, name: str, jobs: list[Job], calls: int = 0) -> None:
        super().__init__(jobs)
        self.name = name
        self.api_calls_count = calls


def _ft_and_jooble_same_job() -> tuple[Job, Job]:
    """The same offer as the two sources report it.

    Different ids, different location format, and Jooble has no contract type — which is
    exactly why the dedup block keys on the company alone.
    """
    description = (
        "Nous recherchons un ingenieur DevOps pour industrialiser nos deploiements "
        "Kubernetes et Terraform au sein d'une equipe de huit personnes."
    )
    ft = _job(
        "FT-77",
        title="Ingénieur DevOps",
        company="Acme Corp",
        location="92 - Nanterre",
        contract_type=ContractType.CDI,
        description=description,
        url="https://candidat.francetravail.fr/offres/FT-77",
    )
    jooble = _job(
        "JB-9001",
        source="jooble",
        title="Ingenieur DevOps",
        company="Acme Corp",
        location="Nanterre",
        contract_type=ContractType.UNKNOWN,
        description=description,
        url="https://jooble.org/jdp/9001",
    )
    return ft, jooble


def test_the_same_job_on_two_sources_becomes_canonical_plus_duplicate(db):
    ft, jooble = _ft_and_jooble_same_job()

    summary = run_jobs(
        [NamedSource("france_travail", [ft]), NamedSource("jooble", [jooble])],
        _profile(), _settings(), db, {},
    )

    assert summary.fetched == 2
    assert summary.eligible == 1    # scored once
    assert summary.duplicates == 1  # the second copy is linked, not scored

    links = db.conn.execute(
        "SELECT canonical_job_id, duplicate_job_id, reason FROM job_duplicates"
    ).fetchall()
    assert len(links) == 1

    canonical = db.conn.execute(
        "SELECT source_id, source_job_id FROM jobs WHERE id = ?", (links[0]["canonical_job_id"],)
    ).fetchone()
    duplicate = db.conn.execute(
        "SELECT source_id, source_job_id FROM jobs WHERE id = ?", (links[0]["duplicate_job_id"],)
    ).fetchone()

    # Read first wins the canonical slot; neither row is deleted.
    assert canonical["source_id"] == "france_travail"
    assert duplicate["source_id"] == "jooble"
    assert db.conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == 2


def test_cross_source_duplicate_is_only_linked_in_one_direction(db):
    """Reversing the source order reverses which row is canonical — nothing is lost."""
    ft, jooble = _ft_and_jooble_same_job()

    run_jobs(
        [NamedSource("jooble", [jooble]), NamedSource("france_travail", [ft])],
        _profile(), _settings(), db, {},
    )

    row = db.conn.execute(
        "SELECT j.source_id AS canonical, d.source_id AS duplicate"
        " FROM job_duplicates l"
        " JOIN jobs j ON j.id = l.canonical_job_id"
        " JOIN jobs d ON d.id = l.duplicate_job_id"
    ).fetchone()
    assert row["canonical"] == "jooble"
    assert row["duplicate"] == "france_travail"


def test_distinct_jobs_from_two_sources_are_both_kept(db):
    a = _job("FT-1", company="Acme Corp", title="Ingénieur DevOps")
    b = _job(
        "JB-1",
        source="jooble",
        company="Globex",
        title="Administrateur Systèmes Linux",
        description="Administration Linux, supervision et scripts Python.",
        url="https://jooble.org/jdp/1",
    )
    summary = run_jobs(
        [NamedSource("france_travail", [a]), NamedSource("jooble", [b])],
        _profile(), _settings(), db, {},
    )
    assert summary.eligible == 2
    assert summary.duplicates == 0


def test_by_source_reports_fetched_eligible_duplicates_and_calls(db):
    ft, jooble = _ft_and_jooble_same_job()
    other = _job("FT-2", company="Globex", url="https://example.com/jobs/2")

    summary = run_jobs(
        [
            NamedSource("france_travail", [ft, other], calls=98),
            NamedSource("jooble", [jooble], calls=7),
        ],
        _profile(), _settings(), db, {},
    )

    # checked / closed / suspended: the closure check's counters (ADR 0027), none here.
    closure = {"checked": 0, "closed": 0, "suspended": 0}
    assert summary.by_source == {
        "france_travail": {"fetched": 2, "eligible": 2, "duplicates": 0, "calls": 98, **closure},
        "jooble": {"fetched": 1, "eligible": 0, "duplicates": 1, "calls": 7, **closure},
    }
    assert summary.api_calls == 105  # summed across sources


def test_a_failing_source_does_not_stop_the_others(db):
    class DeadSource(NamedSource):
        def fetch(self, since):
            raise RuntimeError("API down")

    summary = run_jobs(
        [DeadSource("jooble", []), NamedSource("france_travail", [_job("FT-1")])],
        _profile(), _settings(), db, {},
    )

    assert summary.errors == 1
    assert summary.eligible == 1
    assert summary.by_source["france_travail"]["fetched"] == 1
    assert summary.by_source["jooble"]["fetched"] == 0


def test_a_source_failing_halfway_keeps_what_it_already_returned(db):
    """A query that raises after the first ones answered (a timeout on the third keyword)
    used to throw the whole day's fetch away: `list(source.fetch())` inside the `try`."""
    class HalfwaySource(NamedSource):
        def fetch(self, since):
            yield from self._jobs
            raise RuntimeError("third keyword timed out")

    summary = run_jobs(
        HalfwaySource("france_travail", [_job("FT-1"), _job("FT-2", title="SRE")]),
        _profile(), _settings(), db, {},
    )

    assert summary.errors == 1  # the failure is still counted
    assert summary.fetched == 2
    assert summary.by_source["france_travail"]["fetched"] == 2
    assert {j.source_job_id for j in JobRepository(db.conn).list_all()} == {"FT-1", "FT-2"}


def test_query_stats_are_merged_across_sources(db):
    ft = StatSource([_job("FT-1")], [QueryStat("devops", "75", 1, 10, "france_travail")])
    ft.name = "france_travail"
    jb = StatSource(
        [_job("JB-1", source="jooble", company="Globex", url="https://jooble.org/1")],
        [QueryStat("devops", "Île-de-France", 1, 50, "jooble")],
    )
    jb.name = "jooble"

    summary = run_jobs([ft, jb], _profile(), _settings(), db, {})

    assert summary.queries == 2
    assert summary.by_area == {"75": 1, "Île-de-France": 1}
    assert summary.by_keyword == {"devops": 2}


def test_a_single_source_still_works_unwrapped(db):
    """The common case stays a bare source, not a one-item list."""
    summary = run_jobs(FakeSource([_job("FT-1")]), _profile(), _settings(), db, {})
    assert summary.eligible == 1


# ---------------------------------------------------------------------------
# by_department: where the offers are, not where we searched
# ---------------------------------------------------------------------------

def test_by_department_counts_offers_by_their_own_location(db):
    jobs = [
        _job("FT-1", location="92 - Nanterre"),
        _job("FT-2", location="92 - Courbevoie", url="https://example.com/jobs/2"),
        _job("FT-3", location="31 - Toulouse", url="https://example.com/jobs/3"),
        _job("FT-4", location="Lyon", url="https://example.com/jobs/4"),
    ]
    summary = run_jobs(FakeSource(jobs), _profile(), _settings(), db, {}, dry_run=True)

    assert summary.by_department == {"92": 2, "31": 1, "69": 1}


def test_by_department_marks_unresolvable_locations(db):
    """A region, a country or a town nobody listed has no single department."""
    jobs = [
        _job("FT-1", location="Bretagne"),
        _job("FT-2", location="France", url="https://example.com/jobs/2"),
        _job("FT-3", location="", url="https://example.com/jobs/3"),
        _job("FT-4", location="75 - Paris", url="https://example.com/jobs/4"),
    ]
    summary = run_jobs(FakeSource(jobs), _profile(), _settings(), db, {}, dry_run=True)

    assert summary.by_department == {"?": 3, "75": 1}


def test_by_department_counts_rejected_offers_too(db):
    """It answers "where are the offers", not "where are the matches"."""
    jobs = [
        _job("FT-1", location="92 - Nanterre", contract_type=ContractType.ALTERNANCE),
        _job("FT-2", location="99 - BELGIQUE", url="https://example.com/jobs/2"),
    ]
    summary = run_jobs(FakeSource(jobs), _profile(), _settings(), db, {}, dry_run=True)

    assert summary.eligible == 0
    assert summary.by_department == {"92": 1, "99": 1}


# ---------------------------------------------------------------------------
# Experience stretch tier
# ---------------------------------------------------------------------------

def _stretch_settings(years: float = 1) -> Settings:
    s = _settings()
    s.experience = ExperienceConfig(stretch_years=years)
    return s


class _Src:
    name = "france_travail"

    def __init__(self, jobs: list[Job]) -> None:
        self._jobs = jobs

    def fetch(self, since):
        return iter(self._jobs)

    def to_job(self, raw: Job) -> Job:
        return raw


def test_a_stretch_job_is_stored_as_stretch_and_counted_apart():
    """Candidate has 3 years; the job asks 4 (in the band) and scores like any eligible job."""
    jobs = [
        _job("FT-STRETCH", company="Acme", title="DevOps Engineer",
             description="Kubernetes. 4 ans d'expérience minimum."),
        _job("FT-OK", company="Beta", title="SRE",
             description="Kubernetes. 2 ans d'expérience."),
        _job("FT-NO", company="Gamma", title="Platform Engineer",
             description="Kubernetes. 5 ans d'expérience minimum."),
    ]
    with Database(migrations_dir=MIGRATIONS) as db:
        summary = run_jobs(_Src(jobs), _profile(3.0), _stretch_settings(1), db, {})
        rows = {
            r["source_job_id"]: (r["eligibility"], r["score"], r["rejection_reason"])
            for r in db.conn.execute(
                "SELECT source_job_id, eligibility, score, rejection_reason FROM jobs"
            )
        }

    assert summary.stretch == 1
    assert summary.eligible == 1
    assert summary.strong == 1  # FT-OK only: a stretch job is never strong
    assert summary.rejected_by_reason == {"EXPERIENCE": 1}
    assert rows["FT-STRETCH"][0] == str(Eligibility.STRETCH)
    assert rows["FT-STRETCH"][1] == rows["FT-OK"][1]  # same scorer, same text
    assert rows["FT-STRETCH"][2] is None
    assert rows["FT-NO"][0] == "REJECTED"


def test_the_stretch_tier_is_off_by_default():
    jobs = [_job("FT-STRETCH", description="Kubernetes. 4 ans d'expérience minimum.")]
    with Database(migrations_dir=MIGRATIONS) as db:
        summary = run_jobs(_Src(jobs), _profile(3.0), _settings(), db, {})
    assert summary.stretch == 0
    assert summary.rejected_by_reason == {"EXPERIENCE": 1}


def test_a_stretch_job_carries_its_note_in_the_breakdown():
    jobs = [_job("FT-STRETCH", description="Kubernetes. 4 ans d'expérience minimum.")]
    with Database(migrations_dir=MIGRATIONS) as db:
        run_jobs(_Src(jobs), _profile(3.0), _stretch_settings(1), db, {})
        raw = db.conn.execute("SELECT scoring_breakdown FROM jobs").fetchone()[0]
    assert "stretch: requires 4y, you have 3" in json.loads(raw)["explanations"]


# ---------------------------------------------------------------------------
# M20: closure check inside the run
# ---------------------------------------------------------------------------

class CheckingFakeSource(FakeSource):
    """A fake with `check_offer`: the ids in `closed_ids` are gone, the rest are open."""

    def __init__(self, jobs, *, closed_ids=()):
        super().__init__(jobs)
        self.closed_ids = set(closed_ids)
        self.checks = 0
        self.fetch_calls = 1

    @property
    def api_calls_count(self):
        return self.fetch_calls + self.checks

    def check_offer(self, source_job_id):
        from job_match.adapters.jobs.base import OfferStatus

        self.checks += 1
        return OfferStatus.CLOSED if source_job_id in self.closed_ids else OfferStatus.OPEN


def _lifecycle(db, sid):
    row = db.conn.execute(
        "SELECT closed_at, last_checked_at FROM jobs WHERE source_job_id = ?", (sid,)
    ).fetchone()
    return row["closed_at"], row["last_checked_at"]


def test_a_job_the_search_returned_is_open_without_a_check(db):
    """Re-collected rows are marked open (and reopened if ever closed), no call spent."""
    source = CheckingFakeSource([_job("FT-001")])
    run_jobs(source, _profile(), _settings(), db, aliases={})
    closed_at, checked_at = _lifecycle(db, "FT-001")
    assert closed_at is None and checked_at is not None
    assert source.checks == 0

    repo = JobRepository(db.conn)
    repo.mark_closed([repo.list_all()[0].id], datetime(2026, 10, 1, tzinfo=UTC))
    run_jobs(CheckingFakeSource([_job("FT-001")]), _profile(), _settings(), db, aliases={})
    assert _lifecycle(db, "FT-001")[0] is None


def test_stored_jobs_not_in_the_search_are_checked_and_closed_ones_hidden(db):
    # three employers, or dedup would fold them into one canonical row
    run_jobs(FakeSource([_job("OLD-1", company="Alpha"), _job("OLD-2", company="Beta")]),
             _profile(), _settings(), db, {})
    db.conn.execute("UPDATE jobs SET last_checked_at = NULL")
    db.conn.commit()

    source = CheckingFakeSource([_job("NEW-1", company="Gamma")], closed_ids={"OLD-2"})
    summary = run_jobs(source, _profile(), _settings(), db, aliases={})

    assert summary.checked == 2 and summary.closed == 1
    assert summary.api_calls == 3  # 1 search + 2 checks
    assert summary.by_source["france_travail"]["calls"] == 3
    assert _lifecycle(db, "OLD-2")[0] is not None
    assert _lifecycle(db, "OLD-1")[0] is None
    visible = {j.source_job_id for j in JobRepository(db.conn).list_unnotified()}
    assert visible == {"OLD-1", "NEW-1"}

    row = db.conn.execute("SELECT summary_json FROM runs ORDER BY id DESC").fetchone()
    stored = json.loads(row["summary_json"])
    assert stored["checked"] == 2 and stored["closed"] == 1


def test_a_source_without_check_offer_reports_zero_checks(db):
    run_jobs(FakeSource([_job("OLD-1")]), _profile(), _settings(), db, {})
    summary = run_jobs(FakeSource([_job("NEW-1")]), _profile(), _settings(), db, {})
    assert summary.checked == 0 and summary.closed == 0


def test_dry_run_never_writes_lifecycle_columns(db):
    run_jobs(FakeSource([_job("OLD-1")]), _profile(), _settings(), db, {})
    db.conn.execute("UPDATE jobs SET last_checked_at = NULL")
    db.conn.commit()
    source = CheckingFakeSource([], closed_ids={"OLD-1"})
    summary = run_jobs(source, _profile(), _settings(), db, aliases={}, dry_run=True)
    assert summary.checked == 1 and summary.closed == 1
    assert _lifecycle(db, "OLD-1") == (None, None)


# ---------------------------------------------------------------------------
# Raw payloads
# ---------------------------------------------------------------------------

_SECRET = "PAYLOAD-MARKER-7f3a"


class DictSource(FakeSource):
    """Raw items are dicts, as a real adapter returns them."""

    def __init__(self, raws: list[dict]) -> None:
        self._jobs = raws

    def to_job(self, raw: dict) -> Job:
        return _job(raw["id"], description=f"DevOps Kubernetes. {raw['note']}")


def _raw_rows(db) -> list[tuple[str, str]]:
    return list(db.conn.execute(
        "SELECT source_item_id, payload_json FROM raw_payloads ORDER BY id"
    ))


def test_raw_payloads_are_stored_once_per_unchanged_offer(db):
    raws = [{"id": "R1", "note": "a"}, {"id": "R2", "note": "b"}]
    first = run_jobs(DictSource(raws), _profile(), _settings(), db, {})
    assert first.raw_stored == 2
    rows = _raw_rows(db)
    assert [r[0] for r in rows] == ["R1", "R2"]
    assert json.loads(rows[0][1]) == {"id": "R1", "note": "a"}

    second = run_jobs(DictSource(raws), _profile(), _settings(), db, {})
    assert second.raw_stored == 0
    assert len(_raw_rows(db)) == 2


def test_a_changed_raw_payload_is_stored_again(db):
    run_jobs(DictSource([{"id": "R1", "note": "a"}]), _profile(), _settings(), db, {})
    summary = run_jobs(DictSource([{"id": "R1", "note": "z"}]), _profile(), _settings(), db, {})
    assert summary.raw_stored == 1
    assert len(_raw_rows(db)) == 2


def test_dry_run_stores_no_raw_payload(db):
    summary = run_jobs(
        DictSource([{"id": "R1", "note": "a"}]), _profile(), _settings(), db, {}, dry_run=True
    )
    assert summary.raw_stored == 0
    assert _raw_rows(db) == []


def test_raw_payloads_older_than_retention_are_pruned(db):
    db.conn.execute("INSERT INTO sources(id, kind, name) VALUES ('france_travail', 'job', 'ft')")
    db.conn.execute(
        "INSERT INTO raw_payloads(source_id, source_item_id, fetched_at, payload_json)"
        " VALUES ('france_travail', 'OLD', '2020-01-01T00:00:00+00:00', '{}')"
    )
    summary = run_jobs(DictSource([{"id": "R1", "note": "a"}]), _profile(), _settings(), db, {})
    assert summary.raw_pruned == 1
    assert [r[0] for r in _raw_rows(db)] == ["R1"]


def test_raw_payload_counts_are_in_the_stored_run_summary(db):
    run_jobs(DictSource([{"id": "R1", "note": "a"}]), _profile(), _settings(), db, {})
    stored = json.loads(db.conn.execute("SELECT summary_json FROM runs").fetchone()[0])
    assert stored["raw_stored"] == 1
    assert stored["raw_pruned"] == 0


def test_raw_payload_content_is_never_logged(db, caplog):
    caplog.set_level("DEBUG")
    run_jobs(DictSource([{"id": "R1", "note": "a", "extra": _SECRET}]),
             _profile(), _settings(), db, {})
    assert _SECRET in _raw_rows(db)[0][1]
    assert _SECRET not in caplog.text


def test_adapter_annotations_are_not_stored_and_do_not_count_as_a_change(db):
    # Production: the same offer came back for "devops" and "devsecops"; the adapter's own
    # _jm_query tag made the two copies differ, so every run stored it again.
    raws = [
        {"id": "R1", "note": "a", "_jm_query": "devops"},
        {"id": "R1", "note": "a", "_jm_query": "devsecops"},
    ]
    first = run_jobs(DictSource(raws), _profile(), _settings(), db, {})
    assert first.raw_stored == 1  # counts rows actually written, not attempts
    rows = _raw_rows(db)
    assert len(rows) == 1
    assert "_jm_" not in rows[0][1]

    second = run_jobs(DictSource(list(reversed(raws))), _profile(), _settings(), db, {})
    assert second.raw_stored == 0


def test_board_sources_report_fetched_and_eligible_per_company(db):
    class BoardSource(NamedSource):
        reports_by_company = True

    ats = [
        _job("greenhouse:dataiku:1", source="ats", company="Dataiku",
             url="https://example.com/jobs/d1"),
        _job("greenhouse:dataiku:2", source="ats", company="Dataiku", location="Warsaw",
             title="Senior DevOps", url="https://example.com/jobs/d2",
             description="DevOps with Kubernetes. 8 years of experience required."),
        _job("lever:swile:9", source="ats", company="Swile", title="SRE",
             url="https://example.com/jobs/s9"),
    ]
    summary = run_jobs(
        [NamedSource("france_travail", [_job("FT-1", company="Globex")]),
         BoardSource("ats", ats, calls=2)],
        _profile(), _settings(), db, {},
    )

    assert summary.by_company == {
        "ats": {"Dataiku": {"fetched": 2, "eligible": 1}, "Swile": {"fetched": 1, "eligible": 1}},
    }  # France Travail parses its employers: not broken down
    payload = json.loads(db.conn.execute("SELECT summary_json FROM runs").fetchone()[0])
    assert payload["by_company"] == summary.by_company


# ---------------------------------------------------------------------------
# Source health in the run summary (pipelines/health.py)
# ---------------------------------------------------------------------------

class BoardSource(NamedSource):
    """A fake board source: what `AtsBoardSource` exposes to the pipeline."""

    reports_by_company = True

    def __init__(self, jobs: list[Job], board_health: list[dict]) -> None:
        super().__init__("ats", jobs, calls=len(board_health))
        self.board_health = board_health
        self.listed_by_board = {b["board"]: b["listed"] for b in board_health
                                if b["status"] == "ok"}


def _ats_job(board: str, posting: str, **overrides) -> Job:
    return _job(f"{board}:{posting}", source="ats", url=f"https://example.com/{posting}",
                **overrides)


def test_the_run_summary_carries_the_health_of_each_source_and_board(db):
    boards = [
        {"board": "greenhouse:alpha", "company": "Alpha", "status": "ok", "reason": "",
         "listed": 2, "fetched": 2},
        {"board": "lever:beta", "company": "Beta", "status": "unavailable",
         "reason": "HTTP 503", "listed": 0, "fetched": 0},
    ]
    ats = BoardSource(
        [_ats_job("greenhouse:alpha", "1", company="Alpha"),
         _ats_job("greenhouse:alpha", "2", company="Alpha", title="Lead SRE",
                  description="Kubernetes. 15 ans d'expérience exigés.")],
        boards)
    ft = NamedSource("france_travail", [_job("FT-1"), _job("FT-1")])  # two keywords, one offer

    summary = run_jobs([ft, ats], _profile(), _settings(), db, {})

    health = {(e["source"], e["board"]): e for e in summary.health}
    assert health[("france_travail", None)]["status"] == "ok"
    assert health[("france_travail", None)]["new"] == 1  # counted once, fetched twice
    assert health[("ats", None)]["status"] == "degraded"
    assert health[("ats", None)]["new"] == 2
    alpha = health[("ats", "greenhouse:alpha")]
    assert (alpha["status"], alpha["new"], alpha["eligible"]) == ("ok", 2, 1)
    beta = health[("ats", "lever:beta")]
    assert (beta["status"], beta["reason"], beta["new"]) == ("unavailable", "HTTP 503", 0)
    # A failed board is said by its status; the run's error count is not inflated by it.
    assert summary.errors == 0

    stored = db.conn.execute("SELECT summary_json FROM runs").fetchone()[0]
    assert json.loads(stored)["health"] == summary.health

    # The same offers the next day are no longer new.
    again = run_jobs(
        [NamedSource("france_travail", [_job("FT-1")]),
         BoardSource([_ats_job("greenhouse:alpha", "1", company="Alpha")], boards)],
        _profile(), _settings(), db, {})
    assert {e["new"] for e in again.health} == {0}


def test_a_source_whose_fetch_raises_is_unavailable_and_one_that_stops_halfway_degraded(db):
    class DeadSource(NamedSource):
        def fetch(self, since):
            raise RuntimeError("API down")

    class HalfwaySource(NamedSource):
        def fetch(self, since):
            yield from self._jobs
            raise RuntimeError("third keyword timed out")

    summary = run_jobs(
        [DeadSource("jooble", []), HalfwaySource("france_travail", [_job("FT-1")])],
        _profile(), _settings(), db, {})

    health = {e["source"]: (e["status"], e["fetched"]) for e in summary.health}
    assert health == {"jooble": ("unavailable", 0), "france_travail": ("degraded", 1)}


# ---------------------------------------------------------------------------
# Coverage (ADR 0032): per market, and the boards per market and ATS
# ---------------------------------------------------------------------------

def test_the_run_summary_counts_each_market_and_the_coverage(db):
    class CoveredSource(NamedSource):
        reports_by_company = True
        coverage = {"FR": {"greenhouse": 2}, "BE": {"teamtailor": 1}}

    remote = dict(workplace_type=WorkplaceType.REMOTE, location="London, United Kingdom")
    jobs = [
        _job("greenhouse:a:1", source="ats", company="A"),  # Paris
        _job("teamtailor:b:2", source="ats", company="B", location="Gent, Belgium",
             title="Cloud Engineer", url="https://example.com/jobs/b2"),
        _job("lever:c:3", source="ats", company="C", title="SRE", url="https://example.com/c3",
             description="Fully remote across Europe. Kubernetes.", **remote),
        _job("lever:c:4", source="ats", company="C", title="Platform Engineer",
             url="https://example.com/c4", description="Kubernetes and Terraform.", **remote),
        _job("lever:c:5", source="ats", company="C", title="Site Reliability Engineer",
             url="https://example.com/c5", workplace_type=WorkplaceType.REMOTE,
             location="London, United Kingdom",
             description="Kubernetes. You must have the right to work in the UK."),
    ]
    summary = run_jobs([CoveredSource("ats", jobs)], _profile(), _settings(), db, {})

    assert summary.coverage == {"FR": {"greenhouse": 2}, "BE": {"teamtailor": 1}}
    # No Belgian place in `geography.belgium` here: the Belgian offer is fetched, not kept.
    assert summary.by_market == {
        "FR": {"fetched": 1, "eligible": 1, "to_verify": 0},
        "BE": {"fetched": 1, "eligible": 0, "to_verify": 0},
        "UK_EU": {"fetched": 3, "eligible": 2, "to_verify": 1},
    }
    assert summary.rejected_by_reason.get("REMOTE_UK_ONLY") == 1
    payload = json.loads(db.conn.execute("SELECT summary_json FROM runs").fetchone()[0])
    assert payload["by_market"] == summary.by_market
    assert payload["coverage"] == summary.coverage
