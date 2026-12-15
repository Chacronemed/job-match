"""The market badge in a real browser (ADR 0032): 🇧🇪 and « Remote UK-EU » next to the
title, « À vérifier » for a remote UK offer that does not say France is fine, 🇫🇷 in the
line under a French offer; the same badges on the Tri card and the record. Made-up data."""
import pytest

from job_match.config.schema import Settings
from job_match.dashboard.data import build_dashboard_data
from job_match.persistence.db import Database

ROWS = "#jobs-body tr.row"
READY = "() => window.JM.track.status === 'ready'"
TRI_READY = READY + " && document.querySelector('#tri-stage .tcard:not(.is-next)')"
EMPTY = {"applications": [], "decisions": [], "skill_overrides": [], "ai_verdicts": [],
         "ai_runs": [], "documents": [], "documents_budget": None}


@pytest.fixture
def dashboard_data(seed_dashboard):
    """The shared seed: the strong offer in Gent, the eligible one remote UK to verify."""
    with Database(path=":memory:") as db:
        seed = seed_dashboard(db)
        data = build_dashboard_data(db, Settings(), seed.now)
    by_id = {j["id"]: j for j in data["jobs"]}
    by_id[seed.strong].update(market="BE", location="Gent, Belgium", department=None)
    by_id[seed.eligible].update(market="REMOTE", location="Remote - UK",
                                remote_check="to_verify", department=None,
                                remote_evidence="Remote - UK")
    return data, seed


def _key(data, job_id):
    return next(j["key"] for j in data["jobs"] if j["id"] == job_id)


def test_offres_rows_show_the_market(open_dashboard, dashboard_data):
    data, seed = dashboard_data
    page, errors = open_dashboard(EMPTY, hash_="#offres")
    page.wait_for_selector(ROWS)
    page.wait_for_function(READY)
    be = page.locator(f'{ROWS}[data-key="{_key(data, seed.strong)}"]')
    assert be.locator(".badge-market").inner_text() == "🇧🇪"
    assert be.locator(".badge-market").get_attribute("title") == "Belgique"
    uk = page.locator(f'{ROWS}[data-key="{_key(data, seed.eligible)}"]')
    assert uk.locator(".badge-market").inner_text() == "Remote UK-EU"
    verify = uk.locator(".badge-verify")
    assert verify.inner_text() == "À vérifier"
    assert "candidat basé en France" in verify.get_attribute("title")
    fr = page.locator(f'{ROWS}[data-key="{_key(data, seed.stretch)}"]')
    assert fr.locator(".badge-market").count() == 0
    assert fr.locator(".row-meta").inner_text().count("🇫🇷") == 1
    assert errors == []


def test_record_and_tri_card_carry_the_badges(open_dashboard, dashboard_data):
    data, seed = dashboard_data
    page, errors = open_dashboard(EMPTY, hash_="#offres")
    page.wait_for_selector(ROWS)
    page.wait_for_function(READY)
    key = _key(data, seed.eligible)
    page.locator(f'{ROWS}[data-key="{key}"]').click()
    page.wait_for_function(f"() => decodeURIComponent(location.hash).includes('fiche={key}')")
    tags = page.locator("#record .record-tags")
    assert tags.locator(".badge-market").inner_text() == "Remote UK-EU"
    assert tags.locator(".badge-verify").inner_text() == "À vérifier"
    assert errors == []


@pytest.mark.parametrize("viewport", [(1440, 900), (390, 844)])
def test_tri_card_badges_fit(open_dashboard, dashboard_data, viewport):
    page, errors = open_dashboard(EMPTY, hash_="#tri", viewport=viewport)
    page.wait_for_function(TRI_READY)
    card = page.locator("#tri-stage .tcard:not(.is-next)")
    badge = card.locator(".tcard-badges .badge-market")
    assert badge.count() == 1
    box, card_box = badge.bounding_box(), card.bounding_box()
    assert box["x"] + box["width"] <= card_box["x"] + card_box["width"] + 0.5
    assert errors == []
