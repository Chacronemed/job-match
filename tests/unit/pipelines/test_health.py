"""Source health (pipelines/health.py): the status of a source and of a board for one run,
then last attempt and last success across the stored runs. Made-up counters only."""
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from job_match.adapters.jobs.base import HealthStatus, RequestStats
from job_match.domain.models import RunRecord
from job_match.pipelines.health import (
    STATUS_TEXT,
    board_of,
    health_of,
    important_down,
    run_health,
    source_health,
)
from job_match.pipelines.outage import BOARD_EMPTY, NO_RESULTS, SourceOutage

NOW = datetime(2026, 12, 9, 7, 0, tzinfo=UTC)
FT = {"france_travail": {"fetched": 120, "eligible": 14}}


def _source(health: list[dict], name: str = "france_travail") -> dict:
    return next(e for e in health if e["source"] == name and e["board"] is None)


def _board(company: str, status: str = "ok", reason: str = "", listed: int = 5,
           fetched: int = 5) -> dict:
    return {"board": f"greenhouse:{company.lower()}", "company": company, "status": status,
            "reason": reason, "listed": listed, "fetched": fetched}


def test_every_status_has_its_word_and_the_page_uses_the_same_ones():
    assert set(STATUS_TEXT) == set(HealthStatus)
    js = Path("src/job_match/dashboard/assets/runs.js").read_text(encoding="utf-8")
    block = re.search(r"var HEALTH_TEXT = \{(.*?)\};", js, re.S).group(1)
    assert dict(re.findall(r'(\w+): "([^"]*)"', block)) == STATUS_TEXT


# ---------- one run ----------

def test_a_source_that_answered_is_ok_with_its_counters():
    health = run_health(FT, {"france_travail": RequestStats(13, 0)}, [],
                        new={"france_travail": 9})
    assert health == [{
        "source": "france_travail", "board": None, "label": "France Travail", "status": "ok",
        "reason": "", "fetched": 120, "new": 9, "eligible": 14, "failed": 0}]


def test_an_empty_answer_without_a_failure_is_ok_not_unknown():
    health = run_health({"jooble": {"fetched": 0}}, {"jooble": RequestStats(4, 0)}, [])
    assert _source(health, "jooble")["status"] == "ok"


def test_some_failed_requests_make_a_source_degraded():
    entry = _source(run_health(FT, {"france_travail": RequestStats(13, 2)}, []))
    assert (entry["status"], entry["failed"]) == ("degraded", 2)
    assert entry["reason"] == "2 requête(s) en échec sur 13"


def test_a_fetch_that_stopped_halfway_is_degraded_and_one_that_gave_nothing_unavailable():
    halfway = run_health(FT, {}, [], fetch_failed={"france_travail"})
    assert _source(halfway)["status"] == "degraded"
    nothing = run_health({"france_travail": {"fetched": 0}}, {}, [],
                         fetch_failed={"france_travail"})
    assert _source(nothing)["status"] == "unavailable"


def test_a_source_the_outage_guard_read_as_down_is_unavailable_with_the_guards_reason():
    outage = SourceOutage("france_travail", NO_RESULTS, "0 offre récupérée, contre 143")
    entry = _source(run_health({"france_travail": {"fetched": 0}}, {}, [outage]))
    assert (entry["status"], entry["reason"]) == ("unavailable", "0 offre récupérée, contre 143")


def test_a_refused_access_is_blocked_and_a_quota_is_limited():
    note = (HealthStatus.BLOCKED, "accès refusé (HTTP 401 ou 403)")
    blocked = run_health({"france_travail": {"fetched": 0}},
                         {"france_travail": RequestStats(1, 1)}, [],
                         fetch_failed={"france_travail"}, notes={"france_travail": note})
    assert _source(blocked)["status"] == "blocked"
    quota = run_health(FT, {"france_travail": RequestStats(9, 1)}, [],
                       fetch_failed={"france_travail"},
                       notes={"france_travail": (HealthStatus.LIMITED, "quota atteint")})
    assert (_source(quota)["status"], _source(quota)["reason"]) == ("limited", "quota atteint")


