"""`job-match discover-ats`: which public feed serves each target company (ADR 0032).

For each company of `config/companies.yaml` that is not verified yet (`ats_verified`) nor
already read (`config/ats_boards.yaml`), the careers page is read once and its ATS found by
URL or script pattern, then the ATS's public feed is asked how many offers it lists:

    greenhouse, lever, ashby, smartrecruiters, workday   the JSON endpoints (detect.py)
    teamtailor   https://<host>/jobs.rss          (a *.teamtailor.com link, or its CDN)
    recruitee    https://<x>.recruitee.com/api/offers/
    workable     https://apply.workable.com/api/v1/widget/accounts/<x>
    personio     https://<x>.jobs.personio.de/xml
    talentsoft   https://<host>/handlers/offerRss.ashx?LCID=1036
    jsonld       the careers host's sitemap, one offer page's JobPosting block

A platform recognized without a public feed (Taleo, SuccessFactors, DigitalRecruiters,
Flatchr, Taleez, Jobaffinity...) is reported as such unless its site publishes JSON-LD.

Nothing found here is read by a source: each answer is a *proposal* written to
`config/ats_proposals.yaml` (status `proposed`, `ats_verified: false`, the date), with the
board line to paste into `config/ats_boards.yaml` once checked by hand.

Politeness: robots.txt is read first for every page, sitemap and feed host (a disallowed
URL is never fetched, a redirect is followed by hand so each hop is asked); one request at
a time, `delay` seconds apart whatever the host; no retry: a 401 / 403 / 429 is reported
as blocked, never worked around. Only counts are kept, no offer text.
"""
import logging
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from job_match.adapters.http import HttpClient
from job_match.adapters.jobs import jsonld, personio, recruitee, talentsoft, teamtailor, workable
from job_match.adapters.robots import Robots
from job_match.companies import detect
from job_match.config.schema import TargetCompany

logger = logging.getLogger(__name__)

PROPOSED, NO_FEED, CUSTOM, BLOCKED, NOT_FOUND = (
    "proposed", "no_public_feed", "custom", "blocked", "not_found")
CONFIGURED = "already_read"  # the board found is already in ats_boards.yaml, under a name
STATUSES = (PROPOSED, CONFIGURED, BLOCKED, NO_FEED, CUSTOM, NOT_FOUND)
FEED_ATS = ("teamtailor", "recruitee", "workable", "personio", "talentsoft", "jsonld")
DEFAULT_DELAY = 2.0
MAX_PROBES = 6
MAX_REDIRECTS = 4
_HTML = "text/html,application/xhtml+xml;q=0.9"
_XML = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8"
_BLOCKING = (401, 403, 429)

_ID = r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}"
_HOST_LINKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("teamtailor", re.compile(r"https?://([a-z0-9-]+\.teamtailor\.com)\b", re.I)),
    ("recruitee", re.compile(r"https?://([a-z0-9-]+)\.recruitee\.com\b", re.I)),
    ("personio", re.compile(r"https?://([a-z0-9-]+)\.jobs\.personio\.(?:de|com)\b", re.I)),
    ("workable", re.compile(
        rf"apply\.workable\.com/(?:api/v\d/widget/accounts/)?(?!j/|api/)({_ID})", re.I)),
    ("workable", re.compile(rf"www\.workable\.com/api/accounts/({_ID})", re.I)),
)
# careers-analytics.recruitee.com: the statistics script of every Recruitee site, no board.
_NOT_AN_ID = detect._NOT_AN_ID | {"www", "app", "assets", "cdn", "j", "careers-page",
                                  "careers-analytics"}
# A career site on its own domain served by Teamtailor / Talentsoft says so in its assets.
_TEAMTAILOR_SITE = re.compile(r"teamtailor-cdn\.com|\.teamtailor\.com/(?:assets|packs)", re.I)
_TALENTSOFT_SITE = re.compile(r"offerRss\.ashx|talent-soft\.com", re.I)
_MORE_PLATFORMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("taleez", re.compile(r"taleez\.com", re.I)),
    ("cegid", re.compile(r"cegid\.com/(?:fr/)?recrutement|cegid-talentsoft", re.I)),
)


