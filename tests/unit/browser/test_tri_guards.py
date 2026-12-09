"""Tri: one decision per key press, none without a card on screen, and never on an offer
handled somewhere else since the queue was dealt (docs/audit/AUDIT.md, D2 and D3)."""
import copy
import json
from urllib.parse import unquote

import pytest

from job_match.config.schema import Settings
from job_match.dashboard.data import build_dashboard_data
from job_match.persistence.db import Database

EMPTY = {"applications": [], "decisions": [], "skill_overrides": [], "ai_verdicts": [],
         "ai_runs": [], "documents": [], "documents_budget": None}
TRI_READY = ("() => window.JM.track.status === 'ready'"
             " && document.querySelector('#tri-stage .tcard:not(.is-next)')")
END_SHOWN = "() => !document.getElementById('tri-end').hidden"


@pytest.fixture
def dashboard_data(seed_dashboard, request):
    """The shared seed with its offers replaced by `request.param` made-up ones, all above
    the Tri threshold, so a batch (20) can be finished."""
    with Database(path=":memory:") as db:
        seed = seed_dashboard(db)
        data = build_dashboard_data(db, Settings(), seed.now)
    base = data["jobs"][0]
    jobs = []
    for i in range(request.param):
        job = copy.deepcopy(base)
        job.update(id=1000 + i, key=f"france_travail:q{i:02d}", group=None,
                   title=f"Offre {i + 1:02d}", company=f"Société {i:02d}", score=95 - i)
        jobs.append(job)
    data["jobs"] = jobs
    return data, seed


def queue(n):
    return pytest.mark.parametrize("dashboard_data", [n], indirect=True)


def _open_tri(open_dashboard):
    """The Tri with an API that stores what it is sent, as the Worker does; `page.puts` is
    every PUT as (job key, status)."""
    page, errors = open_dashboard(EMPTY, hash_="#tri")
    page.puts = []

    def put(route, request):
        key = unquote(request.url.rsplit("/", 1)[1])
        body = json.loads(request.post_data)
        page.puts.append((key, body.get("status")))
        body.update(job_key=key, updated_at="2026-10-20T08:00:00Z")
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"application": body}))

    def decide(route, request):
        route.fulfill(status=200, content_type="application/json",
                      body='{"decision": {"id": 1, "created_at": "2026-10-20T08:00:00Z"}}')

    page.route("**/api/applications/*", put)
    page.route("**/api/decisions", decide)
    page.wait_for_function(TRI_READY)
    return page, errors


def _queue(page):
    return page.evaluate("() => window.JM.tri.items.map(i => i.row.key)")


@queue(6)
def test_a_held_arrow_key_decides_one_offer_not_the_batch(open_dashboard):
    page, errors = _open_tri(open_dashboard)
    first = _queue(page)[0]
    for _ in range(8):  # one press held down: the first keydown, then auto-repeats
        page.keyboard.down("ArrowLeft")
    page.keyboard.up("ArrowLeft")
    page.wait_for_function("() => window.JM.tri.pos === 1")
    page.wait_for_timeout(300)  # past any card still in flight
    assert page.puts == [(first, "ignored")]
    assert page.evaluate("() => window.JM.tri.pos") == 1
    assert page.locator("#tri-count").inner_text() == "Offre 2 sur 6"
    # a second, separate press decides the second offer
    page.keyboard.press("ArrowRight")
    page.wait_for_function("() => window.JM.tri.pos === 2")
    assert [status for _key, status in page.puts] == ["ignored", "to_apply"]
    assert errors == []


@queue(22)
def test_no_key_decides_an_offer_from_the_batch_end_screen(open_dashboard):
    page, errors = _open_tri(open_dashboard)
    queue = _queue(page)
    for i in range(20):
        page.keyboard.press("ArrowLeft")
        page.wait_for_function(f"() => window.JM.tri.pos === {i + 1}")
    page.wait_for_function(END_SHOWN)
    assert page.locator("#tri-end h2").inner_text() == "Lot 1 terminé"
    assert len(page.puts) == 20
    # no card on screen: the arrows decide nothing, the screen stays until « Lot suivant »
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(400)
    assert len(page.puts) == 20
    assert page.evaluate("() => window.JM.tri.pos") == 20
    assert page.locator("#tri-end").is_visible()
    # the next batch starts on the offer that was waiting, and is decided as usual
    page.locator("#tri-end button", has_text="Lot suivant").click()
    page.wait_for_function(TRI_READY)
    assert page.locator("#tri-count").inner_text() == "Offre 21 sur 22"
    page.keyboard.press("ArrowRight")
    page.wait_for_function("() => window.JM.tri.pos === 21")
    assert page.puts[-1] == (queue[20], "to_apply")
    assert errors == []


@queue(4)
def test_an_offer_handled_in_offres_is_not_dealt_again_nor_overwritten(open_dashboard):
    page, errors = _open_tri(open_dashboard)
    queue = _queue(page)
    sent = queue[1]
    # « Candidature envoyée » on the second queued offer, from the Offres list
    page.evaluate("() => { location.hash = '#offres'; }")
    row = page.locator(f'#jobs-body tr.row[data-key="{sent}"]')
    row.wait_for()
    row.focus()
    page.keyboard.press("a")
    page.wait_for_function(
        "key => (window.JM.track.apps[key] || {}).status === 'applied'", arg=sent)
    assert page.puts == [(sent, "applied")]

    page.evaluate("() => { location.hash = '#tri'; }")
    page.wait_for_function(TRI_READY)
    # the card under the first one is the third offer, not the one already sent
    under = page.locator("#tri-stage .tcard.is-next .tcard-title").text_content()
    assert under.strip().startswith("Offre 03")
    page.keyboard.press("ArrowLeft")
    page.wait_for_function("() => window.JM.tri.pos === 2")  # 0 decided, 1 passed over
    assert page.locator("#tri-stage .tcard:not(.is-next) .tcard-title").inner_text().startswith(
        "Offre 03")
    page.keyboard.press("ArrowLeft")
    page.wait_for_function("() => window.JM.tri.pos === 3")
    page.keyboard.press("ArrowRight")
    page.wait_for_function(END_SHOWN)
    assert page.puts == [(sent, "applied"), (queue[0], "ignored"), (queue[2], "ignored"),
                         (queue[3], "to_apply")]
    assert page.evaluate("key => window.JM.track.apps[key].status", sent) == "applied"
    assert errors == []
