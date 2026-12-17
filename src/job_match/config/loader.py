import base64
import logging
import os
import re
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from job_match.config.schema import (
    AiConfig,
    ArchiveConfig,
    AtsBoard,
    AtsSearchConfig,
    Candidate,
    ConfigError,
    DigestConfig,
    DocumentsConfig,
    EligibilityConfig,
    ExperienceConfig,
    Filters,
    FTSearch,
    FundingConfig,
    FundingReportConfig,
    GeographyConfig,
    JMSConfig,
    JobsConfig,
    LeadFilterConfig,
    OutageGuardConfig,
    Profile,
    RawPayloadsConfig,
    RelevanceConfig,
    ScoringConfig,
    Settings,
    Skills,
    SkillWeight,
    SourceLimits,
    SourcesConfig,
    TargetCompany,
    TitleRelevanceConfig,
    WorkdayConfig,
)
from job_match.domain.models import ContractType

logger = logging.getLogger(__name__)


def load_profile(path: Path) -> Profile:
    if not path.exists():
        env_val = os.environ.get("PROFILE_YAML")
        if env_val:
            return load_profile_from_env()
        raise ConfigError(
            f"Profile file not found: {path}\n"
            "Copy config/profile.example.yaml to config/profile.yaml and fill in your values."
        )
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return _parse_profile(raw, str(path))


def load_profile_from_env() -> Profile:
    encoded = os.environ.get("PROFILE_YAML")
    if not encoded:
        raise ConfigError("PROFILE_YAML env var is not set")
    try:
        text = base64.b64decode(encoded).decode("utf-8")
    except Exception as exc:
        raise ConfigError(f"PROFILE_YAML is not valid base64: {exc}") from exc
    raw = yaml.safe_load(text)
    return _parse_profile(raw, "PROFILE_YAML env var")


def load_aliases(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"Aliases file must be a YAML mapping: {path}")
    return {
        str(k): [str(v) for v in vs]
        for k, vs in raw.items()
        if isinstance(vs, list)
    }


_ATS_NAMES = ("greenhouse", "lever", "ashby", "smartrecruiters", "workday", "talentsoft",
              "teamtailor", "recruitee", "workable", "personio", "jsonld")
COUNTRIES = ("FR", "BE", "UK")  # the markets of companies and boards (ADR 0032)
_PAGED_ATS = ("workday", "smartrecruiters")  # a listing, then one detail call per posting
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# Workday: <tenant>.<wdN>.myworkdayjobs.com/<tenant>/<site>; the host is pinned to Workday's
# domain because it is called as is.
_WORKDAY_RE = re.compile(
    r"^([a-z0-9-]+)\.wd\d{1,3}\.myworkdayjobs\.com/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+)$")
# Talentsoft: the career site's own host (`recrutement.airfrance.com`), called as is, so a
# plain lowercase host name and nothing else (no port, no path, no IP address).
_TALENTSOFT_RE = re.compile(r"^(?=.{4,253}$)[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")
# Recruitee / Personio: the company's subdomain on the ATS's own domain.
_SUBDOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_SLUG_PATTERNS = {"workday": _WORKDAY_RE, "talentsoft": _TALENTSOFT_RE,
                  "teamtailor": _TALENTSOFT_RE, "jsonld": _TALENTSOFT_RE,
                  "recruitee": _SUBDOMAIN_RE, "personio": _SUBDOMAIN_RE}


