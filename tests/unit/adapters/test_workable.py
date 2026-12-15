"""Workable boards (ADR 0032): the public widget endpoint, read through the `ats` source.

The account is made up (invented jobs): no production data, no network."""
from datetime import UTC, datetime

import httpx
import respx

from job_match.adapters.jobs.ats import AtsBoardSource, board_url
from job_match.config.schema import AtsBoard
from job_match.domain.models import ContractType, WorkplaceType

BOARD = AtsBoard(company="Exemple Remote", ats="workable", slug="exemple-remote", country="UK")
API = "https://apply.workable.com/api/v1/widget/accounts/exemple-remote?details=true"
ROBOTS = "https://apply.workable.com/robots.txt"

ACCOUNT = {"name": "Exemple Remote", "jobs": [
    {"title": "Senior SRE", "shortcode": "AB12CD34", "employment_type": "Full-time",
     "telecommuting": True, "url": "https://apply.workable.com/j/AB12CD34",
     "published_on": "2026-12-03", "country": "United Kingdom", "city": "London",
     "locations": [{"country": "United Kingdom", "countryCode": "GB", "city": "London",
                    "hidden": False}],
     "description": "<p>Remote across EMEA. 5+ years of Linux.</p>"},
    {"title": "DevOps Contractor", "shortcode": "EF56GH78", "employment_type": "Contract",
     "telecommuting": False, "url": "https://apply.workable.com/j/EF56GH78",
     "published_on": "2026-12-04", "locations": [{"city": "Paris", "country": "France"}],
     "description": "Day rate, outside IR35."},
    {"title": "No shortcode"},
]}


def test_board_url_asks_for_the_details():
    assert board_url(BOARD) == API


@respx.mock
def test_fetch_maps_each_job_from_one_call():
    respx.get(ROBOTS).mock(return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n"))
    route = respx.get(API).mock(return_value=httpx.Response(200, json=ACCOUNT))
    src = AtsBoardSource([BOARD], requests_per_second=1000.0)
    sre, contractor = [src.to_job(i) for i in src.fetch()]
    assert route.call_count == 1
    assert sre.source_job_id == "workable:exemple-remote:AB12CD34"
    assert sre.location == "London, United Kingdom"
    assert sre.workplace_type is WorkplaceType.REMOTE
    assert sre.contract_type is ContractType.UNKNOWN  # "Full-time" is working time
    assert sre.published_at == datetime(2026, 12, 3, tzinfo=UTC)
    assert "EMEA" in sre.description
    assert contractor.contract_type is ContractType.FREELANCE
    assert contractor.workplace_type is WorkplaceType.UNKNOWN
