"""Teamtailor career sites through the RSS feed they publish (ADR 0032).

Teamtailor documents the feed for syndication ("RSS feed: how-to guide", support.teamtailor
.com/en/articles/11171756): every career site serves it, no key, on its own host
(`<company>.teamtailor.com` or a custom domain such as `jobs.company.com`):

    GET https://<host>/jobs.rss?per_page=100&offset=<n>     (the first 100 jobs by default)
    → RSS 2.0, xmlns:tt="https://teamtailor.com/locations":
      <item>
        <title>, <description> (HTML, escaped), <pubDate> (RFC 822),
        <link>https://<host>/jobs/<numeric id>-<slug></link>, <guid> (a UUID),
        <remoteStatus>hybrid</remoteStatus>,
        <tt:locations><tt:location><tt:name/><tt:city/><tt:country/></tt:location></tt:locations>,
        <tt:department/>, <tt:role/>
      </item>

One GET per hundred jobs, the descriptions included: no detail call. The feed names no
contract type: the text parser reads the description. `remoteStatus` was seen as `hybrid`
(2026-12-15); `fully` / `remote` read as remote and `none` / `onsite` as on site, anything
else stays unknown. The country is a name ("Belgium"), which the location gate reads.

This module reads the feed and maps an item; `AtsBoardSource` (ats.py) makes the calls.
"""
import re

from job_match.adapters.jobs.feeds import child_text, children, local, parse_xml, rfc822_iso
from job_match.domain.models import WorkplaceType
from job_match.normalization.text import html_to_text

FEED_URL = "https://{host}/jobs.rss"
PAGE = 100
_JOB_ID = re.compile(r"/jobs/(\d+)")
_REMOTE: dict[str, WorkplaceType] = {
    "fully": WorkplaceType.REMOTE, "remote": WorkplaceType.REMOTE,
    "fully_remote": WorkplaceType.REMOTE, "hybrid": WorkplaceType.HYBRID,
    "temporary": WorkplaceType.HYBRID, "none": WorkplaceType.ONSITE,
    "onsite": WorkplaceType.ONSITE, "on_site": WorkplaceType.ONSITE,
}


def parse_feed(content: bytes) -> list[dict]:
    """The feed's jobs as plain dicts (stored as raw payloads). ValueError when the body
    is not an RSS feed. A job without an id (numeric in its link, else its guid) is dropped."""
    root = parse_xml(content)
    if local(root.tag) != "rss":
        raise ValueError("not an RSS feed")
    channel = next(iter(children(root, "channel")), None)
    items: list[dict] = []
    for item in children(channel, "item") if channel is not None else []:
        link = child_text(item, "link")
        m = _JOB_ID.search(link)
        job_id = m.group(1) if m else re.sub(r"[^A-Za-z0-9-]", "", child_text(item, "guid"))
        if not job_id:
            continue
        locations = []
        for group in children(item, "locations"):
            for place in children(group, "location"):
                locations.append({k: child_text(place, k)
                                  for k in ("name", "city", "country", "zip")})
        items.append({
            "id": job_id[:64],
            "title": child_text(item, "title"),
            "link": link,
            "description": child_text(item, "description"),
            "published": rfc822_iso(child_text(item, "pubDate")),
            "remote_status": child_text(item, "remoteStatus"),
            "department": child_text(item, "department"),
            "locations": locations,
        })
    return items


def map_item(raw: dict) -> tuple[str, str, str, WorkplaceType, str | None, str]:
    """(title, url, location, workplace, contract hint, description) of one job."""
    places: list[str] = []
    for loc in raw.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        city = str(loc.get("city") or loc.get("name") or "").strip()
        country = str(loc.get("country") or "").strip()
        place = ", ".join(p for p in (city, country) if p)
        if place and place.lower() not in (p.lower() for p in places):
            places.append(place)
    status = str(raw.get("remote_status") or "").strip().lower()
    return (
        str(raw.get("title") or "").strip(),
        str(raw.get("link") or ""),
        " / ".join(places),
        _REMOTE.get(status, WorkplaceType.UNKNOWN),
        None,  # the feed names no contract type
        html_to_text(raw.get("description")),
    )


__all__ = ["FEED_URL", "PAGE", "map_item", "parse_feed"]
