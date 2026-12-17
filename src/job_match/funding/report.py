"""The funding report (`job-match funding-report`, the Leads download, `/api/funding/report`).

What was raised in a window, the prioritised leads, and for each lead whether its company is
seen hiring. Read from the local DB and the two company lists of `config/`, never from the
network. The rules:

* a funding event is never a Job, a Lead never a Job: the report only *links* a lead to the
  open offers already collected for the same `companies.id`;
* amount, round and investors are shown only when the extractor kept the sentence that says
  them (`evidence`); anything else is « non communiqué », never a guess;
* the hiring signal is « recrute DevOps » (an open offer with a `title_relevance` core title),
  « recrute tech » (an open offer with a near or `relevance.dev_titles` title, or a tech word
  of `funding.report.tech_hiring_terms` in the article's hiring sentence), else « aucun
  signal ». A known careers page or ATS is shown but is not a signal by itself.

`build_report` and the formatters are pure; `load_report` is the only function that reads.
"""
from __future__ import annotations

import html
import sqlite3
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from job_match.config.schema import AtsBoard, Settings, TargetCompany
from job_match.domain.models import FundingEventDetail, LeadDetail, OpenJobTitle
from job_match.funding.extractor import format_amount
from job_match.normalization.company import normalize_company
from job_match.normalization.skills import title_term
from job_match.notification.lead_filter import exclusion_reason, lead_sort_key
from job_match.persistence.repositories import (
    FundingEventRepository,
    JobRepository,
    LeadRepository,
)
from job_match.scoring.title import CORE, NEAR, OFF_DOMAIN, title_family

UNKNOWN = "non communiqué"
DEVOPS, TECH, NONE = "devops", "tech", "none"
STATUS_LABEL = {DEVOPS: "recrute DevOps", TECH: "recrute tech", NONE: "aucun signal"}
EXCLUSION_LABEL = {"country": "pays", "amount": "montant", "sector": "secteur"}
NO_PROOF = "aucune phrase enregistrée"
JOBS_SHOWN = 5  # offer links per lead; the count says how many there are


@dataclass(frozen=True, slots=True)
class Careers:
    """Where a company recruits, from config/: its careers page and the ATS it is read from."""

    careers_url: str | None = None
    ats: str | None = None
    sector: str | None = None


def careers_index(
    targets: Iterable[TargetCompany], boards: Iterable[AtsBoard]
) -> dict[str, Careers]:
    """By normalized company name. An ATS counts only when known: a board of ats_boards.yaml,
    or a companies.yaml guess marked `ats_verified`. Proposals are never read."""
    out: dict[str, Careers] = {}
    for t in targets:
        out[normalize_company(t.name)] = Careers(
            t.careers_url, t.ats_guess if t.ats_verified else None, t.sector
        )
    for b in boards:
        key = normalize_company(b.company)
        prev = out.get(key, Careers())
        out[key] = Careers(prev.careers_url, b.ats, prev.sector)
    return out


@dataclass(frozen=True, slots=True)
class HiringSignal:
    status: str = NONE
    careers_url: str | None = None
    ats: str | None = None
    devops_jobs: tuple[OpenJobTitle, ...] = ()
    tech_jobs: tuple[OpenJobTitle, ...] = ()
    article_term: str | None = None  # the tech word of the article's hiring sentence

    @property
    def label(self) -> str:
        return STATUS_LABEL[self.status]


def job_kind(title: str, settings: Settings) -> str | None:
    """DEVOPS for a core title, TECH for a near or developer title, None otherwise."""
    family = title_family(title, settings.title_relevance).family
    if family == CORE:
        return DEVOPS
    if family == NEAR or (
        family != OFF_DOMAIN and title_term(title, settings.relevance.dev_titles)
    ):
        return TECH
    return None


def hiring_sentence(lead: LeadDetail) -> str | None:
    return lead.evidence.get("hiring") or lead.hiring


