"""What the page gets about experience: the years the source declares feed the badge, the
basis says where they came from, and the salary signal is carried as a flag."""
import re
from datetime import datetime
from pathlib import Path

from job_match.dashboard.data import job_entry, why_entry
from job_match.domain.models import (
    ContractType,
    Eligibility,
    ExperienceBasis,
    ExperienceRequirement,
    ExperienceStatus,
    Job,
    RejectionReason,
    ScoringBreakdown,
    WorkplaceType,
)

ASSETS = Path("src/job_match/dashboard/assets")
NOW = datetime(2026, 11, 28)


def _job(detail: dict, exp: ExperienceRequirement, explanations=()) -> Job:
    bd = ScoringBreakdown(
        eligible=True, experience=exp.status, score=60, explanations=tuple(explanations),
        experience_detail=detail,
    )
    return Job(
        source="france_travail", source_job_id="1", title="Ingénieur Cloud", company="Acme",
        location="75 - Paris", workplace_type=WorkplaceType.UNKNOWN,
        contract_type=ContractType.CDI, description="x", url="https://example.test/1",
        collected_at=NOW, eligibility=Eligibility.ELIGIBLE, experience=exp,
        scoring_breakdown=bd, score=60,
    )


def test_declared_months_reach_the_badge_with_their_basis():
    exp = ExperienceRequirement(ExperienceStatus.ELIGIBLE, min_years=0.5, evidence="6 Mois")
    job = _job({"required_years": 0.5, "basis": "declared", "sentence": "6 Mois"}, exp)
    entry = job_entry(job, 80, NOW)
    assert entry["required_years"] == 0.5
    assert entry["probably_senior"] is False
    assert why_entry(job)["experience"]["basis"] == "declared"
    assert why_entry(job)["experience"]["sentence"] == "6 Mois"


def test_the_salary_signal_is_a_flag_on_the_job_and_in_the_panel():
    exp = ExperienceRequirement(ExperienceStatus.NOT_MENTIONED)
    job = _job(
        {"required_years": None, "basis": "not_mentioned", "sentence": None,
         "probably_senior": True, "salary_min": 58000.0},
        exp, ["Probably senior: minimum salary 58000 EUR (-10)"],
    )
    entry = job_entry(job, 80, NOW)
    assert entry["probably_senior"] is True
    assert entry["required_years"] is None
    assert entry["why"]["experience"]["probably_senior"] is True
    assert entry["why"]["experience"]["salary_min"] == 58000.0


def test_a_job_without_a_breakdown_is_not_probably_senior():
    job = Job(
        source="ats", source_job_id="x", title="t", company="c", location="l",
        workplace_type=WorkplaceType.UNKNOWN, contract_type=ContractType.CDI,
        description="", url="", collected_at=NOW,
    )
    assert job_entry(job, 80, NOW)["probably_senior"] is False


def test_the_page_has_words_for_every_basis_and_every_rejection_reason():
    why = (ASSETS / "why.js").read_text(encoding="utf-8")
    block = re.search(r"var BASIS_TEXT = \{(.*?)\};", why, re.S).group(1)
    for basis in ExperienceBasis:
        assert re.search(rf"\b{basis.value}:", block), basis
    runs = (ASSETS / "runs.js").read_text(encoding="utf-8")
    block = re.search(r"var REASON_TEXT = \{(.*?)\};", runs, re.S).group(1)
    for reason in RejectionReason:
        assert re.search(rf"\b{reason.value}:", block), reason


def test_the_page_reads_the_salary_line_the_scorer_writes():
    """score.js and why.js parse the scorer's own explanation line (scoring/native.py)."""
    line = "Probably senior: minimum salary 58000 EUR (-10)"
    for name in ("score.js", "why.js"):
        source = (ASSETS / name).read_text(encoding="utf-8")
        m = re.search(r"\[/(\^Probably senior.*?\$)/", source)
        assert m, name
        assert re.match(m.group(1).replace("\\/", "/"), line), name
