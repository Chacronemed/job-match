"""Compound tool names are whole tools: "Azure DevOps" is neither the skill "devops" nor
the cloud "azure", "GitHub Actions" is not "github" (`settings.compound_tools`)."""
from pathlib import Path

import pytest

from job_match.config.loader import load_aliases, load_settings
from job_match.normalization.skills import (
    compound_spans,
    find_skill,
    find_term,
    matches_skill,
)

COMPOUNDS = ["azure devops", "github actions", "gitlab ci"]


def _matches(text: str, skill: str, aliases: dict | None = None) -> bool:
    return matches_skill(text, skill, aliases or {}, compound_spans(text, COMPOUNDS))


def test_azure_devops_is_neither_devops_nor_azure():
    text = "Vous utilisez Azure DevOps pour les builds."
    assert not _matches(text, "devops")
    assert not _matches(text, "azure")


@pytest.mark.parametrize("text", [
    "Azure DevOps", "azure devops", "AZURE DEVOPS", "Azure-DevOps", "azure_devops",
    "Azure  DevOps", "Azure\u00a0DevOps", "Azure\nDevOps", "(Azure DevOps)", "Azure DevOps.",
])
def test_the_compound_is_found_whatever_its_case_and_separator(text):
    ((start, end),) = compound_spans(text, COMPOUNDS)
    assert "".join(c for c in text[start:end].lower() if c.isalpha()) == "azuredevops"
    assert not _matches(text, "devops")
    assert not _matches(text, "azure")


def test_without_the_list_the_words_match_as_before():
    text = "Vous utilisez Azure DevOps."
    assert matches_skill(text, "devops", {})
    assert matches_skill(text, "azure", {})
    assert find_term(text, "devops", ()) is not None


def test_a_standalone_mention_elsewhere_still_counts():
    text = "Outils : Azure DevOps. Culture DevOps forte, hébergement sur Azure."
    devops = find_skill(text, "devops", {}, compound_spans(text, COMPOUNDS))
    azure = find_skill(text, "azure", {}, compound_spans(text, COMPOUNDS))
    assert text[devops.start():devops.end()] == "DevOps" and devops.start() > 20
    assert text[azure.start():azure.end()] == "Azure" and azure.start() > 40


def test_the_whole_tool_matches_a_skill_spelled_like_it():
    assert _matches("Pipelines sous Azure DevOps.", "azure devops")
    assert _matches("CI avec GitHub Actions.", "github actions")


def test_github_actions_is_not_github_and_gitlab_ci_is_not_gitlab():
    assert not _matches("CI avec GitHub Actions.", "github")
    assert not _matches("CI avec GitLab CI.", "gitlab")
    assert _matches("Code hébergé sur GitHub, CI avec GitHub Actions.", "github")


def test_an_alias_spelled_like_the_compound_still_validates_its_skill():
    """aliases.yaml keeps "gitlab ci" as an alias of gitlab: an explicit choice, kept."""
    assert _matches("CI avec GitLab CI.", "gitlab", {"gitlab": ["gitlab ci"]})


def test_a_longer_term_around_the_compound_is_not_masked():
    """"GitLab CI/CD" names CI/CD in full: only strict parts of a compound are skipped."""
    assert _matches("Pipelines GitLab CI/CD.", "ci/cd")


def test_a_one_word_entry_is_not_a_compound():
    assert compound_spans("DevOps et Azure", ["devops", "azure"]) == ()


def test_committed_settings_and_aliases_treat_the_three_tools_as_whole():
    settings = load_settings(Path("config/settings.yaml"))
    aliases = load_aliases(Path("config/aliases.yaml"))
    for tool in ("azure devops", "github actions", "gitlab ci"):
        assert tool in settings.compound_tools
    text = "Stack : Azure DevOps, GitHub Actions, GitLab CI."
    within = compound_spans(text, settings.compound_tools)
    assert len(within) == 3
    for skill in ("devops", "azure", "github"):
        assert not matches_skill(text, skill, aliases, within)
    assert matches_skill(text, "azure devops", aliases, within)
    assert matches_skill(text, "github actions", aliases, within)