def hiring_signal(
    sentence: str | None,
    jobs: Sequence[OpenJobTitle],
    careers: Careers | None,
    settings: Settings,
) -> HiringSignal:
    devops = tuple(j for j in jobs if job_kind(j.title, settings) == DEVOPS)
    tech = tuple(j for j in jobs if job_kind(j.title, settings) == TECH)
    term = title_term(sentence, settings.funding.report.tech_hiring_terms) if sentence else None
    status = DEVOPS if devops else (TECH if tech or term else NONE)
    c = careers or Careers()
    return HiringSignal(status, _safe_url(c.careers_url), c.ats, devops, tech, term)


def company_careers(index: dict[str, Careers], company: str) -> Careers | None:
    return index.get(normalize_company(company))


def lead_signals(
    conn: sqlite3.Connection,
    leads: Sequence[LeadDetail],
    settings: Settings,
    index: dict[str, Careers],
    now: datetime,
) -> dict[int, HiringSignal]:
    """By lead id. Offers: open, canonical, collected within `jobs.max_age_days`."""
    since = now - timedelta(days=settings.jobs.max_age_days)
    by_company: dict[int, list[OpenJobTitle]] = {}
    company_ids = [lead.company_id for lead in leads]
    for job in JobRepository(conn).open_titles_by_company(company_ids, since):
        by_company.setdefault(job.company_id, []).append(job)
    return {
        lead.lead_id: hiring_signal(
            hiring_sentence(lead),
            by_company.get(lead.company_id, []),
            company_careers(index, lead.company),
            settings,
        )
        for lead in leads
    }


# -- verified fields -------------------------------------------------------------------------


def round_label(value: str | None) -> str | None:
    """« Seed », « Série A », « Pre-seed », « Bridge »."""
    if not value:
        return None
    if value.startswith("series "):
        return "Série " + value[len("series "):].upper()
    return value[:1].upper() + value[1:]


def amount_label(amount: float, currency: str | None) -> str:
    text = format_amount(amount, currency) or ""
    return text if currency else f"{text} (devise non communiquée)"


def verified_amount(
    amount: float | None, currency: str | None, evidence: dict[str, str]
) -> str | None:
    if amount is None or not evidence.get("amount"):
        return None
    return amount_label(amount, currency)


def verified_round(value: str | None, evidence: dict[str, str]) -> str | None:
    return round_label(value) if value and evidence.get("round") else None


def proof_sentence(evidence: dict[str, str]) -> str | None:
    for key in ("amount", "round", "company"):
        if evidence.get(key):
            return evidence[key]
    return next(iter(evidence.values()), None)


# -- the report ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReportLead:
    company: str
    date: str
    priority: str
    amount: str | None
    round: str | None
    investors: tuple[str, ...]
    sector: str | None
    article_url: str | None
    article_title: str
    proof: str | None
    hiring_sentence: str | None
    signal: HiringSignal


@dataclass(frozen=True, slots=True)
class FundingReport:
    since: date
    until: date
    events: int                      # funding events stored in the window
    raises: int                      # the same, one per company
    verified_totals: dict[str, float]  # currency -> sum of verified amounts
    verified_count: int
    unverified_amounts: int          # an amount without its sentence: out of the total
    by_round: dict[str, int]
    by_sector: dict[str, int]
    by_month: dict[str, int]
    leads: int                       # leads dated in the window
    excluded: dict[str, int]         # digest filters (funding.lead_filters) -> count
    signals: dict[str, int]          # status -> kept leads
    top: tuple[ReportLead, ...] = ()
    to_contact: tuple[ReportLead, ...] = ()


def _verified_fields(e: FundingEventDetail) -> int:
    return (e.amount is not None and bool(e.evidence.get("amount"))) + bool(
        e.round and e.evidence.get("round")
    )


def one_per_company(events: Iterable[FundingEventDetail]) -> list[FundingEventDetail]:
    """The same raise is often covered by two feeds: a company counts once in the window,
    through its event with the most verified fields, then the latest."""
    best: dict[int, FundingEventDetail] = {}
    for e in events:
        cur = best.get(e.company_id)
        if cur is None or (_verified_fields(e), e.date, e.event_id) > (
            _verified_fields(cur), cur.date, cur.event_id
        ):
            best[e.company_id] = e
    return sorted(best.values(), key=lambda e: (e.date, e.event_id))


