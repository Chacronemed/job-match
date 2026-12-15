"""Shared fixtures for tests/unit.

`seed_dashboard` populates a database the way the dashboard tests need it: three tiers, a
duplicate, a rejected job, one notified lead and a few runs. Titles carry markup on purpose,
because in production they come from external sources, and a private keyword is planted in
every place the generator must never read from.
"""
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from job_match.domain.models import (
    Article,
    Company,
    ContractType,
    Eligibility,
    ExperienceRequirement,
    ExperienceStatus,
    FundingEvent,
    Job,
    Lead,
    RunSummary,
    ScoringBreakdown,
    WorkplaceType,
)
from job_match.normalization.company import normalize_company
from job_match.persistence.db import Database
from job_match.persistence.repositories import (
    ArticleRepository,
    CompanyRepository,
    FundingEventRepository,
    JobDuplicateRepository,
    JobRepository,
    LeadRepository,
    RunRepository,
)

_BROWSER_DIR = Path(__file__).parent / "browser"


class _NoBackoff:
    """`time` as `adapters/http.py` sees it in tests: `sleep` returns at once."""

    @staticmethod
    def sleep(_seconds: float) -> None:
        return None


@pytest.fixture(autouse=True)
def _no_http_backoff(monkeypatch):
    """The shared HTTP client waits 1, 2 then 4 s between the retries of a timeout, a dropped
    connection, a 429 or a 5xx. No test needs the wait itself: only the client module's own
    `time` is replaced, the real `time.sleep` is untouched everywhere else. A test that
    counts the waits still patches `job_match.adapters.http.time.sleep` (it lands here)."""
    from job_match.adapters import http

    monkeypatch.setattr(http, "time", _NoBackoff())


def pytest_collection_modifyitems(items):
    """Mark every test under tests/unit/browser/ `browser` (ci.yml runs them in their own job)."""
    for item in items:
        if _BROWSER_DIR in item.path.parents:
            item.add_marker(pytest.mark.browser)


_NOW = datetime(2026, 10, 18, 7, 0, 0, tzinfo=UTC)
_XSS_TITLE = '</script><script>alert(1)</script><img src=x onerror=alert(2)> <!-- x -->'
_SECRET_KEYWORD = "my private search keyword"


@dataclass(frozen=True)
class DashboardSeed:
    """What `seed_dashboard` wrote: the ids to assert on and the constants it used."""

    now: datetime
    xss_title: str
    secret_keyword: str
    strong: int
    eligible: int
    stretch: int
    duplicate: int
    rejected: int
    closed: int   # eligible, but the source said it is gone (M20)
    stale: int    # eligible, posted 46 days ago: hidden by jobs.max_age_days (M20)
    lead: int
    company: int


def _breakdown(score, explanations=(), positive=(), negative=(), missing=()):
    return ScoringBreakdown(
        eligible=True,
        experience=ExperienceStatus.ELIGIBLE,
        score=score,
        positive_matches=tuple(positive),
        negative_matches=tuple(negative),
        missing_preferences=tuple(missing),
        explanations=tuple(explanations),
    )


def _job(sid, title, company_name, *, score, eligibility, location="75 - Paris",
         experience=None, breakdown=None, url=None, collected_at=_NOW, rejection_reason=None,
         company_id=None, published_at=None, source="france_travail"):
    return Job(
        source=source,
        source_job_id=sid,
        title=title,
        company=company_name,
        location=location,
        workplace_type=WorkplaceType.HYBRID,
        contract_type=ContractType.CDI,
        description="Kubernetes, Terraform. Secret description text that must never leave the DB.",
        url=url if url is not None else f"https://example.test/{sid}",
        collected_at=collected_at,
        published_at=published_at,
        company_id=company_id,
        eligibility=eligibility,
        rejection_reason=rejection_reason,
        experience=experience,
        score=score,
        scoring_breakdown=breakdown,
        search_query=_SECRET_KEYWORD,
    )