@dataclass
class Proposal:
    company: str
    country: str
    status: str = NOT_FOUND
    ats: str | None = None
    identifier: str | None = None
    postings: int | None = None   # what the feed lists, every country
    method: str | None = None     # url | page | sitemap | slug
    platform: str | None = None   # no_public_feed: the recognized platform
    guess: str | None = None
    notes: list[str] = field(default_factory=list)

    def board_line(self) -> str | None:
        """The `config/ats_boards.yaml` entry to paste once the proposal is checked."""
        if self.status != PROPOSED or not self.ats or not self.identifier:
            return None
        name = self.company.replace('"', "'")
        return (f'{{company: "{name}", ats: {self.ats}, slug: {self.identifier}, '
                f"country: {self.country}}}")


def host_candidates(text: str, method: str) -> list[detect.Candidate]:
    """Boards of the feed ATS named in a URL or a page (Teamtailor's id is a host)."""
    found: list[detect.Candidate] = []
    for ats, pattern in _HOST_LINKS:
        for m in pattern.finditer(text):
            ident = m.group(1).strip(".").lower() if ats != "workable" else m.group(1).strip(".")
            if ident.lower().split(".", 1)[0] in _NOT_AN_ID:
                continue
            if all((c.ats, c.identifier.lower()) != (ats, ident.lower()) for c in found):
                found.append(detect.Candidate(ats, ident, method))
    return found


def platforms_in(text: str) -> list[str]:
    found = detect.platforms_in(text)
    return found + [name for name, pattern in _MORE_PLATFORMS
                    if pattern.search(text) and name not in found]


