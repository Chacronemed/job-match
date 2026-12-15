from job_match.config.schema import GeographyConfig, Profile, RelevanceConfig, Settings
from job_match.domain.models import (
    ContractType,
    EligibilityResult,
    ExperienceBasis,
    ExperienceRequirement,
    ExperienceStatus,
    Job,
    RejectionReason,
)
from job_match.eligibility import remote as remote_rule
from job_match.eligibility.reserved import (
    end_client,
    recruiter_note,
    rqth_recruiter,
    rqth_reserved,
)
from job_match.experience.parser import infer_seniority
from job_match.normalization.countries import BE, EUROPE, OTHER, UK, belgium_accepts, country_of
from job_match.normalization.location import (
    departments_for,
    french_location,
    is_french_department,
    normalize_location,
    parse_department,
)
from job_match.normalization.skills import (
    compound_spans,
    matches_skill,
    title_keyword,
    title_term,
)
from job_match.scoring.title import is_off_domain


def is_relevant(
    job: Job,
    profile: Profile,
    target_title_keywords: list[str],
    aliases: dict[str, list[str]] | None = None,
    compound_tools: list[str] | tuple[str, ...] = (),
) -> bool:
    """A job is a target role if it matches >=1 preferred skill (title or description,
    aliases included) OR its title contains a target-role keyword. Empty keywords = gate off.

    `compound_tools`: whole tool names ("azure devops"); their words alone validate no skill.
    """
    if not target_title_keywords:
        return True
    if title_keyword(job.title, target_title_keywords):
        return True
    text = f"{job.title} {job.description}"
    within = compound_spans(text, compound_tools)
    return any(
        matches_skill(text, s.name, aliases or {}, within) for s in profile.skills.preferred
    )


def occupation_allowed(code: str | None, prefixes: list[str]) -> bool:
    """The occupation-code gate: a code the source gave must start with one of `prefixes`
    ("M18" lets every M18xx in). No code, or no prefix configured, is never a rejection: we
    do not reject on something the source did not say."""
    if not prefixes or not code:
        return True
    return code.strip().upper().startswith(tuple(p.upper() for p in prefixes))


def title_is_a_dev_role(title: str, relevance: RelevanceConfig) -> bool:
    """True when the TITLE says developer and never says the role we want.

    The description is not consulted on purpose. "Développeur(se) - Java Angular & Cloud"
    matches kubernetes, cloud and docker in its body text and scored 74 as a strong match,
    but the title decides what the job is. A dev_title plus an explicit role_title is
    fine ("Ingénieur DevOps Java"), because then the role is stated.

    "cloud" is deliberately absent from role_titles: only "cloud engineer" and
    "ingénieur cloud" count, so "Développeur Cloud" stays rejected.
    """
    if not relevance.dev_titles:
        return False  # veto off
    if title_term(title, relevance.dev_titles) is None:
        return False
    return title_term(title, relevance.role_titles) is None


