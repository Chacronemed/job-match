"""The source's own experience field is read before the text (France Travail's "Profil
souhaité" block: "8 An(s)", "6 Mois", "Débutant accepté", "Expérience exigée de 3 An(s)")."""
import pytest

from job_match.domain.models import ExperienceRequirement, ExperienceStatus
from job_match.experience.parser import parse_declared, parse_offer, probably_senior

SENIORITY = {"junior": 0, "confirmé": 3, "senior": 5}


@pytest.mark.parametrize("line, years", [
    ("8 An(s)", 8.0),
    ("1 An(s)", 1.0),
    ("Expérience exigée de 3 An(s)", 3.0),
    ("Expérience souhaitée de 2 An(s)", 2.0),
    ("10 an(s) - sur un poste similaire", 10.0),
    ("3 ans et plus", 3.0),
    ("6 Mois", 0.5),
    ("18 Mois", 1.5),
    ("3 Mois", 0.25),
    ("Débutant accepté", 0.0),
    ("Débutant accepté - une première expérience est un plus", 0.0),
    ("Expérience exigée - cinq ans minimum en production", 5.0),
])
def test_declared_years(line, years):
    req = parse_declared(line)
    assert req.status is ExperienceStatus.ELIGIBLE
    assert req.min_years == years
    assert req.declared is True
    assert req.sentence == line


def test_the_label_wins_over_a_number_in_its_comment():
    assert parse_declared("2 An(s) - 5 ans appréciés en cloud").min_years == 2.0


@pytest.mark.parametrize("line", ["Expérience exigée", "Expérience souhaitée", "selon profil"])
def test_a_declared_field_without_a_number_is_unknown_never_a_number(line):
    req = parse_declared(line)
    assert req.status is ExperienceStatus.UNKNOWN
    assert req.min_years is None
    assert req.declared is True


@pytest.mark.parametrize("line", [None, "", "   "])
def test_an_empty_field_declares_nothing(line):
    assert parse_declared(line) is None


def test_a_long_comment_is_cut_for_display():
    req = parse_declared("3 An(s) - " + "x" * 400)
    assert len(req.sentence) == 240 and req.sentence.endswith("…")


# --- precedence -------------------------------------------------------------

def test_the_declared_years_are_read_before_the_text():
    """The bug: "Expérience 8 An(s)" in the structured block, nothing in the description."""
    req = parse_offer("Vous sécurisez nos pipelines CI/CD.", "8 An(s)")
    assert (req.min_years, req.declared, req.evidence) == (8.0, True, "8 An(s)")


def test_the_declared_years_win_over_a_number_in_the_text():
    req = parse_offer("Idéalement 2 ans d'expérience sur Kubernetes.", "8 An(s)")
    assert req.min_years == 8.0 and req.declared


def test_no_declared_field_is_the_text_alone():
    req = parse_offer("Minimum 3 ans d'expérience.")
    assert (req.min_years, req.declared) == (3.0, False)
    assert parse_offer("Minimum 3 ans d'expérience.", None) == req


def test_beginner_accepted_does_not_hide_a_number_in_the_text():
    """"Débutant accepté" is the form's default: "5 ans minimum" below it is 5 years."""
    req = parse_offer("Minimum 5 ans d'expérience en production.", "Débutant accepté")
    assert (req.min_years, req.declared) == (5.0, False)


def test_beginner_accepted_alone_is_zero_year():
    req = parse_offer("Vous rejoignez l'équipe plateforme.", "Débutant accepté")
    assert (req.status, req.min_years, req.declared) == (ExperienceStatus.ELIGIBLE, 0.0, True)


def test_a_declared_field_without_a_number_leaves_the_text():
    req = parse_offer("3 ans d'expérience minimum.", "Expérience exigée")
    assert (req.min_years, req.declared) == (3.0, False)


def test_a_declared_field_without_a_number_and_a_silent_text_is_unknown():
    req = parse_offer("Vous rejoignez l'équipe plateforme.", "Expérience exigée")
    assert (req.status, req.min_years, req.declared) == (ExperienceStatus.UNKNOWN, None, True)


def test_hors_stage_in_the_text_is_kept_with_declared_years():
    req = parse_offer("Expérience hors stage et alternance.", "3 An(s)")
    assert req.min_years == 3.0 and req.excludes_apprenticeship is True


# --- salary signal ----------------------------------------------------------

def _none() -> ExperienceRequirement:
    return ExperienceRequirement(status=ExperienceStatus.NOT_MENTIONED)


def test_no_years_and_a_high_minimum_salary_is_probably_senior():
    assert probably_senior(_none(), "Ingénieur Cloud", "Kubernetes.", 58000.0, SENIORITY, 52000)
    assert probably_senior(_none(), "Ingénieur Cloud", "Kubernetes.", 52000.0, SENIORITY, 52000)
    assert probably_senior(None, "Ingénieur Cloud", "Kubernetes.", 58000.0, SENIORITY, 52000)


@pytest.mark.parametrize("salary, threshold", [
    (51999.0, 52000), (None, 52000), (58000.0, None), (58000.0, 0),
])
def test_below_the_threshold_no_salary_or_no_threshold_is_no_signal(salary, threshold):
    assert not probably_senior(_none(), "Ingénieur Cloud", "", salary, SENIORITY, threshold)


def test_years_found_in_the_text_or_declared_silence_the_signal():
    text = parse_offer("3 ans d'expérience.")
    declared = parse_offer("", "2 An(s)")
    assert not probably_senior(text, "Ingénieur Cloud", "", 58000.0, SENIORITY, 52000)
    assert not probably_senior(declared, "Ingénieur Cloud", "", 58000.0, SENIORITY, 52000)


def test_a_seniority_keyword_is_years_found():
    assert not probably_senior(_none(), "Ingénieur Cloud senior", "", 58000.0, SENIORITY, 52000)
    assert not probably_senior(_none(), "Ingénieur Cloud junior", "", 58000.0, SENIORITY, 52000)


def test_beginner_accepted_with_a_high_salary_is_still_probably_senior():
    beginner = parse_offer("", "Débutant accepté")
    assert probably_senior(beginner, "Ingénieur Cloud", "", 58000.0, SENIORITY, 52000)
