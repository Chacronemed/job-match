"""The structured fields France Travail states besides the text: the experience line, the
ROME code and the salary, mapped to the neutral `Job` fields. Made-up offers only
(tests/fixtures/ft_structured_offers.json)."""
import json
from pathlib import Path

import pytest

from job_match.adapters.jobs.factory import source_fact_reader
from job_match.adapters.jobs.france_travail import FranceTravailSource, source_facts
from job_match.config.schema import Candidate, Filters, FTSearch, Profile, Skills

FIXTURE = Path(__file__).parent.parent.parent / "fixtures" / "ft_structured_offers.json"


def _offers() -> dict[str, dict]:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {o["id"]: o for o in raw["resultats"]}


def _source() -> FranceTravailSource:
    profile = Profile(
        candidate=Candidate(experience_years=2), skills=Skills(), filters=Filters(),
        ft_search=FTSearch(keywords=["devops"]),
    )
    return FranceTravailSource(profile, requests_per_second=1000.0)


def test_to_job_carries_the_experience_line_the_rome_code_and_the_salary():
    job = _source().to_job(_offers()["TST6MOIS"])
    assert job.declared_experience == "6 Mois - sur un poste similaire"
    assert job.occupation_code == "M1801"
    assert job.salary_min == 2400.0 * 13


def test_the_eight_years_of_the_profile_block_reach_the_job():
    job = _source().to_job(_offers()["TST8ANS"])
    assert job.declared_experience == "8 An(s)"
    assert job.occupation_code == "M1805"
    assert job.salary_min is None  # no salary field: nothing is guessed


def test_an_offer_without_the_fields_has_none_of_them():
    job = _source().to_job({"id": "MIN001", "typeContrat": "CDI"})
    assert job.declared_experience is None
    assert job.occupation_code is None
    assert job.salary_min is None


@pytest.mark.parametrize("raw, expected", [
    ({"experienceLibelle": "Expérience exigée de 3 An(s)"}, "Expérience exigée de 3 An(s)"),
    ({"experienceExige": "D"}, "Débutant accepté"),
    ({"experienceExige": "E"}, "Expérience exigée"),
    ({"experienceExige": "S"}, "Expérience souhaitée"),
    ({"experienceExige": "E", "experienceCommentaire": "5 ans en production"},
     "Expérience exigée - 5 ans en production"),
    ({"experienceCommentaire": "  première   expérience appréciée "},
     "première expérience appréciée"),
    # the label already holds the comment: said once
    ({"experienceLibelle": "2 An(s) - cloud", "experienceCommentaire": "cloud"},
     "2 An(s) - cloud"),
    ({"experienceExige": "X"}, None),
    ({"experienceLibelle": 3}, None),
])
def test_declared_experience_wording(raw, expected):
    assert source_facts(raw)["declared_experience"] == expected


@pytest.mark.parametrize("libelle, expected", [
    ("Annuel de 45000.0 Euros à 55000.0 Euros sur 12.0 mois", 45000.0),
    ("Annuel de 52000.00 Euros sur 12 mois", 52000.0),
    ("Annuel de 60000,5 Euros", 60000.5),
    ("Mensuel de 3000.0 Euros à 3500.0 Euros sur 12.0 mois", 36000.0),
    ("Mensuel de 3000.0 Euros sur 13.0 mois", 39000.0),
    ("Mensuel de 3000.0 Euros", 36000.0),
    # an hourly rate is not turned into a yearly salary
    ("Horaire de 14.5 Euros sur 12.0 mois", None),
    # typed in k€, or a yearly figure filed as monthly: unreadable, not a salary
    ("Annuel de 45.0 Euros à 55.0 Euros sur 12.0 mois", None),
    ("Mensuel de 45000.0 Euros à 50000.0 Euros sur 12.0 mois", None),
    ("Selon profil", None),
    ("", None),
])
def test_salary_min_is_yearly_and_never_estimated(libelle, expected):
    assert source_facts({"salaire": {"libelle": libelle}})["salary_min"] == expected


def test_a_salary_comment_alone_is_no_salary():
    assert source_facts({"salaire": {"commentaire": "55 k€ selon profil"}})["salary_min"] is None
    assert source_facts({"salaire": "55000"})["salary_min"] is None


def test_the_rome_code_is_upper_cased_and_empty_is_none():
    assert source_facts({"romeCode": " m1805 "})["occupation_code"] == "M1805"
    assert source_facts({"romeCode": ""})["occupation_code"] is None
    assert source_facts({})["occupation_code"] is None


def test_only_france_travail_has_a_fact_reader():
    assert source_fact_reader("france_travail") is source_facts
    assert source_fact_reader("ats") is None
    assert source_fact_reader("jooble") is None
