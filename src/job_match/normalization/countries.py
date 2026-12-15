"""Which market a location names, beyond France (ADR 0032): Belgium, the UK, Europe-wide.

`location.py` answers one question, "French or not". The BE/UK extension needs the next
one: which foreign place is it? Four answers matter to the gate:

* `BE`: a Belgian city, region or the country itself. The gate keeps it when the
  settings target it (`geography.belgium`), by city, by region or the whole country.
* `UK`: a British place or the country. Only a fully remote job open to a France-based
  candidate can pass (eligibility/remote.py).
* `EUROPE`: the location speaks for a whole area ("Europe", "EMEA", "EU", "Anywhere").
  Same rule as the UK: remote, and not restricted to one country's residents.
* `OTHER`: abroad and none of the above (the US, Germany, "99 - ALLEMAGNE"). Rejected, even
  when it says "remote": "Remote, US" is not a job a France-based candidate can take.

`FR` is a positively French location and `None` says nothing usable ("", "Télétravail",
"Siège social"): the French gate decides those, as before.

Precedence when several are named: a Europe-wide marker, then the UK, then Belgium, then
France. "Paris / London" reads UK, as the French gate already read it abroad; the remote
rule then rejects it unless the job is fully remote. A name that is also a French commune
("Mons") is Belgian only next to a Belgian marker ("Mons, Belgique"): alone it stays French.

Pure data and string matching on the normalized text (accents folded, punctuation gone),
longest name first, like `location.py`.
"""
import functools

from job_match.normalization.location import _places, _us_style, french_location
from job_match.normalization.text import normalize_text

FR, BE, UK, EUROPE, OTHER = "FR", "BE", "UK", "EUROPE", "OTHER"

# Belgian regions, by their canonical key.
BRUSSELS, WALLONIA, FLANDERS = "bruxelles", "wallonie", "flandre"
BELGIUM = "belgique"  # the country as a whole: no region