def evaluate(
    job: Job,
    requirement: ExperienceRequirement,
    profile: Profile,
    settings: Settings | None = None,
    aliases: dict[str, list[str]] | None = None,
) -> EligibilityResult:
    reasons: list[RejectionReason] = []

    # 0. Relevance: not a target role at all (e.g. "Réceptionniste en hôtellerie"), or a
    # developer role wearing our keywords in its description. The title veto runs first
    # and overrides the skill match — that is the point of it.
    if settings and (
        title_is_a_dev_role(job.title, settings.relevance)
        or not is_relevant(
            job, profile, settings.relevance.target_title_keywords, aliases,
            settings.compound_tools,
        )
    ):
        reasons.append(RejectionReason.NOT_RELEVANT)
    # 0'. Occupation code: France Travail's keyword search is full-text, so "plateforme" or
    # "réseau" also bring back doctors and nurses, and one skill word in the description is
    # enough to pass the relevance gate above. The source's own classification is not fooled.
    rejected_code = None
    if settings and not occupation_allowed(job.occupation_code, settings.eligibility.rome_codes):
        reasons.append(RejectionReason.ROME)
        rejected_code = (job.occupation_code or "").strip().upper()
    # 0a. Another trade in the title (recruitment, mechanics, hardware…): whatever skills the
    # description cites, the job is not ours. A core-family term saves it (scoring/title.py).
    if settings and is_off_domain(job.title, settings.title_relevance):
        reasons.append(RejectionReason.TITLE)

    # 0b. Reserved for RQTH / BOETH holders: a job I cannot apply to. Inclusive wording
    # ("ouvert aux personnes en situation de handicap") never matches.
    # A recruiter specialised in RQTH placements counts the same, wording or not.
    notes: tuple[str, ...] = ()
    recruiter = client = None
    if settings and settings.eligibility.exclude_rqth_reserved:
        text = f"{job.title}. {job.description}"
        recruiter = rqth_recruiter(job.company, text, settings.eligibility.rqth_recruiters)
        if recruiter:
            client = end_client(job.description)
            notes = (recruiter_note(recruiter, client),)
        if recruiter or rqth_reserved(text):
            reasons.append(RejectionReason.RESERVED_RQTH)

    # 1. Experience hard gate
    # Seniority keywords (title or description) set a minimum when no explicit number exists.
    # An explicit number in the text always wins over the keyword minimum.
    seniority = None
    if settings and settings.seniority_min_years:
        seniority = infer_seniority(job.title, job.description, settings.seniority_min_years)

    effective_min, basis, basis_evidence = _required(requirement, seniority)

    # Stretch band: candidate < required <= candidate + stretch_years is kept as STRETCH,
    # not rejected. Above the band the hard gate holds. 0 disables the band.
    stretch = False
    have = profile.candidate.experience_years
    if effective_min is not None and effective_min > have:
        band = settings.experience.stretch_years if settings else 0
        if band > 0 and effective_min <= have + band:
            stretch = True
        else:
            reasons.append(RejectionReason.EXPERIENCE)

    # 2. Contract type. UNKNOWN is "not stated", not "wrong": Jooble and Adzuna often
    # ship no usable contract field, and we never reject on something we could not read.
    allowed = profile.filters.contract_types
    if allowed and job.contract_type is not ContractType.UNKNOWN:
        if job.contract_type not in allowed:
            reasons.append(RejectionReason.CONTRACT)

    # 3. Location. Always checked: with a national scope there is no department list to
    # opt in with, and a foreign offer would otherwise sail through. The source matters,
    # because what "unreadable" means depends on who sent the job. A job located in the UK
    # or Europe-wide is decided by the remote rule (ADR 0032): fully remote and open to a
    # France-based candidate, or rejected (REMOTE_UK_ONLY when it says the UK only).
    geography = settings.geography if settings else GeographyConfig()
    remote = None
    if remote_rule.applies(job.location) and geography.remote_uk_europe:
        remote = remote_rule.assess(job)
        if remote is not None and remote.verdict == remote_rule.NOT_REMOTE:
            reasons.append(RejectionReason.LOCATION)
        elif remote is not None and remote.verdict == remote_rule.UK_ONLY:
            reasons.append(RejectionReason.REMOTE_UK_ONLY)
    elif not location_allowed(job.location, profile, source=job.source, geography=geography):
        reasons.append(RejectionReason.LOCATION)

    # A job in the band that fails another gate is rejected, not stretch.
    return EligibilityResult(
        eligible=not reasons,
        reasons=tuple(reasons),
        stretch=stretch and not reasons,
        required_years=effective_min,
        basis=basis,
        basis_evidence=basis_evidence,
        notes=notes,
        rqth_recruiter=recruiter,
        end_client=client,
        occupation_code=rejected_code,
        remote=remote.verdict if remote is not None else None,
        remote_evidence=remote.evidence if remote is not None else None,
    )


