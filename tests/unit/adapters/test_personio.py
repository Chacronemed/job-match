"""Personio boards (ADR 0032): the public XML job feed, read through the `ats` source.

The feed is made up (invented company and positions): no production data, no network."""
from datetime import UTC, datetime

import httpx
import pytest
import respx

from job_match.adapters.jobs import personio
from job_match.adapters.jobs.ats import AtsBoardSource, board_url
from job_match.config.schema import AtsBoard
from job_match.domain.models import ContractType

FR = AtsBoard(company="Exemple FR", ats="personio", slug="exemple")
BE = AtsBoard(company="Exemple BE", ats="personio", slug="exemple-be", country="BE")
ROBOTS = "https://exemple.jobs.personio.de/robots.txt"

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
  <position>
    <id>4242</id>
    <subcompany>Exemple</subcompany>
    <office>Lyon</office>
    <additionalOffices><office>Paris</office></additionalOffices>
    <department>Platform</department>
    <name>Ing\xc3\xa9nieur DevOps</name>
    <jobDescriptions>
      <jobDescription><name>Missions</name>
        <value><![CDATA[<p>Automatiser la plateforme Kubernetes.</p>]]></value>
      </jobDescription>
    </jobDescriptions>
    <employmentType>permanent</employmentType>
    <seniority>experienced</seniority>
    <schedule>full-time</schedule>
    <yearsOfExperience>2-5</yearsOfExperience>
    <createdAt>2026-12-02T10:00:00+00:00</createdAt>
  </position>
  <position><id>x</id><name>No numeric id</name></position>
  <position>
    <id>4243</id><office>Berlin</office><name>Werkstudent DevOps</name>
    <employmentType>working_student</employmentType><yearsOfExperience>lt-1</yearsOfExperience>
    <createdAt>2026-12-01T10:00:00+00:00</createdAt>
  </position>
</workzag-jobs>"""


def test_board_url_asks_for_the_market_language():
    assert board_url(FR) == "https://exemple.jobs.personio.de/xml?language=fr"
    assert board_url(BE) == "https://exemple-be.jobs.personio.de/xml?language=en"


def test_parse_feed_and_declared_experience():
    first, second = personio.parse_feed(FEED)
    assert first["offices"] == ["Lyon", "Paris"]
    assert personio.declared_experience(first) == "2-5 years"
    assert personio.declared_experience(second) == "0-1 years"
    with pytest.raises(ValueError):
        personio.parse_feed(b"<rss/>")


@respx.mock
def test_fetch_maps_positions_and_their_declared_experience():
    respx.get(ROBOTS).mock(return_value=httpx.Response(404))
    route = respx.get(board_url(FR)).mock(return_value=httpx.Response(
        200, content=FEED, headers={"Content-Type": "text/xml"}))
    src = AtsBoardSource([FR], requests_per_second=1000.0)
    job, student = [src.to_job(i) for i in src.fetch()]
    assert route.call_count == 1
    assert job.source_job_id == "personio:exemple:4242"
    assert job.title == "Ingénieur DevOps"
    assert job.location == "Lyon / Paris"
    assert job.contract_type is ContractType.CDI
    assert job.declared_experience == "2-5 years"
    assert "Kubernetes" in job.description and "<p>" not in job.description
    assert job.url == "https://exemple.jobs.personio.de/job/4242"
    assert job.published_at == datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    assert student.contract_type is ContractType.STAGE
