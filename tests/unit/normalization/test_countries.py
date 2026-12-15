"""Which market a location names beyond France (ADR 0032): Belgium, the UK, Europe-wide.

Locations are made up in the formats the sources use; no production data."""
import pytest

from job_match.normalization.countries import (
    BE,
    BELGIUM,
    EUROPE,
    FR,
    OTHER,
    UK,
    belgian_places,
    belgium_accepts,
    country_of,
    market_key,
    resolve_belgian_target,
)


@pytest.mark.parametrize(("location", "country"), [
    ("Bruxelles", BE),
    ("Brussels, Belgium", BE),
    ("Gent", BE),
    ("Antwerpen, België", BE),
    ("Louvain-la-Neuve", BE),
    ("Diegem", BE),                 # Zaventem's business park
    ("1000 Bruxelles", BE),
    ("99 - BELGIQUE", BE),          # France Travail's abroad code
    ("Mons, Belgique", BE),         # Mons is a French town too: the marker decides
    ("Mons", FR),
    ("London", UK),
    ("Remote - UK", UK),
    ("Manchester, England, United Kingdom", UK),
    ("Paris / London", UK),         # the French gate read it abroad already
    ("Remote (EMEA)", EUROPE),
    ("Europe", EUROPE),
    ("Remote, EU", EUROPE),
    ("Anywhere", EUROPE),
    ("Paris", FR),
    ("92 - Nanterre", FR),
    ("Remote - France", FR),
    ("Austin, TX", OTHER),
    ("Remote, United States", OTHER),
    ("Berlin", OTHER),
    ("Cambridge, MA", OTHER),       # the US form wins over the British town
    ("Sydney, New South Wales", OTHER),
    ("Remote", None),
    ("Télétravail", None),
    ("", None),
])
def test_country_of(location, country):
    assert country_of(location) == country


def test_eu_alone_is_the_french_town_of_eu():
    assert country_of("EU") == FR       # Eu (76)
    assert country_of("Remote, EU") == EUROPE


def test_belgian_places_give_city_and_region():
    assert belgian_places("Gent, Belgium") == [("gand", "flandre"), (BELGIUM, "")]
    assert belgian_places("Ixelles") == [("ixelles", "bruxelles")]
    assert belgian_places("Mons") == []          # alone, a French town
    assert belgian_places("Paris") == []


@pytest.mark.parametrize(("name", "canonical"), [
    ("Belgique", BELGIUM), ("Belgium", BELGIUM), ("Brussels", "bruxelles"),
    ("Wallonie", "wallonie"), ("Vlaanderen", "flandre"), ("Gent", "gand"),
    ("Liège", "liege"), ("Louvain-la-Neuve", "louvain la neuve"),
])
def test_configured_targets_resolve_in_any_language(name, canonical):
    assert resolve_belgian_target(name)[0] == canonical


def test_unknown_target_resolves_to_none():
    assert resolve_belgian_target("Atlantis") is None


@pytest.mark.parametrize(("location", "targets", "accepted"), [
    ("Gent", (BELGIUM,), True),                     # the whole country
    ("Gent", ("flandre",), True),                   # its region
    ("Gent", ("gand",), True),                      # the city itself
    ("Gent", ("wallonie",), False),
    ("Liège, Belgique", ("wallonie",), True),
    ("Ixelles", ("bruxelles",), True),              # a commune of the capital region
    ("Antwerpen", ("bruxelles", "gand"), False),
    ("Belgium", ("bruxelles",), True),              # the country alone: cannot tell, kept
    ("Bruxelles", (), False),                       # no target: Belgium is abroad
])
def test_belgium_accepts(location, targets, accepted):
    assert belgium_accepts(location, targets) is accepted


@pytest.mark.parametrize("location, market", [
    ("Paris", "FR"), ("75 - Paris 15e", "FR"), ("Gent, Belgium", "BE"),
    ("London, United Kingdom", "UK_EU"), ("Remote - EMEA", "UK_EU"),
    ("Berlin, Germany", "OTHER"), ("Remote", "UNKNOWN"), ("", "UNKNOWN"),
])
def test_market_key(location, market):
    assert market_key(location) == market
