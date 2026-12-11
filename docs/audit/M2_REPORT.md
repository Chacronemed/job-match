# Rapport M2 — Suivi de la santé des sources

Date : 2026-12-09 · branche `chore/audit-m0-m2` · décision : `docs/adr/0031-source-health.md`.

## Fait

**Un statut par source et par board, à chaque collecte.** OK, Dégradé, Bloqué, Limité,
Indisponible, Sauté, Inconnu. Avec, pour chacun : offres récupérées, nouvelles, éligibles,
requêtes en échec, dernière lecture, dernier succès.

**Rien de parallèle : tout part de l'existant.**

- Le calcul (`pipelines/health.py`, pur) lit ce que le run compte déjà : `by_source`, les
  statistiques de requêtes des adaptateurs, les verdicts de la garde anti-panne (ADR 0027),
  les statuts Workday.
- Le résultat est rangé dans le résumé de run existant (`runs.summary_json`, clé `health`).
  Pas de nouvelle table, pas de migration.
- « Dernière lecture » et « dernier succès » ne sont pas stockés : ils sont relus sur les 30
  dernières collectes. Les runs déjà en base sont relus avec leurs compteurs ; là où ils ne
  permettent pas de trancher, le statut est « Inconnu », jamais deviné.

**Règles de statut d'une source** (la première qui s'applique) :

| Statut | Quand |
|---|---|
| Bloqué | accès refusé (401/403) et aucune offre |
| Indisponible | panne vue par la garde, collecte en échec avant la première offre, ou tous les boards lus en échec |
| Limité | quota atteint (429 après les réessais) ; pour un board Workday, plafond d'appels |
| Dégradé | des boards en échec ou lus en partie, une collecte arrêtée en route, des requêtes en échec |
| Sauté | pas lue volontairement : board Workday hors de son jour, source non lancée |
| OK | a répondu ; une réponse vide sans échec est une réponse |

**Quatre défauts de l'audit corrigés au passage** (ils faussaient le statut) :

- E1 : un board ATS en échec (503, 404, réponse illisible) est « Indisponible » avec sa cause,
  et plus un board à 0 offre.
- E2 : une requête France Travail refusée dès la première page (400) compte comme requête en
  échec, plus comme une recherche vide réussie.
- E3 : un jeton France Travail refusé compte comme requête en échec, comme l'ADR 0027 le dit.
- E4 : le pied de la barre latérale lit la dernière collecte (pas un retraitement) et dit
  quand une source est indisponible.

**Dans le dashboard :**

- Exécutions, bloc « Santé des sources » : une ligne par source (statut, cause, dernière
  lecture, dernier succès, compteurs). Les boards à regarder restent visibles ; les autres
  sont repliés avec leur décompte.
- Bandeau rouge sur toutes les vues, seulement si une source importante n'a pas répondu à la
  dernière collecte : France Travail, ou toutes les pages carrière lues. Un board en panne
  parmi soixante ne déclenche rien : c'est une ligne dans Exécutions.
- Résumé du job GitHub : « Santé des sources », une ligne par source, les boards en panne nommés.

**Correctif de mise en page découvert en testant :** sur téléphone, un bandeau au-dessus du Tri
poussait les boutons Écarter / Garder sous la barre d'onglets (vrai aussi pour le bandeau de
suivi existant). La colonne du Tri prend maintenant la hauteur du bandeau sur la carte.

## Fichiers modifiés

Code :
- `src/job_match/pipelines/health.py` (nouveau)
- `src/job_match/adapters/jobs/base.py` (`HealthStatus`)
- `src/job_match/adapters/jobs/ats.py` (`board_health`)
- `src/job_match/adapters/jobs/france_travail.py` (E2, E3, `health_note`)
- `src/job_match/pipelines/jobs.py`, `src/job_match/domain/models.py`,
  `src/job_match/persistence/repositories.py` (clé `health` du résumé)
- `src/job_match/dashboard/data.py`, `assets/index.template.html`, `assets/runs.js`,
  `assets/dashboard.js`, `assets/app.css`
- `src/job_match/ops/summary.py`

Tests :
- `tests/unit/pipelines/test_health.py` (nouveau, 19 tests)
- `tests/unit/browser/test_source_health.py` (nouveau, 7 tests)
- `tests/unit/pipelines/test_jobs.py`, `tests/unit/adapters/test_ats.py`,
  `tests/unit/adapters/test_workday_calls.py`, `tests/unit/adapters/test_france_travail.py`,
  `tests/unit/dashboard/test_data.py`, `tests/unit/dashboard/test_render.py`,
  `tests/unit/test_ops.py`

Docs : `docs/adr/0031-source-health.md` (nouveau), `docs/PROGRESS.md`, ce rapport.

## Tests

- `ruff check .` : propre.
- `pytest -q -n auto -m "not browser and not worker"` : **2 026 réussis, 3 ignorés**.
- `pytest -q -n auto -m "browser or worker"` : **111 réussis**.
- Tout sur données fabriquées, aucun appel réseau.
- Dashboard vérifié dans Chromium à 1440 px et 390 px (Tri et Exécutions, bandeau affiché,
  quinze boards de statuts variés) : pas de débordement horizontal, aucune erreur console,
  boutons du Tri au-dessus de la barre d'onglets.
- Les tests E2 et E3 échouent sans leur correctif (vérifié).

## Limites

- **Avant le premier Daily run avec ce code**, le bloc s'appuie sur les anciens runs : les
  sources ont un statut fiable, les boards non Workday à 0 offre sont « Inconnu » (l'ancien
  stockage ne distinguait pas vide et en échec). Les compteurs « nouvelles » et « requêtes en
  échec » n'apparaissent qu'à partir de ce run.
- **Fenêtre de 30 collectes.** Un dernier succès plus ancien s'affiche « aucun sur les 30
  dernières collectes ».
- **Un board en échec ne monte pas le compteur d'erreurs du run** (choix : un board mort en
  404 rendrait chaque run orange). Il est visible dans le bloc et dans le résumé GitHub.
- **« Source importante » est une constante** (`IMPORTANT_SOURCES` : France Travail et les
  pages carrière). À passer en configuration si une troisième source devient vitale.
- **« Limité » pour France Travail** repose sur un 429 après réessais : jamais observé en
  réel dans cette session, couvert par un test sur réponse fabriquée.
- **« Nouvelles »** compte les offres vues pour la première fois, rejetées comprises.
- **Taille** : environ 7 Ko de plus par run stocké avec soixante boards.
- Pas d'alerte e-mail nouvelle : les alertes existantes (source muette 3 jours, panne du
  jour) sont inchangées.

## Propositions laissées de côté

- E7 de l'audit : la garde par board ne voit jamais un board Workday lu tous les 7 jours.
  Le statut le montre désormais, la garde n'a pas été modifiée.
- Une alerte quand un board reste « Indisponible » N jours de suite (le dernier succès le
  permet maintenant).
