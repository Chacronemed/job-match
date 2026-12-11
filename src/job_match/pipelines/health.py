"""Source health: what each source, and each board of the `ats` source, did in a run, and
when it last worked.

Nothing new is measured here. A run's health is read from what the run already counts
(`by_source`, the adapters' `request_stats` and `board_health`, the outage guard's verdicts,
ADR 0027) and stored in the run summary as `health`; `source_health` then reads the stored
runs to say, per source and per board, its status at the latest collection, its last
attempt and its last success. Runs stored before `health` existed are read from the
counters they do carry, and say `unknown` where those cannot tell.

Statuses (`HealthStatus`): ok, degraded, blocked, limited, unavailable, skipped, unknown.
Everything here is pure: counters and stored summaries in, plain dicts out.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from job_match.adapters.jobs.base import HealthStatus, RequestStats
from job_match.domain.models import RunRecord
from job_match.pipelines.outage import BOARD_EMPTY, SourceOutage, outages_of, source_label

OK = HealthStatus.OK
DEGRADED = HealthStatus.DEGRADED
BLOCKED = HealthStatus.BLOCKED
LIMITED = HealthStatus.LIMITED
UNAVAILABLE = HealthStatus.UNAVAILABLE
SKIPPED = HealthStatus.SKIPPED
UNKNOWN = HealthStatus.UNKNOWN

# The page's words; assets/runs.js keeps the same map (a test compares them).
STATUS_TEXT: dict[str, str] = {
    OK: "OK",
    DEGRADED: "Dégradé",
    BLOCKED: "Bloqué",
    LIMITED: "Limité",
    UNAVAILABLE: "Indisponible",
    SKIPPED: "Sauté",
    UNKNOWN: "Inconnu",
}
# The source answered something usable: what « dernier succès » means.
SUCCESS = frozenset({OK, LIMITED, DEGRADED})
# No usable answer at all: what the dashboard's banner is about.
DOWN = frozenset({UNAVAILABLE, BLOCKED})
# The sources whose loss empties the Tri. The banner speaks for these only: one board
# among sixty failing is a line in Exécutions, not an alarm.
IMPORTANT_SOURCES: tuple[str, ...] = ("france_travail", "ats")
HISTORY_RUNS = 30

_WORKDAY_STATUS = {"ok": OK, "capped": LIMITED, "skipped": SKIPPED, "blocked": BLOCKED,
                   "error": UNAVAILABLE}


def board_of(source_job_id: str, boards: Iterable[str]) -> str | None:
    """The board ("<ats>:<board id>") an offer of a board source belongs to: its id starts
    with the board's key, as `SourceOutage.covers` reads it."""
    head = source_job_id.rsplit(":", 1)[0]
    known = boards if isinstance(boards, (set, frozenset, dict)) else set(boards)
    if head in known:
        return head
    return next((b for b in known if source_job_id.startswith(b + ":")), None)


def _source_status(
    fetched: int,
    stats: RequestStats | None,
    fetch_failed: bool,
    outage: SourceOutage | None,
    boards: Sequence[Mapping],
    note: tuple[str, str] | None,
) -> tuple[str, str]:
    """(status, reason) of one source for one run; the first rule that applies."""
    failed = stats.failed if stats else 0
    attempted = stats.attempted if stats else 0
    if note is not None and note[0] == BLOCKED and fetched == 0:
        return BLOCKED, note[1]
    if outage is not None:
        return UNAVAILABLE, outage.reason
    if fetch_failed and fetched == 0:
        return UNAVAILABLE, "la collecte a échoué avant la première offre"
    if note is not None and note[0] == LIMITED:
        return LIMITED, note[1]
    read = [b for b in boards if b.get("status") != SKIPPED]
    bad = [b for b in read if b.get("status") in DOWN]
    if read and len(bad) == len(read):
        return UNAVAILABLE, f"aucun des {len(read)} boards lus n’a répondu"
    partial = [b for b in read if b.get("status") in (DEGRADED, LIMITED)]
    if bad or partial:
        n = len(bad) + len(partial)
        return DEGRADED, f"{n} board(s) sur {len(read)} en échec ou lus en partie"
    if fetch_failed:
        return DEGRADED, "la collecte s’est arrêtée en route"
    if failed:
        return DEGRADED, f"{failed} requête(s) en échec sur {attempted}"
    return OK, ""


def run_health(
    by_source: Mapping[str, Mapping[str, int]],
    request_stats: Mapping[str, RequestStats | None],
    outages: Sequence[SourceOutage],
    *,
    fetch_failed: Iterable[str] = (),
    notes: Mapping[str, tuple[str, str] | None] | None = None,
    new: Mapping[str, int] | None = None,
    board_reports: Mapping[str, Sequence[Mapping]] | None = None,
    board_counts: Mapping[str, Mapping[str, Mapping[str, int]]] | None = None,
) -> list[dict]:
    """One entry per source that ran, each followed by its boards:
    `{source, board, label, status, reason, fetched, new, eligible, failed}` (`board` is
    None on the source's own line; a board also carries `listed`).

    `fetch_failed`: the sources whose fetch raised. `notes`: the adapters' `health_note`
    (access refused, quota reached). `new`: offers stored for the first
    time, per source. `board_reports`: the adapter's `board_health`. `board_counts`: source
    → board → {new, eligible}, counted by the pipeline."""
    failed_fetch = set(fetch_failed)
    out: list[dict] = []
    for source in sorted(by_source):
        counts = by_source[source]
        stats = request_stats.get(source)
        whole = next((o for o in outages if o.source == source and o.whole_source), None)
        empty = {b: o.reason for o in outages
                 if o.source == source and o.kind == BOARD_EMPTY for b in o.boards}
        boards = []
        for report in (board_reports or {}).get(source) or ():
            key = str(report.get("board", ""))
            per = ((board_counts or {}).get(source) or {}).get(key) or {}
            status, reason = str(report.get("status") or UNKNOWN), str(report.get("reason") or "")
            if key in empty and status == OK:
                # Listed nothing after a full previous run (ADR 0027): down, not empty.
                status, reason = UNAVAILABLE, "0 offre listée après un run précédent plein"
            boards.append({
                "source": source, "board": key, "label": str(report.get("company") or key),
                "status": status, "reason": reason,
                "listed": int(report.get("listed") or 0),
                "fetched": int(report.get("fetched") or 0),
                "new": int(per.get("new", 0)), "eligible": int(per.get("eligible", 0)),
            })
        fetched = int(counts.get("fetched", 0) or 0)
        status, reason = _source_status(
            fetched, stats, source in failed_fetch, whole, boards, (notes or {}).get(source))
        out.append({
            "source": source, "board": None, "label": source_label(source),
            "status": str(status), "reason": reason, "fetched": fetched,
            "new": int((new or {}).get(source, 0)),
            "eligible": int(counts.get("eligible", 0) or 0),
            "failed": stats.failed if stats else 0,
        })
        out.extend(boards)
    return out


