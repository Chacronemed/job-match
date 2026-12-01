"""The experience badge and the salary signal in a real browser: years the source declares
show as a number with their origin, and « probablement senior » is said next to the missing
years, with its penalty as a line of the score ledger."""
import pytest

from job_match.config.schema import Settings
from job_match.dashboard.data import build_dashboard_data
from job_match.persistence.db import Database

ROWS = "#jobs-body tr.row"
READY = "() => document.querySelector('#track-banner').hidden && window.JM.track.status === 'ready'"
SENIOR_LINE = "Probably senior: minimum salary 58000 EUR (-10)"


def _api():
    return {"applications": [], "decisions": [], "skill_overrides": [], "ai_verdicts": [],
            "ai_runs": [], "documents": [], "documents_budget": None}


@pytest.fixture
def dashboard_data(seed_dashboard):
    """The shared seed, with what the pipeline writes since the fix: the strong offer's
    years come from the source's field (6 months), the eligible one has no years and a high
    minimum salary."""
    with Database(path=":memory:") as db:
        seed = seed_dashboard(db)
        data = build_dashboard_data(db, Settings(), seed.now)
    by_id = {j["id"]: j for j in data["jobs"]}
    declared = by_id[seed.strong]
    declared["required_years"] = 0.5
    declared["why"]["experience"].update(
        required_years=0.5, basis="declared", sentence="6 Mois - sur un poste similaire"
    )
    senior = by_id[seed.eligible]
    senior["probably_senior"] = True
    senior["score"] -= 10
    senior["explanations"].append(SENIOR_LINE)
    senior["why"]["experience"].update(probably_senior=True, salary_min=58000.0)
    return data, seed


def _open(open_dashboard, key):
    page, errors = open_dashboard(_api(), hash_="#offres")
    page.wait_for_selector(ROWS)
    page.wait_for_function(READY)
    page.locator(f'{ROWS}[data-key="{key}"]').click()
    page.wait_for_function(f"() => decodeURIComponent(location.hash).includes('fiche={key}')")
    return page, errors


def _key(data, job_id):
    return next(j["key"] for j in data["jobs"] if j["id"] == job_id)


def test_declared_months_show_as_years_with_their_origin(open_dashboard, dashboard_data):
    data, seed = dashboard_data
    page, errors = _open(open_dashboard, _key(data, seed.strong))
    assert page.locator("#record .record-tags .pill", has_text="0,5 an requis").count() == 1
    gate = page.locator("#record .why-line.gate")
    assert "0,5 an requis" in gate.locator(".why-name").inner_text()
    assert gate.locator(".why-basis").inner_text() == "champ expérience de l’annonce"
    assert gate.locator(".why-ev").inner_text() == "6 Mois - sur un poste similaire"
    assert errors == []


def test_probably_senior_is_said_on_the_badge_and_in_the_ledger(open_dashboard, dashboard_data):
    data, seed = dashboard_data
    page, errors = _open(open_dashboard, _key(data, seed.eligible))
    pill = page.locator("#record .record-tags .pill", has_text="Années non précisées")
    assert pill.inner_text() == "Années non précisées · probablement senior"
    assert page.locator("#record .why-line.gate .tag", has_text="probablement senior").count() == 1
    down = page.locator("#record .why-line.down", has_text="probablement senior")
    assert down.count() == 1
    assert "58" in down.inner_text() and "10" in down.locator(".why-w").inner_text()
    assert errors == []
