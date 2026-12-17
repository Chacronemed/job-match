from dataclasses import dataclass, field

from job_match.domain.models import ContractType


class ConfigError(ValueError):
    pass


@dataclass
class SkillWeight:
    name: str
    weight: int


@dataclass
class Candidate:
    experience_years: float


@dataclass
class Skills:
    preferred: list[SkillWeight] = field(default_factory=list)
    negative: list[SkillWeight] = field(default_factory=list)


@dataclass
class Filters:
    contract_types: list[ContractType] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)


@dataclass
class FTSearch:
    """What we search for, and where.

    `departments` is the parsed form of the profile's single `location_scope` key: a list of
    department codes for a restricted search, and **empty for the whole country**. Every
    source and the location gate read it, so there is one geography setting, not two.
    """

    rome_codes: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    departments: list[str] = field(default_factory=list)
    use_rome_search: bool = False

    @property
    def national(self) -> bool:
        """No department list = search and accept the whole country."""
        return not self.departments


@dataclass
class SourceLimits:
    """Per-source knobs. `max_calls_per_run` caps the quota-light sources (Jooble, Adzuna);
    `published_since_days` is France Travail's publication window (1, 3, 7, 14 or 31, None =
    no window); `radius_km` widens a Jooble place query to the area around it."""

    max_calls_per_run: int = 10
    published_since_days: int | None = None
    radius_km: int | None = None


@dataclass(frozen=True)
class AtsBoard:
    """One company career board behind a public ATS JSON endpoint (config/ats_boards.yaml)."""

    company: str
    ats: str   # greenhouse | lever | ashby | smartrecruiters | workday | talentsoft |
    #            teamtailor | recruitee | workable | personio | jsonld
    slug: str  # the board's identifier in the ATS URL; Workday: <host>/<tenant>/<site>;
    #            Talentsoft, Teamtailor, JSON-LD: the career site's host
    max_postings: int | None = None  # paged boards: listing cap (None = 100)
    frequency_days: int | None = None  # Workday: read every N days (None = the setting's)
    # The market the board is read for (FR / BE / UK, ADR 0032): the country SmartRecruiters
    # and Workday are asked for, and the run summary's coverage per country.
    country: str = "FR"
    # JSON-LD boards only: the sitemap to read (default: the ones robots.txt names, else
    # /sitemap.xml) and a regex an offer page's path matches (default: jsonld.OFFER_PATH).
    sitemap: str | None = None
    path_filter: str | None = None


@dataclass(frozen=True)
class TargetCompany:
    """One company of config/companies.yaml (M28): where its careers page is, and the
    unverified ATS guess `job-match companies detect` checks against the public endpoints."""

    name: str
    careers_url: str | None
    ats_guess: str | None
    priority: int | None = None
    # FR (French sites), BE (Belgian sites), UK (fully remote UK / Europe), ADR 0032.
    country: str = "FR"
    # The board is checked and in ats_boards.yaml: `discover-ats` leaves it alone.
    ats_verified: bool = False
    # My own label in companies.yaml; the funding report falls back on it (the extractor
    # never fills a sector).
    sector: str | None = None


@dataclass(frozen=True)
class WorkdayConfig:
    """How the `ats` source paces its Workday calls (`sources.ats.workday`).

    Every Workday tenant sits behind the same edge, so the tenants share one queue: they are
    read one after the other and two calls are never closer than `request_delay_seconds`,
    whatever the tenant. A 429 or a 5xx is retried `max_retries` times: the wait is the
    response's `Retry-After` when it sends one, else `backoff_seconds` doubled at each
    attempt and capped at `backoff_max_seconds`. A `Retry-After` longer than
    `retry_after_max_seconds`, or `max_consecutive_failures` failed calls in a row, and the
    tenant is left alone until the next run: logged, skipped, the other boards still run.

    The defaults keep a refusing edge cheap: a failed call costs 15 s of backoff (5 + 10),
    so a tenant that answers nothing is given up after about half a minute. Measured
    2026-11-20: the 429 Workday serves is a client check, not a quota, and no pace gets
    through it, so waiting longer or retrying more only makes the run longer.

    Since 2026-11-20 (part 2) that 429 (an HTML « Security Check » page: an anti-robot protection)
    is never retried: the tenant stops at once for the run. And the source calls less:
    `max_calls_per_run` requests per tenant and run at most, every request counted, retries
    and closure probes included (0 = no cap); a tenant read every `frequency_days` days,
    the tenants spread over the days by their position in ats_boards.yaml (1 = every run;
    a board may carry its own `frequency_days`); `skip_known`: no detail call for a posting
    already stored."""

    request_delay_seconds: float = 1.5
    max_retries: int = 2
    backoff_seconds: float = 5.0
    backoff_max_seconds: float = 60.0
    retry_after_max_seconds: float = 120.0
    max_consecutive_failures: int = 2
    max_calls_per_run: int = 15
    frequency_days: int = 7
    skip_known: bool = True


