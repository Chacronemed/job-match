"""`job-match discover-ats` (ADR 0032): every endpoint mocked with respx, no real request.
The companies, hosts and offers are made up (example.* domains)."""
from datetime import datetime
from pathlib import Path

import httpx
import pytest
import respx
import yaml

from job_match.adapters.http import HttpClient
from job_match.companies.discover import (
    BLOCKED,
    CUSTOM,
    NO_FEED,
    NOT_FOUND,
    PROPOSED,
    Discoverer,
    Proposal,
    discover_all,
    host_candidates,
    to_check,
)
from job_match.companies.proposals import render, write_proposals
from job_match.config.schema import TargetCompany

OK_ROBOTS = httpx.Response(200, text="User-agent: *\nAllow: /\n")
RSS = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>'
       b"<item><title>DevOps</title><link>https://jobs.example.be/jobs/7-devops</link>"
       b"<guid>g</guid><pubDate>Fri, 04 Dec 2026 10:00:00 +0100</pubDate></item>"
       b"</channel></rss>")


@pytest.fixture
def disc():
    sleeps: list[float] = []
    d = Discoverer(http=HttpClient(max_retries=0), delay=2.0, sleep=sleeps.append)
    d.sleeps = sleeps
    yield d
    d.close()


def _co(name, url=None, guess=None, country="FR", verified=False):
    return TargetCompany(name=name, careers_url=url, ats_guess=guess, country=country,
                         ats_verified=verified)


def _rest_404():
    respx.route().mock(return_value=httpx.Response(404))


def test_host_candidates_read_the_feed_ats_links():
    text = ('<a href="https://exemple.teamtailor.com/jobs">'
            '<script src="https://exemple.recruitee.com/embed.js"></script>'
            '<a href="https://apply.workable.com/exemple-remote/">'
            '<a href="https://apply.workable.com/j/AB12CD34">'
            '<a href="https://exemple-gmbh.jobs.personio.de/">')
    found = [(c.ats, c.identifier) for c in host_candidates(text, "page")]
    assert found == [("teamtailor", "exemple.teamtailor.com"), ("recruitee", "exemple"),
                     ("personio", "exemple-gmbh"), ("workable", "exemple-remote")]



def test_the_recruitee_statistics_script_is_no_board():
    text = '<script src="https://careers-analytics.recruitee.com/v1.js"></script>'
    assert host_candidates(text, "page") == []

def test_to_check_skips_verified_companies_and_configured_boards():
    companies = [_co("A"), _co("B", verified=True), _co("C")]
    assert [c.name for c in to_check(companies, ["c"])] == ["A"]
    assert len(to_check(companies, ["c"], everything=True)) == 3


@respx.mock
def test_a_teamtailor_link_on_the_careers_page_is_proposed(disc):
    respx.get("https://www.example.be/robots.txt").mock(return_value=OK_ROBOTS)
    respx.get("https://www.example.be/jobs").mock(return_value=httpx.Response(
        200, text='<a href="https://exemple.teamtailor.com/jobs">Jobs</a>',
        headers={"content-type": "text/html"}))
    respx.get("https://exemple.teamtailor.com/robots.txt").mock(return_value=OK_ROBOTS)
    feed = respx.get("https://exemple.teamtailor.com/jobs.rss").mock(
        return_value=httpx.Response(200, content=RSS))
    _rest_404()
    found = disc.discover(_co("Exemple", "https://www.example.be/jobs", country="BE"))
    assert (found.status, found.ats, found.identifier, found.postings, found.method) == (
        PROPOSED, "teamtailor", "exemple.teamtailor.com", 1, "page")
    assert feed.call_count == 1
    assert found.board_line() == ('{company: "Exemple", ats: teamtailor, '
                                  "slug: exemple.teamtailor.com, country: BE}")
    assert disc.sleeps and min(disc.sleeps) > 0  # one request at a time, paced