def load_ats_boards(path: Path) -> list[AtsBoard]:
    """The company boards of `config/ats_boards.yaml`. Missing file: no boards.

    Each entry needs `company`, `ats` (one of `_ATS_NAMES`) and `slug`; the slug is
    checked against a strict character class because it ends up in a URL path (Workday's
    is `<host>/<tenant>/<site>`, host on myworkdayjobs.com; Talentsoft's is the career
    site's host). `max_postings` (optional, Workday / SmartRecruiters) caps the listing.
    """
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    entries = raw.get("boards") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        raise ConfigError(f"ATS boards file must have a `boards` list: {path}")
    boards: list[AtsBoard] = []
    seen: set[tuple[str, str]] = set()
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ConfigError(f"boards[{i}] must be a mapping in {path}")
        company, ats, slug = (str(entry.get(k) or "").strip() for k in ("company", "ats", "slug"))
        if ats not in _ATS_NAMES:
            raise ConfigError(f"boards[{i}].ats must be one of {_ATS_NAMES}, got {ats!r} in {path}")
        pattern = _SLUG_PATTERNS.get(ats, _SLUG_RE)
        if not company or not pattern.match(slug):
            raise ConfigError(f"boards[{i}] needs a company and a URL-safe slug in {path}")
        cap = entry.get("max_postings")
        if cap is not None and (not isinstance(cap, int) or isinstance(cap, bool) or cap < 1):
            raise ConfigError(f"boards[{i}].max_postings must be a positive integer in {path}")
        every = entry.get("frequency_days")
        if every is not None and (
                not isinstance(every, int) or isinstance(every, bool) or every < 1):
            raise ConfigError(f"boards[{i}].frequency_days must be a positive integer in {path}")
        country = str(entry.get("country") or "FR").strip().upper()
        if country not in COUNTRIES:
            raise ConfigError(f"boards[{i}].country must be one of {COUNTRIES} in {path}")
        sitemap, path_filter = _jsonld_fields(entry, ats, slug, f"boards[{i}] in {path}")
        if (ats, slug) in seen:
            raise ConfigError(f"boards[{i}]: {ats} board {slug!r} is listed twice in {path}")
        seen.add((ats, slug))
        boards.append(AtsBoard(company=company, ats=ats, slug=slug, max_postings=cap,
                               frequency_days=every, country=country, sitemap=sitemap,
                               path_filter=path_filter))
    return boards


def _jsonld_fields(entry: dict, ats: str, host: str,
                   where: str) -> tuple[str | None, str | None]:
    """A JSON-LD board's `sitemap` (https, on the board's host: nothing else is fetched)
    and `path_filter` (a regex, compiled here so a bad one fails at load time)."""
    sitemap = str(entry.get("sitemap") or "").strip() or None
    path_filter = str(entry.get("path_filter") or "").strip() or None
    if ats != "jsonld":
        if sitemap or path_filter:
            raise ConfigError(f"{where}: sitemap / path_filter are for jsonld boards only")
        return None, None
    if sitemap is not None:
        parts = urlsplit(sitemap)
        if parts.scheme != "https" or parts.hostname != host:
            raise ConfigError(f"{where}: sitemap must be an https URL on {host}")
    if path_filter is not None:
        try:
            re.compile(path_filter)
        except re.error as exc:
            raise ConfigError(f"{where}: path_filter is not a valid regex: {exc}") from None
        if len(path_filter) > 200:
            raise ConfigError(f"{where}: path_filter is too long")
    return sitemap, path_filter


def load_companies(path: Path) -> list[TargetCompany]:
    """The target companies of `config/companies.yaml`, in file order. Missing file: none.

    Only what detection needs is read (name, careers_url, ats_guess, priority, country,
    ats_verified), plus `sector` for the funding report; the rest (sites, why) is for me.
    A `careers_url` that is not http(s) is dropped: it would be fetched. `country` is FR, BE
    or UK (ADR 0032), FR when absent.
    """
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    entries = raw.get("companies") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        raise ConfigError(f"companies file must have a `companies` list: {path}")
    companies: list[TargetCompany] = []
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or not str(entry.get("name") or "").strip():
            raise ConfigError(f"companies[{i}] needs a name in {path}")
        url = str(entry.get("careers_url") or "").strip()
        priority = entry.get("priority")
        country = str(entry.get("country") or "FR").strip().upper()
        if country not in COUNTRIES:
            raise ConfigError(f"companies[{i}].country must be one of {COUNTRIES} in {path}")
        companies.append(TargetCompany(
            name=str(entry["name"]).strip(),
            careers_url=url if re.match(r"https?://", url) else None,
            ats_guess=str(entry.get("ats_guess") or "").strip().lower() or None,
            priority=priority if isinstance(priority, int) else None,
            country=country,
            ats_verified=entry.get("ats_verified") is True,
            sector=str(entry.get("sector") or "").strip() or None,
        ))
    return companies


