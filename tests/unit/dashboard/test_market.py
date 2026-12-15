"""The market badge of each offer (ADR 0032): 🇫🇷, 🇧🇪, « Remote UK-EU », « À vérifier ».

Offers are made up; no production data."""
from datetime import UTC, datetime

import pytest

from job_match.dashboard.data import market_of
from job_match.domain.models import ContractType, Job, WorkplaceType


def _job(location: str, description: str = "Kubernetes.",
         workplace: WorkplaceType = WorkplaceType.UNKNOWN) -> Job:
    return Job(
        source="ats", source_job_id="teamtailor:example.com:1", title="DevOps Engineer",
        company="Acme", location=location, workplace_type=workplace,
        contract_type=ContractType.UNKNOWN, description=description,
        url="https://example.com/1", collected_at=datetime.now(UTC),
    )


@pytest.mark.parametrize(("location", "market"), [
    ("75 - Paris", "FR"), ("Remote", "FR"), ("Télétravail", "FR"),
    ("Gent, Belgium", "BE"), ("Bruxelles", "BE"),
])
def test_french_and_belgian_offers(location, market):
    assert market_of(_job(location)) == (market, None, None)


def test_remote_open_to_europe():
    market, check, evidence = market_of(_job("Remote (EMEA)"))
    assert (market, check) == ("REMOTE", "open") and evidence == "Remote (EMEA)"


def test_remote_uk_that_does_not_say_is_to_verify():
    market, check, _ = market_of(_job("Remote - UK", "We are a UK-based startup."))
    assert (market, check) == ("REMOTE", "to_verify")


def test_the_page_names_every_market():
    from pathlib import Path
    app = (Path(__file__).parents[3] / "src" / "job_match" / "dashboard" / "assets" / "app.js")
    text = app.read_text(encoding="utf-8")
    for market in ("FR", "BE", "REMOTE"):
        assert f"{market}:" in text
    assert "to_verify" in text and "À vérifier" in text
