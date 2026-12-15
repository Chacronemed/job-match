"""`discover-ats` output: the French report and `config/ats_proposals.yaml` (ADR 0032)."""
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import yaml

from job_match.companies.discover import (
    BLOCKED,
    CONFIGURED,
    CUSTOM,
    NO_FEED,
    NOT_FOUND,
    PROPOSED,
    STATUSES,
    Proposal,
)

STATUS_TEXT = {PROPOSED: "proposé", CONFIGURED: "déjà lu", BLOCKED: "bloqué",
               NO_FEED: "sans flux public", CUSTOM: "site maison", NOT_FOUND: "introuvable"}
ATS_TEXT = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby",
            "smartrecruiters": "SmartRecruiters", "workday": "Workday",
            "talentsoft": "Talentsoft", "teamtailor": "Teamtailor", "recruitee": "Recruitee",
            "workable": "Workable", "personio": "Personio", "jsonld": "JSON-LD (sitemap)"}
COUNTRY_TEXT = {"FR": "🇫🇷 FR", "BE": "🇧🇪 BE", "UK": "Remote UK-EU"}


def _cell(value: object) -> str:
    return str(value if value not in (None, "") else "—").replace("|", "/")


def _detected(p: Proposal) -> str:
    if p.ats:
        return ATS_TEXT.get(p.ats, p.ats)
    return p.platform or "—"


def render(results: Sequence[Proposal], *, skipped: int = 0, requests: int | None = None) -> str:
    """entreprise | pays | ATS détecté | identifiant | nb d'offres visibles | statut."""
    by_status = Counter(p.status for p in results)
    lines = [f"# Découverte des ATS : {len(results)} entreprises", ""]
    lines.append("- " + " · ".join(f"{STATUS_TEXT[s]} : **{by_status.get(s, 0)}**"
                                   for s in STATUSES)
                 + (f" · {requests} requêtes" if requests is not None else ""))
    if skipped:
        lines.append(f"- {skipped} entreprises déjà lues ou vérifiées, non revues")
    proposed = [p for p in results if p.status == PROPOSED]
    if proposed:
        per_ats = Counter(p.ats for p in proposed)
        lines.append("- Proposés par ATS : " + ", ".join(
            f"{ATS_TEXT.get(a, a)} {n}" for a, n in per_ats.most_common()))
        per_country = Counter(p.country for p in proposed)
        lines.append("- Proposés par pays : " + ", ".join(
            f"{COUNTRY_TEXT.get(c, c)} {n}" for c, n in sorted(per_country.items())))
        offers = sum(p.postings or 0 for p in proposed)
        lines.append(f"- Offres visibles sur les flux proposés (tous pays) : {offers}")
    lines += ["", "| Entreprise | Pays | ATS détecté | Identifiant | Offres visibles | Statut |",
              "|---|---|---|---|---:|---|"]
    order = {s: i for i, s in enumerate(STATUSES)}
    for p in sorted(results, key=lambda p: (order.get(p.status, 9), p.country,
                                            p.company.casefold())):
        ident = f"`{p.identifier}`" if p.identifier else "—"
        lines.append(f"| {_cell(p.company)} | {COUNTRY_TEXT.get(p.country, p.country)} | "
                     f"{_cell(_detected(p))} | {ident} | {_cell(p.postings)} | "
                     f"{STATUS_TEXT.get(p.status, p.status)} |")
    notes = [p for p in results if p.status not in (PROPOSED, CONFIGURED) and p.notes]
    if notes:
        lines += ["", "<details><summary>Essais sans résultat</summary>", ""]
        for p in sorted(notes, key=lambda p: p.company.casefold()):
            lines.append(f"- {_cell(p.company)} : {_cell('; '.join(p.notes[:4]))}")
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def load_proposals(path: Path) -> list[Proposal]:
    """The proposals file back as `Proposal`s (to re-render or re-mark it)."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for e in raw.get("companies") or []:
        if isinstance(e, dict) and e.get("name"):
            out.append(Proposal(str(e["name"]), str(e.get("country") or "FR"),
                                status=str(e.get("status") or NOT_FOUND), ats=e.get("ats"),
                                identifier=e.get("id"), postings=e.get("postings"),
                                platform=e.get("platform"),
                                notes=[n for n in str(e.get("why") or "").split("; ") if n]))
    return out


def write_proposals(results: Sequence[Proposal], path: Path, checked_at: datetime,
                    *, merge_into: Sequence[str] | None = None) -> None:
    """One entry per company checked. `merge_into` (a partial run): every company name of
    companies.yaml, in file order; the other entries are kept, a company gone is dropped."""
    day = checked_at.date().isoformat()
    entries = []
    for p in results:
        entry: dict = {"name": p.company, "country": p.country, "status": p.status}
        if p.ats:
            entry.update(ats=p.ats, id=p.identifier)
        if p.postings is not None:
            entry["postings"] = p.postings
        if p.platform:
            entry["platform"] = p.platform
        entry.update(ats_verified=False, checked=day)
        if (line := p.board_line()) is not None:
            entry["board"] = line
        elif p.notes:  # why nothing is proposed: what was tried, in a few words
            entry["why"] = "; ".join(p.notes[:3])
        entries.append(entry)
    if merge_into is not None and path.exists():
        old = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        by_name = {e["name"]: e for e in old.get("companies") or [] if isinstance(e, dict)}
        by_name.update({e["name"]: e for e in entries})
        entries = [by_name[n] for n in merge_into if n in by_name]
    header = (
        "# Written by `job-match discover-ats` (ADR 0032). Do not edit: re-run the command.\n"
        "# Proposals only: no source reads this file. A `proposed` board is checked by hand\n"
        "# (the company's own board? the right country?), then its `board` line is pasted\n"
        "# into config/ats_boards.yaml and `ats_verified: true` set in companies.yaml.\n"
    )
    body = yaml.safe_dump({"checked_at": checked_at.isoformat(timespec="seconds"),
                           "companies": entries}, allow_unicode=True, sort_keys=False,
                          width=120)
    path.write_text(header + body, encoding="utf-8", newline="\n")


__all__ = ["load_proposals", "render", "write_proposals"]
