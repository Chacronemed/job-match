"""Builds the enabled job sources from settings plus the environment.

Credentials come from the environment only, never from a config file. A source that is
enabled but has no credentials is skipped with a single WARNING and the run continues on
whatever is left: a missing Jooble key must not cost us the France Travail run.
"""
import logging
import os
from collections.abc import Callable

from job_match.adapters.jobs.base import JobSource
from job_match.config.schema import AtsBoard, Profile, Settings

logger = logging.getLogger(__name__)

# source name → the env vars it cannot run without
REQUIRED_ENV: dict[str, tuple[str, ...]] = {
    "france_travail": ("FT_CLIENT_ID", "FT_CLIENT_SECRET"),
    "jooble": ("JOOBLE_API_KEY",),
    "adzuna": ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"),
    "ats": (),  # public JSON endpoints, no credentials (config/ats_boards.yaml)
}

KNOWN_SOURCES = tuple(REQUIRED_ENV)


def source_fact_reader(name: str) -> Callable[[dict], dict] | None:
    """What reads a stored raw payload of source `name` back into the `Job` fields its
    adapter fills from structured data (declared experience, occupation code, salary).
    None for a source that has no such fields."""
    if name == "france_travail":
        from job_match.adapters.jobs.france_travail import source_facts

        return source_facts
    return None


def missing_env(name: str) -> list[str]:
    """Env vars required by `name` that are unset or empty."""
    return [var for var in REQUIRED_ENV.get(name, ()) if not os.environ.get(var)]


def paged_title_filter(settings: Settings) -> Callable[[str], bool] | None:
    """What decides, from its title alone, whether a paged ATS posting (Workday,
    SmartRecruiters) is worth a detail call: not a developer role (`relevance.dev_titles`)
    and in the core or near family (`title_relevance`). With no family configured there is
    nothing to filter on, so every posting is read (None)."""
    from job_match.eligibility.gate import title_is_a_dev_role
    from job_match.scoring.title import CORE, NEAR, title_family

    families = settings.title_relevance
    if not families.core and not families.near:
        return None

    def worth_a_detail_call(title: str) -> bool:
        if title_is_a_dev_role(title, settings.relevance):
            return False
        return title_family(title, families).family in (CORE, NEAR)

    return worth_a_detail_call


def build_sources(
    profile: Profile,
    settings: Settings,
    *,
    limit: int | None = None,
    ats_boards: list[AtsBoard] | None = None,
) -> list[JobSource]:
    """The sources listed in `settings.sources.enabled` that have credentials.

    `limit` is a per-query cap, not a global one: France Travail applies it to every
    (keyword, area) query, the quota-light sources to every region query, the ATS boards
    to every company board. `ats_boards` (config/ats_boards.yaml) is what the `ats`
    source reads; enabled with no board, it is skipped like a source with no key.

    Geography comes from the profile's `location_scope`. A national scope means France
    Travail drops its `departement` param. The quota-light sources always walk
    `settings.sources.regions`: nationally that list is the French regions, because Jooble
    has no "France" query that returns French offers (see below).
    """
    # Imported here so a missing optional source never breaks `job-match --help`.
    from job_match.adapters.jobs.adzuna import AdzunaSource
    from job_match.adapters.jobs.ats import AtsBoardSource
    from job_match.adapters.jobs.france_travail import FranceTravailSource
    from job_match.adapters.jobs.jooble import JoobleSource

    sources: list[JobSource] = []
    for name in settings.sources.enabled:
        if name not in REQUIRED_ENV:
            logger.warning("unknown source %r in sources.enabled — skipped", name)
            continue

        missing = missing_env(name)
        if missing:
            logger.warning(
                "%s: skipped, missing %s (set it in .env or as an env var)",
                name, ", ".join(missing),
            )
            continue

        # Jooble's `location` is a literal place filter and jooble.org is a worldwide
        # index, not a French one. Measured 2026-10-18 (scripts/jooble_location_probe.py):
        # an empty location returned 18669 offers of which 0% were in France (46/50 US),
        # "France" returned 16 offers (100% French, but only the ones whose location
        # literally says "France"), and fr.jooble.org answers 403. So the national query
        # is one query per French region, and `sources.regions` lists them.
        areas = list(settings.sources.regions)
        max_calls = settings.sources.max_calls(name)

        if name == "france_travail":
            kwargs = {} if limit is None else {"max_results": limit}
            sources.append(
                FranceTravailSource(
                    profile,
                    requests_per_second=settings.ft_requests_per_second,
                    published_since_days=settings.sources.published_since_days(name),
                    **kwargs,
                )
            )
        elif name == "jooble":
            sources.append(
                JoobleSource(
                    profile,
                    api_key=os.environ["JOOBLE_API_KEY"],
                    regions=areas,
                    max_calls_per_run=max_calls,
                    radius_km=settings.sources.radius_km(name),
                    **({} if limit is None else {"max_results": limit}),
                )
            )
        elif name == "ats":
            if not ats_boards:
                logger.warning("ats: skipped, no board in config/ats_boards.yaml")
                continue
            sources.append(
                AtsBoardSource(
                    ats_boards,
                    workday=settings.sources.workday,
                    keywords=settings.sources.ats_search.search_keywords,
                    title_filter=(paged_title_filter(settings)
                                  if settings.sources.ats_search.title_prefilter else None),
                    title_filter_ats=settings.sources.ats_search.title_prefilter,
                    **({} if limit is None else {"max_results": limit}),
                )
            )
        elif name == "adzuna":
            sources.append(
                AdzunaSource(
                    profile,
                    app_id=os.environ["ADZUNA_APP_ID"],
                    app_key=os.environ["ADZUNA_APP_KEY"],
                    regions=areas,
                    max_calls_per_run=max_calls,
                    **({} if limit is None else {"max_results": limit}),
                )
            )

    return sources