def lead_date(lead: LeadDetail) -> date:
    return (lead.published_at or lead.created_at).date()


def _report_lead(
    lead: LeadDetail, signal: HiringSignal, index: dict[str, Careers]
) -> ReportLead:
    ev = lead.evidence
    investors = lead.investors if lead.investors and ev.get("investors") else ()
    careers = company_careers(index, lead.company)
    return ReportLead(
        company=lead.company,
        date=lead_date(lead).isoformat(),
        priority=lead.priority,
        amount=verified_amount(lead.amount, lead.currency, ev),
        round=verified_round(lead.round, ev),
        investors=tuple(investors),
        sector=lead.sector or (careers.sector if careers else None),
        article_url=_safe_url(lead.article_url),
        article_title=lead.article_title,
        proof=proof_sentence(ev),
        hiring_sentence=hiring_sentence(lead),
        signal=signal,
    )


def build_report(
    events: Sequence[FundingEventDetail],
    leads: Sequence[LeadDetail],
    signals: dict[int, HiringSignal],
    index: dict[str, Careers],
    settings: Settings,
    since: date,
    until: date,
) -> FundingReport:
    raises = one_per_company(e for e in events if e.date >= since.isoformat())
    totals: dict[str, float] = {}
    verified = unverified = 0
    for e in raises:
        if e.amount is None:
            continue
        if e.evidence.get("amount"):
            cur = e.currency or ""  # never assumed to be euros
            totals[cur] = totals.get(cur, 0.0) + e.amount
            verified += 1
        else:
            unverified += 1

    def sector_of(e: FundingEventDetail) -> str:
        careers = company_careers(index, e.company)
        return e.sector or (careers.sector if careers else None) or UNKNOWN

    in_window = [lead for lead in leads if lead_date(lead) >= since]
    excluded: Counter[str] = Counter()
    kept: list[LeadDetail] = []
    for lead in in_window:
        reason = exclusion_reason(lead, settings.funding.lead_filters)
        if reason:
            excluded[reason] += 1
        else:
            kept.append(lead)
    kept.sort(key=lead_sort_key)
    rows = [_report_lead(lead, signals.get(lead.lead_id, HiringSignal()), index) for lead in kept]
    return FundingReport(
        since=since,
        until=until,
        events=sum(1 for e in events if e.date >= since.isoformat()),
        raises=len(raises),
        verified_totals=totals,
        verified_count=verified,
        unverified_amounts=unverified,
        by_round=_ranked(verified_round(e.round, e.evidence) or UNKNOWN for e in raises),
        by_sector=_ranked(sector_of(e) for e in raises),
        by_month=dict(sorted(Counter(e.date[:7] for e in raises).items())),
        leads=len(in_window),
        excluded=dict(excluded),
        signals={s: sum(1 for r in rows if r.signal.status == s) for s in (DEVOPS, TECH, NONE)},
        top=tuple(rows[: settings.funding.report.top]),
        to_contact=tuple(r for r in rows if r.signal.status == TECH),
    )


def load_report(
    conn: sqlite3.Connection,
    settings: Settings,
    index: dict[str, Careers],
    since: date,
    now: datetime,
) -> FundingReport:
    events = FundingEventRepository(conn).list_since(since)
    leads = LeadRepository(conn).list_details(now - timedelta(days=settings.dedup_window_days))
    leads = [lead for lead in leads if lead_date(lead) >= since]
    signals = lead_signals(conn, leads, settings, index, now)
    return build_report(events, leads, signals, index, settings, since, now.date())


def _ranked(values: Iterable[str]) -> dict[str, int]:
    """Most frequent first, « non communiqué » last."""
    counts = Counter(values)
    return dict(sorted(counts.items(), key=lambda kv: (kv[0] == UNKNOWN, -kv[1], kv[0])))


