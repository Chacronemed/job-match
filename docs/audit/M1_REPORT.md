# Rapport M1 — Stabilisation

Date : 2026-12-09 · branche `chore/audit-m0-m2`.

## Fait

Les dix défauts P1 confirmés par l'audit (D1 à D10), chacun avec un test de régression qui
échoue sans le correctif. Aucune nouvelle fonction, aucun P2/P3.

| Défaut | Correctif | Test de régression |
|---|---|---|
| D1 suite rouge sur `main` | Tests seulement : `test_golden_scores` prend l'horloge réelle (la fenêtre de dédoublonnage de 30 jours part de maintenant), `test_cli_dashboard` construit les données à la date de la graine. | Les deux tests eux-mêmes ; vérifiés avec l'horloge décalée de +400 jours. |
| D2 Tri, touche maintenue | `tri.js` `triKeys` ignore la répétition clavier pour ←, → et Z ; `commit()` ne décide rien quand l'écran de fin de lot est affiché. | `test_tri_guards.py` : touche maintenue = 1 envoi ; écran de fin = 0 envoi jusqu'à « Lot suivant ». |
| D3 Tri, offre traitée ailleurs | `tri.js` saute toute offre dont le statut n'est plus « à trier » (rendu, carte du dessous, décision). | `test_tri_guards.py` : offre passée « envoyée » dans Offres, jamais redistribuée ni écrasée. |
| D4 run France Travail perdu | `pipelines/jobs.py` `run_jobs` garde les offres déjà reçues quand la source échoue en cours de route ; l'erreur reste comptée. | `test_a_source_failing_halfway_keeps_what_it_already_returned`. |
| D5 réessais HTTP | `adapters/http.py` `get_with_retry` réessaie toute `httpx.TransportError` (connexion coupée, DNS), même attente que pour un timeout. | `test_fetch_retries_a_dropped_connection_like_a_timeout`, `test_fetch_gives_up_on_a_connection_that_stays_down`. |
| D6 nombres inventés | `experience/parser.py` : un nombre collé à `/`, `.` ou `,` d'un autre nombre n'est pas une durée (« 3/5 ans », « 150 ans ») ; « Bac+5/3 ans » lit 3 ; virgule décimale (« 2,5 ans »). | `tests/unit/experience/test_parser_numbers.py`. |
| D7 fourchettes | « 3 ou 4 ans », « entre 3 et 5 ans » : la borne basse est le minimum. | idem. |
| D8 « Sénior » | `config/settings.yaml` : `sénior: 5` et `expérimentée: 3` dans `seniority_min_years`. | idem (sur le vrai fichier de réglages). |
| D9 pause budget | `worker/src/documents.js` `recentCreditStop` ne lit que les refus réels de l'API (`http_status` renseigné) : une passe arrêtée par la pause ne la prolonge plus. | `documents.test.mjs` « a pass the pause stops does not restart the six hours ». |
| D10 e-mail = donnée | `worker/src/inbox.js` : la règle dit que le contenu entre `<email>` et `</email>` est une donnée, le texte ne peut plus fermer sa balise (`<` neutralisé devant `email`). `INBOX_PROMPT_VERSION = "2"`. | `inbox.test.mjs` « the email is data… ». |

## Fichiers modifiés

Code :
- `src/job_match/pipelines/jobs.py`
- `src/job_match/adapters/http.py`
- `src/job_match/experience/parser.py`
- `src/job_match/dashboard/assets/tri.js`
- `worker/src/documents.js`
- `worker/src/inbox.js`
- `config/settings.yaml`

Tests :
- `tests/unit/conftest.py` (les tests n'attendent plus le délai de réessai HTTP)
- `tests/unit/pipelines/test_golden_scores.py`, `tests/unit/test_cli_dashboard.py`
- `tests/unit/pipelines/test_jobs.py`
- `tests/unit/adapters/test_france_travail.py`, `tests/unit/adapters/test_france_travail_check.py`
- `tests/unit/experience/test_parser_numbers.py` (nouveau)
- `tests/unit/browser/test_tri_guards.py` (nouveau)
- `worker/test/documents.test.mjs`, `worker/test/inbox.test.mjs`

Docs : `docs/PROGRESS.md`, `docs/audit/M1_REPORT.md`.

## Tests

- `ruff check .` : propre.
- `pytest -q -n auto -m "not browser and not worker"` : **1 997 réussis, 3 ignorés**
  (référence M0 : 2 échecs, 1 965 réussis). La suite passe de 35 s à 11 s.
- `pytest -q -n auto -m "browser or worker"` : **104 réussis** (référence : 101).
- Tri vérifié dans Chromium à 1440 px et 390 px sur des offres fabriquées : l'offre déjà
  envoyée est sautée, le compteur suit (« Offre 2 sur 5 »), pas de débordement horizontal.
- Chaque test de régression a été lancé sans son correctif : il échoue.

Le hash CSP de `tri.js` est recalculé au rendu (`render.py`) : rien à mettre à jour à la main.

## Limites

- **Offres déjà stockées inchangées.** D6, D7 et D8 ne s'appliquent qu'aux nouvelles offres ;
  les anciennes bougent au prochain `job-match reprocess`, que tu lances toi-même. Sens
  attendu : quelques offres « sénior » rejetées en plus, quelques rejets sur faux nombres en
  moins. Pas mesuré : aucune donnée de prod lue.
- **D4.** Après un échec en cours de run, les mots-clés France Travail suivants ne sont pas
  interrogés : on garde ce qui est arrivé avant, avec une erreur comptée.
- **D5.** Un hôte mort coûte jusqu'à environ 7 s de réessais par requête (boards ATS,
  `companies detect`, flux RSS).
- **D6.** « 3/5 ans » et « 150 ans d'histoire » donnent maintenant « non mentionné », pas un
  nombre. Les pluriels (« seniors », « confirmés ») ne sont toujours pas des mots de séniorité.
- **D10.** Environ 40 jetons d'entrée Haiku de plus par e-mail : négligeable (moins de
  0,0001 $ par e-mail). Pas de nouvel appel IA.
- **D9, D10, D2, D3** arrivent en production au prochain Daily run (déploiement du Worker et
  du site), pas avant.

## Propositions laissées de côté

- E5 à E20 de l'audit (P2/P3) : non traités. E1 à E4 sont dans M2.
- Les deux règles d'expérience qui rejettent le plus (mots de séniorité lus dans toute la
  description, « N ans » nu lu comme expérience) : décision produit, voir l'audit.
- Docs périmées (README, ARCHITECTURE, ADR 0017 et 0027) : listées dans l'audit, non corrigées.