@dataclass(frozen=True)
class AtsSearchConfig:
    """What the paged ATS (Workday, SmartRecruiters) are asked for (`sources.ats`).

    `search_keywords`: the board is searched for these instead of being listed whole:
    Workday one `searchText` call per keyword (several words are read as AND),
    SmartRecruiters one `q` with all of them (read as OR). Empty = the whole French board.
    `title_prefilter`: the ATS (`workday`, `smartrecruiters`) on which a posting whose title
    is neither in the core nor in the near family (`title_relevance`), or is a developer
    role (`relevance.dev_titles`), gets no detail call; the gates downstream are unchanged.
    Measured on the 2026-11-20 collection: it spares 78 % of the SmartRecruiters detail
    calls and loses 1 of the 8 SmartRecruiters offers that reached the Tri, none on Workday;
    so the committed settings apply it to Workday, whose calls are counted, only."""

    search_keywords: tuple[str, ...] = ()
    title_prefilter: tuple[str, ...] = ()


@dataclass
class SourcesConfig:
    """Which job sources run, and the geography/quota they run with.

    `regions` drives the quota-light sources: one query per keyword x region, never the
    keyword x department fan-out used for France Travail. Keywords stay in the profile
    (`ft_search.keywords`) — they are personal, regions are not.
    """

    enabled: list[str] = field(default_factory=lambda: ["france_travail"])
    regions: list[str] = field(default_factory=list)
    limits: dict[str, SourceLimits] = field(default_factory=dict)
    workday: WorkdayConfig = field(default_factory=WorkdayConfig)
    ats_search: AtsSearchConfig = field(default_factory=AtsSearchConfig)

    def is_enabled(self, name: str) -> bool:
        return name in self.enabled

    def max_calls(self, name: str, default: int = 10) -> int:
        limit = self.limits.get(name)
        return limit.max_calls_per_run if limit else default

    def published_since_days(self, name: str) -> int | None:
        limit = self.limits.get(name)
        return limit.published_since_days if limit else None

    def radius_km(self, name: str) -> int | None:
        limit = self.limits.get(name)
        return limit.radius_km if limit else None


@dataclass
class JMSConfig:
    enabled: bool = False
    commit_sha: str | None = None


@dataclass
class ScoringConfig:
    jms: JMSConfig = field(default_factory=JMSConfig)
    # Weight of a skill marked "je maîtrise" on the dashboard (D1 `skill_overrides`): it
    # joins the preferred skills with this weight on the next run.
    override_weight: int = 2
    # A preferred skill the offer asks for in its profile / skills section (normalization/
    # sections.py) counts its weight times this; found only elsewhere, times 1. 1 = off.
    profile_section_multiplier: float = 1.0


@dataclass
class LeadFilterConfig:
    countries: list[str] = field(default_factory=lambda: ["France"])  # empty = no filter
    min_amount_eur: float | None = None  # unknown amounts always pass
    exclude_sectors: list[str] = field(default_factory=list)  # keywords in title/evidence
    fx_to_eur: dict[str, float] = field(default_factory=lambda: {"USD": 0.92, "GBP": 1.17})


@dataclass
class RelevanceConfig:
    # A job must match >=1 preferred skill or have one of these in its title. Empty = off.
    target_title_keywords: list[str] = field(default_factory=list)
    # Title veto: a dev_title in the title rejects the job unless a role_title is there too.
    # Both empty = veto off.
    role_titles: list[str] = field(default_factory=list)
    dev_titles: list[str] = field(default_factory=list)


@dataclass
class TitleRelevanceConfig:
    """What the title says the job is (scoring/title.py), checked in this order:

    * `core`: the target family (DevOps, SRE, cloud, platform, infrastructure) ->
      `core_points`; a core term protects the title from the off-domain lists, unless the
      title also names a `core_overrides` role (sales, product owner, project manager,
      recruiter…): then it is `other` ("Ingénieur commercial Cloud" sells, it does not run);
    * `off_domain`: another trade (recruitment, mechanics, hardware, data management…) ->
      vetoed at the gate, RejectionReason.TITLE, even when a near term is there too;
    * `near`: an adjacent IT role (systems, networks, IT operations) -> `near_points`;
    * `off_domain_sectors`: a sector rather than a trade (transport, marketing, hotels…) ->
      vetoed only when no core or near term is in the title ("Data engineer - marketing"
      is near, "Chargé marketing" is out);
    * none of them -> `other_points`, a penalty, not a veto: the recall stays wide.

    `blocklist` is checked before all of them: trades that are never ours whatever else the
    title says (médecin, infirmier, pharmacien…), vetoed like `off_domain` even next to a
    core term ("Médecin coordonnateur de plateforme"). The safety net behind the ROME gate.

    Prefix matching, accent- and case-insensitive ("infra" matches "Infrastructure"), except
    `core_overrides`: whole words, so "sales" never matches "Salesforce".
    Empty `core` = feature off: the legacy `title_bonus` keyword bonus applies instead.
    """

    core: list[str] = field(default_factory=list)
    near: list[str] = field(default_factory=list)
    off_domain: list[str] = field(default_factory=list)
    off_domain_sectors: list[str] = field(default_factory=list)
    core_overrides: list[str] = field(default_factory=list)
    blocklist: list[str] = field(default_factory=list)
    core_points: int = 20
    near_points: int = 0
    other_points: int = -15

    @property
    def enabled(self) -> bool:
        return bool(self.core)


