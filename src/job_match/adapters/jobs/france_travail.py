import logging
import os
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx

from job_match.adapters.http import HttpClient
from job_match.adapters.jobs.base import (
    HealthStatus,
    OfferStatus,
    QueryStat,
    RawItem,
    RequestStats,
)
from job_match.config.schema import Profile
from job_match.domain.models import ContractType, Job, WorkplaceType

logger = logging.getLogger(__name__)

TOKEN_URL = "https://entreprise.francetravail.fr/connexion/oauth2/access_token"
SEARCH_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
# One offer by id. A closed offer answers 204 No Content with an empty body; an open one
# answers 200 with the full offer and no status field (measured 2026-10-19 on 9 stored
# offers: 6 × 204, 3 × 200; scripts/ft_closed_probe.py). 404 is read as gone too.
DETAIL_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/{id}"
PAGE_SIZE = 150
# Pagination is the `range` QUERY PARAMETER ("0-149"), not an HTTP Range header: the API
# silently ignores the header and answers page 1 every time (measured 2026-10-18, 7 pages
# of the same 150 offers). The documented window: the range start may not exceed 1000 and
# its end may not exceed 1149, so with 150-offer pages a single query reaches 1050 offers
# over 7 pages and no more. Per department that ceiling was out of reach; a national query
# hits it, so we clamp the range, stop, and say so instead of being refused (on 2026-10-18 a
# range of 3000-3149 was served, so the ceiling may be gone; the guard stays). Results are
# asked newest first (`sort=1`), so what the window drops is the oldest offers, and the
# daily run adds `publieeDepuis` (settings: sources.france_travail.published_since_days)
# so the window holds only recent offers in the first place.
MAX_RANGE_START = 1000
MAX_RANGE_END = 1149
MAX_RESULTS = MAX_RANGE_END + 1
SORT_NEWEST_FIRST = "1"  # 0 = relevance, 1 = creation date descending, 2 = distance
SCOPE = "api_offresdemploiv2 o2dsoffre"
QUERY_KEY = "_jm_query"  # set on raw items by _fetch_query, mapped to Job.search_query

_CONTRACT_MAP: dict[str, ContractType] = {
    "CDI": ContractType.CDI,
    "CDD": ContractType.CDD,
    "MIS": ContractType.INTERIM,
    "SAI": ContractType.CDD,   # saisonnier
    "ALT": ContractType.ALTERNANCE,
    "PRO": ContractType.ALTERNANCE,  # professionnalisation
    "FRA": ContractType.FREELANCE,
    "LIB": ContractType.FREELANCE,
}

_CONTENT_RANGE_RE = re.compile(r"offres\s+\d+-\d+/(\d+)", re.IGNORECASE)

# `experienceExige`, when `experienceLibelle` is empty: D = débutant accepté, E = expérience
# exigée, S = expérience souhaitée.
_EXPERIENCE_CODES: dict[str, str] = {
    "D": "Débutant accepté",
    "E": "Expérience exigée",
    "S": "Expérience souhaitée",
}
# `salaire.libelle`: "Annuel de 45000.0 Euros à 55000.0 Euros sur 12.0 mois", "Mensuel de
# 3200.00 Euros sur 13 mois". The first amount is the minimum.
_SALARY_RE = re.compile(
    r"^\s*(annuel|mensuel)\s+de\s+(\d+(?:[.,]\d+)?)\s*euros?"
    r"(?:\s+à\s+\d+(?:[.,]\d+)?\s*euros?)?(?:\s+sur\s+(\d+(?:[.,]\d+)?)\s*mois)?",
    re.IGNORECASE,
)
# A yearly amount outside this range is a typing mistake at the recruiter's (45 for 45 k€,
# a yearly figure filed as monthly): unreadable, so no salary rather than a wrong one.
_SALARY_PLAUSIBLE = (10_000.0, 300_000.0)


