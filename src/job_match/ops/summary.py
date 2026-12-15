"""What the daily run tells the person who did not read the log.

- `append_step_summary` writes Markdown to `$GITHUB_STEP_SUMMARY` (the job summary GitHub
  shows on the run page); outside Actions it does nothing. Aggregates only: the log is public.
- `jobs_markdown`, `digest_markdown`, `failure_markdown`: the blocks the CLI commands append.
- `silent_sources`: the sources that returned nothing in each of the last N jobs runs, the
  condition for the alert email (`job-match ops check-sources`).
- `outage_alerts`: the sources the latest run read as down (ADR 0027) and not yet announced
  today, the condition for the second alert email of the same command.
"""
from __future__ import annotations

import os
from pathlib import Path

from job_match.adapters.jobs.workday import BLOCKED, CAPPED, OK, SKIPPED, STATUS_TEXT
from job_match.domain.models import RunRecord, RunSummary
from job_match.pipelines.health import OK as HEALTH_OK
from job_match.pipelines.health import SKIPPED as HEALTH_SKIPPED
from job_match.pipelines.health import STATUS_TEXT as HEALTH_TEXT
from job_match.pipelines.outage import SourceOutage, banner, outages_of

DEFAULT_SILENT_DAYS = 3


def append_step_summary(markdown: str) -> bool:
    """Append to the job summary when running in GitHub Actions; False when not."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return False
    with Path(path).open("a", encoding="utf-8") as fh:
        fh.write(markdown.rstrip("\n") + "\n\n")
    return True


def jobs_markdown(summary: RunSummary, elapsed_s: float) -> str:
    """The jobs run as a table: per source, per gate, scored, run time."""
    lines = [
        "## Jobs run",
        "",
        f"**{summary.fetched} fetched** in {elapsed_s:.0f} s · {summary.queries} queries · "
        f"{summary.api_calls} API calls"
        + (f" · ⚠️ {summary.errors} error(s)" if summary.errors else ""),
        "",
        "| Source | Fetched | Eligible | Duplicates | API calls | Checked | Closed | Suspended |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    down = {o["source"] for o in summary.outages if not o.get("boards")}
    for name in sorted(summary.by_source):
        c = summary.by_source[name]
        flag = " ⚠️ down" if name in down else (" ⚠️ 0" if c.get("fetched", 0) == 0 else "")
        lines.append(
            f"| {name}{flag} | {c.get('fetched', 0)} | {c.get('eligible', 0)} | "
            f"{c.get('duplicates', 0)} | {c.get('calls', 0)} | {c.get('checked', 0)} | "
            f"{c.get('closed', 0)} | {c.get('suspended', 0)} |"
        )
    if not summary.by_source:
        lines.append("| (no source ran) | 0 | 0 | 0 | 0 | 0 | 0 | 0 |")
    if summary.outages:
        lines.append("")
        for o in summary.outages:
            lines.append(f"⚠️ **{banner(SourceOutage.from_dict(o))}**")
    lines += health_markdown(summary.health)
    lines += coverage_markdown(summary.coverage, summary.by_market)
    lines += workday_markdown(summary.workday_boards)
    lines += [
        "",
        "| Gate | Rejected |",
        "|---|---:|",
    ]
    for reason, n in sorted(summary.rejected_by_reason.items()):
        lines.append(f"| {reason} | {n} |")
    lines.append(f"| **total rejected jobs** | **{summary.rejected_jobs}** |")
    if summary.rejected_by_occupation:
        ranked = sorted(summary.rejected_by_occupation.items(), key=lambda kv: (-kv[1], kv[0]))
        codes = " · ".join(f"{code} {n}" for code, n in ranked[:15])
        more = f" · +{len(ranked) - 15} codes" if len(ranked) > 15 else ""
        lines.append(f"\nROME hors famille, par code : {codes}{more}")
    if summary.protected:
        lines.append(
            f"\n{summary.protected} offre(s) gardée(s) ou candidatée(s) que les règles "
            "rejetteraient : laissée(s) telle(s) quelle(s)"
        )
    scored = summary.eligible + summary.stretch
    lines += [
        "",
        f"**Scored: {scored}** ({summary.eligible} eligible of which {summary.strong} strong, "
        f"{summary.stretch} stretch) · {summary.duplicates} duplicates · "
        f"{summary.checked} re-checked, {summary.closed} closed"
        + (f", {summary.suspended} closures suspended" if summary.suspended else ""),
    ]
    if summary.archived or summary.archived_today:
        n = summary.archived_today
        lines.append(
            f"\n**{n} candidature{'s' if n != 1 else ''} archivée{'s' if n != 1 else ''} "
            f"aujourd'hui** · {summary.archived} archivée"
            f"{'s' if summary.archived != 1 else ''} au total (ADR 0028)"
        )
    return "\n".join(lines)


def health_markdown(health: list[dict]) -> list[str]:
    """Source health of the run (`pipelines/health.py`): one line per source with its status
    and its new offers, then the boards that did not answer. Nothing for a run without it."""
    sources = [e for e in health if e.get("board") is None]
    if not sources:
        return []
    lines = ["", "**Santé des sources**", ""]
    for e in sources:
        status = str(e.get("status") or "")
        flag = "" if status in (HEALTH_OK, HEALTH_SKIPPED) else "⚠️ "
        reason = f" ({e['reason']})" if e.get("reason") else ""
        lines.append(
            f"- {flag}{e.get('label') or e.get('source')} : "
            f"**{HEALTH_TEXT.get(status, status or '?')}**{reason} · "
            f"{int(e.get('new') or 0)} nouvelle(s) sur {int(e.get('fetched') or 0)} "
            f"récupérée(s), {int(e.get('failed') or 0)} requête(s) en échec"
        )
    down = [e for e in health if e.get("board") is not None
            and e.get("status") not in (HEALTH_OK, HEALTH_SKIPPED)]
    for e in down:
        status = str(e.get("status") or "")
        reason = f" ({e['reason']})" if e.get("reason") else ""
        lines.append(
            f"  - ⚠️ {e.get('label')} `{e.get('board')}` : "
            f"{HEALTH_TEXT.get(status, status or '?')}{reason}"
        )
    return lines


MARKET_TEXT = {"FR": "🇫🇷 France", "BE": "🇧🇪 Belgique", "UK_EU": "Royaume-Uni / Europe",
               "UK": "Remote UK-EU", "OTHER": "autre pays", "UNKNOWN": "lieu illisible"}


def coverage_markdown(coverage: dict[str, dict[str, int]],
                      by_market: dict[str, dict[str, int]]) -> list[str]:
    """Coverage (ADR 0032): companies with a board per market and ATS, then what each market
    gave this run (fetched / eligible, and the remote offers to verify). Aggregates only."""
    if not coverage and not by_market:
        return []
    lines = ["", "**Couverture**", ""]
    for country, per_ats in coverage.items():
        total = sum(per_ats.values())
        detail = ", ".join(f"{ats} {n}" for ats, n in sorted(per_ats.items(),
                                                             key=lambda kv: (-kv[1], kv[0])))
        lines.append(f"- {MARKET_TEXT.get(country, country)} : {total} entreprise(s) "
                     f"({detail})")
    if by_market:
        lines += ["", "| Marché | Récupérées | Éligibles | À vérifier |", "|---|---:|---:|---:|"]
        for market, c in by_market.items():
            lines.append(f"| {MARKET_TEXT.get(market, market)} | {c.get('fetched', 0)} | "
                         f"{c.get('eligible', 0)} | {c.get('to_verify', 0) or ''} |")
    return lines


def workday_counts(boards: list[dict]) -> str:
    """« 2 OK · 9 sautés par fréquence · 0 bloqué anti-robot », plus the errors if any."""
    n = {status: sum(1 for b in boards if b.get("status") == status) for status in STATUS_TEXT}
    parts = [
        f"{n[OK] + n[CAPPED]} OK",
        f"{n[SKIPPED]} sauté{'s' if n[SKIPPED] > 1 else ''} par fréquence",
        f"{n[BLOCKED]} bloqué{'s' if n[BLOCKED] > 1 else ''} anti-robot",
    ]
    if n["error"]:
        parts.append(f"{n['error']} en erreur")
    return " · ".join(parts)


def workday_status_text(board: dict) -> str:
    """One board's status as the summaries show it; a skipped board says when it is next."""
    status = str(board.get("status") or "")
    text = STATUS_TEXT.get(status, status or "?")
    due_in = int(board.get("due_in") or 0)
    if status == SKIPPED and due_in:
        text += f" (prochaine lecture dans {due_in} j)"
    return text


