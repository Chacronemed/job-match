"""Scoring side of two fixes: compound tool names never validate their words as skills, and
the salary signal is a visible penalty, never a rejection."""
from dataclasses import replace
from datetime import datetime

from job_match.config.schema import (
    Candidate,
    ExperienceConfig,
    Filters,
    FTSearch,
    Profile,
    ScoringConfig,
    Settings,
    Skills,
    SkillWeight,
)
from job_match.domain.models import (
    ContractType,
    EligibilityResult,
    ExperienceRequirement,
    ExperienceStatus,
    Job,
    WorkplaceType,
)
from job_match.experience.parser import parse_offer
from job_match.scoring.engine import ScoringEngine
from job_match.scoring.native import NativeRuleScorer

COMPOUNDS = ["azure devops", "github actions", "gitlab ci"]


def _job(description: str, title: str = "Ingénieur systèmes", **kwargs) -> Job:
    return Job(
        source="test", source_job_id="1", title=title, company="ACME", location="Paris",
        workplace_type=WorkplaceType.ONSITE, contract_type=ContractType.CDI,
        description=description, url="https://example.test/1",
        collected_at=datetime(2026, 11, 1), **kwargs,
    )


def _profile() -> Profile:
    return Profile(
        candidate=Candidate(experience_years=2),
        skills=Skills(
            preferred=[SkillWeight("devops", 5), SkillWeight("github", 3),
                       SkillWeight("gitlab", 3)],
            negative=[SkillWeight("azure", -8)],
        ),
        filters=Filters(), ft_search=FTSearch(), scoring=ScoringConfig(),
    )


def _settings(**kwargs) -> Settings:
    return Settings(base_score=50, title_bonus=0, compound_tools=COMPOUNDS, **kwargs)


def test_azure_devops_gives_no_devops_point_and_no_azure_penalty():
    result = NativeRuleScorer({}).score(
        _job("Builds et releases sous Azure DevOps."), _profile(), _settings()
    )
    assert result.positive_matches == ()
    assert result.negative_matches == ()
    assert "devops" in result.missing_preferences
    assert result.score == 50


def test_before_the_fix_the_same_offer_matched_both():
    """Without the list (the old behaviour): +5 for devops, -8 for azure."""
    settings = Settings(base_score=50, title_bonus=0)
    result = NativeRuleScorer({}).score(
        _job("Builds et releases sous Azure DevOps."), _profile(), settings
    )
    assert result.positive_matches == ("devops",)
    assert result.negative_matches == ("azure",)
    assert result.score == 47


def test_real_devops_and_real_azure_next_to_the_tool_still_count():
    result = NativeRuleScorer({}).score(
        _job("Azure DevOps pour la CI. Culture DevOps. Hébergement Azure."),
        _profile(), _settings(),
    )
    assert result.positive_matches == ("devops",)
    assert result.negative_matches == ("azure",)
    assert result.evidence["devops"] == "Culture DevOps"
    assert result.evidence["azure"] == "Hébergement Azure"


def test_github_actions_and_gitlab_ci_are_not_github_and_gitlab():
    result = NativeRuleScorer({}).score(
        _job("CI avec GitHub Actions ou GitLab CI."), _profile(), _settings()
    )
    assert result.positive_matches == ()


def test_the_tool_in_the_title_is_masked_too():
    result = NativeRuleScorer({}).score(
        _job("Développement .NET.", title="Développeur .NET Azure DevOps"),
        _profile(), _settings(),
    )
    assert result.positive_matches == () and result.negative_matches == ()


def test_the_whole_tool_is_named_as_an_unlisted_vocabulary_skill():
    scorer = NativeRuleScorer({}, ("azure devops", "azure", "kubernetes"))
    result = scorer.score(_job("Builds sous Azure DevOps."), _profile(), _settings())
    assert result.unlisted == {"azure devops": "Builds sous Azure DevOps"}


def test_the_profile_section_weight_ignores_the_tool_too():
    settings = _settings()
    settings.scoring = ScoringConfig(profile_section_multiplier=1.5)
    job = _job("Mission : culture DevOps.\n\nProfil recherché :\nMaîtrise d'Azure DevOps.")
    result = NativeRuleScorer({}).score(job, _profile(), settings)
    assert result.weights == {"devops": 5}  # found in the mission, not asked in the profile


# --- salary signal ----------------------------------------------------------

def _salary_settings() -> Settings:
    return _settings(
        seniority_min_years={"senior": 5, "junior": 0},
        experience=ExperienceConfig(senior_salary_min=52000, senior_salary_penalty=-10),
    )


def _scored(job: Job, settings: Settings):
    exp = parse_offer(job.description, job.declared_experience)
    return NativeRuleScorer({}).score(replace(job, experience=exp), _profile(), settings), exp


def test_no_years_and_a_high_salary_is_a_visible_penalty():
    result, _ = _scored(_job("Plateforme interne.", salary_min=58000.0), _salary_settings())
    assert result.score == 40
    assert "Probably senior: minimum salary 58000 EUR (-10)" in result.explanations
    assert result.raw["probably_senior"] is True


def test_a_salary_below_the_threshold_or_no_salary_changes_nothing():
    for salary in (51000.0, None):
        result, _ = _scored(_job("Plateforme interne.", salary_min=salary), _salary_settings())
        assert result.score == 50
        assert result.raw["probably_senior"] is False
        assert not any("senior" in line for line in result.explanations)


def test_years_found_silence_the_salary_signal():
    stated, _ = _scored(
        _job("3 ans d'expérience.", salary_min=58000.0), _salary_settings()
    )
    declared, _ = _scored(
        _job("Plateforme.", salary_min=58000.0, declared_experience="2 An(s)"),
        _salary_settings(),
    )
    keyword, _ = _scored(
        _job("Plateforme.", title="Ingénieur systèmes senior", salary_min=58000.0),
        _salary_settings(),
    )
    assert stated.score == declared.score == keyword.score == 50


def test_the_signal_is_off_by_default():
    result, _ = _scored(_job("Plateforme interne.", salary_min=90000.0), _settings())
    assert result.score == 50


def test_the_breakdown_says_probably_senior_and_the_job_stays_eligible():
    settings = _salary_settings()
    job = _job("Plateforme interne.", salary_min=58000.0)
    exp = parse_offer(job.description, job.declared_experience)
    bd = ScoringEngine([NativeRuleScorer({})]).score(
        replace(job, experience=exp), _profile(), settings,
        EligibilityResult(eligible=True), exp,
    )
    assert bd.eligible is True
    assert bd.score == 40
    assert bd.experience_detail["probably_senior"] is True
    assert bd.experience_detail["salary_min"] == 58000.0


def test_a_job_without_the_signal_has_no_such_detail():
    bd = ScoringEngine([NativeRuleScorer({})]).score(
        _job("Plateforme interne."), _profile(), _salary_settings(),
        EligibilityResult(eligible=True), ExperienceRequirement(ExperienceStatus.NOT_MENTIONED),
    )
    assert "probably_senior" not in bd.experience_detail