class FranceTravailSource:
    name = "france_travail"

    def __init__(
        self,
        profile: Profile,
        http: HttpClient | None = None,
        max_results: int = MAX_RESULTS,
        requests_per_second: float = 3.0,
        published_since_days: int | None = None,
    ) -> None:
        self._profile = profile
        self._http = http or HttpClient()
        self._max_results = max_results
        self._published_since_days = published_since_days
        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._min_interval: float = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._last_request_time: float = 0.0
        self._api_calls: int = 0
        self._query_stats: list[QueryStat] = []
        self._attempted = 0
        self._failed = 0
        self._refused = 0
        self._limited = 0

    @property
    def api_calls_count(self) -> int:
        return self._api_calls

    @property
    def request_stats(self) -> RequestStats:
        """Requests made and failed this run (token, search, detail), for the outage guard."""
        return RequestStats(self._attempted, self._failed)

    @property
    def health_note(self) -> tuple[HealthStatus, str] | None:
        """What the failed requests were, when it names the source's state: access refused
        (401 / 403 on the token or the search) or the quota reached (429 after retries)."""
        if self._refused:
            return HealthStatus.BLOCKED, "accès refusé (HTTP 401 ou 403)"
        if self._limited:
            return HealthStatus.LIMITED, "quota atteint (HTTP 429)"
        return None

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        """One counted request: a transport error, a timeout, a 429 or a 5xx after the
        client's retries (all raised by the client as httpx errors) is a failed request, and
        so is a refused one (401 / 403: the token, or the key's rights)."""
        self._attempted += 1
        try:
            resp = getattr(self._http, method)(url, **kwargs)
        except httpx.HTTPError as exc:
            self._failed += 1
            if getattr(getattr(exc, "response", None), "status_code", None) == 429:
                self._limited += 1
            raise
        if resp.status_code >= 500:
            self._failed += 1
        elif resp.status_code in (401, 403):
            self._failed += 1
            self._refused += 1
        return resp

    @property
    def query_stats(self) -> tuple[QueryStat, ...]:
        """One entry per (keyword|rome, department) query, in execution order."""
        return tuple(self._query_stats)

    def _ensure_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires_at - 60:
            return self._token
        resp = self._request(
            "post",
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": os.environ["FT_CLIENT_ID"],
                "client_secret": os.environ["FT_CLIENT_SECRET"],
                "scope": SCOPE,
            },
            params={"realm": "/partenaire"},
        )
        resp.raise_for_status()
        body = resp.json()
        self._token = body["access_token"]
        self._token_expires_at = time.monotonic() + float(body["expires_in"])
        return self._token

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_time
        wait = self._min_interval - elapsed
        if wait > 0:
            time.sleep(wait)
        self._last_request_time = time.monotonic()

    def fetch(self, since: datetime | None = None) -> Iterator[RawItem]:
        # An empty department list is a national search (`location_scope: france`): no
        # `departement` param, one paginated query per keyword.
        departments = self._profile.ft_search.departments or [None]
        keywords = self._profile.ft_search.keywords or []

        # One request per (keyword, area) — never join keywords (AND semantics)
        for keyword in keywords:
            for dept in departments:
                yield from self._fetch_query(since, dept, keyword=keyword)

        # Optional ROME-only searches (off by default — controlled by use_rome_search in profile)
        if self._profile.ft_search.use_rome_search:
            for rome_code in self._profile.ft_search.rome_codes:
                for dept in departments:
                    yield from self._fetch_query(since, dept, rome_code=rome_code)

    def _fetch_query(
        self,
        since: datetime | None,
        dept: str | None,
        *,
        keyword: str | None = None,
        rome_code: str | None = None,
    ) -> Iterator[RawItem]:
        params = _build_params(
            self._profile, since, dept, keyword=keyword, rome_code=rome_code,
            published_since_days=self._published_since_days,
        )
        label = keyword or rome_code or "no-filter"
        dept_label = dept or "all"
        start = 0
        fetched = 0
        total: int | None = None
        window_exhausted = False

        # _max_results caps THIS query only — never the fan-out, so every
        # (keyword, department) pair always gets its own budget.
        try:
            while fetched < self._max_results:
                if start > MAX_RANGE_START:
                    window_exhausted = True
                    break  # no further page is addressable; see the warning in `finally`
                end = min(start + PAGE_SIZE - 1, MAX_RANGE_END)
                token = self._ensure_token()
                self._throttle()
                resp = self._request(
                    "get",
                    SEARCH_URL,
                    headers={"Authorization": f"Bearer {token}"},
                    params={**params, "range": f"{start}-{end}"},
                )
                self._api_calls += 1

                if resp.status_code == 400:
                    # A refused range ends this query, it does not end the run: the other
                    # keywords are still worth fetching. On the first page there is no
                    # range to refuse: the query itself was, and that is a failed request,
                    # not an empty answer.
                    if start == 0:
                        self._failed += 1
                    logger.warning(
                        "%s: area=%s %s (HTTP 400), stopping this query",
                        self.name, dept_label,
                        "query refused" if start == 0 else f"range {start}-{end} refused",
                    )
                    break
                resp.raise_for_status()

                if resp.status_code == 204:
                    break

                body = resp.json()
                results: list[RawItem] = body.get("resultats") or []
                page_total = _parse_content_range_total(resp.headers.get("Content-Range", ""))
                if page_total is not None:
                    total = page_total

                for item in results:
                    item[QUERY_KEY] = label  # adapter-private: which query returned the item
                    yield item
                    fetched += 1
                    if fetched >= self._max_results:
                        return

                if total is None or fetched >= total or not results:
                    break
                start += len(results)
        finally:
            # Runs on normal exit, on the max_results return, and on errors.
            if window_exhausted and total is not None and fetched < total:
                # Drained the whole window and the API says there is more. Nationwide this
                # is the ceiling that bites, and it must not be silent.
                logger.warning(
                    "%s: area=%s truncated by the API window: %d of %d offers reachable "
                    "(narrow the keyword, or restrict location_scope)",
                    self.name, dept_label, fetched, total,
                )
            self._query_stats.append(QueryStat(label, dept_label, fetched, total, self.name))
            available = total if total is not None else "?"
            # Query keywords come from the private profile: aggregates at INFO, keyword at DEBUG.
            logger.info("query dept=%s fetched=%d available=%s", dept_label, fetched, available)
            logger.debug(
                "query keyword=%s dept=%s fetched=%d available=%s",
                label, dept_label, fetched, available,
            )

    def check_offer(self, source_job_id: str) -> OfferStatus:
        """Ask the API whether a stored offer is still online. One throttled call.

        Only a clear answer is reported: 200 is OPEN, 204 and 404 are CLOSED. Everything
        else (a refused request, 429 or 5xx after the client's retries, a timeout, a
        transport error) is UNKNOWN and the caller leaves the job as it is. A token
        failure propagates: it would fail for every offer, so the caller stops instead.
        """
        token = self._ensure_token()
        self._throttle()
        try:
            resp = self._request(
                "get",
                DETAIL_URL.format(id=source_job_id),
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            self._api_calls += 1
            logger.warning("%s: offer check failed: %s", self.name, type(exc).__name__)
            return OfferStatus.UNKNOWN
        self._api_calls += 1
        if resp.status_code == 200:
            return OfferStatus.OPEN
        if resp.status_code in (204, 404):
            return OfferStatus.CLOSED
        logger.warning("%s: offer check answered HTTP %d", self.name, resp.status_code)
        return OfferStatus.UNKNOWN

    def to_job(self, raw: RawItem) -> Job:
        return Job(
            source=self.name,
            source_job_id=raw["id"],
            title=raw.get("intitule", ""),
            company=(raw.get("entreprise") or {}).get("nom", ""),
            location=(raw.get("lieuTravail") or {}).get("libelle", ""),
            workplace_type=WorkplaceType.UNKNOWN,
            contract_type=_CONTRACT_MAP.get(
                raw.get("typeContrat", ""), ContractType.UNKNOWN
            ),
            description=raw.get("description", ""),
            url=(raw.get("origineOffre") or {}).get("urlOrigine", ""),
            published_at=_parse_dt(raw.get("dateCreation")),
            collected_at=datetime.now(UTC),
            search_query=raw.get(QUERY_KEY),
            **source_facts(raw),
        )


def source_facts(raw: RawItem) -> dict[str, str | float | None]:
    """The offer's structured fields as the neutral `Job` fields of the same names.

    Kept apart from `to_job` so `job-match reprocess` can read them back from a stored raw
    payload (offers collected before these fields existed). Nothing is derived from the
    description here.
    """
    if not isinstance(raw, dict):
        return {"declared_experience": None, "occupation_code": None, "salary_min": None}
    return {
        "declared_experience": _declared_experience(raw),
        "occupation_code": _text(raw.get("romeCode")).upper() or None,
        "salary_min": _salary_min(raw.get("salaire")),
    }


def _text(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _declared_experience(raw: RawItem) -> str | None:
    """`experienceLibelle` ("8 An(s)", "Débutant accepté", "Expérience exigée de 3 An(s)"),
    else the wording of the `experienceExige` code, then `experienceCommentaire` (free text:
    "sur un poste similaire", sometimes the years themselves) after a dash."""
    label = _text(raw.get("experienceLibelle")) or _EXPERIENCE_CODES.get(
        _text(raw.get("experienceExige")).upper(), ""
    )
    comment = _text(raw.get("experienceCommentaire"))
    if comment and comment.lower() not in label.lower():
        label = f"{label} - {comment}" if label else comment
    return label or None


def _salary_min(salaire: object) -> float | None:
    """The minimum gross salary per year in euros, from `salaire.libelle`. A monthly amount
    is multiplied by its number of months (12 when not stated). An hourly rate, a free-text
    comment or an implausible amount is None: never estimated."""
    if not isinstance(salaire, dict):
        return None
    m = _SALARY_RE.match(_text(salaire.get("libelle")))
    if not m:
        return None
    amount = float(m.group(2).replace(",", "."))
    if m.group(1).lower() == "mensuel":
        months = float(m.group(3).replace(",", ".")) if m.group(3) else 12.0
        amount *= months if 12.0 <= months <= 16.0 else 12.0
    low, high = _SALARY_PLAUSIBLE
    return amount if low <= amount <= high else None


def _build_params(
    profile: Profile,
    since: datetime | None,
    dept: str | None,
    *,
    keyword: str | None = None,
    rome_code: str | None = None,
    published_since_days: int | None = None,
) -> dict[str, str]:
    # Newest first, always: the API window caps a query at 1050 offers, and newest-first
    # means the cut falls on the oldest ones.
    params: dict[str, str] = {"sort": SORT_NEWEST_FIRST}
    if keyword:
        params["motsCles"] = keyword  # single keyword — never combined with ROME
    elif rome_code:
        params["codeROME"] = rome_code  # ROME-only, no keywords
    if dept:
        params["departement"] = dept
    if since:
        params["minCreationDate"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    if published_since_days is not None:
        params["publieeDepuis"] = str(published_since_days)
    return params


def _parse_content_range_total(header: str) -> int | None:
    m = _CONTENT_RANGE_RE.match(header.strip())
    return int(m.group(1)) if m else None


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).astimezone(UTC)
    except (ValueError, TypeError):
        logger.debug("could not parse datetime: %r", s)
        return None
