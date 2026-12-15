"""Experience in French, Dutch and English (ADR 0032: Belgian and British offers).

Ambiguous wording stays UNKNOWN in every language: no number is ever invented."""
import pytest

from job_match.domain.models import ContractType, ExperienceStatus
from job_match.experience.parser import parse
from job_match.normalization.contract import parse_contract_type


@pytest.mark.parametrize(("text", "years"), [
    ("Vous avez 3 ans d'expérience en DevOps.", 3),
    ("Je hebt 3 jaar ervaring als DevOps engineer.", 3),
    ("Minimaal 2 jaar ervaring met Kubernetes.", 2),
    ("Minstens drie jaar werkervaring.", 3),
    ("Ten minste 4 jaar ervaring in een cloudomgeving.", 4),
    ("3+ jaar ervaring met Terraform.", 3),
    ("3+ years of experience with AWS.", 3),
    ("Minimum 2 years in a similar role.", 2),
    ("A minimum of 4 years experience.", 4),
    ("3 yrs experience required.", 3),
])
def test_minimum_years_in_three_languages(text, years):
    result = parse(text)
    assert result.status is ExperienceStatus.ELIGIBLE
    assert result.min_years == years


@pytest.mark.parametrize(("text", "low", "high"), [
    ("2 tot 5 jaar ervaring", 2, 5),
    ("Tussen 2 en 4 jaar ervaring", 2, 4),
    ("Between 3 and 5 years of experience", 3, 5),
    ("2 or 3 years of experience", 2, 3),
])
def test_ranges_read_their_lower_bound(text, low, high):
    result = parse(text)
    assert (result.min_years, result.max_years) == (low, high)


def test_dutch_maximum():
    result = parse("Minder dan 2 jaar ervaring is geen probleem.")
    assert result.min_years is None and result.max_years == 2


@pytest.mark.parametrize("text", [
    "Een eerste ervaring is een plus.",
    "Je hebt ruime ervaring met Linux.",
    "Aantoonbare ervaring met CI/CD.",
    "Solid experience with Kubernetes.",
    "Une première expérience est appréciée.",
])
def test_ambiguous_wording_is_unknown(text):
    result = parse(text)
    assert result.status is ExperienceStatus.UNKNOWN
    assert result.min_years is None


@pytest.mark.parametrize(("text", "contract"), [
    ("Contrat à durée indéterminée", ContractType.CDI),
    ("Vast contract", ContractType.CDI),
    ("Contract van onbepaalde duur", ContractType.CDI),
    ("Permanent", ContractType.CDI),
    ("Contract van bepaalde duur (12 maanden)", ContractType.CDD),
    ("Zelfstandige / freelancer", ContractType.FREELANCE),
    ("Contract role, outside IR35", ContractType.FREELANCE),
    ("Uitzendkracht", ContractType.INTERIM),
    ("Full-time", ContractType.UNKNOWN),   # working time, not a contract
    ("Voltijds", ContractType.UNKNOWN),
])
def test_contracts_in_three_languages(text, contract):
    assert parse_contract_type(text) is contract
