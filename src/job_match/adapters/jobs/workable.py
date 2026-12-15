"""Workable career pages through the public widget endpoint (ADR 0032).

Workable documents "public endpoints" for embedding an account's jobs
(help.workable.com/hc/en-us/articles/4903195036183): `www.workable.com/api/accounts/<account>`
answers with a redirect to the widget endpoint, which is what is called here:

    GET https://apply.workable.com/api/v1/widget/accounts/<account>?details=true
    → {name, description, jobs[{title, shortcode, code, employment_type ("Full-time"),
                               telecommuting (bool), url, application_url,
                               published_on ("YYYY-MM-DD"), country, city, state,
                               locations[{country, countryCode, city, region}],
                               description (HTML)}]}

One GET per board, descriptions included (`details=true`), the listing complete. Workable
asks for at most 10 requests per 10 seconds; one per board and run stays far below.
"""
from job_match.domain.models import WorkplaceType
from job_match.normalization.text import html_to_text

API_URL = "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"


def jobs(body: object) -> list[dict] | None:
    """The jobs of an answer, each with `id` = its shortcode; None when it is no board."""
    if not isinstance(body, dict) or not isinstance(body.get("jobs"), list):
        return None
    out = []
    for job in body["jobs"]:
        if isinstance(job, dict) and job.get("shortcode"):
            job["id"] = str(job["shortcode"])
            out.append(job)
    return out


def map_item(raw: dict) -> tuple[str, str, str, WorkplaceType, str | None, str]:
    """(title, url, location, workplace, contract hint, description) of one job."""
    places: list[str] = []
    for loc in raw.get("locations") or [raw]:
        if isinstance(loc, dict) and not loc.get("hidden"):
            place = ", ".join(str(p) for p in (loc.get("city"), loc.get("country")) if p)
            if place and place not in places:
                places.append(place)
    return (
        str(raw.get("title") or "").strip(),
        str(raw.get("url") or raw.get("shortlink") or ""),
        " / ".join(places),
        WorkplaceType.REMOTE if raw.get("telecommuting") is True else WorkplaceType.UNKNOWN,
        str(raw.get("employment_type") or "") or None,
        html_to_text(raw.get("description")),
    )


__all__ = ["API_URL", "jobs", "map_item"]
