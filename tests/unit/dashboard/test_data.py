"""`build_dashboard_data`: shape, tiers, what is kept out, what is never invented."""
import json
from datetime import UTC, datetime

import pytest

from job_match.config.schema import Settings
from job_match.dashboard.data import (
    RUN_LIMIT,
    build_dashboard_data,
    required_years,
    safe_url,
)
from job_match.persistence.db import Database
from job_match.tracking.constants import JOB_KEY_RE

JOB_KEYS = {
    "id", "key", "group", "section", "title", "company", "department", "location", "contract",
    "source", "ats",
    "score", "required_years", "experience_status", "probably_senior", "collected_at",
    "published_at",
    "posted_at", "age_days", "url", "explanations", "positive", "negative", "missing", "why",
    "description_excerpt", "ai_hash", "apply_form", "closed",
    "market", "remote_check", "remote_evidence",
}
RUN_KEYS = {
    "id", "pipeline", "started_at", "finished_at", "fetched", "normalized",
    "rejected_by_reason", "duplicates", "self_links_dropped", "stale_links_dropped",
    "eligible", "strong", "stretch", "errors", "api_calls", "checked", "closed",
    "suspended", "outages", "by_source", "by_company", "rejected",
    "archived", "archived_today", "by_source", "by_company", "rejected",
    "workday_boards", "workday_blocked", "coverage", "by_market",
}


def _by_id(data, job_id):
    return next(j for j in data["jobs"] if j["id"] == job_id)


def test_top_level_shape_and_thresholds(dashboard_data):
    data, seed = dashboard_data
    assert set(data) == {
        "generated_at", "thresholds", "jobs", "tracked", "leads", "leads_report_top", "runs",
        "health"}
    assert data["thresholds"] == {"strong": 70, "min_score": 60}
    assert data["generated_at"] == seed.now.isoformat()
    json.dumps(data)  # serialisable as-is


def test_jobs_are_canonical_eligible_or_stretch_only(dashboard_data):
    data, seed = dashboard_data
    listed = {j["id"] for j in data["jobs"]}
    assert listed == {seed.strong, seed.eligible, seed.stretch}
    assert seed.duplicate not in listed and seed.rejected not in listed
    # M20: a closed offer and a posting older than jobs.max_age_days are hidden too
    assert seed.closed not in listed and seed.stale not in listed
    # best score first, like the digest
    assert [j["score"] for j in data["jobs"]] == [85, 72, 65]


def test_sections_follow_the_digest_split(dashboard_data):
    data, seed = dashboard_data
    assert _by_id(data, seed.strong)["section"] == "strong"
    assert _by_id(data, seed.eligible)["section"] == "eligible"
    # a stretch job scores above the strong threshold and is still never strong
    assert _by_id(data, seed.stretch)["section"] == "stretch"


def test_job_entry_keys_and_fields(dashboard_data):
    data, seed = dashboard_data
    strong = _by_id(data, seed.strong)
    assert set(strong) == JOB_KEYS
    assert strong["title"] == seed.xss_title  # verbatim: the page escapes, the data does not
    assert strong["department"] == "75"
    assert (strong["market"], strong["remote_check"]) == ("FR", None)
    assert strong["contract"] == "CDI"
    assert strong["url"] == "https://example.test/strong"
    assert strong["explanations"] == ["+15 kubernetes (title)", "+10 terraform"]
    assert strong["positive"] == ["kubernetes", "terraform"]
    assert strong["missing"] == ["aws"]
    assert strong["collected_at"] == seed.now.isoformat()


def test_job_key_is_the_natural_source_key(dashboard_data):
    data, _ = dashboard_data
    keys = [j["key"] for j in data["jobs"]]
    assert len(keys) == len(set(keys))
    for job in data["jobs"]:
        assert JOB_KEY_RE.match(job["key"]), job["key"]
        assert job["key"].split(":", 1)[0] == job["source"]


def test_posted_at_is_the_posting_date_or_the_collection_date_and_age_counts_days(
    dashboard_data,
):
    data, seed = dashboard_data
    strong = _by_id(data, seed.strong)  # no posting date from the source
    assert strong["published_at"] is None
    assert strong["posted_at"] == seed.now.isoformat()
    assert strong["age_days"] == 0


def test_the_age_cutoff_is_the_setting(seed_dashboard):
    from job_match.config.schema import JobsConfig

    with Database() as db:
        seed = seed_dashboard(db)
        data = build_dashboard_data(db, Settings(jobs=JobsConfig(max_age_days=60)), seed.now)
    stale = _by_id(data, seed.stale)
    assert stale["posted_at"] == "2026-09-02T07:00:00+00:00"
    assert stale["age_days"] == 46
    assert seed.closed not in {j["id"] for j in data["jobs"]}  # closed stays hidden


