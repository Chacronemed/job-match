"""Source health on the page: the « Santé des sources » block of Exécutions, the banner when
an important source is down, the sidebar's last collection. Made-up health only."""
import pytest

from job_match.config.schema import Settings
from job_match.dashboard.data import build_dashboard_data
from job_match.persistence.db import Database

API = {"applications": [], "decisions": [], "skill_overrides": [], "ai_verdicts": [],
       "ai_runs": [], "documents": [], "documents_budget": None}
LATEST = "2026-10-04T07:00:00+00:00"
BEFORE = "2026-10-03T07:00:00+00:00"
OVERFLOW = "() => document.documentElement.scrollWidth - window.innerWidth"


def _source(source, label, status="ok", reason="", last_success=LATEST, boards=(), **counts):
    return {"source": source, "board": None, "label": label, "status": status,
            "reason": reason, "important": True, "last_attempt": LATEST,
            "last_success": last_success, "boards": list(boards),
            "fetched": 120, "new": 9, "eligible": 14, "failed": 0, **counts}


def _board(label, status="ok", reason="", last_success=LATEST, **counts):
    return {"source": "ats", "board": f"greenhouse:{label.lower()}", "label": label,
            "status": status, "reason": reason, "last_attempt": LATEST,
            "last_success": last_success, "listed": 6, "fetched": 4, "new": 1, "eligible": 1,
            **counts}


def _health(ft_status="ok", ft_reason="", ft_success=LATEST, beta="ok"):
    boards = [_board("Alpha"), _board("Beta", beta, "HTTP 503" if beta != "ok" else "",
                                      BEFORE if beta != "ok" else LATEST),
              _board("Gamma", "skipped", "prochaine lecture dans 3 j", BEFORE)]
    return {"runs": 30, "latest": LATEST, "sources": [
        _source("france_travail", "France Travail", ft_status, ft_reason, ft_success,
                failed=3 if ft_status != "ok" else 0),
        _source("ats", "Pages carrière (ATS)", "degraded" if beta != "ok" else "ok",
                "1 board(s) sur 2 en échec ou lus en partie" if beta != "ok" else "",
                boards=boards, fetched=10, new=2, eligible=2),
    ]}


@pytest.fixture
def dashboard_data(seed_dashboard, request):
    """The shared seed with the health of `request.param` and no outage on its runs: each
    test states the health it shows."""
    with Database(path=":memory:") as db:
        seed = seed_dashboard(db)
        data = build_dashboard_data(db, Settings(), seed.now)
    for run in data["runs"]:
        run["outages"] = []
    data["health"] = request.param
    return data, seed


def health(**kwargs):
    return pytest.mark.parametrize("dashboard_data", [_health(**kwargs)], indirect=True)


@health()
def test_healthy_sources_show_no_banner_and_one_line_each_in_executions(open_dashboard):
    page, errors = open_dashboard(API, hash_="#executions")
    page.wait_for_selector("#health .health-row")

    assert page.locator("#source-banner").is_hidden()
    rows = page.locator("#health .health-row")
    assert rows.count() == 2
    ft = rows.nth(0)
    assert ft.get_attribute("data-source") == "france_travail"
    assert ft.locator(".health-status").inner_text() == "OK"
    text = ft.locator(".health-meta").inner_text()
    assert "dernière lecture 04 oct. 2026" in text and "dernier succès 04 oct. 2026" in text
    assert "120 récupérées, 9 nouvelles, 14 éligibles" in text
    assert "échec" not in text  # no failed request: none shown
    fold = rows.nth(1).locator("details.health-boards")
    assert fold.locator("summary").inner_text() == "Par board (3) : 1 sauté, 2 OK"
    assert fold.evaluate("d => d.open") is False  # nothing to look at: folded
    assert "Dernière collecte réussie" in page.locator("#last-run").inner_text()
    assert errors == []


@health(ft_status="unavailable", ft_reason="0 offre récupérée, contre 143 en moyenne",
        ft_success=BEFORE)