def _legacy_health(summary: Mapping) -> list[dict]:
    """A run stored before `health` existed, read from what it does carry: a whole-source
    outage is `unavailable`, a source that fetched something is `ok`, the Workday boards
    keep their status; everything else is `unknown` (a failed board was stored as 0)."""
    outages = outages_of(summary)
    out: list[dict] = []
    for source, counts in sorted((summary.get("by_source") or {}).items()):
        fetched = int((counts or {}).get("fetched", 0) or 0)
        whole = next((o for o in outages if o.source == source and o.whole_source), None)
        status = UNAVAILABLE if whole else (OK if fetched else UNKNOWN)
        out.append({"source": source, "board": None, "label": source_label(source),
                    "status": str(status), "reason": whole.reason if whole else "",
                    "fetched": fetched, "eligible": int((counts or {}).get("eligible", 0) or 0)})
        down = {b for o in outages if o.source == source for b in o.boards}
        workday = {str(b.get("board")): b for b in summary.get("workday_boards") or []
                   if isinstance(b, Mapping)} if source == "ats" else {}
        listed = dict((summary.get("by_board") or {}).get(source) or {})
        for key in sorted({*listed, *workday}):
            wd = workday.get(key)
            if wd is not None:
                status = _WORKDAY_STATUS.get(str(wd.get("status")), UNKNOWN)
            elif key in down:
                status = UNAVAILABLE
            else:
                status = OK if int(listed.get(key) or 0) else UNKNOWN
            out.append({"source": source, "board": key,
                        "label": str((wd or {}).get("company") or key),
                        "status": str(status), "reason": "",
                        "listed": int(listed.get(key) or 0)})
    return out


def health_of(summary: Mapping) -> list[dict]:
    """The health entries of a stored run summary, whatever its age."""
    stored = summary.get("health")
    if isinstance(stored, list) and stored:
        return [e for e in stored if isinstance(e, Mapping)]
    return _legacy_health(summary)


def source_health(runs: Sequence[RunRecord], limit: int = HISTORY_RUNS) -> dict:
    """Per source and per board, over the last `limit` stored jobs runs (`runs` newest
    first): the status, reason and counters of the latest collection, `last_attempt` (the
    newest run that read it) and `last_success` (the newest run where it answered), both
    ISO dates or None when no run of the window qualifies.

    A source seen in the window but absent from the latest run is `skipped`: it was not
    launched (not enabled, no key). A board absent from the latest run is not listed: it
    left the config."""
    jobs_runs = [r for r in runs if r.pipeline == "jobs"][:limit]
    if not jobs_runs:
        return {"runs": 0, "latest": None, "sources": []}
    units: dict[tuple[str, str | None], dict] = {}
    for index, record in enumerate(jobs_runs):
        when = record.started_at.isoformat()
        for entry in health_of(record.summary):
            key = (str(entry.get("source")), entry.get("board"))
            status = str(entry.get("status") or UNKNOWN)
            unit = units.get(key)
            if unit is None:
                if key[1] is not None and index:
                    continue  # a board the latest run no longer has
                unit = units[key] = {
                    **entry, "status": status if index == 0 else str(SKIPPED),
                    "reason": entry.get("reason", "") if index == 0
                    else "pas lancée à la dernière collecte",
                    "last_attempt": None, "last_success": None,
                }
                if index:
                    for counter in ("fetched", "new", "eligible", "failed"):
                        unit.pop(counter, None)
            if unit["last_attempt"] is None and status != SKIPPED:
                unit["last_attempt"] = when
            if unit["last_success"] is None and status in SUCCESS:
                unit["last_success"] = when
    sources = []
    for (source, board), unit in units.items():
        if board is not None:
            continue
        boards = [u for (s, b), u in units.items() if s == source and b is not None]
        sources.append({**unit, "important": source in IMPORTANT_SOURCES, "boards": boards})
    rank = {name: i for i, name in enumerate(IMPORTANT_SOURCES)}
    sources.sort(key=lambda s: (rank.get(s["source"], len(rank)), s["source"]))
    return {"runs": len(jobs_runs), "latest": jobs_runs[0].started_at.isoformat(),
            "sources": sources}


def important_down(health: Mapping) -> list[dict]:
    """The important sources that gave no usable answer at the latest collection."""
    return [s for s in health.get("sources") or []
            if s.get("important") and s.get("status") in DOWN]
