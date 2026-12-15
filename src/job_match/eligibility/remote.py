"""Fully remote from France: the rule for a job located in the UK or Europe-wide (ADR 0032).

A job whose location names the UK ("London", "Remote - UK") or a whole area ("EMEA",
"Remote, Europe", "Anywhere") is only worth anything to a France-based candidate when it
is fully remote AND open to someone living in France. Four verdicts:

* `not_remote`: a British office, or a hybrid job (the workplace field, or "hybrid" / "office"
  in the location). Rejected on LOCATION, as a London office always was.
* `uk_only`: fully remote, but the offer says the candidate must live in the UK or hold the
  right to work there ("UK-based", "right to work in the UK", "must live in the UK",
  "remote within the UK"). Rejected with its own reason, REMOTE_UK_ONLY: never silently.
  "Right to work in the UK or the EU" is not UK-only.
* `open`: fully remote and the offer names Europe as the area (the location says
  "EMEA" / "Europe" / "Anywhere" / France, or the text "remote across Europe", "EU-based",
  "from anywhere", an employer of record). Eligible.
* `to_verify`: fully remote, nothing either way. Eligible, with a badge « à vérifier » in the
  dashboard: the decision is mine, not the parser's. An area ("EMEA") with no workplace
  field reads `to_verify` too: an area is not an office, but it does not say remote.

Restrictions win over openings: "Remote (EMEA)" with "you must be based in the UK" is UK-only.
Patterns read the raw title, location and description; every verdict keeps the sentence it
came from, for the dashboard's tooltip. No number, place or claim is invented: what the text
does not say stays `to_verify`.
"""
import re
from dataclasses import dataclass

from job_match.domain.models import Job, WorkplaceType
from job_match.normalization.countries import EUROPE, UK, country_of
from job_match.normalization.location import _scan, normalize_location
from job_match.normalization.skills import snippet

OPEN, UK_ONLY, TO_VERIFY, NOT_REMOTE = "open", "uk_only", "to_verify", "not_remote"
EVIDENCE_MAX = 240

_UK = r"(?:the\s+)?(?:uk|u\.k\.?|united\s+kingdom|great\s+britain|britain|england)"
# "...in the UK or the EU", "UK/EEA", "UK and Ireland": the restriction is not to the UK.
_NOT_ALONE = (r"(?!\s*(?:,|/|\bor\b|\band\b|&|\+)\s*(?:the\s+)?"
              r"(?:eu\b|e\.u\.|eea\b|europe|european|ireland|france|emea))")

_UK_ONLY_RE = re.compile(
    "|".join((
        # right / eligibility / authorisation to work in the UK
        r"\b(?:right|eligib(?:le|ility)|entitle(?:d|ment)|authori[sz](?:ed|ation)|permission"
        r"|permit(?:ted)?|legally\s+(?:able|allowed)|allowed)\s+to\s+(?:live\s+and\s+)?work"
        rf"\s+(?:in|within|from)\s+{_UK}\b{_NOT_ALONE}",
        # must live / be based / reside in the UK
        r"\b(?:must|should|need\s+to|needs\s+to|required\s+to|will\s+need\s+to|have\s+to)"
        r"\s+(?:already\s+|currently\s+)?(?:be\s+)?(?:live|living|reside|residing|based|located"
        rf"|resident)\s+(?:in|within)\s+{_UK}\b{_NOT_ALONE}",
        # remote, but within the UK
        r"\bremote\b[^.\n;]{0,30}?\b(?:within|in|across|from\s+anywhere\s+in)\s+"
        rf"{_UK}\b{_NOT_ALONE}",
        # UK residents only, UK-only, UK-based candidates
        r"\b(?:uk|united\s+kingdom)[\s-]+residents?\s+only\b",
        r"\b(?:uk|u\.k\.)[\s-]?only\b",
        r"\buk[\s-]based\s+(?:candidates?|applicants?|employees?|people|remote\s+role"
        r"|role|position|hire)\b",
        r"\b(?:role|position|job|opportunity)\s+is\s+(?:a\s+|an\s+)?(?:fully\s+remote\s+)?"
        r"(?:uk|united\s+kingdom)[\s-]based\b",
        # only open to candidates in the UK
        r"\bonly\s+(?:open\s+to|accept(?:ing)?|consider(?:ing)?|hir(?:e|ing))\s+(?:candidates|"
        r"applicants|people|residents)?\s*(?:who\s+(?:are|live)\s+)?(?:based\s+|located\s+|living"
        rf"\s+|resident\s+)?in\s+{_UK}\b{_NOT_ALONE}",
        r"\b(?:open|available)\s+(?:only\s+)?to\s+(?:candidates|applicants|people)\s+(?:who\s+"
        rf"(?:are|live)\s+)?(?:based|located|living|residing)\s+in\s+{_UK}\b{_NOT_ALONE}",
        # a British work permit or visa
        r"\buk\s+work(?:ing)?\s+(?:visa|permit|authori[sz]ation|rights)\b",
    )),
    re.IGNORECASE,
)

