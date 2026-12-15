"""Recruitee career sites through the Careers Site API (ADR 0032).

    GET https://<subdomain>.recruitee.com/api/offers/
    → {"offers": [{id, slug, status, title, description, requirements, careers_url,
                   published_at ("YYYY-MM-DD HH:MM:SS UTC"), remote, hybrid, on_site,
                   locations[{city, country, country_code}], employment_type_code, ...}]}

Documented at docs.recruitee.com/reference/offers, the call the career site itself makes:
one GET per board, every offer with its description, no detail call, the listing complete.

**Deadline:** the docs require an `X-Careers-Sites-Token` header from 10 February 2027,
created by the employer. From then on a board answers 401 and is reported unavailable with
that reason; no token is ever looked for (it is the employer's, not mine).
"""
from job_match.domain.models import WorkplaceType
from job_match.normalization.text import html_to_text

API_URL = "https://{slug}.recruitee.com/api/offers/"

# `employment_type_code` words that name a contract; `fulltime` alone is working time.
_EMPLOYMENT: tuple[tuple[str, str], ...] = (
    ("permanent", "permanent"), ("fixed_term", "fixed term"), ("intern", "internship"),
    ("apprentice", "apprenticeship"), ("freelance", "freelance"), ("contract", "contractor"),
    ("temporary", "temporary"),
)


def offers(body: object) -> list[dict] | None:
    """The published offers of an answer, None when it is not a Recruitee board."""
    if not isinstance(body, dict) or not isinstance(body.get("offers"), list):
        return None
    out = []
    for offer in body["offers"]:
        if not isinstance(offer, dict) or offer.get("id") is None:
            continue
        if offer.get("status") not in (None, "published"):
            continue
        out.append(offer)
    return out


def _location(raw: dict) -> str:
    places: list[str] = []
    for loc in raw.get("locations") or []:
        if isinstance(loc, dict):
            place = ", ".join(str(p) for p in (loc.get("city"), loc.get("country")) if p)
            if place and place not in places:
                places.append(place)
    if not places:  # the older flat fields
        flat = raw.get("location") or ", ".join(
            str(p) for p in (raw.get("city"), raw.get("country")) if p)
        if flat:
            places.append(str(flat))
    return " / ".join(places)


def map_item(raw: dict) -> tuple[str, str, str, WorkplaceType, str | None, str]:
    """(title, url, location, workplace, contract hint, description) of one offer."""
    if raw.get("remote") is True:
        workplace = WorkplaceType.REMOTE
    elif raw.get("hybrid") is True:
        workplace = WorkplaceType.HYBRID
    elif raw.get("on_site") is True:
        workplace = WorkplaceType.ONSITE
    else:
        workplace = WorkplaceType.UNKNOWN
    code = str(raw.get("employment_type_code") or "").lower()
    contract = next((word for key, word in _EMPLOYMENT if key in code), None)
    text = "\n".join(p for p in (html_to_text(raw.get("description")),
                                  html_to_text(raw.get("requirements"))) if p)
    return (
        str(raw.get("title") or "").strip(),
        str(raw.get("careers_url") or ""),
        _location(raw),
        workplace,
        contract,
        text,
    )


def published(raw: dict) -> str | None:
    """`2026-12-01 09:30:00 UTC` → ISO 8601."""
    value = str(raw.get("published_at") or raw.get("created_at") or "").strip()
    if not value:
        return None
    return value.replace(" UTC", "+00:00").replace(" ", "T", 1)


__all__ = ["API_URL", "map_item", "offers", "published"]