# (canonical, region, names...): the French name first; Dutch and English spellings after.
# Names that are also common elsewhere ("Spa", "Mol", "Halle", "Bergen", "Forest") are
# left out on purpose: a location only says "Halle" when it means Germany as often as not.
_BELGIAN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (BELGIUM, "", ("belgique", "belgium", "belgie", "belgien", "royaume de belgique")),
    # Regions and provinces
    (BRUSSELS, BRUSSELS, ("bruxelles", "brussels", "brussel", "bruxelles capitale",
                          "region de bruxelles capitale", "brussels capital region",
                          "brussels hoofdstedelijk gewest")),
    (WALLONIA, WALLONIA, ("wallonie", "wallonia", "wallonien", "region wallonne")),
    (FLANDERS, FLANDERS, ("flandre", "flandres", "vlaanderen", "flanders",
                          "region flamande", "vlaams gewest")),
    ("brabant wallon", WALLONIA, ("brabant wallon", "waals brabant", "walloon brabant")),
    ("hainaut", WALLONIA, ("hainaut", "henegouwen")),
    ("province de liege", WALLONIA, ("province de liege", "provincie luik")),
    ("province de namur", WALLONIA, ("province de namur", "provincie namen")),
    ("brabant flamand", FLANDERS, ("brabant flamand", "vlaams brabant", "flemish brabant")),
    ("flandre orientale", FLANDERS, ("flandre orientale", "oost vlaanderen", "east flanders")),
    ("flandre occidentale", FLANDERS, ("flandre occidentale", "west vlaanderen",
                                       "west flanders")),
    ("province d anvers", FLANDERS, ("province d anvers", "provincie antwerpen")),
    # Brussels-Capital: the city and its communes
    ("ixelles", BRUSSELS, ("ixelles", "elsene")),
    ("etterbeek", BRUSSELS, ("etterbeek",)),
    ("schaerbeek", BRUSSELS, ("schaerbeek", "schaarbeek")),
    ("anderlecht", BRUSSELS, ("anderlecht",)),
    ("uccle", BRUSSELS, ("uccle", "ukkel")),
    ("evere", BRUSSELS, ("evere",)),
    ("woluwe", BRUSSELS, ("woluwe saint lambert", "woluwe saint pierre",
                          "sint lambrechts woluwe", "sint pieters woluwe")),
    ("saint gilles", BRUSSELS, ("saint gilles", "sint gillis")),
    ("molenbeek", BRUSSELS, ("molenbeek", "molenbeek saint jean", "sint jans molenbeek")),
    ("auderghem", BRUSSELS, ("auderghem", "oudergem")),
    ("watermael boitsfort", BRUSSELS, ("watermael boitsfort", "watermaal bosvoorde")),
    ("saint josse ten noode", BRUSSELS, ("saint josse ten noode", "sint joost ten node")),
    ("jette", BRUSSELS, ("jette",)),
    ("koekelberg", BRUSSELS, ("koekelberg",)),
    ("laeken", BRUSSELS, ("laeken", "laken")),
    # Wallonia
    ("liege", WALLONIA, ("liege", "luik", "luttich")),
    ("namur", WALLONIA, ("namur",)),
    ("charleroi", WALLONIA, ("charleroi",)),
    ("mons", WALLONIA, ("mons",)),
    ("tournai", WALLONIA, ("tournai", "doornik")),
    ("louvain la neuve", WALLONIA, ("louvain la neuve", "ottignies louvain la neuve",
                                    "ottignies")),
    ("wavre", WALLONIA, ("wavre", "waver")),
    ("nivelles", WALLONIA, ("nivelles", "nijvel")),
    ("braine l alleud", WALLONIA, ("braine l alleud", "eigenbrakel")),
    ("waterloo", WALLONIA, ("waterloo",)),
    ("gosselies", WALLONIA, ("gosselies",)),
    ("mont saint guibert", WALLONIA, ("mont saint guibert",)),
    ("seraing", WALLONIA, ("seraing",)),
    ("verviers", WALLONIA, ("verviers",)),
    ("arlon", WALLONIA, ("arlon", "aarlen")),
    ("mouscron", WALLONIA, ("mouscron", "moeskroen")),
    ("la louviere", WALLONIA, ("la louviere",)),
    ("herstal", WALLONIA, ("herstal",)),
    ("gembloux", WALLONIA, ("gembloux",)),
    ("rixensart", WALLONIA, ("rixensart", "genval")),
    ("la hulpe", WALLONIA, ("la hulpe", "terhulpen", "ter hulpen")),
    ("marche en famenne", WALLONIA, ("marche en famenne",)),
    ("eupen", WALLONIA, ("eupen",)),
    # Flanders
    ("anvers", FLANDERS, ("anvers", "antwerpen", "antwerp")),
    ("gand", FLANDERS, ("gand", "gent", "ghent")),
    ("bruges", FLANDERS, ("bruges", "brugge")),
    ("louvain", FLANDERS, ("louvain", "leuven", "heverlee")),
    ("malines", FLANDERS, ("malines", "mechelen")),
    ("alost", FLANDERS, ("alost", "aalst")),
    ("hasselt", FLANDERS, ("hasselt",)),
    ("genk", FLANDERS, ("genk",)),
    ("courtrai", FLANDERS, ("courtrai", "kortrijk")),
    ("ostende", FLANDERS, ("ostende", "oostende", "ostend")),
    ("roulers", FLANDERS, ("roulers", "roeselare")),
    ("saint nicolas", FLANDERS, ("sint niklaas",)),
    ("vilvorde", FLANDERS, ("vilvorde", "vilvoorde")),
    ("zaventem", FLANDERS, ("zaventem", "diegem", "nossegem", "sint stevens woluwe")),
    ("machelen", FLANDERS, ("machelen",)),
    ("dilbeek", FLANDERS, ("dilbeek", "groot bijgaarden")),
    ("grimbergen", FLANDERS, ("grimbergen",)),
    ("kontich", FLANDERS, ("kontich",)),
    ("mortsel", FLANDERS, ("mortsel", "edegem", "wilrijk")),
    ("turnhout", FLANDERS, ("turnhout",)),
    ("herentals", FLANDERS, ("herentals",)),
    ("ypres", FLANDERS, ("ypres", "ieper")),
    ("waregem", FLANDERS, ("waregem",)),
    ("termonde", FLANDERS, ("termonde", "dendermonde")),
    ("lokeren", FLANDERS, ("lokeren",)),
    ("zwijnaarde", FLANDERS, ("zwijnaarde", "merelbeke", "destelbergen")),
    ("kortenberg", FLANDERS, ("kortenberg",)),
    ("tirlemont", FLANDERS, ("tirlemont", "tienen")),
    ("saint trond", FLANDERS, ("saint trond", "sint truiden")),
    ("tongres", FLANDERS, ("tongres", "tongeren")),
    ("beringen", FLANDERS, ("beringen",)),
    ("lommel", FLANDERS, ("lommel",)),
    ("wemmel", FLANDERS, ("wemmel", "zellik")),
)

# Britain: the country, its nations, the cities postings name. "York" and "Wales" are left
# out ("New York", "New South Wales"); "Cambridge, MA" is caught by the US check first.
_UK_NAMES: tuple[str, ...] = (
    "united kingdom", "uk", "u k", "great britain", "britain", "royaume uni", "england",
    "angleterre", "scotland", "ecosse", "pays de galles", "northern ireland",
    "irlande du nord", "london", "londres", "greater london", "manchester", "edinburgh",
    "edimbourg", "glasgow", "bristol", "leeds", "birmingham", "liverpool", "newcastle",
    "newcastle upon tyne", "sheffield", "nottingham", "cambridge", "oxford", "belfast",
    "cardiff", "reading", "brighton", "southampton", "milton keynes", "guildford",
    "aberdeen", "dundee", "leicester", "coventry", "exeter", "norwich", "cheltenham",
    "basingstoke", "swindon", "bournemouth", "warrington", "stockport",
)