def _safe_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme.lower() in ("http", "https") and parts.netloc else None


# -- Markdown --------------------------------------------------------------------------------

_MD_SPECIAL = str.maketrans({c: "\\" + c for c in "\\`*_[]<>|#"})


def _md(text: str | None) -> str:
    """External text in Markdown: one line, no markup it could inject."""
    return " ".join(str(text or "").split()).translate(_MD_SPECIAL)


def _md_link(text: str, url: str | None) -> str:
    if not url:
        return _md(text)
    target = url.replace(" ", "%20").replace("<", "%3C").replace(">", "%3E")
    return f"[{_md(text)}](<{target}>)"


def _totals(report: FundingReport) -> str:
    if not report.verified_totals:
        return UNKNOWN
    parts = [
        amount_label(v, k or None)
        for k, v in sorted(report.verified_totals.items(), key=lambda kv: (kv[0] != "EUR", kv[0]))
    ]
    return " + ".join(parts) + f" ({report.verified_count} levée(s) avec phrase de preuve)"


def _careers_md(s: HiringSignal) -> str:
    parts = []
    if s.careers_url:
        parts.append(_md_link("page carrière", s.careers_url))
    if s.ats:
        parts.append("ATS " + _md(s.ats))
    return " · ".join(parts) or "aucune connue"


def _jobs_md(jobs: tuple[OpenJobTitle, ...]) -> str:
    shown = ", ".join(_md_link(j.title, _safe_url(j.url)) for j in jobs[:JOBS_SHOWN])
    more = f" (+{len(jobs) - JOBS_SHOWN})" if len(jobs) > JOBS_SHOWN else ""
    return f"{len(jobs)} : {shown}{more}" if jobs else "0"


def _counts_table(title: str, head: str, counts: dict[str, int]) -> list[str]:
    lines = [f"### {title}", ""]
    if not counts:
        return [*lines, "Aucune levée dans la fenêtre.", ""]
    lines += [f"| {head} | Levées |", "|---|---:|"]
    lines += [f"| {_md(k)} | {v} |" for k, v in counts.items()]
    return [*lines, ""]


def format_markdown(report: FundingReport) -> str:
    r = report
    excluded = ", ".join(f"{EXCLUSION_LABEL.get(k, k)} {v}" for k, v in sorted(r.excluded.items()))
    lines = [
        f"# Levées de fonds — du {r.since.isoformat()} au {r.until.isoformat()}",
        "",
        "> Une levée n'est pas une offre d'emploi. Montant, tour et investisseurs ne sont"
        " donnés que lorsque l'article contient la phrase qui les dit ; sinon"
        f" « {UNKNOWN} ».",
        "",
        "## Résumé",
        "",
        f"- Levées : **{r.raises}** ({r.events} article(s) ; une entreprise compte une fois)",
        f"- Montant total vérifié : **{_totals(r)}**",
    ]
    if r.unverified_amounts:
        lines.append(f"- Montants sans phrase de preuve, hors total : {r.unverified_amounts}")
    filtered = f" (exclus par les filtres du digest : {excluded})" if excluded else ""
    lines.append(f"- Leads : {r.leads}{filtered}")
    lines += [
        "- Signal de recrutement : "
        + " · ".join(f"{STATUS_LABEL[s]} {r.signals.get(s, 0)}" for s in (DEVOPS, TECH, NONE)),
        "",
    ]
    lines += _counts_table("Par tour", "Tour", r.by_round)
    lines += _counts_table("Par secteur", "Secteur", r.by_sector)
    lines += _counts_table("Par mois", "Mois", r.by_month)
    lines += [f"## Top {len(r.top)} des leads priorisés", ""]
    if not r.top:
        lines += ["Aucun lead dans la fenêtre.", ""]
    for i, lead in enumerate(r.top, 1):
        s = lead.signal
        lines += [
            f"### {i}. {_md(lead.company)} — {s.label}",
            "",
            f"- Date : {lead.date} · Montant : {_md(lead.amount or UNKNOWN)}"
            f" · Tour : {_md(lead.round or UNKNOWN)}",
            f"- Investisseurs : {_md(', '.join(lead.investors)) if lead.investors else UNKNOWN}",
            f"- Secteur : {_md(lead.sector or UNKNOWN)}",
            f"- Preuve : « {_md(lead.proof)} »" if lead.proof else f"- Preuve : {NO_PROOF}",
        ]
        if lead.hiring_sentence:
            lines.append(f"- Recrutement annoncé : « {_md(lead.hiring_sentence)} »")
        lines += [
            f"- Page carrière / ATS : {_careers_md(s)}",
            f"- Offres DevOps/Cloud collectées : {_jobs_md(s.devops_jobs)}",
            f"- Autres offres tech collectées : {_jobs_md(s.tech_jobs)}",
            f"- Article : {_md_link(lead.article_title or 'lien', lead.article_url)}",
            "",
        ]
    lines += [
        "## À contacter",
        "",
        "Signal de recrutement tech, aucune offre DevOps/Cloud collectée : une candidature"
        " spontanée est possible.",
        "",
    ]
    if not r.to_contact:
        lines += ["Aucun lead dans ce cas.", ""]
    else:
        lines += ["| Entreprise | Pourquoi | Page carrière / ATS | Article |", "|---|---|---|---|"]
        for lead in r.to_contact:
            lines.append(
                f"| {_md(lead.company)} | {_md(_why_tech(lead.signal))}"
                f" | {_careers_md(lead.signal)} | {_md_link('article', lead.article_url)} |"
            )
        lines.append("")
    return "\n".join(lines)


