"""Offers of another trade (médecin généraliste, gynécologue…) reached the Tri: France
Travail's keyword search is full-text, and one skill word in the description passes the
relevance gate. Two nets: the source's occupation code (ROME, hard gate) and a title
blocklist. Plus the experience gate reading the source's own experience field."""
from datetime import UTC, datetime
from pathlib import Path

import pytest

from job_match.config.loader import load_settings
from job_match.config.schema import (
    Candidate,
    EligibilityConfig,
    ExperienceConfig,
    Filters,
    FTSearch,
    Profile,
    RelevanceConfig,
    ScoringConfig,
    Settings,
    Skills,
    SkillWeight,
    TitleRelevanceConfig,
)
from job_match.domain.models import (
    ContractType,
    ExperienceBasis,
    Job,
    RejectionReason,
    WorkplaceType,
)
from job_match.eligibility.gate import evaluate, is_relevant, occupation_allowed
from job_match.experience.parser import parse_offer
from job_match.scoring.title import is_off_domain, title_family

COMMITTED = load_settings(Path("config/settings.yaml"))


def _job(title: str = "Ingénieur DevOps", description: str = "Kubernetes.", **kwargs) -> Job:
    return Job(
        source=kwargs.pop("source", "france_travail"), source_job_id="X1", title=title,
        company="ACME", location="75 - Paris", workplace_type=WorkplaceType.UNKNOWN,
        contract_type=ContractType.CDI, description=description,
        url="https://example.test/x1", collected_at=datetime(2026, 11, 28, tzinfo=UTC),
        **kwargs,
    )


def _profile(years: float = 2.0) -> Profile:
    return Profile(
        candidate=Candidate(experience_years=years),
        skills=Skills(preferred=[SkillWeight("kubernetes", 3), SkillWeight("docker", 2),
                                 SkillWeight("devops", 3)]),
        filters=Filters(contract_types=[ContractType.CDI]),
        ft_search=FTSearch(), scoring=ScoringConfig(),
    )


def _settings(**kwargs) -> Settings:
    return Settings(
        eligibility=EligibilityConfig(rome_codes=kwargs.pop("rome_codes", ["M18"])),
        relevance=RelevanceConfig(target_title_keywords=["devops", "cloud", "plateforme"]),
        **kwargs,
    )


def _evaluate(job: Job, settings: Settings | None = None, years: float = 2.0):
    exp = parse_offer(job.description, job.declared_experience)
    return evaluate(job, exp, _profile(years), settings or _settings(), {})


# --- ROME gate --------------------------------------------------------------

def test_a_doctor_offer_passed_the_relevance_gate_on_one_skill_word():
    """The diagnostic: the description names a tool, so NOT_RELEVANT lets it through."""
    doctor = _job("Médecin généraliste H/F", "Téléconsultation, outil Docker.")
    assert is_relevant(doctor, _profile(), ["devops", "cloud"], {})
    assert _evaluate(doctor, _settings(rome_codes=[])).eligible


def test_a_rome_code_outside_the_it_family_is_rejected_with_rome():
    doctor = _job("Médecin généraliste H/F", "Téléconsultation, outil Docker.",
                  occupation_code="J1102")
    result = _evaluate(doctor)
    assert not result.eligible
    assert result.reasons == (RejectionReason.ROME,)
    assert result.occupation_code == "J1102"


@pytest.mark.parametrize("code", ["M1801", "M1805", "M1810", "m1806", " M1855 "])
def test_every_m18_code_passes(code):
    result = _evaluate(_job(occupation_code=code))
    assert result.eligible and result.occupation_code is None


@pytest.mark.parametrize("code", ["J1102", "J1506", "K1103", "I1401", "M1707", "M1"])
def test_other_families_are_rejected(code):
    assert RejectionReason.ROME in _evaluate(_job(occupation_code=code)).reasons


def test_an_offer_without_a_code_is_never_rejected_by_the_code_gate():
    """Jooble, Adzuna and the ATS boards give no ROME code: unknown is not wrong."""
    assert _evaluate(_job(source="ats", occupation_code=None)).eligible
    assert _evaluate(_job(occupation_code="")).eligible


def test_an_empty_list_turns_the_gate_off():
    assert _evaluate(_job(occupation_code="J1102"), _settings(rome_codes=[])).eligible


def test_the_list_is_configurable():
    settings = _settings(rome_codes=["M18", "I1401"])
    assert _evaluate(_job(occupation_code="I1401"), settings).eligible
    assert not _evaluate(_job(occupation_code="I1402"), settings).eligible
    assert occupation_allowed("i1401", ["m18", "i1401"])


def test_rome_combines_with_the_other_reasons():
    job = _job("Gynécologue H/F", "Consultations.", occupation_code="J1102",
               declared_experience="8 An(s)")
    reasons = _evaluate(job).reasons
    assert RejectionReason.ROME in reasons
    assert RejectionReason.NOT_RELEVANT in reasons
    assert RejectionReason.EXPERIENCE in reasons


