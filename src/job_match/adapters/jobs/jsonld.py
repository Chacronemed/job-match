"""In-house career sites through their schema.org JobPosting markup (ADR 0032).

A company that runs its own career site (or an ATS with no public feed, DigitalRecruiters
for one) still tells search engines about each offer: the offer page carries a
`<script type="application/ld+json">` block of type `JobPosting` (Google's job search reads
it), and the site's sitemap lists the offer pages. Both are published to be read by
machines; nothing else of the page is used, no HTML is scraped.

    robots.txt          → may this client read the sitemap and the pages? Crawl-delay?
    GET <sitemap>       → <urlset><url><loc/><lastmod/></url>…  or a <sitemapindex>
    GET <offer page>    → <script type="application/ld+json">{"@type": "JobPosting",
                            title, description (HTML), datePosted, validThrough,
                            employmentType, jobLocation{address{addressLocality,
                            addressRegion, addressCountry}}, jobLocationType ("TELECOMMUTE"),
                            applicantLocationRequirements, experienceRequirements
                            {monthsOfExperience}, url}</script>

The sitemap is the listing: an offer page it no longer lists is closed. A page is read once
(its id, the hash of its URL, is then known), at most `max_postings` new pages per board
and run (30 by default), the newest first when the sitemap dates them, at the pace the
site's Crawl-delay asks for. A path robots.txt disallows is never fetched.
"""
import json
import re
from datetime import UTC, datetime
from typing import Any

from job_match.adapters.jobs.feeds import child_text, children, local, parse_xml
from job_match.domain.models import WorkplaceType
from job_match.normalization.text import html_to_text

DEFAULT_MAX_PAGES = 30   # offer pages read per board and run (new ones only)
MAX_SITEMAPS = 5         # child sitemaps read from a sitemap index
MAX_PAGE_BYTES = 3_000_000
MAX_CRAWL_DELAY = 60.0   # a site asking for more is not read (it would take too long)
# A path that names an offer page, when the board gives no `path_filter` of its own.
# Something must follow the word: `/careers/` alone is the listing page, not an offer.
OFFER_PATH = re.compile(
    r"/(?:jobs?|offres?(?:-d-emploi)?|emplois?|vacanc(?:y|ies)|vacatures?|careers?|"
    r"carrieres?|positions?|postes?|annonces?)[/-][^?#]*?[A-Za-z0-9]{3,}", re.IGNORECASE)
_SCRIPT = re.compile(
    r"<script\b[^>]*type\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script\s*>",
    re.IGNORECASE | re.DOTALL)

# schema.org `employmentType` values that name a contract; FULL_TIME / PART_TIME are
# working time and say nothing of it. Any other text ("CDI") goes to the contract parser.
_EMPLOYMENT = {"contractor": "freelance", "temporary": "temporary", "intern": "internship",
               "full_time": None, "part_time": None, "per_diem": None, "volunteer": None,
               "other": None}


def sitemap_entries(content: bytes) -> tuple[list[tuple[str, str]], list[str]]:
    """((page URL, lastmod) of a urlset, child sitemap URLs of an index). ValueError when
    the body is not a sitemap."""
    root = parse_xml(content)
    kind = local(root.tag)
    if kind == "sitemapindex":
        return [], [child_text(s, "loc") for s in children(root, "sitemap")
                    if child_text(s, "loc")]
    if kind != "urlset":
        raise ValueError("not a sitemap")
    pages = [(child_text(u, "loc"), child_text(u, "lastmod")) for u in children(root, "url")]
    return [(loc, mod) for loc, mod in pages if loc], []


def job_postings(html: str) -> list[dict]:
    """The JobPosting objects of a page's JSON-LD blocks (inside `@graph` or a list too).
    A block that is not valid JSON is skipped; nothing in it is executed."""
    found: list[dict] = []
    for block in _SCRIPT.findall(html):
        try:
            data = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        _collect(data, found, depth=0)
    return found


def _collect(node: Any, found: list[dict], depth: int) -> None:
    if depth > 4:
        return
    if isinstance(node, list):
        for item in node:
            _collect(item, found, depth + 1)
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "JobPosting" in kinds:
            found.append(node)
        elif isinstance(node.get("@graph"), list):
            _collect(node["@graph"], found, depth + 1)


def _names(value: Any) -> list[str]:
    """Place names out of schema.org's many shapes: "France", {"name": …}, an address, a
    list of any of these."""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [n for item in value for n in _names(item)]
    if not isinstance(value, dict):
        return []
    address = value.get("address")
    if isinstance(address, (dict, list)):
        return _names(address)
    if any(k in value for k in ("addressLocality", "addressRegion", "addressCountry")):
        parts = [_names(value.get(k)) for k in ("addressLocality", "addressRegion",
                                                 "addressCountry")]
        place = ", ".join(dict.fromkeys(p for group in parts for p in group))
        return [place] if place else []
    return _names(value.get("name"))


def is_expired(raw: dict, now: datetime | None = None) -> bool:
    """`validThrough` in the past: the site still shows the page, the offer is over."""
    value = str(raw.get("validThrough") or "").strip()
    if not value:
        return False
    try:
        until = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return until < (now or datetime.now(UTC))


def map_item(raw: dict) -> tuple[str, str, str, WorkplaceType, str | None, str]:
    """(title, url, location, workplace, contract hint, description) of one JobPosting.

    A remote offer's `applicantLocationRequirements` (who may apply from where) joins its
    places: the remote rule reads "France" or "European Union" there."""
    places = _names(raw.get("jobLocation"))
    remote = "TELECOMMUTE" in str(raw.get("jobLocationType") or "").upper()
    if remote:
        places += _names(raw.get("applicantLocationRequirements"))
    location = " / ".join(dict.fromkeys(p for p in places if p))
    kinds = raw.get("employmentType")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    contract = None
    for kind in (str(k).strip() for k in kinds if k):
        key = kind.lower().replace("-", "_").replace(" ", "_")
        contract = _EMPLOYMENT[key] if key in _EMPLOYMENT else kind
        if contract:
            break
    parts = [html_to_text(raw.get("description"))]
    for extra in ("qualifications", "skills", "responsibilities"):
        if isinstance(raw.get(extra), str):
            parts.append(html_to_text(raw[extra]))
    if isinstance(raw.get("experienceRequirements"), str):
        parts.append(html_to_text(raw["experienceRequirements"]))
    return (
        html_to_text(str(raw.get("title") or "")),
        str(raw.get("url") or raw.get("_jm_page") or ""),
        location,
        WorkplaceType.REMOTE if remote else WorkplaceType.UNKNOWN,
        contract,
        "\n".join(p for p in parts if p).strip(),
    )


def declared_experience(raw: dict) -> str | None:
    """`experienceRequirements.monthsOfExperience` in the words of France Travail's field
    ("36 Mois"), read by the experience parser; None when the page gives no number."""
    req = raw.get("experienceRequirements")
    months = req.get("monthsOfExperience") if isinstance(req, dict) else None
    try:
        value = float(months)
    except (TypeError, ValueError):
        return None
    return f"{round(value)} Mois" if 0 <= value <= 600 else None


__all__ = ["DEFAULT_MAX_PAGES", "MAX_CRAWL_DELAY", "MAX_PAGE_BYTES", "MAX_SITEMAPS",
           "OFFER_PATH", "declared_experience", "is_expired", "job_postings", "map_item",
           "sitemap_entries"]
