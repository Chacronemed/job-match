import re
from dataclasses import replace

from job_match.domain.models import ExperienceRequirement, ExperienceStatus
from job_match.normalization.numbers import WORD_NUMBERS as _WORD_NUMS
from job_match.normalization.skills import snippet

SENTENCE_MAX = 240

# Non-capturing alternation of written numbers
_W = "(?:" + "|".join(_WORD_NUMS) + ")"
# A number of years in digits: one or two digits, an optional decimal ("2,5", "1.5"), and
# never a piece of something else. Without the guards "100 ans" read as "00 ans" (a minimum
# of 0 that hid the real requirement), "150 ans" as 50, "2,5 ans" as 5 and the "7" of "24/7"
# as years. The second lookbehind is "a digit then . , or /", so a number right after a
# full stop ("recherché.5 ans") still counts.
_D = r"(?<!\d)(?<!\d[.,/])\d{1,2}(?:[.,]\d)?(?!\d)"
# Capturing group: such a number OR a written number with word boundaries
_NC = r"(" + _D + r"|\b" + _W + r"\b)"

# Strips company-founding year context ("fondée en 2018", "founded in 2010")
_FALSE_POSITIVE_RE = re.compile(
    r"(?:fond[eé]e?|cr[eé][eé]e?|[eé]tabli(?:e)?|founded|established)\s+(?:en\s+|in\s+)?\d{4}",
    re.IGNORECASE,
)

# A degree level is not a number of years: "Bac+5 - 2 ans d'expérience" asks for 2, and used
# to read as the range "5 - 2 ans". The digits go, the word stays.
_DEGREE_RE = re.compile(r"\bbac\s*\+\s*\d(?:/\d)?", re.IGNORECASE)

# Ambiguous phrases — checked only when no numeric match is found. Dutch too (ADR 0032):
# « eerste ervaring », « ruime ervaring » say experience matters and give no number.
_AMBIGUOUS_RE = re.compile(
    r"\b(?:premi[eè]re?\s+exp[eé]rience|premier\s+emploi|d[eé]butant"
    r"|junior|entry[\s-]level"
    r"|solid\s+experience|significant\s+experience"
    r"|proven\s+experience|extensive\s+experience"
    r"|eerste\s+(?:werk)?ervaring|ruime\s+(?:werk)?ervaring|relevante\s+(?:werk)?ervaring"
    r"|aantoonbare\s+(?:werk)?ervaring|grondige\s+ervaring)\b",
    re.IGNORECASE,
)

# Unit after the number. The trailing \b keeps "Un anglais" from reading as "un an".
# "années" only counts after a qualifier (au moins, range, jusqu'à) or, in the plain
# form, before "d'expérience": "deux années consécutives" is not a requirement.
# Dutch "jaar" / "jaren" and the English "yrs" (ADR 0032: Belgian and British offers).
_UNIT = r"(?:ans?|ann[ée]es?|years?|yrs?|jaar|jaren)\b"

# Range: "2 à 5 ans", "2-5 years", "2 to 5 years", and the spellings postings really use:
# an unaccented "a", an en or em dash, "2 ou 3 ans", "entre 2 et 5 ans". Unread, each of
# these left only its upper bound to the plain pattern: "entre 2 et 5 ans" asked for 5.
_RANGE_RE = re.compile(
    r"(?:" + _NC + r"\s*(?:à|a|to|ou|or|tot|-|–|—)\s*" + _NC
    + r"|\b(?:entre|between|tussen)\s+" + _NC + r"\s+(?:et|and|en)\s+" + _NC + r")\s*" + _UNIT,
    re.IGNORECASE,
)

# Explicit minimum: "au moins 3 ans", "at least 3 years", "minimum 3 years", "a minimum of
# 3 years", "minimaal 3 jaar", "minstens 3 jaar", "ten minste 3 jaar"
_MIN_EXPLICIT_RE = re.compile(
    r"(?:au\s+moins|minimum(?:\s+of)?|au\s+minimum|at\s+least|minimaal|minstens"
    r"|ten\s+minste)\s+" + _NC + r"\s*" + _UNIT,
    re.IGNORECASE,
)

# Plus notation: "3+ ans", "3+ years"
_MIN_PLUS_RE = re.compile(r"(" + _D + r")\s*\+\s*" + _UNIT, re.IGNORECASE)

# Plain: "3 ans d'expérience", "3 years of experience", "deux ans d'expérience",
# "3 jaar ervaring", "3 jaren werkervaring"
# NOTE: numbers at positions claimed by other patterns are skipped in parse()
_PLAIN_RE = re.compile(
    _NC + r"\s+(?:(?:ans?|years?|yrs?|jaar|jaren)\b"
    r"(?:\s+(?:d[''']?expérience|of\s+experience|expérience|experience|(?:werk)?ervaring))?"
    r"|ann[ée]es?\s+d[''']?\s*expérience)",
    re.IGNORECASE,
)

