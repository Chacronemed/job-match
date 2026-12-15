"""Personio career pages through the public XML job feed (ADR 0032).

Documented at developer.personio.de/v1.0/reference/get_xml ("integration of open
positions"): no key, one document per company, every position with its description.

    GET https://<company>.jobs.personio.de/xml?language=<fr|en|nl|de>
    → <workzag-jobs><position>
        <id/>, <name/>, <office/> (a city name), <additionalOffices><office/></additionalOffices>,
        <department/>, <employmentType>permanent | fixed_term | intern | trainee | freelance
        </employmentType>, <schedule>full-time</schedule>,
        <yearsOfExperience>lt-1 | 1-2 | 2-5 | 5-7 | 7-10 | 10-15 | gt-15</yearsOfExperience>,
        <jobDescriptions><jobDescription><name/><value>HTML</value></jobDescription>…,
        <createdAt>ISO 8601</createdAt>
      </position></workzag-jobs>

`yearsOfExperience` is the employer's own field: it becomes the offer's declared experience
("2-5 years" reads as 2 at least), as France Travail's does. The feed has no country and
no remote flag: the office is a city name the location gate reads ("Berlin" is abroad).
"""
from job_match.adapters.jobs.feeds import child_text, children, local, parse_xml
from job_match.domain.models import WorkplaceType
from job_match.normalization.text import html_to_text

FEED_URL = "https://{slug}.jobs.personio.de/xml?language={language}"
LANGUAGE = {"FR": "fr", "BE": "en", "UK": "en"}

_EMPLOYMENT = {"permanent": "permanent", "fixed_term": "fixed term", "intern": "internship",
               "trainee": "apprenticeship", "working_student": "internship",
               "freelance": "freelance"}
# The field's codes in the words the experience parser reads (a range reads its low end).
_YEARS = {"lt-1": "0-1 years", "1-2": "1-2 years", "2-5": "2-5 years",
          "5-7": "5-7 years", "7-10": "7-10 years", "10-15": "10-15 years",
          "gt-15": "15+ years"}


def parse_feed(content: bytes) -> list[dict]:
    """The positions as plain dicts; ValueError when the body is not a Personio feed."""
    root = parse_xml(content)
    if local(root.tag) != "workzag-jobs":
        raise ValueError("not a Personio feed")
    out: list[dict] = []
    for position in children(root, "position"):
        pid = child_text(position, "id")
        if not pid.isdigit():
            continue
        offices = [child_text(position, "office")]
        for extra in children(position, "additionalOffices"):
            offices += [(o.text or "").strip() for o in children(extra, "office")]
        sections = []
        for group in children(position, "jobDescriptions"):
            for block in children(group, "jobDescription"):
                sections.append({"name": child_text(block, "name"),
                                 "value": child_text(block, "value")})
        out.append({
            "id": pid,
            "name": child_text(position, "name"),
            "offices": [o for o in dict.fromkeys(offices) if o],
            "department": child_text(position, "department"),
            "employment_type": child_text(position, "employmentType"),
            "schedule": child_text(position, "schedule"),
            "years_of_experience": child_text(position, "yearsOfExperience"),
            "sections": sections,
            "created_at": child_text(position, "createdAt"),
            "apply_url": child_text(position, "applyUrl"),
        })
    return out


def map_item(raw: dict, slug: str) -> tuple[str, str, str, WorkplaceType, str | None, str]:
    """(title, url, location, workplace, contract hint, description) of one position."""
    parts = []
    for section in raw.get("sections") or []:
        if isinstance(section, dict):
            parts += [str(section.get("name") or ""), html_to_text(section.get("value"))]
    url = str(raw.get("apply_url") or f"https://{slug}.jobs.personio.de/job/{raw.get('id')}")
    return (
        str(raw.get("name") or "").strip(),
        url,
        " / ".join(str(o) for o in raw.get("offices") or []),
        WorkplaceType.UNKNOWN,
        _EMPLOYMENT.get(str(raw.get("employment_type") or "").lower()),
        "\n".join(p for p in parts if p).strip(),
    )


def declared_experience(raw: dict) -> str | None:
    return _YEARS.get(str(raw.get("years_of_experience") or "").strip().lower())


__all__ = ["FEED_URL", "LANGUAGE", "declared_experience", "map_item", "parse_feed"]
