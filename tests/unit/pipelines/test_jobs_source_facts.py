"""The pipeline end to end on made-up France Travail offers: the structured experience and
the ROME code decide at collection, and the replay (`reprocess_jobs`) applies them to the
offers already stored, without touching the ones I kept or applied to."""
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from job_match.adapters.jobs.france_travail import FranceTravailSource
from job_match.config.schema import (
    Candidate,
    EligibilityConfig,
    ExperienceConfig,
    Filters,
    FTSearch,
    Profile,
    RelevanceConfig,
    ScoringConfig,
    Settings,
    Skills,
    SkillWeight,
)
from job_match.domain.models import ContractType, Eligibility, RawPayload
from job_match.persistence.db import Database
from job_match.persistence.repositories import (
    ApplicationRepository,
    JobRepository,
    RawPayloadRepository,
    RunRepository,
)
from job_match.pipelines.jobs import reprocess_jobs, run_jobs

FIXTURE = Path(__file__).parent.parent.parent / "fixtures" / "ft_structured_offers.json"
_NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)


def _raw_offers() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["resultats"]


def _profile() -> Profile:
    return Profile(
        candidate=Candidate(experience_years=2.0),
        skills=Skills(preferred=[
            SkillWeight("kubernetes", 10), SkillWeight("terraform", 10),
            SkillWeight("docker", 5), SkillWeight("ci/cd", 5), SkillWeight("linux", 5),
        ]),
        filters=Filters(contract_types=[ContractType.CDI]),
        ft_search=FTSearch(keywords=["devops"], departments=[]),
        scoring=ScoringConfig(),
    )


def _settings(**kwargs) -> Settings:
    return Settings(
        strong_threshold=70, base_score=50, title_bonus=0,
        relevance=RelevanceConfig(target_title_keywords=["devops", "cloud"]),
        eligibility=EligibilityConfig(rome_codes=kwargs.pop("rome_codes", ["M18"])),
        experience=ExperienceConfig(
            stretch_years=1, senior_salary_min=52000, senior_salary_penalty=-10
        ),
        **kwargs,
    )


def _old_settings() -> Settings:
    """The rules before the fix: no ROME gate, no salary signal."""
    return Settings(
        strong_threshold=70, base_score=50, title_bonus=0,
        relevance=RelevanceConfig(target_title_keywords=["devops", "cloud"]),
        experience=ExperienceConfig(stretch_years=1),
    )


class RawSource:
    """A France Travail source fed from the fixture: the real `to_job`, no network."""

    name = "france_travail"

    def __init__(self, items: list[dict], *, with_facts: bool = True) -> None:
        self._items = items
        self._with_facts = with_facts
        self._adapter = FranceTravailSource(_profile(), requests_per_second=1000.0)

    def fetch(self, since):
        return iter(self._items)

    def to_job(self, raw: dict):
        job = self._adapter.to_job(raw)
        if not self._with_facts:  # an offer collected before the fields existed
            job = replace(job, declared_experience=None, occupation_code=None, salary_min=None)
        return replace(job, collected_at=_NOW, published_at=_NOW)


@pytest.fixture
def db():
    with Database() as d:
        yield d


def _by_id(db) -> dict:
    return {j.source_job_id: j for j in JobRepository(db.conn).list_all()}


def _track(db, *rows: tuple[str, str]) -> None:
    ApplicationRepository(db.conn).replace_all(
        [
            {"job_key": f"france_travail:{sid}", "status": status, "applied_at": None,
             "follow_up_at": None, "note": None, "cv_url": None,
             "updated_at": "2026-11-28T10:00:00+00:00"}
            for sid, status in rows
        ],
        [],
    )


# --- collection -------------------------------------------------------------

def test_collection_applies_the_declared_years_and_the_rome_code(db):
    summary = run_jobs(RawSource(_raw_offers()), _profile(), _settings(), db, {})
    jobs = _by_id(db)

    eight = jobs["TST8ANS"]
    assert eight.eligibility is Eligibility.REJECTED
    assert eight.rejection_reason == "EXPERIENCE"
    assert eight.experience.min_years == 8.0
    assert eight.experience.evidence == "8 An(s)"
    assert eight.declared_experience == "8 An(s)"
    assert eight.occupation_code == "M1805"

    doctor = jobs["TSTMEDECIN"]
    assert doctor.eligibility is Eligibility.REJECTED
    assert "ROME" in doctor.rejection_reason
    assert doctor.occupation_code == "J1102"

    assert summary.rejected_by_reason["ROME"] == 1
    assert summary.rejected_by_reason["EXPERIENCE"] == 1
    assert summary.rejected_by_occupation == {"J1102": 1}
    assert summary.eligible == 2 and summary.protected == 0