def load_skill_vocabulary(path: Path) -> tuple[str, ...]:
    """Skills worth naming when an offer asks for them and the profile does not list them.

    A YAML list of canonical names, lowercased and de-duplicated in file order. Their
    aliases live in `aliases.yaml`, like the profile's. Missing file: empty vocabulary.
    """
    if not path.exists():
        return ()
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or []
    if not isinstance(raw, list) or not all(isinstance(v, str) for v in raw):
        raise ConfigError(f"Skill vocabulary must be a YAML list of strings: {path}")
    return tuple(dict.fromkeys(v.strip().lower() for v in raw if v.strip()))


def apply_skill_overrides(profile: Profile, overrides: list[str], weight: int) -> Profile:
    """A copy of `profile` where each override is one more preferred skill.

    An override the profile already lists (preferred or negative) changes nothing: a
    negative skill is a choice the profile made on purpose, and the dashboard never offers
    "je maîtrise" for one anyway.
    """
    listed = {s.name.lower() for s in (*profile.skills.preferred, *profile.skills.negative)}
    added = [
        SkillWeight(name=name, weight=weight)
        for name in dict.fromkeys(o.lower() for o in overrides)
        if name not in listed
    ]
    if not added:
        return profile
    skills = Skills(preferred=[*profile.skills.preferred, *added], negative=profile.skills.negative)
    return replace(profile, skills=skills)


def load_settings(path: Path) -> Settings:
    if not path.exists():
        raise ConfigError(f"Settings file not found: {path}")
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    scoring_raw = raw.get("scoring") or {}
    jms_raw = scoring_raw.get("jms") or {} if isinstance(scoring_raw, dict) else {}
    funding_raw = raw.get("funding") or {}
    if not isinstance(funding_raw, dict):
        raise ConfigError(f"funding must be a mapping (in {path})")
    funding_defaults = FundingConfig()
    sources_raw = funding_raw.get("sources", funding_defaults.sources)
    if not isinstance(sources_raw, list) or not all(isinstance(s, str) for s in sources_raw):
        raise ConfigError(f"funding.sources must be a list of strings (in {path})")
    return Settings(
        strong_threshold=int(raw.get("strong_threshold", 70)),
        divergence_threshold=int(raw.get("divergence_threshold", 30)),
        dedup_window_days=int(raw.get("dedup_window_days", 30)),
        fuzzy_title_threshold=float(raw.get("fuzzy_title_threshold", 0.85)),
        fuzzy_desc_threshold=float(raw.get("fuzzy_desc_threshold", 0.80)),
        base_score=int(raw.get("base_score", 50)),
        title_bonus=int(raw.get("title_bonus", 10)),
        ft_requests_per_second=float(raw.get("ft_requests_per_second", 3.0)),
        seniority_min_years={
            str(k): int(v) for k, v in (raw.get("seniority_min_years") or {}).items()
        },
        compound_tools=[
            " ".join(t.lower().split())
            for t in _str_list(raw.get("compound_tools"), "compound_tools", path)
            if t.strip()
        ],
        sources=_parse_sources(raw.get("sources"), path),
        experience=_parse_experience(raw.get("experience"), path),
        eligibility=_parse_eligibility(raw.get("eligibility"), path),
        scoring=ScoringConfig(
            jms=JMSConfig(
                enabled=bool(jms_raw.get("enabled", False)),
                commit_sha=jms_raw.get("commit_sha"),
            ),
            override_weight=_positive_int(
                scoring_raw.get("override_weight", ScoringConfig().override_weight)
                if isinstance(scoring_raw, dict) else ScoringConfig().override_weight,
                "scoring.override_weight",
                path,
            ),
            profile_section_multiplier=_multiplier(
                scoring_raw.get("profile_section_multiplier", 1.0)
                if isinstance(scoring_raw, dict) else 1.0,
                "scoring.profile_section_multiplier",
                path,
            ),
        ),
        funding=FundingConfig(
            requests_per_second=float(
                funding_raw.get("requests_per_second", funding_defaults.requests_per_second)
            ),
            extract_max_chars=int(
                funding_raw.get("extract_max_chars", funding_defaults.extract_max_chars)
            ),
            sources=list(sources_raw),
            lead_dedup_days=int(
                funding_raw.get("lead_dedup_days", funding_defaults.lead_dedup_days)
            ),
            job_link_days=int(
                funding_raw.get("job_link_days", funding_defaults.job_link_days)
            ),
            lead_filters=_parse_lead_filters(funding_raw.get("lead_filters"), path),
            report=_parse_funding_report(funding_raw.get("report"), path),
        ),
        relevance=_parse_relevance(raw.get("relevance"), path),
        title_relevance=_parse_title_relevance(raw.get("title_relevance"), path),
        digest=_parse_digest(raw.get("digest"), path),
        jobs=_parse_jobs(raw.get("jobs"), path),
        raw_payloads=_parse_raw_payloads(raw.get("raw_payloads"), path),
        outage_guard=_parse_outage_guard(raw.get("outage_guard"), path),
        archive=_parse_archive(raw.get("archive"), path),
        geography=_parse_geography(raw.get("geography"), path),
        ai=_parse_ai(raw.get("ai"), path),
        documents=_parse_documents(raw.get("documents"), path),
    )