def _why_tech(s: HiringSignal) -> str:
    parts = []
    if s.tech_jobs:
        parts.append(f"{len(s.tech_jobs)} offre(s) tech collectée(s)")
    if s.article_term:
        parts.append(f"l'article annonce des recrutements (« {s.article_term} »)")
    return " ; ".join(parts)


# -- HTML ------------------------------------------------------------------------------------

_CSS = (
    "body{font:15px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;"
    "color:#1c1c1c}table{border-collapse:collapse;margin:.5rem 0 1rem}td,th{border:1px solid"
    " #ccc;padding:.25rem .5rem;text-align:left;vertical-align:top}blockquote{color:#555;"
    "margin:0;border-left:3px solid #ccc;padding-left:.75rem}q{font-style:italic}"
)


def _h(text: object) -> str:
    return html.escape(str(text or ""), quote=True)


def _a(text: str, url: str | None) -> str:
    return f'<a href="{_h(url)}" rel="noopener noreferrer">{_h(text)}</a>' if url else _h(text)


def _counts_html(title: str, head: str, counts: dict[str, int]) -> str:
    if not counts:
        return f"<h3>{_h(title)}</h3><p>Aucune levée dans la fenêtre.</p>"
    rows = "".join(f"<tr><td>{_h(k)}</td><td>{v}</td></tr>" for k, v in counts.items())
    return f"<h3>{_h(title)}</h3><table><tr><th>{_h(head)}</th><th>Levées</th></tr>{rows}</table>"


def _careers_html(s: HiringSignal) -> str:
    parts = []
    if s.careers_url:
        parts.append(_a("page carrière", s.careers_url))
    if s.ats:
        parts.append("ATS " + _h(s.ats))
    return " · ".join(parts) or "aucune connue"


def _jobs_html(jobs: tuple[OpenJobTitle, ...]) -> str:
    if not jobs:
        return "0"
    shown = ", ".join(_a(j.title, _safe_url(j.url)) for j in jobs[:JOBS_SHOWN])
    more = f" (+{len(jobs) - JOBS_SHOWN})" if len(jobs) > JOBS_SHOWN else ""
    return f"{len(jobs)} : {shown}{more}"