def test_required_years_is_the_stored_number_or_the_stretch_note_or_null(dashboard_data):
    data, seed = dashboard_data
    assert _by_id(data, seed.strong)["required_years"] == 2
    assert _by_id(data, seed.stretch)["required_years"] == 3.0
    assert _by_id(data, seed.eligible)["required_years"] is None
    assert _by_id(data, seed.stretch)["experience_status"] == "UNKNOWN"


def test_unreadable_department_is_null(dashboard_data):
    data, seed = dashboard_data
    assert _by_id(data, seed.eligible)["department"] is None


def test_descriptions_and_search_keywords_never_leave_the_db(dashboard_data):
    data, seed = dashboard_data
    # The triage card's capped excerpt is the one place description text may appear.
    for job in data["jobs"] + data["tracked"]:
        assert len(job.pop("description_excerpt")) <= 600
    blob = json.dumps(data, ensure_ascii=False)
    assert "Secret description" not in blob
    assert seed.secret_keyword not in blob
    assert "by_keyword" not in blob and "queries" not in blob and "search_query" not in blob


def test_javascript_urls_are_dropped(dashboard_data):
    data, seed = dashboard_data
    assert _by_id(data, seed.eligible)["url"] is None


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://a.b/c?d=1", "https://a.b/c?d=1"),
        ("http://a.b", "http://a.b"),
        ("javascript:alert(1)", None),
        ("JAVASCRIPT:alert(1)", None),
        ("data:text/html,hi", None),
        ("ftp://a.b/x", None),
        ("", None),
        (None, None),
        ("https:///nohost", None),
    ],
)
def test_safe_url(url, expected):
    assert safe_url(url) == expected


def test_required_years_without_breakdown_is_none():
    from job_match.domain.models import ContractType, Eligibility, Job, WorkplaceType

    job = Job(
        source="x", source_job_id="1", title="t", company="c", location="l",
        workplace_type=WorkplaceType.UNKNOWN, contract_type=ContractType.UNKNOWN,
        description="", url="", collected_at=datetime(2026, 10, 18, tzinfo=UTC),
        eligibility=Eligibility.STRETCH,
    )
    assert required_years(job) is None


def test_leads_include_notified_ones_with_evidence(dashboard_data):
    data, seed = dashboard_data
    assert len(data["leads"]) == 1
    lead = data["leads"][0]
    assert lead["id"] == seed.lead
    assert lead["company"] == "Acme" and lead["priority"] == "high"
    assert lead["evidence"]["hiring"] == "Acme veut recruter 30 personnes."
    assert lead["amount"] == 1.1e7 and lead["round"] == "series a"
    assert lead["investors"] == ["Shift4Good"]
    assert lead["article_url"] == "https://www.maddyness.com/acme-leve"
    assert lead["open_jobs"] == 1  # the strong Acme job; the duplicate is not counted
    # The « Télécharger le rapport » fields, decided here, only formatted in the page.
    assert lead["rank"] == 1 and lead["excluded"] is None
    assert lead["signal"] == "none"  # default settings: no title family, no tech word
    assert lead["devops_jobs"] == [] and lead["devops_count"] == 0
    assert lead["careers_url"] is None and lead["ats"] is None and lead["sector"] is None


def test_runs_are_the_last_thirty_job_runs_newest_first(dashboard_data):
    data, _ = dashboard_data
    runs = data["runs"]
    assert len(runs) == RUN_LIMIT
    assert {r["pipeline"] for r in runs} <= {"jobs", "jobs_reprocess"}
    assert runs[0]["pipeline"] == "jobs_reprocess"  # 2026-10-18 09:00 is the newest
    starts = [r["started_at"] for r in runs]
    assert starts == sorted(starts, reverse=True)
    assert set(runs[1]) == RUN_KEYS


def test_run_funnel_counts(dashboard_data):
    data, _ = dashboard_data
    run = next(r for r in data["runs"] if r["pipeline"] == "jobs")
    # 100+ fetched = rejected + 5 duplicates + 20 eligible + 3 stretch
    assert run["rejected"] == run["fetched"] - 5 - 20 - 3
    assert run["rejected_by_reason"] == {"EXPERIENCE": 50, "CONTRACT": 30, "NOT_RELEVANT": 10}
    assert run["strong"] == 8 and run["stretch"] == 3
    assert run["by_source"]["france_travail"]["calls"] == 13
    assert run["checked"] == 0 and run["closed"] == 0  # runs recorded before M20