def _required(
    requirement: ExperienceRequirement, seniority: tuple[int, str] | None
) -> tuple[float | None, ExperienceBasis, str | None]:
    """(required years, how they were found, the sentence that says so).

    A number wins over a seniority keyword: the source's own experience field (DECLARED),
    else the text (EXPLICIT). One exception: a declared "Débutant accepté" (0 year) is the
    field's default on many forms, so a seniority keyword asking for more ("Senior" in the
    title) is believed over it.
    """
    stated = requirement.min_years
    declared_beginner = requirement.declared and stated == 0
    if stated is not None and not (declared_beginner and seniority and seniority[0] > 0):
        basis = ExperienceBasis.DECLARED if requirement.declared else ExperienceBasis.EXPLICIT
        return stated, basis, requirement.sentence
    if seniority is not None:  # keyword fallback (may be 0 = no restriction)
        return float(seniority[0]), ExperienceBasis.SENIORITY, seniority[1]
    if requirement.status is ExperienceStatus.ELIGIBLE:  # a maximum only ("up to 2 years")
        return None, ExperienceBasis.EXPLICIT, requirement.sentence
    if requirement.status is ExperienceStatus.UNKNOWN:
        return None, ExperienceBasis.UNKNOWN, requirement.sentence
    return None, ExperienceBasis.NOT_MENTIONED, None


FRANCE_TRAVAIL = "france_travail"  # the one source whose index is French by construction


def location_allowed(
    location: str, profile: Profile, *, source: str = "",
    geography: GeographyConfig | None = None,
) -> bool:
    """Accept remote, a configured city name, and whatever the search scope covers.

    The scope is `profile.ft_search.departments`, the parsed form of the profile's single
    `location_scope` key, so there is no second location list to keep in sync:

    * national scope (empty list) -> the location must be **positively** French: a French
      department prefix, a commune, department or region name, a postal code, or "France"
      (`french_location`). Jooble and Adzuna index the whole world, so a location we cannot
      read there ("Bethpage", "") is far more often abroad than a French town nobody lists,
      and it is rejected. France Travail is the exception: its offers are French unless
      filed under the abroad code 99 or naming a foreign place, so an unreadable France
      Travail location is kept;
    * restricted scope -> the location must resolve to one of those departments, and a
      location we cannot read is kept (it was fetched for one of them). A clearly foreign
      location is rejected in both modes.

    Source-independent by design: France Travail sends "92 - Nanterre", Jooble and Adzuna
    send "Nanterre" or "Ile-de-France", and `departments_for` resolves all three.

    Beyond France (ADR 0032, `geography`): a Belgian location passes when it is one of the
    targeted places (`belgium_accepts`); a UK or Europe-wide one is the remote rule's
    (`evaluate`), here it is abroad; any other foreign place is rejected even when it says
    "remote" ("Remote, US").
    """
    job_loc = normalize_location(location)
    if any(normalize_location(loc) in job_loc for loc in profile.filters.locations):
        return True
    country = country_of(location)
    if country == BE:
        return belgium_accepts(location, (geography or GeographyConfig()).belgium)
    if country in (UK, EUROPE, OTHER):
        return False
    if "remote" in job_loc or "teletravail" in job_loc:
        return True

    if source == FRANCE_TRAVAIL:
        code = parse_department(location)
        if code and not is_french_department(code):
            return False  # "99 - ALLEMAGNE"
        if profile.ft_search.national:
            # French by construction, prefix or not; a foreign marker still says no.
            return french_location(location) is not False

    if profile.ft_search.national:
        return french_location(location) is True

    if french_location(location) is False:
        return False
    candidates = departments_for(location)
    if not candidates:
        return True  # unknown / unparseable -> keep the job
    return bool(candidates & {str(d).upper() for d in profile.ft_search.departments})