@dataclass
class ExperienceConfig:
    """`stretch_years`: a job whose required years exceed the candidate's by at most this
    much is STRETCH instead of rejected (every other gate still applies). 0 = no stretch
    tier. Above the band the experience gate rejects as it always did.

    `senior_salary_min`: when no required years are found anywhere (the source's experience
    field, the text, a seniority keyword) and the offer's minimum yearly salary is at or
    above this, the offer is "probably senior": `senior_salary_penalty` points (negative) on
    its score, shown as such, never a rejection. None = signal off."""

    stretch_years: float = 0
    senior_salary_min: float | None = None
    senior_salary_penalty: int = -10


@dataclass
class EligibilityConfig:
    """`exclude_rqth_reserved`: reject offers reserved for RQTH / BOETH holders (a hard
    gate, reason RESERVED_RQTH). Inclusive wording ("ouvert aux personnes en situation de
    handicap") never rejects.

    `rome_codes`: the occupation-code prefixes an offer may be filed under ("M18" = every
    M18xx code). An offer whose source gives a code outside them is rejected with ROME; an
    offer with no code (every source but France Travail) is never rejected by this gate.
    Empty = gate off."""

    exclude_rqth_reserved: bool = False
    rome_codes: list[str] = field(default_factory=list)
    # Recruiters whose job is placing RQTH candidates (a Talents Handicap forum offer never
    # says "réservé"). Matched on the company name or on their own boilerplate sentence; same
    # RESERVED_RQTH rejection, only while `exclude_rqth_reserved` is on.
    rqth_recruiters: list[str] = field(default_factory=list)


@dataclass
class DigestConfig:
    min_score: int = 60  # eligible jobs below this stay in the DB but are not emailed
    max_leads: int = 10  # leads beyond this roll over to the next digest


@dataclass
class JobsConfig:
    """`max_age_days`: a job whose posting date (collection date when unknown) is older than
    this is hidden from the digest and the dashboard even if its source was never asked
    whether it is still open. The closure check is the primary mechanism; this is the net."""

    max_age_days: int = 45


@dataclass
class OutageGuardConfig:
    """Source outage guard (ADR 0027): when a source looks down for the day, none of its
    offers is closed, so a dead API never expires live offers or applications.

    A source is down this run when it fetched 0 while the mean of its last `history_runs`
    stored runs is at least `min_average_fetched`; or when more than `max_failed_ratio` of
    its collection requests failed (5xx after the retries, timeout, network error); or when
    the closure check says "gone" for more than `max_closed_ratio` of at least
    `min_checked` offers asked. One ATS board alone is down when it lists 0 postings after
    at least `board_min_previous` on the previous run: only that board's closures stop."""

    history_runs: int = 7
    min_average_fetched: int = 20
    max_failed_ratio: float = 0.5
    max_closed_ratio: float = 0.3
    min_checked: int = 10
    board_min_previous: int = 5


@dataclass(frozen=True)
class GeographyConfig:
    """Beyond France (ADR 0032), `geography` in settings.yaml.

    `belgium`: the Belgian places the location gate keeps, as canonical keys of
    normalization/countries.py (`belgique` = the whole country, `bruxelles` / `wallonie` /
    `flandre` = a region, else a city). Empty: Belgium is abroad, as before.
    `remote_uk_europe`: a job located in the UK or Europe-wide passes when it is fully
    remote and open to a France-based candidate (eligibility/remote.py); off, every such
    job is rejected on LOCATION."""

    belgium: tuple[str, ...] = ()
    remote_uk_europe: bool = True


