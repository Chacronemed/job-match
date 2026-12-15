"""JSON-LD boards (ADR 0032): sitemap + JobPosting markup, read through the `ats` source.

The site is made up (example.org, invented offers): no production data, no network."""
from datetime import UTC, datetime

import httpx
import pytest
import respx

from job_match.adapters.jobs import jsonld
from job_match.adapters.jobs.ats import AtsBoardSource
from job_match.adapters.jobs.base import OfferStatus
from job_match.adapters.jobs.feeds import url_id
from job_match.adapters.robots import Robots
from job_match.config.schema import AtsBoard
from job_match.domain.models import ContractType, WorkplaceType

HOST = "careers.example.org"
BOARD = AtsBoard(company="Exemple Group", ats="jsonld", slug=HOST, max_postings=5)
ROBOTS = f"https://{HOST}/robots.txt"
SITEMAP = f"https://{HOST}/sitemap.xml"
OFFER_A = f"https://{HOST}/offres/ingenieur-devops-123"
OFFER_B = f"https://{HOST}/offres/sre-remote-456"
PRIVATE = f"https://{HOST}/offres/private/stage-789"


def _sitemap(*urls: tuple[str, str]) -> bytes:
    body = "".join(f"<url><loc>{u}</loc><lastmod>{m}</lastmod></url>" for u, m in urls)
    return ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<url><loc>https://{HOST}/</loc></url>"
            f"<url><loc>https://{HOST}/careers/</loc></url>{body}</urlset>").encode()


def _page(posting: str) -> str:
    return (f"<html><head><title>x</title><script type=\"application/ld+json\">{posting}"
            "</script><script>alert(1)</script></head><body>…</body></html>")


POSTING_A = """{"@context": "https://schema.org", "@type": "JobPosting",
  "title": "Ingénieur DevOps (H/F)", "datePosted": "2026-12-05",
  "validThrough": "2099-01-31T00:00:00+01:00", "employmentType": "CDI",
  "description": "<p>Kubernetes, Terraform et GitLab CI.</p>",
  "experienceRequirements": {"@type": "OccupationalExperienceRequirements",
                             "monthsOfExperience": 24},
  "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress",
     "addressLocality": "Nantes", "addressCountry": "FR"}}}"""
POSTING_B = """{"@context": "https://schema.org", "@graph": [
  {"@type": "Organization", "name": "Exemple"},
  {"@type": "JobPosting", "title": "Site Reliability Engineer", "datePosted": "2026-12-06",
   "employmentType": ["FULL_TIME", "CONTRACTOR"], "jobLocationType": "TELECOMMUTE",
   "applicantLocationRequirements": [{"@type": "Country", "name": "France"},
                                      {"@type": "Country", "name": "Belgium"}],
   "jobLocation": {"address": {"addressLocality": "London",
                               "addressCountry": {"name": "United Kingdom"}}},
   "description": "Remote."}]}"""


def _html(text: str) -> httpx.Response:
    return httpx.Response(200, text=text, headers={"Content-Type": "text/html"})


def _mock_site(robots: str = "User-agent: *\nDisallow: /offres/private/\n"):
    respx.get(ROBOTS).mock(return_value=httpx.Response(200, text=robots))
    respx.get(SITEMAP).mock(return_value=httpx.Response(200, content=_sitemap(
        (OFFER_A, "2026-12-05"), (OFFER_B, "2026-12-06"), (PRIVATE, "2026-12-07"))))
    return (respx.get(OFFER_A).mock(return_value=_html(_page(POSTING_A))),
            respx.get(OFFER_B).mock(return_value=_html(_page(POSTING_B))),
            respx.get(PRIVATE).mock(return_value=_html(_page(POSTING_A))))


def test_job_postings_reads_plain_graph_and_list_blocks_and_skips_bad_json():
    assert [p["title"] for p in jsonld.job_postings(_page(POSTING_A))] == [
        "Ingénieur DevOps (H/F)"]
    assert [p["title"] for p in jsonld.job_postings(_page(POSTING_B))] == [
        "Site Reliability Engineer"]
    assert jsonld.job_postings(_page(f"[{POSTING_A}]"))[0]["datePosted"] == "2026-12-05"
    assert jsonld.job_postings(_page("{not json")) == []
    assert jsonld.job_postings("<html>no markup</html>") == []


def test_sitemap_entries_reads_a_urlset_and_an_index():
    pages, nested = jsonld.sitemap_entries(_sitemap((OFFER_A, "2026-12-05")))
    assert (OFFER_A, "2026-12-05") in pages and nested == []
    index = (b'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/'
             b'sitemap/0.9"><sitemap><loc>https://careers.example.org/jobs.xml</loc>'
             b"</sitemap></sitemapindex>")
    assert jsonld.sitemap_entries(index) == ([], ["https://careers.example.org/jobs.xml"])
    with pytest.raises(ValueError):
        jsonld.sitemap_entries(b"<rss/>")


@pytest.mark.parametrize("path, offer", [
    ("/offres/ingenieur-devops-123", True), ("/jobs/sre", True), ("/vacatures/devops", True),
    ("/careers/", False), ("/", False), ("/blog/devops", False),
])
def test_offer_path(path, offer):
    assert bool(jsonld.OFFER_PATH.search(path)) is offer