def test_boards_carry_their_own_status_and_what_the_pipeline_counted():
    reports = [_board("Alpha"), _board("Beta", "unavailable", "HTTP 503", 0, 0),
               _board("Gamma", "skipped", "prochaine lecture dans 3 j", 0, 0)]
    health = run_health(
        {"ats": {"fetched": 5, "eligible": 2}}, {"ats": RequestStats(2, 1)}, [],
        new={"ats": 3}, board_reports={"ats": reports},
        board_counts={"ats": {"greenhouse:alpha": {"new": 3, "eligible": 2}}})

    source = _source(health, "ats")
    assert source["status"] == "degraded"  # one board of the two read failed
    assert source["reason"] == "1 board(s) sur 2 en échec ou lus en partie"
    boards = {e["label"]: e for e in health if e["board"]}
    assert boards["Alpha"] == {
        "source": "ats", "board": "greenhouse:alpha", "label": "Alpha", "status": "ok",
        "reason": "", "listed": 5, "fetched": 5, "new": 3, "eligible": 2}
    assert (boards["Beta"]["status"], boards["Beta"]["reason"]) == ("unavailable", "HTTP 503")
    assert boards["Gamma"]["status"] == "skipped"


def test_a_source_whose_read_boards_all_failed_is_unavailable_skipped_ones_aside():
    reports = [_board("Alpha", "unavailable", "HTTP 503", 0, 0),
               _board("Beta", "blocked", "anti-robot", 0, 0), _board("Gamma", "skipped")]
    health = run_health({"ats": {"fetched": 0}}, {"ats": RequestStats(2, 2)}, [],
                        board_reports={"ats": reports})
    assert _source(health, "ats")["status"] == "unavailable"


def test_a_board_listing_nothing_after_a_full_run_is_unavailable_not_empty():
    outage = SourceOutage("ats", BOARD_EMPTY, "1 board(s) à 0 offre",
                          boards=("greenhouse:alpha",))
    health = run_health({"ats": {"fetched": 4}}, {}, [outage],
                        board_reports={"ats": [_board("Alpha", listed=0, fetched=0),
                                               _board("Beta")]})
    boards = {e["label"]: e["status"] for e in health if e["board"]}
    assert boards == {"Alpha": "unavailable", "Beta": "ok"}
    assert _source(health, "ats")["status"] == "degraded"  # one board down, not the source


@pytest.mark.parametrize("job_id, expected", [
    ("greenhouse:alpha:123", "greenhouse:alpha"),
    ("workday:thales.Careers:R:1", "workday:thales.Careers"),  # an id with a colon
    ("lever:unknown:9", None),
])
def test_board_of_reads_the_board_from_the_offer_id(job_id, expected):
    assert board_of(job_id, {"greenhouse:alpha", "workday:thales.Careers"}) == expected


# ---------- the stored runs ----------

def _run(days_ago: int, summary: dict, pipeline: str = "jobs") -> RunRecord:
    at = NOW - timedelta(days=days_ago)
    return RunRecord(id=100 - days_ago, pipeline=pipeline, started_at=at, finished_at=at,
                     summary=summary)


def _stored(ft_status: str, board_status: str | None = "ok") -> dict:
    health = [{"source": "france_travail", "board": None, "label": "France Travail",
               "status": ft_status, "reason": "", "fetched": 100, "new": 7, "eligible": 9,
               "failed": 0},
              {"source": "ats", "board": None, "label": "Pages carrière (ATS)",
               "status": "ok", "reason": "", "fetched": 5, "new": 1, "eligible": 1, "failed": 0}]
    if board_status is not None:
        health.append({"source": "ats", "board": "greenhouse:alpha", "label": "Alpha",
                       "status": board_status, "reason": "", "listed": 5, "fetched": 5,
                       "new": 1, "eligible": 1})
    return {"health": health}