def test_empty_database_gives_empty_lists():
    with Database(path=":memory:") as db:
        data = build_dashboard_data(db, Settings(), datetime(2026, 10, 18, tzinfo=UTC))
    assert data["jobs"] == [] and data["leads"] == [] and data["runs"] == []


def test_raw_payloads_never_reach_the_dashboard(seed_dashboard):
    from job_match.domain.models import RawPayload
    from job_match.persistence.repositories import RawPayloadRepository

    marker = "RAW-PAYLOAD-MARKER-91c2"
    with Database(path=":memory:") as db:
        seed = seed_dashboard(db)
        RawPayloadRepository(db.conn).save(
            RawPayload("france_travail", "X1", seed.now, json.dumps({"secret": marker}))
        )
        data = build_dashboard_data(db, Settings(), seed.now)
    assert marker not in json.dumps(data)


def test_ai_hash_follows_the_title_and_the_description_only():
    from job_match.dashboard.data import ai_hash

    same = ai_hash("Ingénieur DevOps", "Kubernetes.")
    assert len(same) == 64 and same == ai_hash("ingenieur devops", "Kubernetes.")
    assert same != ai_hash("Ingénieur DevOps", "Kubernetes !")
    assert same != ai_hash("SRE", "Kubernetes.")


def test_an_ats_offer_names_its_ats_and_runs_carry_the_per_company_counts(dashboard_data):
    data, seed = dashboard_data
    board = _by_id(data, seed.stretch)
    assert board["source"] == "ats" and board["ats"] == "greenhouse"
    assert _by_id(data, seed.strong)["ats"] is None
    run = next(r for r in data["runs"] if r["pipeline"] == "jobs")
    assert run["by_company"]["ats"]["Gamma"] == {"fetched": 7, "eligible": 2}
    reprocess = next(r for r in data["runs"] if r["pipeline"] == "jobs_reprocess")
    assert reprocess["by_company"] == {}


def test_health_says_what_each_source_did_at_the_latest_collection(dashboard_data):
    """The seed's runs predate `health`: they are read from their counters. The newest
    collection read France Travail as down; a reprocess is newer and is not a collection."""
    data, _seed = dashboard_data
    health = data["health"]
    assert health["runs"] == 30 and health["latest"] == "2026-10-04T07:00:00+00:00"
    ft, ats = health["sources"]
    assert (ft["source"], ft["status"], ft["important"]) == ("france_travail", "unavailable", True)
    assert ft["reason"].startswith("0 offre récupérée")
    assert ft["last_attempt"] == "2026-10-04T07:00:00+00:00"
    assert ft["last_success"] == "2026-10-03T07:00:00+00:00"
    assert (ats["source"], ats["status"]) == ("ats", "ok")
    assert {b["label"]: b["status"] for b in ats["boards"]} == {
        "Alpha": "ok", "Beta": "skipped", "Delta": "blocked"}
    # Nothing private: no search keyword, no query, no offer.
    assert "by_keyword" not in json.dumps(health)


def test_lead_signal_names_the_devops_offer_and_the_careers_page(seed_dashboard):
    from job_match.config.schema import TitleRelevanceConfig
    from job_match.domain.models import ContractType, Eligibility, Job, WorkplaceType
    from job_match.funding.report import Careers
    from job_match.persistence.repositories import JobRepository

    settings = Settings(title_relevance=TitleRelevanceConfig(core=["devops"]))
    careers = {"acme": Careers("https://acme.example.test/jobs", "lever", "Cloud")}
    with Database(path=":memory:") as db:
        seed = seed_dashboard(db)
        JobRepository(db.conn).save(Job(
            source="ats", source_job_id="acme-sre", title="Ingénieur DevOps junior",
            company="Acme", location="Paris", workplace_type=WorkplaceType.HYBRID,
            contract_type=ContractType.CDI, description="fabricated",
            url="https://example.test/acme-sre", collected_at=seed.now,
            company_id=seed.company, eligibility=Eligibility.REJECTED,
            rejection_reason="EXPERIENCE",
        ))
        data = build_dashboard_data(db, settings, seed.now, careers)
    lead = data["leads"][0]
    assert data["leads_report_top"] == 20
    # A rejected offer still says the company hires; the seed's duplicate does not count.
    assert lead["signal"] == "devops" and lead["devops_count"] == 1
    assert lead["devops_jobs"] == [{"title": "Ingénieur DevOps junior",
                                    "url": "https://example.test/acme-sre"}]
    assert (lead["careers_url"], lead["ats"], lead["sector"]) == (
        "https://acme.example.test/jobs", "lever", "Cloud")