def test_an_expired_posting_is_recognised():
    assert jsonld.is_expired({"validThrough": "2020-01-01"}) is True
    assert jsonld.is_expired({"validThrough": "2099-01-01T00:00:00Z"}) is False
    assert jsonld.is_expired({}) is False


@respx.mock
def test_fetch_reads_the_sitemap_then_each_allowed_offer_page():
    page_a, page_b, private = _mock_site()
    src = AtsBoardSource([BOARD], requests_per_second=1000.0)
    jobs = {j.title: j for j in (src.to_job(i) for i in src.fetch())}

    assert private.call_count == 0  # robots.txt disallows /offres/private/
    assert page_a.call_count == 1 and page_b.call_count == 1
    devops = jobs["Ingénieur DevOps (H/F)"]
    assert devops.source_job_id == f"jsonld:{HOST}:{url_id(OFFER_A)}"
    assert devops.url == OFFER_A
    assert devops.location == "Nantes, FR"
    assert devops.contract_type is ContractType.CDI
    assert devops.declared_experience == "24 Mois"
    assert devops.published_at == datetime(2026, 12, 5, tzinfo=UTC)
    sre = jobs["Site Reliability Engineer"]
    assert sre.workplace_type is WorkplaceType.REMOTE
    assert sre.location == "London, United Kingdom / France / Belgium"
    assert sre.contract_type is ContractType.FREELANCE  # CONTRACTOR
    assert "alert" not in sre.description
    # The sitemap is the listing: the pages it lists are open, the others closed.
    assert src.check_offer(f"jsonld:{HOST}:{url_id(OFFER_B)}") is OfferStatus.OPEN
    assert src.check_offer(f"jsonld:{HOST}:{url_id(PRIVATE)}") is OfferStatus.OPEN
    assert src.check_offer(f"jsonld:{HOST}:0000000000000000") is OfferStatus.CLOSED


@respx.mock
def test_a_page_read_on_an_earlier_run_is_not_read_again():
    page_a, page_b, _private = _mock_site()
    src = AtsBoardSource([BOARD], requests_per_second=1000.0)
    src.set_known_ids([f"jsonld:{HOST}:{url_id(OFFER_A)}"])
    assert [i["_jm_page"] for i in src.fetch()] == [OFFER_B]
    assert page_a.call_count == 0
    assert src.listed_by_board == {f"jsonld:{HOST}": 3}


@respx.mock
def test_max_postings_caps_the_pages_read_newest_first():
    page_a, page_b, _private = _mock_site(robots="User-agent: *\nAllow: /\n")
    board = AtsBoard(company="Exemple Group", ats="jsonld", slug=HOST, max_postings=1)
    src = AtsBoardSource([board], requests_per_second=1000.0)
    list(src.fetch())
    assert page_a.call_count == 0 and page_b.call_count == 0  # PRIVATE (newest) only


@respx.mock
def test_a_long_crawl_delay_is_slept_and_a_huge_one_skips_the_site():
    _mock_site(robots="User-agent: *\nCrawl-delay: 5\n")
    sleeps: list[float] = []
    src = AtsBoardSource([BOARD], requests_per_second=1000.0, sleep=sleeps.append)
    assert len(list(src.fetch())) == 3
    assert sleeps and max(sleeps) > 4  # the site's pace, not the source's

    respx.get(ROBOTS).mock(return_value=httpx.Response(200, text="User-agent: *\n"
                                                                  "Crawl-delay: 600\n"))
    src = AtsBoardSource([BOARD], requests_per_second=1000.0, sleep=lambda _s: None)
    assert list(src.fetch()) == []
    assert "Crawl-delay" in src.board_health[0]["reason"]


@respx.mock
def test_a_site_whose_robots_txt_cannot_be_read_is_left_alone():
    respx.get(ROBOTS).mock(return_value=httpx.Response(503))
    sitemap = respx.get(SITEMAP).mock(return_value=httpx.Response(200, content=_sitemap()))
    src = AtsBoardSource([BOARD], requests_per_second=1000.0)
    assert list(src.fetch()) == []
    assert sitemap.call_count == 0


def test_robots_reads_once_per_origin_and_follows_the_rules():
    calls: list[str] = []

    def fetch(url):
        calls.append(url)
        return 200, ("User-agent: job-match\nDisallow: /private\nCrawl-delay: 3\n"
                     "Sitemap: https://example.org/jobs.xml\n")

    robots = Robots(fetch)
    assert robots.allowed("https://example.org/offres/1")
    assert not robots.allowed("https://example.org/private/x")
    assert robots.crawl_delay("https://example.org/") == 3.0
    assert robots.sitemaps("https://example.org/") == ["https://example.org/jobs.xml"]
    assert calls == ["https://example.org/robots.txt"]
    assert Robots(lambda _u: (404, None)).allowed("https://example.org/x")
    assert not Robots(lambda _u: (403, None)).allowed("https://example.org/x")
    assert not Robots(lambda _u: (None, None)).allowed("https://example.org/x")