def _str_list(value: object, key: str, path: Path) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{key} must be a list of strings (in {path})")
    return list(value)


def _mapping(value: object, key: str, path: Path) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{key} must be a mapping (in {path})")
    return value


def _parse_lead_filters(value: object, path: Path) -> LeadFilterConfig:
    raw = _mapping(value, "funding.lead_filters", path)
    d = LeadFilterConfig()
    min_amount = raw.get("min_amount_eur", d.min_amount_eur)
    fx = _mapping(raw.get("fx_to_eur"), "funding.lead_filters.fx_to_eur", path) or d.fx_to_eur
    return LeadFilterConfig(
        countries=_str_list(
            raw.get("countries", d.countries), "funding.lead_filters.countries", path
        ),
        min_amount_eur=float(min_amount) if min_amount is not None else None,
        exclude_sectors=_str_list(
            raw.get("exclude_sectors"), "funding.lead_filters.exclude_sectors", path
        ),
        fx_to_eur={str(k).upper(): float(v) for k, v in fx.items()},
    )


def _parse_funding_report(value: object, path: Path) -> FundingReportConfig:
    raw = _mapping(value, "funding.report", path)
    d = FundingReportConfig()
    since_days = int(raw.get("since_days", d.since_days))
    top = int(raw.get("top", d.top))
    if since_days < 1 or top < 1:
        raise ConfigError(f"funding.report.since_days and .top must be >= 1 (in {path})")
    return FundingReportConfig(
        since_days=since_days,
        top=top,
        tech_hiring_terms=_str_list(
            raw.get("tech_hiring_terms"), "funding.report.tech_hiring_terms", path
        ),
    )


# The only windows France Travail's `publieeDepuis` accepts.
PUBLISHED_SINCE_DAYS = (1, 3, 7, 14, 31)