_OPEN_RE = re.compile(
    "|".join((
        r"\bremote\b[^.\n;]{0,40}?\b(?:emea|europe|eu|eea|anywhere|france)\b",
        r"\b(?:emea|europe|eu|eea)\b[^.\n;]{0,20}?\bremote\b",
        r"\banywhere\s+in\s+(?:europe|the\s+eu|emea|the\s+world)\b",
        r"\b(?:across|within|throughout)\s+(?:europe|the\s+eu|the\s+eea|emea)\b",
        r"\b(?:work\s+)?from\s+anywhere\b",
        r"\b(?:europe|eu|eea)[\s-]based\b",
        r"\bbased\s+(?:anywhere\s+)?in\s+(?:europe|the\s+eu|the\s+eea|france)\b",
        r"\bemployer\s+of\s+record\b",
        r"\bEOR\b",
        r"\b(?:via|through|with)\s+(?:deel|remote\.com|oyster|papaya\s+global|omnipresent)\b",
        r"\beuropean\s+time\s*zones?\b",
        r"\b(?:cet|cest)\s*(?:time\s*zone|hours|[+±]\s*\d)",
        r"\b(?:uk|united\s+kingdom)\s*(?:,|/|\bor\b|\band\b|&)\s*(?:the\s+)?(?:eu|eea|europe|france)\b",
    )),
    re.IGNORECASE,
)

# Fully remote, said in the title, the location or the description.
_REMOTE_PLACE_RE = re.compile(
    r"\b(?:remote|anywhere|work\s+from\s+home|wfh|distributed|t[ée]l[ée]travail)\b", re.I)
_FULLY_REMOTE_RE = re.compile(
    r"\b(?:fully|100\s*%|completely|entirely|full)[\s-]*remote\b|\bremote[\s-]only\b"
    r"|\bwork\s+from\s+anywhere\b|\bfully\s+distributed\b"
    r"|\b(?:100\s*%|full|complet)\s*(?:en\s+)?t[ée]l[ée]travail\b|\bt[ée]l[ée]travail\s+complet\b",
    re.IGNORECASE,
)
_NOT_REMOTE_PLACE_RE = re.compile(
    r"\b(?:hybrid|hybride|on[\s-]?site|in[\s-]office|office[\s-]based)\b", re.I)


@dataclass(frozen=True, slots=True)
class RemoteCheck:
    verdict: str                 # open | uk_only | to_verify | not_remote
    evidence: str | None = None  # the sentence the verdict came from, when there is one


def applies(location: str) -> bool:
    """The rule is for jobs located in the UK or in a whole area (Europe, EMEA, Anywhere)."""
    return country_of(location) in (UK, EUROPE)


def _evidence(text: str, match: re.Match[str]) -> str:
    return snippet(text, match.start(), match.end(), EVIDENCE_MAX)


def _remote(job: Job, area: bool) -> bool | None:
    """True fully remote, False not, None the offer does not say (an area only)."""
    if job.workplace_type is WorkplaceType.REMOTE:
        return True
    if job.workplace_type in (WorkplaceType.HYBRID, WorkplaceType.ONSITE):
        return False
    place = f"{job.title} {job.location}"
    if _NOT_REMOTE_PLACE_RE.search(job.location or ""):
        return False
    if _REMOTE_PLACE_RE.search(place) or _FULLY_REMOTE_RE.search(job.description or ""):
        return True
    return None if area else False


def assess(job: Job) -> RemoteCheck | None:
    """The verdict for a job located in the UK or Europe-wide; None for any other job."""
    country = country_of(job.location)
    if country not in (UK, EUROPE):
        return None
    remote = _remote(job, area=country == EUROPE)
    if remote is False:
        return RemoteCheck(NOT_REMOTE, job.location or None)
    text = "\n".join(p for p in (job.title, job.location, job.description) if p)
    if m := _UK_ONLY_RE.search(text):
        return RemoteCheck(UK_ONLY, _evidence(text, m))
    if remote is None:
        return RemoteCheck(TO_VERIFY, job.location or None)
    normalized = normalize_location(job.location)
    french, _foreign = _scan(normalized)
    if country == EUROPE or french or "france" in normalized.split():
        return RemoteCheck(OPEN, job.location)
    if m := _OPEN_RE.search(text):
        return RemoteCheck(OPEN, _evidence(text, m))
    return RemoteCheck(TO_VERIFY, None)


__all__ = ["NOT_REMOTE", "OPEN", "TO_VERIFY", "UK_ONLY", "RemoteCheck", "applies", "assess"]
