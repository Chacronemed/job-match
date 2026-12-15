"""Teamtailor boards (ADR 0032): the career site's RSS feed, read through the `ats` source.

The feed is made up (example.com, invented jobs): no production data, no network."""
from datetime import UTC, datetime

import httpx
import pytest
import respx

from job_match.adapters.jobs import teamtailor
from job_match.adapters.jobs.ats import AtsBoardSource, board_id, board_url
from job_match.adapters.jobs.base import OfferStatus
from job_match.config.schema import AtsBoard
from job_match.domain.models import ContractType, WorkplaceType

BOARD = AtsBoard(company="Exemple BE", ats="teamtailor", slug="jobs.example.be", country="BE")
FEED_URL = "https://jobs.example.be/jobs.rss"
ROBOTS = "https://jobs.example.be/robots.txt"


def _item(num: int, title: str, city: str, country: str, remote: str = "hybrid",
          date: str = "Fri, 04 Dec 2026 10:00:00 +0100") -> str:
    return f"""<item>
      <title>{title}</title>
      <description>&lt;p&gt;Vast contract. Minimum 3 jaar ervaring met Kubernetes.&lt;/p&gt;
      </description>
      <pubDate>{date}</pubDate>
      <link>https://jobs.example.be/jobs/{num}-{title.lower().replace(' ', '-')}</link>
      <guid>8f1c{num:04d}-0000-4000-8000-000000000000</guid>
      <remoteStatus>{remote}</remoteStatus>
      <tt:locations><tt:location>
        <tt:name>{city} office</tt:name><tt:city>{city}</tt:city><tt:country>{country}</tt:country>
      </tt:location></tt:locations>
      <tt:department>Platform</tt:department>
    </item>"""


def _feed(*items: str) -> bytes:
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel>'
            "<title>Exemple BE jobs</title>" + "".join(items) + "</channel></rss>").encode()


FEED = _feed(_item(101, "DevOps Engineer", "Gent", "Belgium"),
             _item(102, "SRE", "Remote", "United Kingdom", remote="fully",
                   date="Mon, 01 Jun 2026 09:00:00 +0000"))


def _source(*boards: AtsBoard) -> AtsBoardSource:
    return AtsBoardSource(list(boards), requests_per_second=1000.0)


def _rss(content: bytes = FEED, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=content,
                          headers={"Content-Type": "application/rss+xml"})


def test_board_url_and_id_are_the_career_site_host():
    assert board_url(BOARD) == FEED_URL
    assert board_id(BOARD) == "jobs.example.be"


def test_parse_feed_reads_id_place_and_remote_status():
    first, second = teamtailor.parse_feed(FEED)
    assert first["id"] == "101" and first["remote_status"] == "hybrid"
    assert first["locations"][0]["city"] == "Gent"
    assert first["published"] == "2026-12-04T09:00:00+00:00"
    assert second["remote_status"] == "fully"


def test_an_item_without_a_numeric_link_falls_back_to_its_guid():
    feed = FEED.replace(b"/jobs/101-devops-engineer", b"/jobs/devops")
    assert teamtailor.parse_feed(feed)[0]["id"] == "8f1c0101-0000-4000-8000-000000000000"


def test_parse_feed_refuses_what_is_not_rss():
    with pytest.raises(ValueError):
        teamtailor.parse_feed(b"<html><body>Not found</body></html>")
    with pytest.raises(ValueError):
        teamtailor.parse_feed(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')


@respx.mock
def test_fetch_reads_robots_then_the_feed_and_maps_each_job():
    respx.get(ROBOTS).mock(return_value=httpx.Response(200, text="User-agent: *\nAllow: /\n"))
    route = respx.get(url__startswith=FEED_URL).mock(return_value=_rss())
    src = _source(BOARD)
    jobs = [src.to_job(item) for item in src.fetch()]

    assert route.call_count == 1  # two jobs, less than a page: done
    params = route.calls[0].request.url.params
    assert (params["per_page"], params["offset"]) == ("100", "0")
    job = jobs[0]
    assert job.source_job_id == "teamtailor:jobs.example.be:101"
    assert job.company == "Exemple BE"
    assert job.location == "Gent, Belgium"
    assert job.workplace_type is WorkplaceType.HYBRID
    assert job.contract_type is ContractType.CDI  # "Vast contract", read in the text
    assert job.url == "https://jobs.example.be/jobs/101-devops-engineer"
    assert job.published_at == datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
    assert "<p>" not in job.description
    assert jobs[1].workplace_type is WorkplaceType.REMOTE
    assert src.query_stats[0].fetched == 2 and src.query_stats[0].area == "teamtailor"


@respx.mock
def test_a_full_page_asks_for_the_next_one():
    respx.get(ROBOTS).mock(return_value=httpx.Response(404))
    page1 = _feed(*(_item(n, f"Job {n}", "Liège", "Belgium") for n in range(1, 101)))
    page2 = _feed(_item(500, "Cloud Engineer", "Namur", "Belgium"))
    route = respx.get(url__startswith=FEED_URL).mock(side_effect=[_rss(page1), _rss(page2)])
    src = _source(BOARD)
    assert len(list(src.fetch())) == 101
    assert route.call_count == 2
    assert route.calls[1].request.url.params["offset"] == "100"
    # The listing is complete: a stored job it no longer lists is closed.
    assert src.check_offer("teamtailor:jobs.example.be:500") is OfferStatus.OPEN
    assert src.check_offer("teamtailor:jobs.example.be:999") is OfferStatus.CLOSED


@respx.mock
def test_robots_txt_disallowing_the_feed_skips_the_board():
    respx.get(ROBOTS).mock(return_value=httpx.Response(
        200, text="User-agent: *\nDisallow: /jobs\n"))
    route = respx.get(url__startswith=FEED_URL).mock(return_value=_rss())
    src = _source(BOARD)
    assert list(src.fetch()) == []
    assert route.call_count == 0
    (health,) = src.board_health
    assert health["status"] == "unavailable" and "robots.txt" in health["reason"]


@respx.mock
def test_since_skips_the_older_jobs():
    respx.get(ROBOTS).mock(return_value=httpx.Response(404))
    respx.get(url__startswith=FEED_URL).mock(return_value=_rss())
    items = list(_source(BOARD).fetch(since=datetime(2026, 11, 1, tzinfo=UTC)))
    assert [i["id"] for i in items] == ["101"]
