# Rapport M0 — Audit

Date : 2026-12-09 · branche `chore/audit-m0-m2` · base `main` 8197366.

## Fait

- Lecture de `CLAUDE.md`, `docs/PROGRESS.md`, `PRODUCT.md`, `README.md`, des ADR 0016 à 0030
  utiles et de `docs/design/DESIGN.md`. Tous les documents cités existent.
- Audit ciblé de cinq zones : collecte, éligibilité et score, Worker et IA, dashboard, tests et
  docs. Chaque défaut retenu a été reproduit sur des données fabriquées.
- Livrable : `docs/audit/AUDIT.md` (résumé, top 10, autres défauts, top 5 des améliorations,
  périmètre M1 et M2).

## Fichiers modifiés

- `docs/audit/AUDIT.md` (nouveau)
- `docs/audit/M0_REPORT.md` (nouveau)

Aucun fichier de code, de configuration ou de test.

## Tests

État de référence, avant toute modification :

- `ruff check .` : propre.
- `pytest -q -n auto -m "not browser and not worker"` : **2 échecs, 1 965 réussis, 3 ignorés**.
  Les deux échecs sont le défaut D1 (dates fixes vieillies), présents sur `main`.
- `pytest -q -n auto -m "browser or worker"` : **101 réussis**.

## Limites

- Aucune donnée de production lue : les volumes cités (93 et 19 rejets fragiles) viennent du
  rapport du 2026-11-20, pas d'une nouvelle mesure.
- Aucun appel réseau : trois points restent des hypothèses (schéma JSON de l'inbox, limites
  d'exécution du Worker, CPU réel dans le Worker). Ils sont listés comme tels dans l'audit.
- Environnement : Linux, Python 3.12, Playwright 1.63 (le Chromium préinstallé ; `pip install
  .[dev]` résout 1.65, dont le navigateur n'est pas disponible ici).
