"""Shared term matching for skills (scorer + relevance gate) and title keywords."""
import re
from collections.abc import Iterable
from functools import lru_cache

from job_match.normalization.text import normalize_text


def skill_forms(name: str, aliases: dict[str, list[str]]) -> list[str]:
    """Canonical skill name plus its aliases, lowercased."""
    canonical = name.lower()
    return [canonical] + [a.lower() for a in aliases.get(canonical, [])]


def canonical_skill(
    name: str, aliases: dict[str, list[str]], allowed: set[str] | frozenset[str]
) -> str | None:
    """The canonical name behind `name` (itself or an alias), when it is one of `allowed`.

    `allowed` is the vocabulary, the alias keys and the profile's skills, lowercased. None
    when the name resolves to nothing known: the caller decides whether that is an error.
    """
    key = " ".join(name.lower().split())
    if not key:
        return None
    if key in allowed:
        return key
    for canonical, forms in aliases.items():
        if key in (f.lower() for f in forms) and canonical.lower() in allowed:
            return canonical.lower()
    return None


Spans = tuple[tuple[int, int], ...]


@lru_cache(maxsize=8)
def _compound_res(compounds: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    """One pattern per compound tool name: its words joined by spaces, hyphens or
    underscores ("Azure DevOps", "azure-devops"), whole-term like `find_term`."""
    patterns = []
    for name in compounds:
        words = [re.escape(w) for w in re.split(r"[\s\-_]+", name.strip().lower()) if w]
        if len(words) > 1:
            patterns.append(
                re.compile(r"(?<!\w)" + r"[\s\-_]+".join(words) + r"(?!\w)", re.IGNORECASE)
            )
    return tuple(patterns)


def compound_spans(text: str, compounds: Iterable[str]) -> Spans:
    """Where the compound tool names (`settings.compound_tools`) occur in `text`.

    "Azure DevOps" is one tool: computed once per text, then given to `find_term` /
    `find_skill` so "azure" and "devops" never match inside it.
    """
    return tuple(
        m.span() for pattern in _compound_res(tuple(compounds)) for m in pattern.finditer(text)
    )


def _inside(span: tuple[int, int], within: Spans) -> bool:
    """`span` is a strict part of a compound occurrence (the whole occurrence is not)."""
    start, end = span
    return any(lo <= start and end <= hi and (end - start) < (hi - lo) for lo, hi in within)


def find_term(text: str, term: str, within: Spans = ()) -> re.Match[str] | None:
    """Whole-term, case-insensitive match: `ci/cd` works, `java` never matches `javascript`.

    `within`: the text's compound spans; an occurrence that is only a part of one is skipped
    ("devops" in "Azure DevOps"), the next occurrence may still match."""
    pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
    if not within:
        return re.search(pattern, text, re.IGNORECASE)
    for m in re.finditer(pattern, text, re.IGNORECASE):
        if not _inside(m.span(), within):
            return m
    return None


def contains_term(text: str, term: str) -> bool:
    return find_term(text, term) is not None


def find_skill(
    text: str, name: str, aliases: dict[str, list[str]], within: Spans = ()
) -> re.Match[str] | None:
    """Earliest match of the skill or one of its aliases, None when absent. `within`: see
    `find_term`; a skill or an alias spelled like the compound itself still matches it."""
    found = [m for form in skill_forms(name, aliases) if (m := find_term(text, form, within))]
    return min(found, key=lambda m: m.start()) if found else None


def matches_skill(
    text: str, name: str, aliases: dict[str, list[str]], within: Spans = ()
) -> bool:
    return find_skill(text, name, aliases, within) is not None


SNIPPET_MAX = 160
# Sentence or bullet boundaries a snippet never crosses.
# A full stop only ends a sentence before a space, so "node.js" and "asp.net" stay whole.
_BOUNDARY_RE = re.compile(r"[.!?;](?=\s|$)|[\u2022\n\r]")


def sentences(text: str) -> list[str]:
    """`text` cut at the same boundaries as `snippet`, whitespace collapsed, empties dropped."""
    parts = _BOUNDARY_RE.split(text)
    return [" ".join(p.split()) for p in parts if p.strip()]


def snippet(text: str, start: int, end: int, max_len: int = SNIPPET_MAX) -> str:
    """The sentence around text[start:end], whitespace collapsed, at most `max_len` chars.

    A longer sentence is cut to a window centred on the match, with "…" on the cut sides.
    """
    left = max((m.end() for m in _BOUNDARY_RE.finditer(text, 0, start)), default=0)
    right_m = _BOUNDARY_RE.search(text, end)
    right = right_m.start() if right_m else len(text)
    if right - left > max_len:
        max_len -= 2  # room for the two ellipses
        half = max(0, (max_len - (end - start)) // 2)
        lo = max(left, start - half)
        hi = min(right, lo + max_len)
        lo = max(left, hi - max_len)
        out = text[lo:hi]
        prefix = "…" if lo > left else ""
        suffix = "…" if hi < right else ""
    else:
        out, prefix, suffix = text[left:right], "", ""
    # A bullet's own marker ("- ", "* ") is layout, not part of the sentence.
    body = " ".join(out.split()).lstrip("-*·–— ")
    return f"{prefix}{body}{suffix}" if body else ""


def title_term(title: str, terms: list[str]) -> str | None:
    """First term present in the title as a whole word, accent- and case-insensitive.

    Whole-word, unlike `title_keyword`: ".net" normalizes to "net" and must not match
    "network", and "dev" must not match "devops". Use this when a false positive costs
    more than a miss.
    """
    folded = normalize_text(title)
    for term in terms:
        t = normalize_text(term)
        if t and contains_term(folded, t):
            return term
    return None


def title_keyword(title: str, keywords: list[str]) -> str | None:
    """First keyword found at the start of a word in the title, accent- and case-insensitive.

    Prefix match on purpose: "infra" matches "Infrastructure", "système" matches "Systèmes".
    """
    folded = f" {normalize_text(title)} "
    for kw in keywords:
        k = normalize_text(kw)
        if k and re.search(r"(?<!\w)" + re.escape(k), folded):
            return kw
    return None