def _seed(db: Database) -> DashboardSeed:
    conn = db.conn
    jobs = JobRepository(conn)
    acme = CompanyRepository(conn).upsert(
        Company(name="Acme", normalized_name=normalize_company("Acme"))
    )

    strong = jobs.save(_job(
        "strong", _XSS_TITLE, "Acme", score=85, eligibility=Eligibility.ELIGIBLE,
        company_id=acme.id,
        experience=ExperienceRequirement(ExperienceStatus.ELIGIBLE, 2, None, "2 ans"),
        breakdown=_breakdown(85, ["+15 kubernetes (title)", "+10 terraform"],
                             positive=["kubernetes", "terraform"], missing=["aws"]),
    ))
    eligible = jobs.save(_job(
        "eligible", "Ingénieur DevOps", "Beta <b>Corp</b>", score=65,
        eligibility=Eligibility.ELIGIBLE, location="Télétravail",
        breakdown=_breakdown(65, ["+15 docker"], positive=["docker"], negative=["php"]),
        url="javascript:alert(1)",
    ))
    stretch = jobs.save(_job(
        "greenhouse:gamma:42", "SRE confirmé", "Gamma", score=72,
        eligibility=Eligibility.STRETCH, location="69 - Lyon", source="ats",
        url="https://example.test/stretch",
        experience=ExperienceRequirement(ExperienceStatus.UNKNOWN, None, None, None),
        breakdown=_breakdown(72, ["stretch: requires 3y, you have 2", "+12 kubernetes"],
                             positive=["kubernetes"]),
    ))
    duplicate = jobs.save(_job(
        "dup", "Ingénieur DevOps (H/F)", "Acme", score=90, eligibility=Eligibility.ELIGIBLE,
    ))
    JobDuplicateRepository(conn).save_link(strong.id, duplicate.id, "exact")
    rejected = jobs.save(_job(
        "rejected", "Senior DevOps", "Delta", score=None, eligibility=Eligibility.REJECTED,
        rejection_reason="EXPERIENCE",
    ))
    closed = jobs.save(_job(
        "closed", "DevOps parti", "Epsilon", score=88, eligibility=Eligibility.ELIGIBLE,
    ))
    jobs.mark_closed([closed.id], _NOW)
    stale = jobs.save(_job(
        "stale", "DevOps d'automne", "Zeta", score=86, eligibility=Eligibility.ELIGIBLE,
        published_at=datetime(2026, 9, 2, 7, 0, 0, tzinfo=UTC),  # 46 days before _NOW
    ))

    article = ArticleRepository(conn).save(Article(
        source="maddyness", url="https://www.maddyness.com/acme-leve",
        title="Acme lève 11 millions", collected_at=_NOW, published_at=_NOW,
    ))
    event = FundingEventRepository(conn).upsert(FundingEvent(
        company_id=acme.id, source="maddyness", article_url=article.url,
        article_id=article.id, collected_at=_NOW, amount=1.1e7, currency="EUR",
        round="series a", date="2026-10-17", investors=("Shift4Good",),
        recruiting_signal="recruter 30 personnes",
        evidence={"amount": "Acme lève 11 millions d'euros.",
                  "hiring": "Acme veut recruter 30 personnes."},
        country="France",
    ))
    lead = LeadRepository(conn).upsert(Lead(
        company_id=acme.id, funding_event_id=event.id, reason="funding 11 M€ series a; hiring",
        created_at=_NOW, priority="high", notified_at=_NOW,
    ))

    runs = RunRepository(conn)
    for i in range(32):
        started = (datetime(2026, 9, 1 + i, 7, 0, tzinfo=UTC) if i < 28
                   else datetime(2026, 10, 1 + i - 28, 7, 0, tzinfo=UTC))
        # The newest jobs run (i == 31) read France Travail as down (ADR 0027): the page
        # shows the banner and the per-source closure counters on that card.
        down = i == 31
        ft = {"fetched": 90 + i, "eligible": 18, "calls": 13}
        if down:
            ft.update({"checked": 0, "closed": 0, "suspended": 12})
        runs.save(
            RunSummary(
                pipeline="jobs", fetched=100 + i, duplicates=5, eligible=20, strong=8,
                stretch=3, errors=1 if i == 0 else 0, api_calls=13,
                rejected_by_reason={"EXPERIENCE": 50, "CONTRACT": 30, "NOT_RELEVANT": 10},
                suspended=12 if down else 0,
                outages=[{"source": "france_travail", "label": "France Travail",
                          "kind": "no_results", "boards": [],
                          "reason": "0 offre récupérée, contre 143 en moyenne sur les 7 "
                                    "derniers runs"}] if down else [],
                by_source={"france_travail": ft,
                           "ats": {"fetched": 10, "eligible": 2, "calls": 2}},
                by_company={"ats": {"Gamma": {"fetched": 7, "eligible": 2},
                                    "Dataiku": {"fetched": 3, "eligible": 0}}},
                workday_boards=[
                    {"board": "workday:alpha.Jobs", "company": "Alpha", "status": "ok",
                     "calls": 9, "listed": 14, "fetched": 4, "due_in": 0},
                    {"board": "workday:beta.Jobs", "company": "Beta", "status": "skipped",
                     "calls": 0, "listed": 0, "fetched": 0, "due_in": 3},
                    {"board": "workday:delta.Jobs", "company": "Delta", "status": "blocked",
                     "calls": 1, "listed": 0, "fetched": 0, "due_in": 0},
                ],
                workday_blocked=1,
                coverage={"FR": {"greenhouse": 2, "workday": 3}, "BE": {"teamtailor": 1}},
                by_market={"FR": {"fetched": 80, "eligible": 18, "to_verify": 0},
                           "BE": {"fetched": 6, "eligible": 1, "to_verify": 0},
                           "UK_EU": {"fetched": 9, "eligible": 1, "to_verify": 1}},
                by_keyword={_SECRET_KEYWORD: 40},
            ),
            started_at=started,
        )
    runs.save(RunSummary(pipeline="funding", fetched=9, articles=9), started_at=_NOW)
    runs.save(
        RunSummary(pipeline="jobs_reprocess", fetched=533, duplicates=2, eligible=85,
                   strong=28, stretch=43, rejected_by_reason={"EXPERIENCE": 197}),
        started_at=datetime(2026, 10, 18, 9, 0, tzinfo=UTC),
    )

    return DashboardSeed(
        now=_NOW, xss_title=_XSS_TITLE, secret_keyword=_SECRET_KEYWORD,
        strong=strong.id, eligible=eligible.id, stretch=stretch.id,
        duplicate=duplicate.id, rejected=rejected.id, closed=closed.id, stale=stale.id,
        lead=lead.id, company=acme.id,
    )


@pytest.fixture
def seed_dashboard():
    """A factory: `seed_dashboard(db)` populates `db` and returns a `DashboardSeed`."""
    return _seed