def workday_markdown(boards: list[dict]) -> list[str]:
    """The Workday boards of the run, one line each; nothing when no Workday board ran."""
    if not boards:
        return []
    calls = sum(int(b.get("calls") or 0) for b in boards)
    lines = [
        "",
        f"**Workday : {workday_counts(boards)}** · {calls} appel{'s' if calls != 1 else ''}",
        "",
        "| Board Workday | Statut | Appels | Listées | Lues |",
        "|---|---|---:|---:|---:|",
    ]
    for b in boards:
        flag = "⚠️ " if b.get("status") in (BLOCKED, "error") else ""
        lines.append(
            f"| {b.get('company', '?')} | {flag}{workday_status_text(b)} | "
            f"{int(b.get('calls') or 0)} | {int(b.get('listed') or 0)} | "
            f"{int(b.get('fetched') or 0)} |"
        )
    return lines


def funding_markdown(summary: RunSummary, elapsed_s: float) -> str:
    return (
        f"## Funding run\n\n{summary.feeds} feeds · {summary.funding_articles} articles · "
        f"{summary.funding_events} events · **{summary.leads} leads** in {elapsed_s:.0f} s"
        + (f" · ⚠️ {summary.errors} error(s)" if summary.errors else "")
    )


def digest_markdown(
    *, jobs: int, strong: int, leads: int, followups: int, sent: bool,
    outages: tuple[str, ...] | list[str] = (),
) -> str:
    """`outages`: the labels of the sources down today (ADR 0027): an empty digest then says
    so instead of « 0 jobs »."""
    state = "**Emailed**" if sent else "Nothing to send"
    text = f"## Digest\n\n{state}: {jobs} jobs ({strong} strong), {leads} leads, "
    text += f"{followups} follow-ups due"
    if outages:
        names = ", ".join(outages)
        text += f"\n\n⚠️ **{names} indisponible aujourd'hui** : clôtures suspendues, "
        text += "aucune nouvelle offre de cette source n'était attendue."
    return text