# Maximum: "jusqu'à 2 ans", "up to 2 years", "moins de 2 ans", "less than 2 years",
# "minder dan 2 jaar", "maximaal 2 jaar"
_MAX_RE = re.compile(
    r"(?:jusqu[''']à|up\s+to|moins\s+de|less\s+than|minder\s+dan|maximaal)\s+"
    + _NC + r"\s*" + _UNIT,
    re.IGNORECASE,
)

# "hors stage", "hors alternance", "hors stage et alternance": internships and work-study
# years do not count. Stored as a flag, never changes eligibility on its own.
_EXCLUDES_APPRENTICESHIP_RE = re.compile(
    r"\bhors\s+(?:stages?(?:\s*(?:et|ni|/|,)\s*(?:d['’]\s*)?alternances?)?|alternances?)\b",
    re.IGNORECASE,
)


# A source's own experience field (`Job.declared_experience`). France Travail words it
# "8 An(s)", "6 Mois", "Expérience exigée de 3 An(s)", "Débutant accepté", sometimes followed
# by a free comment.
_DECLARED_YEARS_RE = re.compile(
    r"(\d{1,2})\s*an(?:n[ée]e)?(?:\(s\)|s)?(?!\w)", re.IGNORECASE
)
_DECLARED_MONTHS_RE = re.compile(r"(\d{1,3})\s*mois\b", re.IGNORECASE)
_DECLARED_BEGINNER_RE = re.compile(
    r"\bd[eé]butante?s?(?:\(e\))?\s+accept[eé]", re.IGNORECASE
)


def parse_declared(declared: str | None) -> ExperienceRequirement | None:
    """What a source's structured experience field asks for, None when it is empty.

    Years ("8 An(s)") or months ("6 Mois" = 0.5 year) give the minimum; "Débutant accepté"
    is a minimum of 0; anything else ("Expérience exigée", no number) is UNKNOWN: the field
    says experience matters and gives no number, and none is invented.
    """
    line = " ".join((declared or "").split())
    if not line:
        return None
    years: float | None = None
    if m := _DECLARED_YEARS_RE.search(line):
        years = float(m.group(1))
    elif m := _DECLARED_MONTHS_RE.search(line):
        years = round(int(m.group(1)) / 12, 2)
    elif (worded := _parse(line)).min_years is not None:  # "deux ans minimum" in a comment
        years = worded.min_years
    elif _DECLARED_BEGINNER_RE.search(line):
        years = 0.0
    sentence = line if len(line) <= SENTENCE_MAX else line[: SENTENCE_MAX - 1] + "…"
    if years is None:
        return ExperienceRequirement(
            status=ExperienceStatus.UNKNOWN, evidence=sentence, sentence=sentence, declared=True
        )
    return ExperienceRequirement(
        status=ExperienceStatus.ELIGIBLE, min_years=years, evidence=sentence,
        sentence=sentence, declared=True,
    )


def parse_offer(description: str, declared: str | None = None) -> ExperienceRequirement:
    """The offer's requirement: the source's own experience field first, then the text.

    A declared number of years or months wins over whatever the description says. "Débutant
    accepté" is the field's default on many forms, so it only stands when the description
    gives no number of its own ("Débutant accepté" above "5 ans minimum" is 5 years). A
    declared field with no number leaves the text's reading, or UNKNOWN when the text says
    nothing either.
    """
    from_text = parse(description)
    stated = parse_declared(declared)
    if stated is None:
        return from_text
    if stated.min_years is None:
        if from_text.status is ExperienceStatus.NOT_MENTIONED:
            return replace(stated, excludes_apprenticeship=from_text.excludes_apprenticeship)
        return from_text
    if stated.min_years > 0 or from_text.min_years is None:
        return replace(stated, excludes_apprenticeship=from_text.excludes_apprenticeship)
    return from_text


def parse(text: str) -> ExperienceRequirement:
    req = _parse(text)
    if text and _EXCLUDES_APPRENTICESHIP_RE.search(text):
        req = replace(req, excludes_apprenticeship=True)
    if req.evidence:
        req = replace(req, sentence=sentence_of(text, req.evidence))
    return req


def sentence_of(text: str, phrase: str) -> str | None:
    """The sentence of `text` holding `phrase` (first occurrence, case-insensitive)."""
    m = re.search(re.escape(phrase), text, re.IGNORECASE)
    return snippet(text, m.start(), m.end(), SENTENCE_MAX) if m else None


