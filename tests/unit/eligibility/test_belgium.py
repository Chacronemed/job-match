"""The location gate for Belgian offers (ADR 0032): kept when the settings target them.

`geography.belgium` names cities, regions or the whole country; empty keeps Belgium abroad.
Offers are made up; no production data."""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from job_match.config.loader import ConfigError, load_settings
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
from job_match.eligibility.gate import evaluate, location_allowed
from job_match.experience.parser import parse as parse_experience
from job_match.normalization.countries import BELGIUM


def _profile() -> Profile:
    return Profile(
        candidate=Candidate(experience_years=3.0), skills=Skills(),
        filters=Filters(contract_types=[ContractType.CDI]),
        ft_search=FTSearch(keywords=["devops"], departments=[]), scoring=ScoringConfig(),
    )


def _job(location: str, description: str = "Kubernetes.", source: str = "ats") -> Job:
    return Job(
        source=source, source_job_id="recruitee:acme:1", title="DevOps Engineer",
        company="Acme", location=location, workplace_type=WorkplaceType.UNKNOWN,
        contract_type=ContractType.CDI, description=description,
        url="https://example.com/1", collected_at=datetime.now(UTC),
    )


def _settings(*targets: str) -> Settings:
    return Settings(geography=GeographyConfig(belgium=targets))


@pytest.mark.parametrize("location", ["Bruxelles", "Gent, Belgium", "Liège", "Diegem",
                                      "Louvain-la-Neuve, Belgique", "99 - BELGIQUE"])
def test_whole_country_keeps_every_belgian_offer(location):
    geo = GeographyConfig(belgium=(BELGIUM,))
    assert location_allowed(location, _profile(), source="ats", geography=geo)


def test_targets_by_region_and_city():
    geo = GeographyConfig(belgium=("bruxelles", "gand"))
    assert location_allowed("Ixelles", _profile(), geography=geo)
    assert location_allowed("Ghent", _profile(), geography=geo)
    assert not location_allowed("Antwerpen", _profile(), geography=geo)
    assert not location_allowed("Namur", _profile(), geography=geo)


def test_no_target_keeps_belgium_abroad():
    assert not location_allowed("Bruxelles", _profile(), geography=GeographyConfig())
    result = evaluate(_job("Bruxelles"), parse_experience(""), _profile(), Settings())
    assert result.reasons == (RejectionReason.LOCATION,)


def test_gate_keeps_a_targeted_belgian_offer():
    job = _job("Gent", "Minimaal 2 jaar ervaring met Kubernetes. Vast contract.")
    result = evaluate(job, parse_experience(job.description), _profile(),
                      _settings("flandre"))
    assert result.eligible and result.required_years == 2


def test_dutch_experience_above_the_candidate_is_rejected():
    job = _job("Antwerpen", "Je hebt minstens 6 jaar ervaring als DevOps engineer.")
    result = evaluate(job, parse_experience(job.description), _profile(),
                      _settings(BELGIUM))
    assert result.reasons == (RejectionReason.EXPERIENCE,)


def test_french_offers_are_unchanged_by_the_belgian_targets():
    assert location_allowed("Lille", _profile(), geography=GeographyConfig(belgium=("gand",)))
    assert location_allowed("Mons", _profile(), geography=GeographyConfig())   # French Mons


# ---------------------------------------------------------------------- settings

def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "settings.yaml"
    path.write_text(body, encoding="utf-8")
    return path


def test_settings_resolve_names_in_any_language(tmp_path):
    path = _write(tmp_path, "geography:\n  belgium: [Brussels, Gent, Wallonia]\n")
    geo = load_settings(path).geography
    assert geo.belgium == ("bruxelles", "gand", "wallonie")
    assert geo.remote_uk_europe is True


def test_settings_refuse_an_unknown_place(tmp_path):
    path = _write(tmp_path, "geography:\n  belgium: [Bruxels]\n")
    with pytest.raises(ConfigError, match="Bruxels"):
        load_settings(path)


def test_settings_default_keeps_belgium_abroad(tmp_path):
    assert load_settings(_write(tmp_path, "strong_threshold: 70\n")).geography == GeographyConfig()


def test_repo_settings_target_belgium():
    geo = load_settings(Path(__file__).parents[3] / "config" / "settings.yaml").geography
    assert geo.belgium == (BELGIUM,) and geo.remote_uk_europe