def test_an_important_source_down_raises_the_banner_on_every_view(open_dashboard):
    page, errors = open_dashboard(API, hash_="#tri")
    banner = page.locator("#source-banner")
    banner.wait_for(state="visible")
    text = banner.inner_text()
    assert "France Travail : aucune réponse à la dernière collecte" in text
    assert "pas de nouvelle offre de cette source" in text
    assert "Dernier succès le 03/10." in text
    assert "Dernière collecte : France Travail indisponible" in page.locator(
        "#last-run").inner_text()

    banner.get_by_role("link", name="Voir le détail").click()
    page.wait_for_selector("#health .health-row")
    assert banner.is_visible()  # the banner follows the views
    ft = page.locator("#health .health-row[data-source='france_travail']")
    assert ft.locator(".health-status").inner_text() == "Indisponible"
    assert ft.locator(".health-reason").inner_text() == "0 offre récupérée, contre 143 en moyenne"
    assert "3 requêtes en échec" in ft.locator(".health-meta").inner_text()
    assert errors == []


@health(ft_status="blocked", ft_reason="accès refusé (HTTP 401 ou 403)", ft_success=None)
def test_a_refused_access_is_said_as_such_and_no_success_is_not_a_date(open_dashboard):
    page, errors = open_dashboard(API, hash_="#executions")
    text = page.locator("#source-banner").inner_text()
    assert "France Travail : accès refusé à la dernière collecte" in text
    assert "Aucun succès sur les 30 dernières collectes." in text
    ft = page.locator("#health .health-row[data-source='france_travail']")
    assert ft.locator(".health-status").inner_text() == "Bloqué"
    assert "dernier succès aucun sur les 30 dernières collectes" in ft.locator(
        ".health-meta").inner_text()
    assert errors == []


@health(beta="unavailable")
def test_one_board_down_is_a_line_in_executions_not_a_banner(open_dashboard):
    page, errors = open_dashboard(API, hash_="#executions")
    page.wait_for_selector("#health .health-row")

    assert page.locator("#source-banner").is_hidden()
    assert "Dernière collecte réussie" in page.locator("#last-run").inner_text()
    ats = page.locator("#health .health-row[data-source='ats']")
    assert ats.locator(".health-head .health-status").inner_text() == "Dégradé"
    # The board that needs a look is in view, the others stay folded.
    issues = ats.locator(".health-issues li")
    assert issues.count() == 1 and issues.first.is_visible()
    assert issues.first.get_attribute("data-board") == "greenhouse:beta"
    first = issues.first.text_content()
    assert "Beta : Indisponible (HTTP 503)" in first and "dernier succès 03 oct. 2026" in first
    assert "listées" not in first  # it did not answer: no counter to show
    fold = ats.locator("details.health-boards")
    assert fold.evaluate("d => d.open") is False
    assert fold.locator("summary").inner_text() == "Par board (3) : 1 indisponible, 1 sauté, 1 OK"
    fold.locator("summary").click()
    lines = fold.locator("li")
    assert [li.get_attribute("data-status") for li in lines.all()] == ["skipped", "ok"]
    assert "6 listées, 4 récupérées, 1 nouvelle, 1 éligible" in lines.nth(1).text_content()
    assert errors == []


@health(ft_status="unavailable", ft_reason="0 offre récupérée", ft_success=BEFORE,
        beta="unavailable")
@pytest.mark.parametrize("view", ["tri", "offres", "executions"])
def test_the_banner_and_the_block_fit_a_phone(open_dashboard, view):
    page, errors = open_dashboard(API, hash_="#" + view, viewport=(390, 844))
    page.locator("#source-banner").wait_for(state="visible")
    assert page.evaluate(OVERFLOW) <= 0
    banner = page.locator("#source-banner").bounding_box()
    assert banner["x"] >= 0 and banner["x"] + banner["width"] <= 390
    if view == "tri":  # the banner takes its room from the card, never from the actions
        bar = page.locator("#tri-bar").bounding_box()
        tabbar = page.locator("#tabbar").bounding_box()
        assert bar["y"] + bar["height"] <= tabbar["y"] + 1
    assert errors == []