def _parse(text: str) -> ExperienceRequirement:
    if not text:
        return ExperienceRequirement(status=ExperienceStatus.NOT_MENTIONED)

    clean = _DEGREE_RE.sub("bac", _FALSE_POSITIVE_RE.sub("", text))

    # (min_years, max_years, evidence)
    candidates: list[tuple[float | None, float | None, str]] = []
    # Positions of number groups already claimed by a specific pattern;
    # prevents _PLAIN_RE from double-capturing numbers inside max phrases.
    claimed: set[int] = set()

    for m in _RANGE_RE.finditer(clean):
        # groups 1-2: "N <sep> M"; groups 3-4: "entre N et M"
        first, second = (1, 2) if m.group(1) is not None else (3, 4)
        lo = _to_num(m.group(first))
        hi = _to_num(m.group(second))
        # "5 - 2 ans" is not a range (a list item, a level, then a requirement): left
        # unclaimed, so the plain pattern reads its "2 ans".
        if lo is not None and hi is not None and lo <= hi:
            candidates.append((lo, hi, m.group(0)))
            claimed.add(m.start(first))
            claimed.add(m.start(second))

    # Explicit minimums ("minimum 5 ans", "au moins 3 ans", "5+ years"), kept apart so
    # one can override a smaller plain mention below.
    explicit: list[tuple[float, str]] = []

    for m in _MIN_EXPLICIT_RE.finditer(clean):
        val = _to_num(m.group(1))
        if val is not None:
            candidates.append((val, None, m.group(0)))
            explicit.append((val, m.group(0)))
            claimed.add(m.start(1))

    for m in _MIN_PLUS_RE.finditer(clean):
        val = _to_num(m.group(1))
        if val is not None:
            candidates.append((val, None, m.group(0)))
            explicit.append((val, m.group(0)))
            claimed.add(m.start(1))

    for m in _MAX_RE.finditer(clean):
        val = _to_num(m.group(1))
        if val is not None:
            candidates.append((None, val, m.group(0)))
            claimed.add(m.start(1))

    for m in _PLAIN_RE.finditer(clean):
        if m.start(1) in claimed:
            continue
        val = _to_num(m.group(1))
        if val is not None:
            candidates.append((val, None, m.group(0)))

    if not candidates:
        am = _AMBIGUOUS_RE.search(clean)
        if am:
            return ExperienceRequirement(status=ExperienceStatus.UNKNOWN, evidence=am.group(0))
        return ExperienceRequirement(status=ExperienceStatus.NOT_MENTIONED)

    # Smallest-minimum rule: pick the candidate with the lowest min_years, unless an
    # explicit minimum asks for more; then the stated minimum wins.
    with_min = [(mn, mx, ev) for mn, mx, ev in candidates if mn is not None]
    if with_min:
        mn, mx, ev = min(with_min, key=lambda t: t[0])
        if explicit:
            top, top_ev = max(explicit, key=lambda t: t[0])
            if top > mn:
                mn, mx, ev = top, None, top_ev
        return ExperienceRequirement(
            status=ExperienceStatus.ELIGIBLE, min_years=mn, max_years=mx, evidence=ev
        )

    # Only max-only candidates
    _, mx, ev = min(
        ((mn, mx, ev) for mn, mx, ev in candidates if mx is not None),
        key=lambda t: t[1],  # type: ignore[arg-type]
    )
    return ExperienceRequirement(
        status=ExperienceStatus.ELIGIBLE, min_years=None, max_years=mx, evidence=ev
    )


def infer_seniority_min(title: str, description: str, seniority_map: dict[str, int]) -> int | None:
    """Return highest min_years implied by seniority keywords in title or description.

    Returns None when no keyword matches or the map is empty.
    An explicit numeric requirement from the parser always wins over this value.
    """
    found = infer_seniority(title, description, seniority_map)
    return found[0] if found else None


def infer_seniority(
    title: str, description: str, seniority_map: dict[str, int]
) -> tuple[int, str] | None:
    """`infer_seniority_min` plus the sentence holding the winning keyword."""
    if not seniority_map:
        return None
    # The full stop keeps the title out of the description's first sentence.
    text = f"{title}. {description}"
    best: tuple[int, str] | None = None
    for keyword, min_years in seniority_map.items():
        m = re.search(r"\b" + re.escape(keyword) + r"\b", text, re.IGNORECASE)
        if m and (best is None or min_years > best[0]):
            best = (min_years, snippet(text, m.start(), m.end(), SENTENCE_MAX))
    return best


def probably_senior(
    requirement: ExperienceRequirement | None,
    title: str,
    description: str,
    salary_min: float | None,
    seniority_map: dict[str, int],
    threshold: float | None,
) -> bool:
    """The salary signal: no required years anywhere (declared field, text, seniority
    keyword; a declared "Débutant accepté" alone counts as none) and a minimum salary at or
    above `threshold`. A hint the scorer turns into a
    visible penalty, never a rejection: a salary is not a number of years."""
    if not threshold or salary_min is None or salary_min < threshold:
        return False
    if requirement is not None and requirement.min_years is not None:
        # A declared "Débutant accepté" is the form's default, not a number of years found.
        if not (requirement.declared and requirement.min_years == 0):
            return False
    return infer_seniority(title, description, seniority_map) is None


def _to_num(s: str) -> float | None:
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return _WORD_NUMS.get(s.lower())