def format_html(report: FundingReport) -> str:
    """A standalone page: no script, no external resource, every value escaped."""
    r = report
    title = f"Levées de fonds — du {r.since.isoformat()} au {r.until.isoformat()}"
    excluded = ", ".join(f"{EXCLUSION_LABEL.get(k, k)} {v}" for k, v in sorted(r.excluded.items()))
    out = [
        "<!DOCTYPE html>",
        '<html lang="fr"><head><meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';'
        ' style-src \'unsafe-inline\'">',
        f"<title>{_h(title)}</title><style>{_CSS}</style></head><body>",
        f"<h1>{_h(title)}</h1>",
        "<blockquote>Une levée n'est pas une offre d'emploi. Montant, tour et investisseurs ne"
        " sont donnés que lorsque l'article contient la phrase qui les dit ; sinon"
        f" « {UNKNOWN} ».</blockquote>",
        "<h2>Résumé</h2><ul>",
        f"<li>Levées : <strong>{r.raises}</strong> ({r.events} article(s) ; une entreprise"
        " compte une fois)</li>",
        f"<li>Montant total vérifié : <strong>{_h(_totals(r))}</strong></li>",
    ]
    if r.unverified_amounts:
        out.append(f"<li>Montants sans phrase de preuve, hors total : {r.unverified_amounts}</li>")
    out.append(
        f"<li>Leads : {r.leads}"
        + (f" (exclus par les filtres du digest : {_h(excluded)})" if excluded else "")
        + "</li>"
    )
    out.append(
        "<li>Signal de recrutement : "
        + " · ".join(_h(f"{STATUS_LABEL[s]} {r.signals.get(s, 0)}") for s in (DEVOPS, TECH, NONE))
        + "</li></ul>"
    )
    out += [
        _counts_html("Par tour", "Tour", r.by_round),
        _counts_html("Par secteur", "Secteur", r.by_sector),
        _counts_html("Par mois", "Mois", r.by_month),
        f"<h2>Top {len(r.top)} des leads priorisés</h2>",
    ]
    if not r.top:
        out.append("<p>Aucun lead dans la fenêtre.</p>")
    for i, lead in enumerate(r.top, 1):
        s = lead.signal
        items = [
            f"Date : {_h(lead.date)} · Montant : {_h(lead.amount or UNKNOWN)}"
            f" · Tour : {_h(lead.round or UNKNOWN)}",
            "Investisseurs : " + (_h(", ".join(lead.investors)) if lead.investors else UNKNOWN),
            "Secteur : " + _h(lead.sector or UNKNOWN),
            f"Preuve : <q>{_h(lead.proof)}</q>" if lead.proof else f"Preuve : {NO_PROOF}",
        ]
        if lead.hiring_sentence:
            items.append(f"Recrutement annoncé : <q>{_h(lead.hiring_sentence)}</q>")
        items += [
            "Page carrière / ATS : " + _careers_html(s),
            "Offres DevOps/Cloud collectées : " + _jobs_html(s.devops_jobs),
            "Autres offres tech collectées : " + _jobs_html(s.tech_jobs),
            "Article : " + _a(lead.article_title or "lien", lead.article_url),
        ]
        out.append(f"<h3>{i}. {_h(lead.company)} — {_h(s.label)}</h3><ul>"
                   + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
    out.append("<h2>À contacter</h2><p>Signal de recrutement tech, aucune offre DevOps/Cloud"
               " collectée : une candidature spontanée est possible.</p>")
    if not r.to_contact:
        out.append("<p>Aucun lead dans ce cas.</p>")
    else:
        rows = "".join(
            f"<tr><td>{_h(lead.company)}</td><td>{_h(_why_tech(lead.signal))}</td>"
            f"<td>{_careers_html(lead.signal)}</td><td>{_a('article', lead.article_url)}</td></tr>"
            for lead in r.to_contact
        )
        out.append("<table><tr><th>Entreprise</th><th>Pourquoi</th><th>Page carrière / ATS</th>"
                   f"<th>Article</th></tr>{rows}</table>")
    out.append("</body></html>")
    return "\n".join(out) + "\n"