@respx.mock
def test_a_teamtailor_site_on_its_own_domain_is_found_by_its_assets(disc):
    respx.get("https://jobs.example.be/robots.txt").mock(return_value=httpx.Response(404))
    respx.get("https://jobs.example.be/").mock(return_value=httpx.Response(
        200, text='<link href="https://assets.teamtailor-cdn.com/app.css">',
        headers={"content-type": "text/html"}))
    respx.get("https://jobs.example.be/jobs.rss").mock(
        return_value=httpx.Response(200, content=RSS))
    _rest_404()
    found = disc.discover(_co("Exemple", "https://jobs.example.be/", country="BE"))
    assert (found.status, found.ats, found.identifier) == (PROPOSED, "teamtailor",
                                                           "jobs.example.be")


@respx.mock
def test_robots_txt_is_asked_at_every_redirect_hop(disc):
    respx.get("https://example.fr/robots.txt").mock(return_value=OK_ROBOTS)
    respx.get("https://example.fr/carrieres").mock(return_value=httpx.Response(
        301, headers={"location": "https://careers.example.fr/fr"}))
    respx.get("https://careers.example.fr/robots.txt").mock(return_value=httpx.Response(
        200, text="User-agent: *\nDisallow: /\n"))
    page = respx.get("https://careers.example.fr/fr").mock(return_value=httpx.Response(200))
    _rest_404()
    found = disc.discover(_co("Exemple", "https://example.fr/carrieres"))
    assert page.call_count == 0
    assert found.status == BLOCKED
    assert "page → robots.txt" in found.notes


@respx.mock
def test_a_site_publishing_jobposting_markup_is_proposed_as_jsonld(disc):
    host = "careers.example.org"
    respx.get(f"https://{host}/robots.txt").mock(return_value=httpx.Response(
        200, text=f"User-agent: *\nAllow: /\nSitemap: https://{host}/sitemap-jobs.xml\n"))
    respx.get(f"https://{host}/").mock(return_value=httpx.Response(
        200, text='<script src="https://cdn.digitalrecruiters.com/x.js"></script>',
        headers={"content-type": "text/html"}))
    respx.get(f"https://{host}/sitemap-jobs.xml").mock(return_value=httpx.Response(
        200, content=(f'<urlset><url><loc>https://{host}/offres/devops-1</loc></url>'
                      f'<url><loc>https://{host}/offres/sre-2</loc></url>'
                      f'<url><loc>https://{host}/a-propos</loc></url></urlset>').encode()))
    respx.get(f"https://{host}/offres/devops-1").mock(return_value=httpx.Response(
        200, text='<script type="application/ld+json">{"@type": "JobPosting", '
                  '"title": "DevOps"}</script>'))
    _rest_404()
    found = disc.discover(_co("Exemple", f"https://{host}/"))
    assert (found.status, found.ats, found.identifier, found.postings, found.method) == (
        PROPOSED, "jsonld", host, 2, "sitemap")


@respx.mock
def test_a_known_platform_without_feed_and_without_markup(disc):
    respx.get("https://example.com/robots.txt").mock(return_value=OK_ROBOTS)
    respx.get("https://example.com/jobs").mock(return_value=httpx.Response(
        200, text='<iframe src="https://x.taleo.net/careersection">',
        headers={"content-type": "text/html"}))
    _rest_404()
    found = disc.discover(_co("Exemple", "https://example.com/jobs"))
    assert (found.status, found.platform) == (NO_FEED, "taleo")


@respx.mock
def test_an_own_site_is_custom_and_a_dead_one_not_found(disc):
    respx.get("https://example.com/robots.txt").mock(return_value=OK_ROBOTS)
    respx.get("https://example.com/jobs").mock(return_value=httpx.Response(
        200, text="<p>Nos offres</p>", headers={"content-type": "text/html"}))
    _rest_404()
    assert disc.discover(_co("Exemple", "https://example.com/jobs")).status == CUSTOM
    assert disc.discover(_co("Nowhere", "https://example.com/gone")).status == NOT_FOUND


@respx.mock
def test_an_anti_robot_answer_is_blocked_and_not_retried(disc):
    respx.get("https://example.com/robots.txt").mock(return_value=OK_ROBOTS)
    page = respx.get("https://example.com/jobs").mock(return_value=httpx.Response(403))
    _rest_404()
    found = disc.discover(_co("Exemple", "https://example.com/jobs"))
    assert found.status == BLOCKED and page.call_count == 1