def test_committed_settings_keep_the_m18_family():
    assert COMMITTED.eligibility.rome_codes == ["M18"]


# --- title blocklist --------------------------------------------------------

@pytest.mark.parametrize("title", [
    "Médecin généraliste H/F",
    "Médecin coordonnateur de plateforme territoriale",   # "plateforme" is a core term
    "Gynécologue obstétricien (H/F)",
    "Infirmier / Infirmière de bloc",
    "Infirmière coordinatrice - réseau de santé",
    "Pharmacien adjoint",
    "Pharmacienne responsable plateforme logistique",
    "Aide-soignant(e) de nuit",
    "Aide soignant en EHPAD",
    "Sage-femme",
    "Chirurgien-dentiste",
    "Masseur-kinésithérapeute",
    "Vétérinaire canin",
])
def test_committed_blocklist_vetoes_health_trades_even_next_to_a_core_term(title):
    assert is_off_domain(title, COMMITTED.title_relevance)
    result = evaluate(
        _job(title, "Kubernetes, Docker."), parse_offer("", None), _profile(), COMMITTED, {}
    )
    assert RejectionReason.TITLE in result.reasons


@pytest.mark.parametrize("title", [
    "Ingénieur DevOps - industrie pharmaceutique",
    "Ingénieur Cloud - éditeur de logiciels médicaux",
    "Administrateur systèmes et réseaux - centre hospitalier",
    "SRE - plateforme de télémédecine",
    "Ingénieur DevOps",
])
def test_committed_blocklist_keeps_it_roles_in_the_health_sector(title):
    assert not is_off_domain(title, COMMITTED.title_relevance)


def test_the_blocklist_works_without_any_title_family():
    cfg = TitleRelevanceConfig(blocklist=["médecin"])
    assert not cfg.enabled
    assert is_off_domain("Médecin du travail", cfg)
    assert not is_off_domain("Ingénieur DevOps", cfg)


def test_the_blocklist_wins_over_core_in_the_family():
    cfg = TitleRelevanceConfig(core=["cloud"], blocklist=["médecin"])
    assert title_family("Médecin cloud", cfg).family == "off_domain"
    assert title_family("Ingénieur cloud", cfg).family == "core"


# --- experience: the source's own field --------------------------------------

def _stretch(**kwargs) -> Settings:
    return _settings(experience=ExperienceConfig(stretch_years=1), **kwargs)


def test_eight_declared_years_reject_a_two_year_candidate():
    """The bug: "Expérience 8 An(s)" was ignored, the offer scored 89 with no years."""
    job = _job("DevSecOps / Application Security Engineer", "CI/CD, Kubernetes.",
               declared_experience="8 An(s)", occupation_code="M1805")
    result = _evaluate(job, _stretch())
    assert result.reasons == (RejectionReason.EXPERIENCE,)
    assert result.required_years == 8.0
    assert result.basis is ExperienceBasis.DECLARED
    assert result.basis_evidence == "8 An(s)"


def test_before_the_fix_the_same_offer_had_no_years():
    job = _job("DevSecOps / Application Security Engineer", "CI/CD, Kubernetes.")
    result = _evaluate(job, _stretch())
    assert result.eligible and result.required_years is None
    assert result.basis is ExperienceBasis.NOT_MENTIONED


def test_declared_years_inside_the_stretch_band_are_stretch():
    result = _evaluate(_job(declared_experience="3 An(s)"), _stretch())
    assert result.eligible and result.stretch and result.required_years == 3.0


def test_six_declared_months_pass():
    result = _evaluate(_job(declared_experience="6 Mois"), _stretch())
    assert result.eligible and not result.stretch
    assert result.required_years == 0.5
    assert result.basis is ExperienceBasis.DECLARED


def test_beginner_accepted_is_zero_declared_year():
    result = _evaluate(_job(declared_experience="Débutant accepté"), _stretch())
    assert result.eligible and result.required_years == 0.0
    assert result.basis is ExperienceBasis.DECLARED


def test_a_seniority_keyword_is_believed_over_beginner_accepted():
    """"Débutant accepté" is the form's default: a "Senior" title still asks for 5 years."""
    settings = _stretch(seniority_min_years={"senior": 5, "junior": 0})
    job = _job("Ingénieur DevOps Senior", declared_experience="Débutant accepté")
    result = _evaluate(job, settings)
    assert result.reasons == (RejectionReason.EXPERIENCE,)
    assert result.required_years == 5.0
    assert result.basis is ExperienceBasis.SENIORITY


def test_declared_years_win_over_a_seniority_keyword():
    settings = _stretch(seniority_min_years={"senior": 5})
    job = _job("Ingénieur DevOps Senior", declared_experience="2 An(s)")
    result = _evaluate(job, settings)
    assert result.eligible and result.required_years == 2.0
    assert result.basis is ExperienceBasis.DECLARED


def test_a_declared_field_without_a_number_is_unknown_and_passes():
    result = _evaluate(_job(declared_experience="Expérience exigée"), _stretch())
    assert result.eligible and result.required_years is None
    assert result.basis is ExperienceBasis.UNKNOWN