def test_collection_shows_the_years_and_the_salary_signal(db):
    run_jobs(RawSource(_raw_offers()), _profile(), _settings(), db, {})
    jobs = _by_id(db)

    months = jobs["TST6MOIS"]
    assert months.eligibility is Eligibility.ELIGIBLE
    assert months.scoring_breakdown.experience_detail["required_years"] == 0.5
    assert months.scoring_breakdown.experience_detail["basis"] == "declared"
    assert months.scoring_breakdown.experience_detail["sentence"] == (
        "6 Mois - sur un poste similaire"
    )
    assert "probably_senior" not in months.scoring_breakdown.experience_detail

    cloud = jobs["TSTSALAIRE"]  # "Débutant accepté", 58 k€ minimum
    assert cloud.eligibility is Eligibility.ELIGIBLE
    assert cloud.salary_min == 58000.0
    assert cloud.scoring_breakdown.experience_detail["probably_senior"] is True
    assert cloud.score == 50 + 10 + 10 - 10  # kubernetes, terraform, the salary penalty
    assert "Probably senior: minimum salary 58000 EUR (-10)" in (
        cloud.scoring_breakdown.explanations
    )


def test_the_run_summary_is_stored_with_the_rome_counts(db):
    run_jobs(RawSource(_raw_offers()), _profile(), _settings(), db, {})
    (run,) = RunRepository(db.conn).list_recent(("jobs",))
    assert run.summary["rejected_by_reason"]["ROME"] == 1
    assert run.summary["rejected_by_occupation"] == {"J1102": 1}
    assert run.summary["protected"] == 0


def test_collection_never_overwrites_an_offer_i_kept(db):
    run_jobs(RawSource(_raw_offers(), with_facts=False), _profile(), _old_settings(), db, {})
    before = _by_id(db)["TST8ANS"]
    assert before.eligibility is Eligibility.ELIGIBLE
    _track(db, ("TST8ANS", "to_apply"))

    summary = run_jobs(RawSource(_raw_offers()), _profile(), _settings(), db, {})

    after = _by_id(db)["TST8ANS"]
    assert after.eligibility is Eligibility.ELIGIBLE
    assert after.score == before.score
    assert after.declared_experience is None  # the row was not touched at all
    assert summary.protected == 1
    assert "EXPERIENCE" not in summary.rejected_by_reason
    assert _by_id(db)["TSTMEDECIN"].eligibility is Eligibility.REJECTED  # not tracked


# --- replay over stored offers ----------------------------------------------

def _store_as_before_the_fix(db) -> None:
    """Offers collected by the old code: no source fields on the row, the raw payload kept."""
    raws = _raw_offers()
    run_jobs(RawSource(raws, with_facts=False), _profile(), _old_settings(), db, {})
    repo = RawPayloadRepository(db.conn)
    for raw in raws:
        repo.save(RawPayload("france_travail", raw["id"], _NOW, json.dumps(raw)))
    db.conn.commit()


def test_before_the_fix_all_four_offers_were_shown(db):
    _store_as_before_the_fix(db)
    jobs = _by_id(db)
    assert {j.eligibility for j in jobs.values()} == {Eligibility.ELIGIBLE}
    assert jobs["TST8ANS"].experience.min_years is None  # « Années non précisées »
    assert jobs["TSTMEDECIN"].score is not None


def test_the_replay_reads_the_fields_back_and_takes_the_offers_out(db):
    _store_as_before_the_fix(db)

    summary = reprocess_jobs(_profile(), _settings(), db, {})

    jobs = _by_id(db)
    assert jobs["TST8ANS"].eligibility is Eligibility.REJECTED
    assert jobs["TST8ANS"].rejection_reason == "EXPERIENCE"
    assert jobs["TST8ANS"].experience.min_years == 8.0
    assert jobs["TST8ANS"].score is None
    assert jobs["TSTMEDECIN"].eligibility is Eligibility.REJECTED
    assert jobs["TSTMEDECIN"].rejection_reason == "ROME"
    assert jobs["TST6MOIS"].eligibility is Eligibility.ELIGIBLE
    assert jobs["TSTSALAIRE"].eligibility is Eligibility.ELIGIBLE
    assert jobs["TSTSALAIRE"].score == 60
    assert jobs["TST6MOIS"].occupation_code == "M1801"

    assert summary.backfilled == 4
    assert summary.newly_rejected == 2
    assert summary.newly_rejected_by_reason == {"EXPERIENCE": 1, "ROME": 1}
    assert summary.rejected_by_occupation == {"J1102": 1}
    assert summary.rome_by_query == {"?": 1}
    assert summary.protected == 0 and summary.protected_jobs == []
    assert summary.eligible == 2


