"""Recruitee boards (ADR 0032): the Careers Site API, read through the `ats` source.

The offers are made up (invented company and jobs): no production data, no network."""
from datetime import UTC, datetime

import httpx
import respx

from job_match.adapters.jobs import recruitee
from job_match.adapters.jobs.ats import AtsBoardSource, board_url
from job_match.adapters.jobs.base import OfferStatus
from job_match.config.schema import AtsBoard
from job_match.domain.models import ContractType, WorkplaceType

BOARD = AtsBoard(company="Exemple", ats="recruitee", slug="exemple", country="BE")
API = "https://exemple.recruitee.com/api/offers/"
ROBOTS = "https://exemple.recruitee.com/robots.txt"

OFFERS = {"offers": [
    {"id": 11, "slug": "devops", "status": "published", "title": "DevOps Engineer",
     "careers_url": "https://exemple.recruitee.com/o/devops",
     "published_at": "2026-12-01 09:30:00 UTC", "remote": False, "hybrid": True,
     "on_site": False, "employment_type_code": "fulltime_permanent",
     "locations": [{"city": "Bruxelles", "country": "Belgium", "country_code": "BE"}],
     "description": "<p>Infrastructure as code with Terraform.</p>",
     "requirements": "<ul><li>3+ years of experience with AWS</li></ul>"},
    {"id": 12, "status": "draft", "title": "Hidden"},
    {"id": 13, "status": "published", "title": "Platform Engineer", "remote": True,
     "careers_url": "https://exemple.recruitee.com/o/platform",
     "published_at": "2026-12-02 08:00:00 UTC", "employment_type_code": "fulltime_fixed_term",
     "locations": [], "city": "London", "country": "United Kingdom",
     "description": "Fully remote across Europe."},
]}


def _source() -> AtsBoardSource:
    return AtsBoardSource([BOARD], requests_per_second=1000.0)


def test_board_url_is_the_subdomain_api():
    assert board_url(BOARD) == API


def test_offers_keep_the_published_ones_only():
    assert [o["id"] for o in recruitee.offers(OFFERS)] == [11, 13]
    assert recruitee.offers({"jobs": []}) is None


def test_published_date_reads_the_utc_suffix():
    assert recruitee.published(OFFERS["offers"][0]) == "2026-12-01T09:30:00+00:00"


@respx.mock
def test_fetch_maps_each_published_offer():
    respx.get(ROBOTS).mock(return_value=httpx.Response(404))
    route = respx.get(API).mock(return_value=httpx.Response(200, json=OFFERS))
    src = _source()
    first, second = [src.to_job(i) for i in src.fetch()]
    assert route.call_count == 1
    assert first.source_job_id == "recruitee:exemple:11"
    assert first.location == "Bruxelles, Belgium"
    assert first.workplace_type is WorkplaceType.HYBRID
    assert first.contract_type is ContractType.CDI  # "permanent"
    assert "Terraform" in first.description and "3+ years" in first.description
    assert first.published_at == datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
    assert second.location == "London, United Kingdom"
    assert second.workplace_type is WorkplaceType.REMOTE
    assert second.contract_type is ContractType.CDD
    assert src.check_offer("recruitee:exemple:99") is OfferStatus.CLOSED


@respx.mock
def test_a_401_names_the_token_deadline():
    respx.get(ROBOTS).mock(return_value=httpx.Response(404))
    respx.get(API).mock(return_value=httpx.Response(401))
    src = _source()
    assert list(src.fetch()) == []
    (health,) = src.board_health
    assert health["status"] == "unavailable" and "jeton" in health["reason"]