def _parse_sources(value: object, path: Path) -> SourcesConfig:
    """Parse the `sources` block.

    `enabled` and `regions` are lists; every other key is a source name carrying that
    source's limits, so adding a source needs no schema change.
    """
    raw = _mapping(value, "sources", path)
    d = SourcesConfig()
    if not raw:
        return d
    limits: dict[str, SourceLimits] = {}
    for key, sub in raw.items():
        if key in ("enabled", "regions"):
            continue
        sub_raw = _mapping(sub, f"sources.{key}", path)
        limits[str(key)] = SourceLimits(
            max_calls_per_run=int(
                sub_raw.get("max_calls_per_run", SourceLimits().max_calls_per_run)
            ),
            published_since_days=_published_since_days(
                sub_raw.get("published_since_days"), f"sources.{key}", path
            ),
            radius_km=_optional_positive_int(
                sub_raw.get("radius_km"), f"sources.{key}.radius_km", path
            ),
        )
    return SourcesConfig(
        enabled=_str_list(raw.get("enabled", d.enabled), "sources.enabled", path),
        regions=_str_list(raw.get("regions"), "sources.regions", path),
        limits=limits,
        workday=_parse_workday(_mapping(raw.get("ats"), "sources.ats", path).get("workday"), path),
        ats_search=_parse_ats_search(_mapping(raw.get("ats"), "sources.ats", path), path),
    )


def _parse_ats_search(raw: dict, path: Path) -> AtsSearchConfig:
    """`sources.ats.search_keywords` (a list of words) and `sources.ats.title_prefilter`
    (a list among the paged ATS: workday, smartrecruiters)."""
    prefilter = _str_list(raw.get("title_prefilter"), "sources.ats.title_prefilter", path)
    unknown = sorted(set(prefilter) - set(_PAGED_ATS))
    if unknown:
        raise ConfigError(
            f"sources.ats.title_prefilter must list {_PAGED_ATS} only, got {unknown} (in {path})")
    keywords = _str_list(raw.get("search_keywords"), "sources.ats.search_keywords", path)
    return AtsSearchConfig(
        search_keywords=tuple(k.strip() for k in keywords if k.strip()),
        title_prefilter=tuple(prefilter),
    )


def _parse_workday(value: object, path: Path) -> WorkdayConfig:
    """`sources.ats.workday`: every key optional, none may be negative; the two counters
    are integers (`max_retries` may be 0, `max_consecutive_failures` at least 1)."""
    raw = _mapping(value, "sources.ats.workday", path)
    d = WorkdayConfig()
    out: dict = {}
    for key in ("request_delay_seconds", "backoff_seconds", "backoff_max_seconds",
                "retry_after_max_seconds"):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise ConfigError(
                f"sources.ats.workday.{key} must be a number of seconds >= 0 (in {path})")
        out[key] = float(v)
    for key, minimum in (("max_retries", 0), ("max_consecutive_failures", 1),
                         ("max_calls_per_run", 0), ("frequency_days", 1)):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
            raise ConfigError(
                f"sources.ats.workday.{key} must be an integer >= {minimum} (in {path})")
        out[key] = v
    skip_known = raw.get("skip_known", d.skip_known)
    if not isinstance(skip_known, bool):
        raise ConfigError(f"sources.ats.workday.skip_known must be true or false (in {path})")
    return WorkdayConfig(**out, skip_known=skip_known)


