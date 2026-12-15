"""The remote rule for jobs located in the UK or Europe-wide (ADR 0032).

A UK or Europe-wide job is eligible only fully remote and open to a France-based candidate;
one that requires the UK is rejected as REMOTE_UK_ONLY; one that says neither stays eligible,
flagged « à vérifier ». Offers are made up; no production data."""
from datetime import UTC, datetime

import pytest

from job_match.config.schema import (
    Candidate,
    Filters,
    FTSearch,
    GeographyConfig,
    Profile,
    ScoringConfig,
    Settings,
    Skills,
)
from job_match.domain.models import ContractType, Job, RejectionReason, WorkplaceType
from job_match.eligibility import remote
from job_match.eligibility.gate import evaluate
from job_match.experience.parser import parse as parse_experience


def _job(location: str, description: str = "Kubernetes, Terraform.", *,
         workplace: WorkplaceType = WorkplaceType.UNKNOWN,
         contract: ContractType = ContractType.UNKNOWN, title: str = "DevOps Engineer") -> Job:
    return Job(
        source="ats", source_job_id="greenhouse:acme:1", title=title, company="Acme",
        location=location, workplace_type=workplace, contract_type=contract,
        description=description, url="https://example.com/1", collected_at=datetime.now(UTC),
    )


def _profile() -> Profile:
    return Profile(
        candidate=Candidate(experience_years=3.0), skills=Skills(),
        filters=Filters(contract_types=[ContractType.CDI]),
        ft_search=FTSearch(keywords=["devops"], departments=[]), scoring=ScoringConfig(),
    )


def _gate(job: Job, settings: Settings | None = None):
    return evaluate(job, parse_experience(job.description), _profile(), settings)


# ---------------------------------------------------------------------- verdicts

@pytest.mark.parametrize("description", [
    "This is a fully remote role. You must be based in the UK.",
    "Candidates must have the right to work in the UK.",
    "You must live in the UK to be considered.",
    "We can only hire UK-based candidates for this role.",
    "Fully remote within the UK.",
    "This role is open to UK residents only.",
    "Applicants must be eligible to work in the United Kingdom.",
])
def test_uk_only_wording_rejects_with_its_own_reason(description):
    job = _job("Remote - UK", description)
    check = remote.assess(job)
    assert check.verdict == remote.UK_ONLY
    assert check.evidence  # the sentence that decided
    result = _gate(job)
    assert not result.eligible
    assert result.reasons == (RejectionReason.REMOTE_UK_ONLY,)
    assert result.remote == remote.UK_ONLY


@pytest.mark.parametrize("description", [
    "Fully remote: you can work from anywhere in Europe.",
    "We hire across the EMEA region, remote from France or Spain is fine.",
    "Remote (EMEA). We employ through an employer of record in your country.",
    "You need the right to work in the UK or the EU.",       # not UK-only
    "Work from anywhere, we are fully distributed.",
    "EU-based engineers welcome.",
])
def test_open_wording_keeps_the_job(description):
    job = _job("Remote - UK", description)
    assert remote.assess(job).verdict == remote.OPEN
    result = _gate(job)
    assert result.eligible and result.remote == remote.OPEN


@pytest.mark.parametrize("location", ["Remote (EMEA)", "Remote - Europe", "Anywhere",
                                      "Remote - UK or France"])
def test_a_location_that_names_the_area_is_open(location):
    job = _job(location, "Kubernetes and Terraform.")
    assert remote.assess(job).verdict == remote.OPEN
    assert _gate(job).eligible


def test_ambiguous_remote_uk_is_kept_to_verify_never_silently_rejected():
    job = _job("Remote - UK", "We are a UK-based startup building cloud tooling.")
    check = remote.assess(job)
    assert check.verdict == remote.TO_VERIFY
    result = _gate(job)
    assert result.eligible
    assert result.remote == remote.TO_VERIFY


def test_an_area_without_a_workplace_says_to_verify():
    job = _job("EMEA", "Platform team.")
    assert remote.assess(job).verdict == remote.TO_VERIFY
    assert _gate(job).eligible


def test_restriction_wins_over_the_area():
    job = _job("Remote (EMEA)", "Remote, but you must be based in the UK.")
    assert remote.assess(job).verdict == remote.UK_ONLY


@pytest.mark.parametrize(("location", "workplace"), [
    ("London", WorkplaceType.UNKNOWN),          # an office
    ("London (Hybrid)", WorkplaceType.UNKNOWN),
    ("Remote - UK", WorkplaceType.HYBRID),      # the structured field wins
    ("Manchester", WorkplaceType.ONSITE),
])
def test_not_fully_remote_is_rejected_on_location(location, workplace):
    job = _job(location, "Fully remote friendly team.", workplace=workplace)
    if workplace is WorkplaceType.UNKNOWN and "Hybrid" not in location:
        job = _job(location, "Our London office.", workplace=workplace)
    assert remote.assess(job).verdict == remote.NOT_REMOTE
    result = _gate(job)
    assert result.reasons == (RejectionReason.LOCATION,)


def test_fully_remote_said_in_the_description_counts_for_a_city():
    job = _job("London", "This is a fully remote position, EU-based engineers welcome.")
    assert remote.assess(job).verdict == remote.OPEN


def test_workplace_remote_from_the_ats_counts():
    job = _job("London, United Kingdom", "Kubernetes.", workplace=WorkplaceType.REMOTE)
    assert remote.assess(job).verdict == remote.TO_VERIFY


# ---------------------------------------------------------------------- other markets

def test_remote_us_is_rejected_on_location():
    job = _job("Remote, United States", "Fully remote.", workplace=WorkplaceType.REMOTE)
    assert remote.assess(job) is None   # not the UK nor Europe
    result = _gate(job)
    assert result.reasons == (RejectionReason.LOCATION,)
    assert result.remote is None


def test_french_jobs_are_untouched():
    for location in ("Remote", "Télétravail", "Paris", "Remote - France"):
        job = _job(location)
        assert remote.assess(job) is None
        assert _gate(job).eligible, location


def test_rule_off_rejects_every_uk_job_on_location():
    settings = Settings(geography=GeographyConfig(remote_uk_europe=False))
    job = _job("Remote (EMEA)", "Work from anywhere in Europe.")
    assert _gate(job, settings).reasons == (RejectionReason.LOCATION,)


# ---------------------------------------------------------------------- contract

def test_contractor_stays_rejected_by_the_contract_filter():
    job = _job("Remote (EMEA)", "Contract role, outside IR35, day rate.",
               contract=ContractType.FREELANCE)
    assert _gate(job).reasons == (RejectionReason.CONTRACT,)


def test_full_time_passes_as_not_stated_and_permanent_is_cdi():
    from job_match.normalization.contract import parse_contract_type
    assert parse_contract_type("Full-time") is ContractType.UNKNOWN
    assert parse_contract_type("Permanent, full-time") is ContractType.CDI
    assert _gate(_job("Remote (EMEA)", "Full-time.")).eligible
