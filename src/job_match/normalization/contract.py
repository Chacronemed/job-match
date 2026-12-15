"""Contract type from free text (FR + EN + NL).

France Travail ships a clean code (`typeContrat`), so its adapter maps that directly.
Jooble and Adzuna ship free text, or nothing at all, which is why this lives here rather
than in one adapter: the mapping is shared, the field names are not.

Anything unrecognised is `UNKNOWN`, never a guess. "Full-time" ("temps plein", "voltijds")
is working time, not a contract type, and deliberately does not map to CDI: a fixed-term or
a contractor job is full-time too. UNKNOWN never fails the contract filter, so a
"Permanent, full-time" offer is CDI and a "Full-time" one passes as not stated.

Belgian and British offers (ADR 0032) name the same contracts in Dutch and English: « vast
contract » / « contract van onbepaalde duur » is CDI, « contract van bepaalde duur » a CDD,
« zelfstandige » or an IR35 / day-rate mention a contractor (FREELANCE, rejected by the
contract filter like any freelance offer).
"""
import re

from job_match.domain.models import ContractType
from job_match.normalization.text import normalize_text

# Order matters: the first match wins, so the specific forms come before the generic
# ones ("contrat a duree determinee" before "contrat").
_PATTERNS: tuple[tuple[ContractType, tuple[str, ...]], ...] = (
    (ContractType.ALTERNANCE, ("alternance", "apprentissage", "apprenticeship",
                               "contrat de professionnalisation", "alternant", "duaal leren")),
    (ContractType.STAGE, ("stage", "stagiaire", "internship", "intern", "stagiair")),
    (ContractType.INTERIM, ("interim", "temporary", "mission d interim", "vacataire",
                            "uitzendwerk", "uitzendkracht", "uitzendcontract")),
    (ContractType.FREELANCE, ("freelance", "independant", "auto entrepreneur",
                              "portage salarial", "contractor", "self employed",
                              "zelfstandige", "freelancer", "outside ir35", "inside ir35",
                              "ir35", "day rate", "daily rate")),
    (ContractType.CDD, ("cdd", "contrat a duree determinee", "fixed term", "fixed-term",
                        "contract van bepaalde duur", "bepaalde duur", "tijdelijk contract")),
    (ContractType.CDI, ("cdi", "contrat a duree indeterminee", "permanent",
                        "contract van onbepaalde duur", "onbepaalde duur", "vast contract",
                        "vaste aanstelling", "vast dienstverband", "vaste betrekking",
                        "contrat fixe")),
)


def parse_contract_type(*texts: str | None) -> ContractType:
    """First contract type named in the given texts, most reliable field first.

    Call it with the source's own contract field before the description, so an explicit
    field wins over a word that happens to appear in the body text.
    """
    for text in texts:
        if not text:
            continue
        normalized = normalize_text(text)
        for contract, terms in _PATTERNS:
            for term in terms:
                if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized):
                    return contract
    return ContractType.UNKNOWN