def failure_markdown(step: str, exc: BaseException) -> str:
    """One loud line: the step, the exception type, its message. No traceback (public log)."""
    return f"## ❌ {step} failed\n\n`{type(exc).__name__}: {exc}`"


def silent_sources(runs: list[RunRecord], days: int = DEFAULT_SILENT_DAYS) -> list[str]:
    """Sources that fetched 0 in each of the last `days` jobs runs.

    A source absent from a run (not enabled, no key) does not count as silent that day:
    the alert is about a source that ran and found nothing, three times. Fewer runs than
    `days` stored means no alert yet.
    """
    recent = [r for r in runs if r.pipeline == "jobs"][:days]
    if len(recent) < days:
        return []
    names: set[str] = set.intersection(
        *[set((r.summary.get("by_source") or {}).keys()) for r in recent]
    ) if recent else set()
    return sorted(
        name for name in names
        if all((r.summary["by_source"][name] or {}).get("fetched", 0) == 0 for r in recent)
    )


def alert_text(names: list[str], days: int) -> tuple[str, str]:
    """Subject and body of the alert email."""
    subject = f"[job-match] {', '.join(names)}: 0 results for {days} days"
    body = (
        f"The daily run fetched nothing from {', '.join(names)} in each of the last {days} "
        "runs. The source ran (it is enabled and its key is set) and returned an empty list.\n\n"
        "Check the API's status, the query (config/settings.yaml, the profile keywords) and "
        "the run logs under Actions → Daily run.\n"
    )
    return subject, body


def outage_alerts(runs: list[RunRecord]) -> list[SourceOutage]:
    """The outages of the newest jobs run that no earlier jobs run of the same UTC day already
    carried: one alert per source and per day, however many times the run is replayed.
    `runs` newest first, as `RunRepository.list_recent` returns them."""
    jobs_runs = [r for r in runs if r.pipeline == "jobs"]
    if not jobs_runs:
        return []
    latest = jobs_runs[0]
    today = latest.started_at.date()
    announced = {
        (o.source, o.boards)
        for r in jobs_runs[1:]
        if r.started_at.date() == today
        for o in outages_of(r.summary)
    }
    return [o for o in outages_of(latest.summary) if (o.source, o.boards) not in announced]


def outage_alert_text(outages: list[SourceOutage], day: str) -> tuple[str, str]:
    """Subject and body of the outage alert email (ADR 0027)."""
    names = ", ".join(sorted({o.label for o in outages}))
    subject = f"[job-match] {names} indisponible — clôtures suspendues ({day})"
    lines = [
        f"Le run du {day} a lu une ou plusieurs sources comme indisponibles. Aucune offre de "
        "ces sources n'a été fermée aujourd'hui et aucune candidature n'est passée « Expirée » "
        "à cause d'elles ; les autres sources ont tourné normalement.",
        "",
    ]
    for o in outages:
        lines.append(f"- {banner(o)}")
    lines += [
        "",
        "Si des offres ont été fermées à tort pendant une panne (un run antérieur à la garde, "
        "ou au-delà du seuil), les rouvrir avec :",
        f"  job-match ops reopen --since {day} --source <source>        (dry-run)",
        f"  job-match ops reopen --since {day} --source <source> --apply",
        "",
        "Détail : Actions → Daily run → résumé du job, et la page Exécutions du site.",
    ]
    return subject, "\n".join(lines) + "\n"