def test_last_attempt_and_last_success_come_from_the_stored_runs():
    runs = [_run(0, _stored("unavailable", "skipped")), _run(1, _stored("blocked", "unavailable")),
            _run(2, _stored("ok", "ok"))]
    health = source_health(runs)

    assert (health["runs"], health["latest"]) == (3, NOW.isoformat())
    assert [s["source"] for s in health["sources"]] == ["france_travail", "ats"]
    ft = health["sources"][0]
    assert (ft["status"], ft["important"]) == ("unavailable", True)
    assert ft["last_attempt"] == NOW.isoformat()
    assert ft["last_success"] == (NOW - timedelta(days=2)).isoformat()
    board = health["sources"][1]["boards"][0]
    assert board["status"] == "skipped"  # not read today
    assert board["last_attempt"] == (NOW - timedelta(days=1)).isoformat()  # read, and failed
    assert board["last_success"] == (NOW - timedelta(days=2)).isoformat()
    assert [s["source"] for s in important_down(health)] == ["france_travail"]


def test_no_success_in_the_window_is_none_never_a_made_up_date():
    health = source_health([_run(0, _stored("unavailable")), _run(1, _stored("unavailable"))])
    assert health["sources"][0]["last_success"] is None


def test_a_source_not_launched_at_the_latest_collection_is_skipped_without_counters():
    latest = {"health": [e for e in _stored("ok")["health"] if e["source"] == "ats"]}
    health = source_health([_run(0, latest), _run(1, _stored("ok"))])
    ft = next(s for s in health["sources"] if s["source"] == "france_travail")
    assert (ft["status"], ft["reason"]) == ("skipped", "pas lancée à la dernière collecte")
    assert ft["last_success"] == (NOW - timedelta(days=1)).isoformat()
    assert "fetched" not in ft and "new" not in ft
    assert important_down(health) == []  # not launched is not down


def test_a_board_that_left_the_config_is_not_listed_and_a_reprocess_is_not_a_collection():
    runs = [_run(0, _stored("ok", None)), _run(0, _stored("unavailable"), "jobs_reprocess"),
            _run(1, _stored("ok", "ok"))]
    health = source_health(runs)
    assert health["runs"] == 2
    assert health["sources"][0]["status"] == "ok"
    assert health["sources"][1]["boards"] == []


def test_no_stored_collection_gives_an_empty_health():
    assert source_health([]) == {"runs": 0, "latest": None, "sources": []}
    assert source_health([_run(0, {}, "funding")])["sources"] == []


def test_a_run_stored_before_health_existed_is_read_from_its_counters():
    summary = {
        "by_source": {"france_travail": {"fetched": 0, "eligible": 0},
                      "ats": {"fetched": 6, "eligible": 2}, "jooble": {"fetched": 0}},
        "outages": [SourceOutage("france_travail", NO_RESULTS, "0 offre").as_dict(),
                    SourceOutage("ats", BOARD_EMPTY, "x", boards=("lever:beta",)).as_dict()],
        "by_board": {"ats": {"greenhouse:alpha": 6, "lever:beta": 0, "ashby:gamma": 0}},
        "workday_boards": [{"board": "workday:d.Jobs", "company": "Delta", "status": "capped"}],
    }
    health = {(e["source"], e["board"]): e["status"] for e in health_of(summary)}
    assert health == {
        ("france_travail", None): "unavailable",
        ("ats", None): "ok",
        ("jooble", None): "unknown",  # 0 offers and nothing says why
        ("ats", "greenhouse:alpha"): "ok",
        ("ats", "lever:beta"): "unavailable",
        ("ats", "ashby:gamma"): "unknown",  # stored as 0: empty or failed, it cannot tell
        ("ats", "workday:d.Jobs"): "limited",
    }