# A whole area rather than one country. "EU" is read only next to another word ("Remote,
# EU"): alone it is also Eu, Seine-Maritime.
_EUROPE_NAMES: tuple[str, ...] = (
    "europe", "european union", "union europeenne", "emea", "eu", "eea", "eee",
    "europe middle east and africa", "europe middle east africa", "anywhere", "worldwide",
)


@functools.lru_cache(maxsize=1)
def _belgian_table() -> tuple[dict[str, tuple[str, str]], int]:
    """normalized name → (canonical, region); and the longest name in words."""
    table: dict[str, tuple[str, str]] = {}
    for canonical, region, names in _BELGIAN:
        for name in names:
            table.setdefault(normalize_text(name), (canonical, region))
    return table, max(len(n.split()) for n in table)


def _find(normalized: str, names: dict | frozenset, max_words: int) -> list[str]:
    """The names of `names` in the text, longest first, left to right, never overlapping."""
    tokens = normalized.split()
    found: list[str] = []
    i = 0
    while i < len(tokens):
        for n in range(min(max_words, len(tokens) - i), 0, -1):
            key = " ".join(tokens[i:i + n])
            if key in names:
                found.append(key)
                i += n
                break
        else:
            i += 1
    return found


@functools.lru_cache(maxsize=1)
def _uk_names() -> tuple[frozenset[str], int]:
    names = frozenset(normalize_text(n) for n in _UK_NAMES)
    return names, max(len(n.split()) for n in names)


@functools.lru_cache(maxsize=1)
def _europe_names() -> tuple[frozenset[str], int]:
    names = frozenset(normalize_text(n) for n in _EUROPE_NAMES)
    return names, max(len(n.split()) for n in names)


def belgian_places(location: str) -> list[tuple[str, str]]:
    """The Belgian places a location names, as (canonical, region); [] when none.

    A name that is also a French place ("Mons") only counts next to a Belgian marker that
    is not one ("Mons, Belgique"); `("belgique", "")` stands for the country alone."""
    normalized = normalize_text(location or "")
    if not normalized:
        return []
    table, max_words = _belgian_table()
    names = _find(normalized, table, max_words)
    if not names:
        return []
    french, _ = _places()
    sure = [n for n in names if french.get(n) is None]  # not a French town (or foreign)
    if not sure:
        return []
    return list(dict.fromkeys(table[n] for n in names))


def names_uk(location: str) -> bool:
    normalized = normalize_text(location or "")
    names, max_words = _uk_names()
    return bool(_find(normalized, names, max_words))


def names_europe(location: str) -> bool:
    normalized = normalize_text(location or "")
    names, max_words = _europe_names()
    found = _find(normalized, names, max_words)
    if found == ["eu"] and normalized == "eu":
        return False  # Eu (76): a French town, not the Union
    return bool(found)


@functools.lru_cache(maxsize=4096)
def country_of(location: str) -> str | None:
    """FR / BE / UK / EUROPE / OTHER, or None when the location says nothing usable."""
    if not normalize_text(location or ""):
        return None
    if _us_style(location):
        return OTHER
    if names_europe(location):
        return EUROPE
    if names_uk(location):
        return UK
    if belgian_places(location):
        return BE
    french = french_location(location)
    if french is True:
        return FR
    if french is False:
        return OTHER
    return None


def resolve_belgian_target(name: str) -> tuple[str, str] | None:
    """A configured Belgian target ("Gent", "Wallonie", "Belgique") → (canonical, region),
    None when it is no Belgian place this module knows."""
    table, _ = _belgian_table()
    return table.get(normalize_text(name or ""))


def belgium_accepts(location: str, targets: tuple[str, ...]) -> bool:
    """Is this Belgian location one of the targeted places?

    `targets` are canonical keys (`resolve_belgian_target`): the country (`belgique`) takes
    every Belgian location, a region takes its cities, a city itself. A location naming the
    country alone ("Belgium") is kept whatever the targets: it cannot say where it is, and
    an unreadable place never rejects (the restricted French scope does the same)."""
    if not targets:
        return False
    wanted = set(targets)
    if BELGIUM in wanted:
        return True
    places = belgian_places(location)
    if not places:
        return False
    if all(canonical == BELGIUM for canonical, _region in places):
        return True
    return any(canonical in wanted or (region and region in wanted)
               for canonical, region in places)


# The run summary's markets (ADR 0032): where each fetched offer is, by its location.
UK_EU, UNKNOWN = "UK_EU", "UNKNOWN"
MARKETS = (FR, BE, UK_EU, OTHER, UNKNOWN)


def market_key(location: str) -> str:
    """FR, BE, UK_EU (the UK or Europe-wide, remote or not), OTHER (abroad elsewhere) or
    UNKNOWN (no country can be read: "Remote", an empty place)."""
    country = country_of(location or "")
    if country in (UK, EUROPE):
        return UK_EU
    return country or UNKNOWN


__all__ = [
    "BE", "BELGIUM", "EUROPE", "FR", "MARKETS", "OTHER", "UK", "UK_EU", "UNKNOWN",
    "belgian_places", "belgium_accepts", "country_of", "market_key", "names_europe",
    "names_uk", "resolve_belgian_target",
]