def test_the_replay_counts_an_offer_the_declared_years_let_back_in(db):
    """Declared years win over the text in both directions: "2 An(s)" above "minimum 6 ans"
    is 2 years, so an offer the text alone rejected comes back, and the replay says so."""
    raw = {**_raw_offers()[3], "id": "TSTRETOUR", "experienceLibelle": "2 An(s)",
           "experienceCommentaire": None,
           "description": "Linux, Docker. Minimum 6 ans d'expérience souhaités."}
    run_jobs(RawSource([raw], with_facts=False), _profile(), _old_settings(), db, {})
    assert _by_id(db)["TSTRETOUR"].eligibility is Eligibility.REJECTED
    RawPayloadRepository(db.conn).save(
        RawPayload("france_travail", "TSTRETOUR", _NOW, json.dumps(raw))
    )

    summary = reprocess_jobs(_profile(), _settings(), db, {})

    back = _by_id(db)["TSTRETOUR"]
    assert back.eligibility is Eligibility.ELIGIBLE
    assert back.scoring_breakdown.experience_detail["required_years"] == 2.0
    assert summary.newly_admitted == 1 and summary.newly_rejected == 0


def test_the_replay_is_idempotent(db):
    _store_as_before_the_fix(db)
    reprocess_jobs(_profile(), _settings(), db, {})
    again = reprocess_jobs(_profile(), _settings(), db, {})
    assert again.newly_rejected == 0
    assert again.backfilled == 0
    assert again.rejected_by_reason == {"EXPERIENCE": 1, "ROME": 1}


@pytest.mark.parametrize("status", ["to_apply", "applied", "interview", "rejected"])
def test_the_replay_lists_a_kept_or_applied_offer_and_leaves_it_alone(db, status):
    _store_as_before_the_fix(db)
    before = _by_id(db)["TST8ANS"]
    _track(db, ("TST8ANS", status))

    summary = reprocess_jobs(_profile(), _settings(), db, {})

    after = _by_id(db)["TST8ANS"]
    assert after == before  # not a column changed
    assert summary.protected == 1
    assert summary.protected_jobs == [{
        "key": "france_travail:TST8ANS",
        "title": "DevSecOps / Application Security Engineer",
        "company": "Exemple Sécurité SAS",
        "reasons": ["EXPERIENCE"],
    }]
    assert summary.newly_rejected == 1  # the doctor only
    assert summary.newly_rejected_by_reason == {"ROME": 1}
    assert "EXPERIENCE" not in summary.rejected_by_reason
    assert summary.eligible == 3  # the protected offer still counts as shown


@pytest.mark.parametrize("status", ["ignored", "to_review"])
def test_an_offer_i_only_dismissed_or_never_handled_is_not_protected(db, status):
    _store_as_before_the_fix(db)
    _track(db, ("TST8ANS", status))
    summary = reprocess_jobs(_profile(), _settings(), db, {})
    assert _by_id(db)["TST8ANS"].eligibility is Eligibility.REJECTED
    assert summary.protected == 0


def test_a_tracked_offer_the_rules_still_accept_is_rescored_as_usual(db):
    _store_as_before_the_fix(db)
    _track(db, ("TSTSALAIRE", "to_apply"))
    summary = reprocess_jobs(_profile(), _settings(), db, {})
    cloud = _by_id(db)["TSTSALAIRE"]
    assert cloud.score == 60 and cloud.salary_min == 58000.0
    assert summary.protected == 0


def test_a_dry_run_reports_the_same_numbers_and_writes_nothing(db):
    _store_as_before_the_fix(db)
    _track(db, ("TST8ANS", "applied"))
    before = _by_id(db)

    summary = reprocess_jobs(_profile(), _settings(), db, {}, dry_run=True)

    assert _by_id(db) == before
    assert summary.newly_rejected == 1 and summary.protected == 1
    assert summary.backfilled == 4
    assert RunRepository(db.conn).list_recent(("jobs_reprocess",)) == []


def test_without_a_raw_payload_the_offer_is_judged_on_its_text_as_before(db):
    run_jobs(
        RawSource(_raw_offers(), with_facts=False), _profile(), _old_settings(), db, {}
    )
    db.conn.execute("DELETE FROM raw_payloads")
    db.conn.commit()
    summary = reprocess_jobs(_profile(), _settings(), db, {})
    assert summary.backfilled == 0 and summary.newly_rejected == 0
    assert _by_id(db)["TST8ANS"].eligibility is Eligibility.ELIGIBLE


def test_a_broken_raw_payload_is_skipped_not_fatal(db):
    _store_as_before_the_fix(db)
    db.conn.execute("UPDATE raw_payloads SET payload_json = '{not json'")
    db.conn.commit()
    summary = reprocess_jobs(_profile(), _settings(), db, {})
    assert summary.errors == 0 and summary.backfilled == 0


def test_the_stored_run_keeps_counts_only(db):
    _store_as_before_the_fix(db)
    _track(db, ("TST8ANS", "applied"))
    reprocess_jobs(_profile(), _settings(), db, {})
    (run,) = RunRepository(db.conn).list_recent(("jobs_reprocess",))
    assert run.summary["protected"] == 1
    assert run.summary["newly_rejected"] == 1
    assert run.summary["backfilled"] == 4
    assert "protected_jobs" not in run.summary and "rome_by_query" not in run.summary
    assert "DevSecOps" not in json.dumps(run.summary)