def _published_since_days(value: object, key: str, path: Path) -> int | None:
    """None, or one of the windows the API accepts; a typo must not silently widen the run."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value not in PUBLISHED_SINCE_DAYS:
        allowed = ", ".join(str(d) for d in PUBLISHED_SINCE_DAYS)
        raise ConfigError(
            f"{key}.published_since_days must be one of {allowed} (in {path})"
        )
    return value


def _positive_int(value: object, key: str, path: Path) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{key} must be a positive integer (in {path})")
    return value


def _optional_positive_int(value: object, key: str, path: Path) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{key} must be a positive integer (in {path})")
    return value


def _parse_relevance(value: object, path: Path) -> RelevanceConfig:
    raw = _mapping(value, "relevance", path)
    return RelevanceConfig(
        target_title_keywords=_str_list(
            raw.get("target_title_keywords"), "relevance.target_title_keywords", path
        ),
        role_titles=_str_list(raw.get("role_titles"), "relevance.role_titles", path),
        dev_titles=_str_list(raw.get("dev_titles"), "relevance.dev_titles", path),
    )


def _multiplier(value: object, key: str, path: Path) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 1 <= value <= 3:
        raise ConfigError(f"{key} must be a number from 1 to 3 (in {path})")
    return float(value)


def _int(value: object, key: str, path: Path) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{key} must be an integer (in {path})")
    return value


def _parse_title_relevance(value: object, path: Path) -> TitleRelevanceConfig:
    raw = _mapping(value, "title_relevance", path)
    d = TitleRelevanceConfig()
    return TitleRelevanceConfig(
        core=_str_list(raw.get("core"), "title_relevance.core", path),
        near=_str_list(raw.get("near"), "title_relevance.near", path),
        off_domain=_str_list(raw.get("off_domain"), "title_relevance.off_domain", path),
        off_domain_sectors=_str_list(
            raw.get("off_domain_sectors"), "title_relevance.off_domain_sectors", path
        ),
        core_overrides=_str_list(
            raw.get("core_overrides"), "title_relevance.core_overrides", path
        ),
        blocklist=_str_list(raw.get("blocklist"), "title_relevance.blocklist", path),
        core_points=_int(
            raw.get("core_points", d.core_points), "title_relevance.core_points", path
        ),
        near_points=_int(
            raw.get("near_points", d.near_points), "title_relevance.near_points", path
        ),
        other_points=_int(
            raw.get("other_points", d.other_points), "title_relevance.other_points", path
        ),
    )


def _parse_experience(value: object, path: Path) -> ExperienceConfig:
    raw = _mapping(value, "experience", path)
    d = ExperienceConfig()
    years = raw.get("stretch_years", d.stretch_years)
    if isinstance(years, bool) or not isinstance(years, int | float) or years < 0:
        raise ConfigError(f"experience.stretch_years must be a number >= 0 (in {path})")
    salary = raw.get("senior_salary_min", d.senior_salary_min)
    if salary is not None and (
        isinstance(salary, bool) or not isinstance(salary, int | float) or salary <= 0
    ):
        raise ConfigError(
            f"experience.senior_salary_min must be a number > 0 or null (in {path})"
        )
    penalty = _int(
        raw.get("senior_salary_penalty", d.senior_salary_penalty),
        "experience.senior_salary_penalty", path,
    )
    if penalty > 0:
        raise ConfigError(f"experience.senior_salary_penalty must be <= 0 (in {path})")
    return ExperienceConfig(
        stretch_years=float(years),
        senior_salary_min=float(salary) if salary is not None else None,
        senior_salary_penalty=penalty,
    )


def _parse_eligibility(value: object, path: Path) -> EligibilityConfig:
    raw = _mapping(value, "eligibility", path)
    flag = raw.get("exclude_rqth_reserved", EligibilityConfig().exclude_rqth_reserved)
    if not isinstance(flag, bool):
        raise ConfigError(f"eligibility.exclude_rqth_reserved must be true or false (in {path})")
    return EligibilityConfig(
        exclude_rqth_reserved=flag,
        rqth_recruiters=_str_list(
            raw.get("rqth_recruiters"), "eligibility.rqth_recruiters", path
        ),
        rome_codes=[
            c.strip().upper()
            for c in _str_list(raw.get("rome_codes"), "eligibility.rome_codes", path)
            if c.strip()
        ],
    )


def _parse_digest(value: object, path: Path) -> DigestConfig:
    raw = _mapping(value, "digest", path)
    d = DigestConfig()
    return DigestConfig(
        min_score=int(raw.get("min_score", d.min_score)),
        max_leads=int(raw.get("max_leads", d.max_leads)),
    )


def _parse_jobs(value: object, path: Path) -> JobsConfig:
    raw = _mapping(value, "jobs", path)
    d = JobsConfig()
    days = raw.get("max_age_days", d.max_age_days)
    if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
        raise ConfigError(f"jobs.max_age_days must be a positive integer (in {path})")
    return JobsConfig(max_age_days=days)


def _parse_ai(value: object, path: Path) -> AiConfig:
    raw = _mapping(value, "ai", path)
    d = AiConfig()
    out = {}
    for key in ("daily_limit", "disagreement_gap"):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ConfigError(f"ai.{key} must be a positive integer (in {path})")
        out[key] = v
    version = raw.get("prompt_version", d.prompt_version)
    if not isinstance(version, (str, int)) or isinstance(version, bool) or not str(version).strip():
        raise ConfigError(f"ai.prompt_version must be a non-empty string (in {path})")
    return AiConfig(prompt_version=str(version).strip(), **out)


def _parse_documents(value: object, path: Path) -> DocumentsConfig:
    raw = _mapping(value, "documents", path)
    d = DocumentsConfig()
    out = {}
    for key in ("monthly_budget_usd", "batch_size", "max_bullets", "max_skills",
                "max_bullet_chars", "max_profile_chars", "max_letter_chars"):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ConfigError(f"documents.{key} must be a positive integer (in {path})")
        out[key] = v
    for key in ("model", "prompt_version"):
        v = raw.get(key, getattr(d, key))
        if not isinstance(v, (str, int)) or isinstance(v, bool) or not str(v).strip():
            raise ConfigError(f"documents.{key} must be a non-empty string (in {path})")
        out[key] = str(v).strip()
    est = raw.get("default_estimate_per_document_usd", d.default_estimate_per_document_usd)
    if isinstance(est, bool) or not isinstance(est, (int, float)) or est <= 0:
        raise ConfigError(
            f"documents.default_estimate_per_document_usd must be a positive number (in {path})")
    out["default_estimate_per_document_usd"] = float(est)
    phrases = raw.get("forbidden_phrases")
    out["forbidden_phrases"] = (
        list(d.forbidden_phrases) if phrases is None
        else _str_list(phrases, "documents.forbidden_phrases", path)
    )
    return DocumentsConfig(**out)


def _parse_outage_guard(value: object, path: Path) -> OutageGuardConfig:
    raw = _mapping(value, "outage_guard", path)
    d = OutageGuardConfig()
    out: dict = {}
    for key in ("history_runs", "min_average_fetched", "min_checked", "board_min_previous"):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ConfigError(f"outage_guard.{key} must be a positive integer (in {path})")
        out[key] = v
    for key in ("max_failed_ratio", "max_closed_ratio"):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1:
            raise ConfigError(f"outage_guard.{key} must be a number between 0 and 1 (in {path})")
        out[key] = float(v)
    return OutageGuardConfig(**out)


def _parse_geography(value: object, path: Path) -> GeographyConfig:
    """`geography.belgium`: Belgian places by name, any language ("Gent", "Brussels",
    "Wallonie", "Belgique"); each must be one normalization/countries.py knows, so a typo
    fails the load instead of silently rejecting every Belgian offer."""
    from job_match.normalization.countries import resolve_belgian_target

    raw = _mapping(value, "geography", path)
    d = GeographyConfig()
    targets: list[str] = []
    for name in _str_list(raw.get("belgium"), "geography.belgium", path):
        found = resolve_belgian_target(name)
        if found is None:
            raise ConfigError(f"geography.belgium: unknown Belgian place {name!r} (in {path})")
        targets.append(found[0])
    remote = raw.get("remote_uk_europe", d.remote_uk_europe)
    if not isinstance(remote, bool):
        raise ConfigError(f"geography.remote_uk_europe must be true or false (in {path})")
    return GeographyConfig(belgium=tuple(dict.fromkeys(targets)), remote_uk_europe=remote)


def _parse_archive(value: object, path: Path) -> ArchiveConfig:
    raw = _mapping(value, "archive", path)
    d = ArchiveConfig()
    out: dict = {}
    for key in ("kept_days", "published_days"):
        v = raw.get(key, getattr(d, key))
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ConfigError(f"archive.{key} must be a positive integer (in {path})")
        out[key] = v
    return ArchiveConfig(**out)


def _parse_raw_payloads(value: object, path: Path) -> RawPayloadsConfig:
    raw = _mapping(value, "raw_payloads", path)
    d = RawPayloadsConfig()
    days = raw.get("retention_days", d.retention_days)
    if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
        raise ConfigError(f"raw_payloads.retention_days must be a positive integer (in {path})")
    return RawPayloadsConfig(retention_days=days)


def _require_key(raw: dict, key: str, source: str) -> object:
    if key not in raw:
        raise ConfigError(f"missing required key: {key} (in {source})")
    return raw[key]


_NATIONAL_SCOPES = {"france", "fr", "national", "all", "nationwide", "*"}


def _parse_location_scope(raw: dict, ft_search_raw: dict, source: str) -> list[str]:
    """The profile's one geography setting -> a department list (empty = whole country).

    `location_scope: france` (or fr / national / all) searches and accepts all of France.
    `location_scope: ["75", "92"]` restricts both the queries and the gate to those
    departments. The key is read from the top level, or from inside `ft_search` for
    convenience; the legacy `ft_search.departments` list is still accepted when neither is
    set, so an older profile keeps working.
    """
    scope = raw.get("location_scope", ft_search_raw.get("location_scope"))
    if scope is None:
        legacy = [str(d) for d in (ft_search_raw.get("departments") or [])]
        if legacy:
            logger.debug(
                "%s: ft_search.departments is deprecated, use location_scope", source
            )
        return legacy
    if isinstance(scope, str):
        if scope.strip().lower() in _NATIONAL_SCOPES or not scope.strip():
            return []
        return [scope.strip().upper()]  # a single department code
    if isinstance(scope, list):
        return [str(d).strip().upper() for d in scope if str(d).strip()]
    raise ConfigError(
        f"location_scope must be 'france' or a list of department codes (in {source})"
    )


def _parse_profile(raw: object, source: str) -> Profile:
    if not isinstance(raw, dict):
        raise ConfigError(f"Profile must be a YAML mapping (in {source})")

    candidate_raw = _require_key(raw, "candidate", source)
    skills_raw = _require_key(raw, "skills", source)
    _require_key(raw, "ft_search", source)  # presence check; value used below

    if not isinstance(candidate_raw, dict) or "experience_years" not in candidate_raw:
        raise ConfigError(
            f"missing required key: candidate.experience_years (in {source})"
        )

    candidate = Candidate(experience_years=float(candidate_raw["experience_years"]))

    preferred = [
        SkillWeight(name=str(s["name"]), weight=int(s["weight"]))
        for s in (skills_raw.get("preferred") or [] if isinstance(skills_raw, dict) else [])
    ]
    negative = [
        SkillWeight(name=str(s["name"]), weight=int(s["weight"]))
        for s in (skills_raw.get("negative") or [] if isinstance(skills_raw, dict) else [])
    ]
    skills = Skills(preferred=preferred, negative=negative)

    filters_raw = raw.get("filters") or {}
    filters = Filters(
        contract_types=[
            ContractType(str(c))
            for c in (
                filters_raw.get("contract_types") or []
                if isinstance(filters_raw, dict)
                else []
            )
        ],
        locations=list(
            filters_raw.get("locations") or []
            if isinstance(filters_raw, dict)
            else []
        ),
    )

    ft_search_raw = raw["ft_search"]
    if not isinstance(ft_search_raw, dict):
        raise ConfigError(f"ft_search must be a mapping (in {source})")
    ft_search = FTSearch(
        rome_codes=[str(c) for c in (ft_search_raw.get("rome_codes") or [])],
        keywords=[str(k) for k in (ft_search_raw.get("keywords") or [])],
        departments=_parse_location_scope(raw, ft_search_raw, source),
        use_rome_search=bool(ft_search_raw.get("use_rome_search", False)),
    )

    scoring_raw = raw.get("scoring") or {}
    jms_raw = scoring_raw.get("jms") or {} if isinstance(scoring_raw, dict) else {}
    scoring = ScoringConfig(
        jms=JMSConfig(
            enabled=bool(jms_raw.get("enabled", False)),
            commit_sha=jms_raw.get("commit_sha"),
        )
    )

    return Profile(
        candidate=candidate,
        skills=skills,
        filters=filters,
        ft_search=ft_search,
        scoring=scoring,
    )