@respx.mock
def test_a_recruitee_guess_is_probed_as_a_slug(disc):
    respx.get("https://exemple.recruitee.com/robots.txt").mock(return_value=OK_ROBOTS)
    respx.get("https://exemple.recruitee.com/api/offers/").mock(return_value=httpx.Response(
        200, json={"offers": [{"id": 1, "status": "published"}]}))
    _rest_404()
    found = disc.discover(_co("Exemple", None, guess="recruitee"))
    assert (found.status, found.ats, found.identifier, found.method) == (
        PROPOSED, "recruitee", "exemple", "slug")


@respx.mock
def test_discover_all_report_and_proposals_file(disc, tmp_path):
    respx.get("https://exemple.recruitee.com/robots.txt").mock(return_value=OK_ROBOTS)
    respx.get("https://exemple.recruitee.com/api/offers/").mock(return_value=httpx.Response(
        200, json={"offers": [{"id": 1}, {"id": 2}]}))
    _rest_404()
    results = discover_all([_co("Exemple", None, guess="recruitee", country="BE"),
                            _co("Perdue", None, guess="lever")], disc)
    report = render(results, skipped=3, requests=disc.total_requests)
    assert "| Entreprise | Pays | ATS détecté | Identifiant | Offres visibles | Statut |" in report
    assert "| Exemple | 🇧🇪 BE | Recruitee | `exemple` | 2 | proposé |" in report
    assert "| Perdue | 🇫🇷 FR | — | — | — | introuvable |" in report
    assert "3 entreprises déjà lues" in report

    out = tmp_path / "ats_proposals.yaml"
    write_proposals(results, out, datetime(2026, 12, 15, 9, 0).astimezone())
    record = yaml.safe_load(out.read_text(encoding="utf-8"))
    first = record["companies"][0]
    assert record["companies"][1]["why"] == "slug lever:perdue → HTTP 404"
    assert first["status"] == "proposed" and first["ats_verified"] is False
    assert first["checked"] == "2026-12-15"
    board = yaml.safe_load(first["board"])  # ready to paste into ats_boards.yaml
    assert board == {"company": "Exemple", "ats": "recruitee", "slug": "exemple",
                     "country": "BE"}
    # A partial run replaces its own entries and keeps the others.
    write_proposals([Proposal("Perdue", "FR", status=CUSTOM)], out,
                    datetime(2026, 12, 16).astimezone(), merge_into=["Exemple", "Perdue"])
    record = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert [(e["name"], e["status"]) for e in record["companies"]] == [
        ("Exemple", "proposed"), ("Perdue", "custom")]
    lost = next(e for e in yaml.safe_load(
        (tmp_path / "ats_proposals.yaml").read_text(encoding="utf-8"))["companies"]
        if e["name"] == "Perdue")
    assert "why" not in lost  # no note: nothing to say


def test_the_proposals_file_is_not_a_boards_file():
    """Proposals are never read: ats_boards.yaml stays the only list a source reads."""
    assert not Path("config/ats_boards.yaml").read_text(encoding="utf-8").count(
        "status: proposed")


def test_a_board_already_read_under_another_name_is_not_proposed_twice(tmp_path):
    from job_match.companies.discover import CONFIGURED, mark_configured
    from job_match.companies.proposals import load_proposals

    results = [Proposal("Exemple Cloud", "FR", status=PROPOSED, ats="lever", identifier="Exemple"),
               Proposal("Autre", "BE", status=PROPOSED, ats="recruitee", identifier="autre")]
    mark_configured(results, [("Exemple", "lever", "exemple")])
    assert [p.status for p in results] == [CONFIGURED, PROPOSED]
    assert results[0].board_line() is None
    assert "| Exemple Cloud | 🇫🇷 FR | Lever | `Exemple` | — | déjà lu |" in render(results)
    out = tmp_path / "p.yaml"
    write_proposals(results, out, datetime(2026, 12, 15).astimezone())
    back = load_proposals(out)
    assert [(p.company, p.status, p.ats, p.identifier) for p in back] == [
        ("Exemple Cloud", "already_read", "lever", "Exemple"),
        ("Autre", "proposed", "recruitee", "autre")]