class Discoverer:
    def __init__(self, http: HttpClient | None = None, delay: float = DEFAULT_DELAY,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._http = http or HttpClient(max_retries=0, timeout_read=20.0)
        self._delay = delay
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None
        self._robots = Robots(self._robots_txt)
        # The JSON endpoints are probed by detect.py, on the same client and pace.
        self._detector = detect.Detector(http=self._http, page_http=self._http,
                                         per_host_interval=0.0, sleep=sleep, clock=clock)
        self.requests = 0

    def close(self) -> None:
        self._http.close()

    @property
    def total_requests(self) -> int:
        return self.requests + self._detector.requests

    # ------------------------------------------------------------------ HTTP

    def _wait(self) -> None:
        if self._last is not None:
            wait = self._delay - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()

    def _get(self, url: str, accept: str) -> tuple[httpx.Response | None, str | None]:
        self._wait()
        self.requests += 1
        try:
            return self._http.get(url, headers={"Accept": accept}), None
        except httpx.HTTPStatusError as exc:  # 429 / 5xx: no retry here
            return exc.response, None
        except Exception as exc:
            return None, type(exc).__name__

    def _robots_txt(self, url: str) -> tuple[int | None, str | None]:
        resp, _why = self._get(url, "text/plain")
        if resp is None:
            return None, None
        return resp.status_code, resp.text if resp.status_code == 200 else None

    def fetch(self, url: str, accept: str) -> tuple[httpx.Response | None, str | None]:
        """One GET, its redirects followed by hand: robots.txt asked at every hop."""
        for _hop in range(MAX_REDIRECTS + 1):
            if not self._robots.allowed(url):
                return None, "robots.txt"
            resp, why = self._get(url, accept)
            if resp is None:
                return None, why
            location = resp.headers.get("location")
            if resp.status_code in (301, 302, 303, 307, 308) and location:
                url = urljoin(url, location)
                continue
            return resp, None
        return None, "too many redirects"

    # ------------------------------------------------------------------ probes

    def probe(self, ats: str, ident: str) -> tuple[int | None, str | None]:
        """(offers listed, None) when the public feed answers with a board, else (None, why)."""
        if ats not in FEED_ATS:
            self._wait()
            return self._detector.probe(ats, ident)
        if ats == "jsonld":
            return self._probe_jsonld(ident)
        url = {
            "teamtailor": teamtailor.FEED_URL.format(host=ident),
            "recruitee": recruitee.API_URL.format(slug=ident),
            "workable": workable.API_URL.format(slug=ident).split("?", 1)[0],
            "personio": personio.FEED_URL.format(slug=ident, language="en"),
            "talentsoft": talentsoft.FEED_URL.format(host=ident),
        }[ats]
        json_api = ats in ("recruitee", "workable")
        resp, why = self.fetch(url, "application/json" if json_api else _XML)
        if resp is None:
            return None, why
        if resp.status_code != 200:
            return None, f"HTTP {resp.status_code}"
        try:
            if ats == "recruitee":
                items = recruitee.offers(resp.json())
            elif ats == "workable":
                items = workable.jobs(resp.json())
            else:
                parse = {"teamtailor": teamtailor.parse_feed, "personio": personio.parse_feed,
                         "talentsoft": talentsoft.parse_feed}[ats]
                items = parse(resp.content)
        except ValueError:
            return None, "unexpected shape"
        return (len(items), None) if items is not None else (None, "unexpected shape")

    def _probe_jsonld(self, host: str) -> tuple[int | None, str | None]:
        """Offer pages in the host's sitemap, once one of them shows a JobPosting block."""
        sitemaps = [u for u in self._robots.sitemaps(f"https://{host}/")
                    if urlsplit(u).hostname == host] or [f"https://{host}/sitemap.xml"]
        pages: list[str] = []
        for url in sitemaps[:2]:
            resp, why = self.fetch(url, _XML)
            if resp is None or resp.status_code != 200:
                continue
            try:
                found, nested = jsonld.sitemap_entries(resp.content)
            except ValueError:
                continue
            if nested and not found:  # an index: its offer sitemap, if one is named so
                job_maps = [u for u in nested if urlsplit(u).hostname == host
                            and re.search(r"job|offre|emploi|vacan|career", u, re.I)]
                for child in job_maps[:1]:
                    resp, why = self.fetch(child, _XML)
                    if resp is not None and resp.status_code == 200:
                        try:
                            found = jsonld.sitemap_entries(resp.content)[0]
                        except ValueError:
                            found = []
            pages += [loc for loc, _mod in found if urlsplit(loc).hostname == host
                      and jsonld.OFFER_PATH.search(urlsplit(loc).path)]
            if pages:
                break
        if not pages:
            return None, "no offer page in the sitemap"
        resp, why = self.fetch(pages[0], _HTML)
        if resp is None or resp.status_code != 200:
            return None, why or f"HTTP {resp.status_code}"
        if not jsonld.job_postings(resp.text[:jsonld.MAX_PAGE_BYTES]):
            return None, "no JobPosting markup"
        return len(dict.fromkeys(pages)), None

    def _try(self, cands: Iterable[detect.Candidate], result: Proposal,
             tried: set[tuple[str, str]]) -> bool:
        for cand in cands:
            key = (cand.ats, cand.identifier.lower())
            if key in tried:
                continue
            if len(tried) >= MAX_PROBES:
                result.notes.append("probe limit reached")
                return False
            tried.add(key)
            count, why = self.probe(cand.ats, cand.identifier)
            if count:
                result.status, result.ats, result.identifier = PROPOSED, cand.ats, cand.identifier
                result.postings, result.method = count, cand.method
                return True
            why = why or "0 offers"
            result.notes.append(f"{cand.method} {cand.ats}:{cand.identifier} → {why}")
            blocked = why == "robots.txt" or any(f"HTTP {c}" == why for c in _BLOCKING)
            if blocked and result.ats is None:  # kept unless something else answers
                result.ats, result.identifier = cand.ats, cand.identifier
        return False

    # ------------------------------------------------------------------ one company

    def discover(self, company: TargetCompany) -> Proposal:
        result = Proposal(company.name, company.country, guess=company.ats_guess)
        tried: set[tuple[str, str]] = set()
        url = company.careers_url or ""

        def found_in(text: str, method: str) -> list[detect.Candidate]:
            return detect.candidates_in(text, method) + host_candidates(text, method)

        # 1. The URL names its ATS.
        if self._try(found_in(url, "url"), result, tried):
            return result

        # 2. The careers page links to it, or is served by it.
        platforms = platforms_in(url)
        page_ok = page_blocked = False
        host = urlsplit(url).hostname
        if url:
            resp, why = self.fetch(url, _HTML)
            if resp is None:
                result.notes.append(f"page → {why}")
                page_blocked = why == "robots.txt"
            elif resp.status_code != 200:
                result.notes.append(f"page → HTTP {resp.status_code}")
                page_blocked = resp.status_code in _BLOCKING
            else:
                page_ok = True
                final = str(resp.url)
                host = urlsplit(final).hostname
                kind = resp.headers.get("content-type", "")
                html = resp.text[:detect._PAGE_LIMIT] if "html" in kind or not kind else ""
                text = f"{final}\n{html}"
                cands = found_in(text, "page")
                if host and _TEAMTAILOR_SITE.search(html) and not host.endswith("teamtailor.com"):
                    cands.append(detect.Candidate("teamtailor", host, "page"))
                if host and _TALENTSOFT_SITE.search(text):
                    cands.append(detect.Candidate("talentsoft", host, "page"))
                if self._try(cands, result, tried):
                    return result
                platforms += [p for p in platforms_in(text) if p not in platforms]

        # 3. The careers site's own JobPosting markup.
        if host and (page_ok or not page_blocked):
            if self._try([detect.Candidate("jsonld", host, "sitemap")], result, tried):
                return result

        # 4. The guessed ATS, the name as its slug.
        guess = company.ats_guess
        if guess in detect.SLUG_ATS + ("recruitee", "workable", "personio", "teamtailor"):
            slugs = detect.slugs_for(company.name)[:2]
            if guess == "teamtailor":
                slugs = [f"{s}.teamtailor.com" for s in slugs]
            if self._try([detect.Candidate(guess, s, "slug") for s in slugs], result, tried):
                return result

        if result.ats is not None or (page_blocked and not platforms):
            result.status = BLOCKED
        elif platforms:
            result.status, result.platform = NO_FEED, platforms[0]
        elif page_ok:
            result.status = CUSTOM
        return result


def to_check(companies: Iterable[TargetCompany], configured: Iterable[str], *,
             everything: bool = False) -> list[TargetCompany]:
    """The companies worth a look: not verified and not read by a board yet."""
    if everything:
        return list(companies)
    known = {name.casefold() for name in configured}
    return [c for c in companies if not c.ats_verified and c.name.casefold() not in known]


def mark_configured(results: Iterable[Proposal],
                    boards: Iterable[tuple[str, str, str]]) -> None:
    """A proposal whose board is already read (`(company, ats, slug)` of ats_boards.yaml),
    under another company name (a group's shared board), is not proposed twice."""
    read = {(ats, slug.casefold()): company for company, ats, slug in boards}
    for p in results:
        if p.status == PROPOSED and p.ats and p.identifier:
            owner = read.get((p.ats, p.identifier.casefold()))
            if owner is not None:
                p.status = CONFIGURED
                p.notes.append(f"board déjà lu pour {owner}")


def discover_all(companies: Iterable[TargetCompany], discoverer: Discoverer,
                 progress: Callable[[int, Proposal], None] | None = None) -> list[Proposal]:
    results = []
    for i, company in enumerate(companies, 1):
        found = discoverer.discover(company)
        logger.info("%s: %s %s", company.name, found.status, found.ats or found.platform or "")
        results.append(found)
        if progress:
            progress(i, found)
    return results


__all__ = ["BLOCKED", "CONFIGURED", "CUSTOM", "DEFAULT_DELAY", "NOT_FOUND", "NO_FEED",
           "PROPOSED", "STATUSES", "Discoverer", "Proposal", "discover_all", "host_candidates",
           "mark_configured", "platforms_in", "to_check"]
