"""Regressions from the 2026-12 audit (docs/audit/AUDIT.md, D6-D8): the parser never builds a
number of years out of a fragment, reads the ranges postings really write, and the seniority
map knows the French spelling. Made-up sentences only."""
from pathlib import Path

import pytest

from job_match.config.loader import load_settings
from job_match.domain.models import ExperienceStatus
from job_match.experience.parser import infer_seniority_min, parse, parse_offer

CONFIG = Path(__file__).resolve().parents[3] / "config"

# --- D6: no number out of a fragment -------------------------------------------------


def test_a_three_digit_age_is_not_read_as_its_last_two_digits():
    """"100 ans" read as "00 ans": a minimum of 0 that hid the real requirement."""
    req = parse("Maison fondée il y a 100 ans. 8 ans d'expérience exigés sur Kubernetes.")
    assert req.min_years == 8.0
    assert parse("Groupe de 150 ans d'histoire.").status is ExperienceStatus.NOT_MENTIONED


@pytest.mark.parametrize(("text", "years"), [
    ("2,5 ans d'expérience", 2.5),
    ("1,5 an d'expérience", 1.5),
    ("2.5 years of experience", 2.5),
    ("minimum 2,5 ans", 2.5),
])
def test_a_decimal_is_read_whole_not_as_its_decimal_part(text, years):
    assert parse(text).min_years == years


@pytest.mark.parametrize("text", [
    "Bac+5 - 2 ans d'expérience",
    "Bac +5 / 2 ans d'expérience",
    "Astreintes 24/7 - 2 ans d'expérience",
    "niveau 5 - 2 ans d'expérience",
])
def test_a_degree_level_or_a_ratio_is_not_the_start_of_a_range(text):
    """Each read as a range starting at 5 or 7 ("5 - 2 ans", "7 - 2 ans")."""
    req = parse(text)
    assert (req.min_years, req.max_years) == (2.0, None)


@pytest.mark.parametrize("text", ["Bac+5", "Bac +5", "bac +2/3", "Bac+2 à Bac+5 ans"])
def test_a_degree_alone_is_never_years(text):
    assert parse(text).min_years is None


def test_a_number_right_after_a_full_stop_still_counts():
    assert parse("Profil recherché.5 ans d'expérience").min_years == 5.0


def test_a_fraction_of_years_stays_unread_rather_than_invented():
    """"3/5 ans" is ambiguous (3 to 5? three fifths?): no number is better than 5."""
    assert parse("3/5 ans d'expérience").status is ExperienceStatus.NOT_MENTIONED


# --- D7: the ranges postings really write ---------------------------------------------


@pytest.mark.parametrize(("text", "low", "high"), [
    ("Entre 2 et 5 ans d'expérience sur Kubernetes", 2.0, 5.0),
    ("entre deux et quatre ans d'expérience", 2.0, 4.0),
    ("2 – 5 ans d'expérience", 2.0, 5.0),   # en dash
    ("2 — 5 ans d'expérience", 2.0, 5.0),   # em dash
    ("5 a 7 ans d'expérience", 5.0, 7.0),   # unaccented « à »
    ("2 ou 3 ans d'expérience", 2.0, 3.0),
])
def test_a_range_gives_its_lower_bound_whatever_its_separator(text, low, high):
    """Each of these left only its upper bound to the plain pattern: a 2-to-5 offer was
    rejected at 5 years."""
    req = parse(text)
    assert (req.min_years, req.max_years) == (low, high)


def test_the_ranges_already_read_are_unchanged():
    assert (parse("2 à 5 ans").min_years, parse("2-5 years").max_years) == (2.0, 5.0)
    assert parse("junior (0-2 ans)").min_years == 0.0
    assert parse("3+ years").min_years == 3.0
    assert parse("+5 ans d'expérience").min_years == 5.0


def test_a_declared_beginner_still_yields_to_a_range_in_the_text():
    req = parse_offer("Entre 3 et 5 ans d'expérience.", "Débutant accepté")
    assert req.min_years == 3.0


# --- D8: the committed seniority map ---------------------------------------------------


@pytest.mark.parametrize(("title", "years"), [
    ("Ingénieur DevOps Sénior", 5),
    ("Ingénieur DevOps Senior", 5),
    ("Ingénieure DevOps expérimentée", 3),
    ("Ingénieur DevOps expérimenté", 3),
])
def test_the_committed_map_knows_both_spellings(title, years):
    """« Sénior » matched nothing: the offer went through the hard gate as if it asked for
    no experience, while « Senior » was rejected at 5 years."""
    seniority = load_settings(CONFIG / "settings.yaml").seniority_min_years
    assert infer_seniority_min(title, "Kubernetes.", seniority) == years