@dataclass
class ArchiveConfig:
    """Auto-archive of stale « À candidater » applications (ADR 0028). Derived at display
    time, never written: kept more than `kept_days` ago (the « Garder » decision, or the
    reactivation) without being sent, or the offer published more than `published_days` ago
    (ignored once reactivated; unknown publication: the kept rule alone). The Worker and the
    page repeat the two values as constants; a test keeps them equal."""

    kept_days: int = 15
    published_days: int = 20


@dataclass
class RawPayloadsConfig:
    """`retention_days`: raw source payloads (private DB only) older than this are pruned at
    the end of each jobs run."""

    retention_days: int = 60


@dataclass
class AiConfig:
    """The AI rerank (ADR 0016) as the Python side sees it. The calls run in the Worker
    (worker/src/ai.js), whose constants these repeat: a test keeps them equal. `daily_limit`
    is the cap on calls per day, `disagreement_gap` the score gap that makes a disagreement,
    `prompt_version` the version whose verdicts count."""

    daily_limit: int = 100
    disagreement_gap: int = 25
    prompt_version: str = "1"
    # The recruiter inbox (ADR 0018, worker/src/inbox.js): its own daily cap and the
    # confidence threshold above which an interview or a refusal is applied unreviewed.
    inbox_daily_limit: int = 50
    inbox_confidence: float = 0.85


@dataclass
class DocumentsConfig:
    """Application documents (ADR 0017, M26). The generation runs in the Worker
    (worker/src/documents.js), whose constants these repeat: a test keeps them equal.
    `monthly_budget_usd` caps the month's estimated spend on the documents model;
    `forbidden_phrases` never appear in the master nor in a generated document."""

    model: str = "claude-sonnet-5-5"
    prompt_version: str = "4"
    monthly_budget_usd: int = 60
    default_estimate_per_document_usd: float = 0.08
    batch_size: int = 5
    max_bullets: int = 18
    max_skills: int = 15
    max_bullet_chars: int = 220
    max_profile_chars: int = 450
    max_letter_chars: int = 2200
    forbidden_phrases: list[str] = field(default_factory=lambda: [
        "sans régression", "zéro régression", "0 régression", "63 dimensions",
    ])


@dataclass
class FundingReportConfig:
    """`job-match funding-report` (and the Leads download): the window, the top's length, and
    the words that make an article's hiring sentence a *tech* hiring signal (whole words,
    accent- and case-insensitive). A job title's own family comes from `title_relevance`."""

    since_days: int = 30
    top: int = 20
    tech_hiring_terms: list[str] = field(default_factory=list)


@dataclass
class FundingConfig:
    requests_per_second: float = 1.0
    extract_max_chars: int = 600
    sources: list[str] = field(default_factory=lambda: ["maddyness", "frenchweb"])
    lead_dedup_days: int = 30  # no second Lead for the same company within this window
    job_link_days: int = 180  # a job is flagged when its company raised within this window
    lead_filters: LeadFilterConfig = field(default_factory=LeadFilterConfig)
    report: FundingReportConfig = field(default_factory=FundingReportConfig)


@dataclass
class Profile:
    candidate: Candidate
    skills: Skills
    filters: Filters
    ft_search: FTSearch
    scoring: ScoringConfig = field(default_factory=ScoringConfig)


@dataclass
class Settings:
    strong_threshold: int = 70
    divergence_threshold: int = 30
    dedup_window_days: int = 30
    fuzzy_title_threshold: float = 0.85
    fuzzy_desc_threshold: float = 0.80
    base_score: int = 50
    title_bonus: int = 10
    ft_requests_per_second: float = 3.0
    seniority_min_years: dict[str, int] = field(default_factory=dict)
    # Tool names made of other skills' names ("azure devops", "github actions"): inside one,
    # its words never count as skills of their own (normalization/skills.py).
    compound_tools: list[str] = field(default_factory=list)
    sources: SourcesConfig = field(default_factory=SourcesConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    funding: FundingConfig = field(default_factory=FundingConfig)
    relevance: RelevanceConfig = field(default_factory=RelevanceConfig)
    title_relevance: TitleRelevanceConfig = field(default_factory=TitleRelevanceConfig)
    digest: DigestConfig = field(default_factory=DigestConfig)
    experience: ExperienceConfig = field(default_factory=ExperienceConfig)
    eligibility: EligibilityConfig = field(default_factory=EligibilityConfig)
    jobs: JobsConfig = field(default_factory=JobsConfig)
    raw_payloads: RawPayloadsConfig = field(default_factory=RawPayloadsConfig)
    outage_guard: OutageGuardConfig = field(default_factory=OutageGuardConfig)
    archive: ArchiveConfig = field(default_factory=ArchiveConfig)
    geography: GeographyConfig = field(default_factory=GeographyConfig)
    ai: AiConfig = field(default_factory=AiConfig)
    documents: DocumentsConfig = field(default_factory=DocumentsConfig)
