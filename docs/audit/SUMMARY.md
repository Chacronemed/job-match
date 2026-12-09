# Synthèse — audit et stabilisation M0 → M2

Date : 2026-12-09 · branche `chore/audit-m0-m2` (un commit par milestone, plus cette synthèse) · base
`main` 8197366. Mode autonome : aucune action en production, aucun secret, aucune donnée de
prod lue, aucun appel IA, aucun déploiement, aucun workflow lancé à la main.

## Ce qui a été fait

| Milestone | Résultat | Détail |
|---|---|---|
| M0 Audit | 10 défauts P1 confirmés (D1 à D10), 20 défauts P2/P3 (E1 à E20), 5 améliorations classées, coûts IA estimés, docs périmées listées | `AUDIT.md`, `M0_REPORT.md` |
| M1 Stabilisation | Les 10 P1 corrigés, un test de régression chacun | `M1_REPORT.md` |
| M2 Santé des sources | Statut, dernière lecture, dernier succès, récupérées / nouvelles / éligibles / échecs par source et par board ; bloc dans Exécutions ; bandeau seulement si une source importante tombe ; E1 à E4 corrigés | `M2_REPORT.md`, `docs/adr/0031-source-health.md` |

Tests, avant → après :

- suite rapide : 2 échecs + 1 965 réussis → **2 026 réussis** (3 ignorés) ;
- suite navigateur + Worker : 101 → **111 réussis** ;
- `ruff check .` propre.

Ce que tu gagnes concrètement :

- **Plus d'offres gardées.** Une requête France Travail qui échoue en cours de run ne fait
  plus perdre les offres déjà reçues ; une connexion coupée est réessayée.
- **Moins de bruit et moins de rejets à tort.** Le parseur d'expérience n'invente plus de
  nombre (« 3/5 ans », « 150 ans d'histoire »), lit les fourchettes par leur borne basse, et
  « Sénior » avec accent est bien filtré.
- **Un Tri fiable.** Une touche maintenue ne décide plus des offres jamais affichées ; une
  offre déjà traitée ailleurs n'est plus redistribuée ni écrasée.
- **IA sous contrôle.** La pause budget des documents dure bien 6 h ; un e-mail entrant est
  traité comme une donnée, pas comme une consigne.
- **Tu vois quand une source ne répond plus**, laquelle, depuis quand, et pourquoi.

## Ce qui reste

Propositions, non faites (hors périmètre M1/M2 ou décision produit) :

1. **Les deux règles d'expérience qui rejettent le plus** : mots de séniorité lus dans toute
   la description, « N ans » nu lu comme expérience ; les deux passent devant « Débutant
   accepté ». C'est l'amélioration n° 1 de l'audit et une décision à toi.
2. **E5 à E20** (P2/P3) : double comptage des offres France Travail vues par plusieurs
   mots-clés, `Retry-After` sans plafond, garde par board aveugle aux boards Workday
   hebdomadaires, passe documents en 429 invisible (demande une migration D1 non
   destructive), prise non atomique d'une ligne de document, `max_tokens` jamais testé,
   échec d'enregistrement du Tri dit seulement aux lecteurs d'écran, etc. Détail et effort
   dans `AUDIT.md`.
3. **Docs périmées** : README (nombre de tests, 30 entreprises au lieu de 61 boards,
   Jooble/Adzuna présentés comme actifs), ARCHITECTURE, ADR 0017 § 3, quelques lignes de
   PROGRESS. Listées dans l'audit, non corrigées.
4. **Trois hypothèses non vérifiées** faute d'appel réel : mots-clés du schéma JSON de
   l'inbox, limites d'exécution du Worker, temps CPU réel dans le Worker.

Aucun `BLOCKED.md` : aucune étape n'a demandé d'action en prod, de secret, de dépense IA, de
suppression de données, de migration D1 ou de décision produit non tranchée.

## À vérifier avant de fusionner

1. **CI de la PR.** La CI est rouge sur le premier commit de la branche (l'audit seul) : ce
   sont les deux tests vieillis de `main` (D1), corrigés au commit suivant. Vérifie que les
   deux jobs (`fast`, `browser-worker`) sont verts sur le dernier commit. Pousser la branche
   a déclenché `ci.yml` (il tourne à chaque push) ; rien d'autre n'a été lancé.
2. **Relis les trois changements de comportement visibles :**
   - Tri : l'offre déjà traitée ailleurs est sautée (compteur « Offre 2 sur 5 » cohérent) ;
   - parseur : « 3/5 ans » et « 150 ans d'histoire » donnent « non mentionné » ;
   - `config/settings.yaml` : `sénior: 5`, `expérimentée: 3` ajoutés. Change les valeurs si
     elles ne te conviennent pas.
3. **Bandeau.** Il s'affiche si France Travail, ou toutes les pages carrière lues, sont
   « Indisponible » ou « Bloqué » à la dernière collecte. Si tu veux une autre liste de
   sources importantes : `IMPORTANT_SOURCES` dans `src/job_match/pipelines/health.py`.
4. **Invite de l'inbox passée en version 2** (`INBOX_PROMPT_VERSION`) : environ 40 jetons
   d'entrée Haiku de plus par e-mail, soit moins de 0,0001 $ par e-mail. Pas de nouvel appel.

## Après la fusion (toi)

1. **Lance le Daily run** : il déploie le Worker (D9, D10) et le site (Tri, santé des
   sources). Aucune migration D1 dans cette branche.
2. **Regarde Exécutions → « Santé des sources »** après ce run : à partir de lui, les boards
   ont un vrai statut et les compteurs « nouvelles » / « requêtes en échec » apparaissent.
   Avant, les boards à 0 offre des anciens runs sont « Inconnu ».
3. **`job-match reprocess`** pour appliquer les correctifs du parseur (D6 à D8) aux offres
   déjà stockées. Attendu : quelques offres « sénior » rejetées en plus, quelques rejets sur
   faux nombres en moins. Les offres gardées ou candidatées ne sont jamais modifiées.
4. **Un vrai e-mail dans l'inbox** pour confirmer que la classification répond toujours avec
   la version 2 de l'invite (hypothèse sur le schéma JSON, voir l'audit).

## Environnement de la session

Linux, Python 3.12, Playwright 1.63 (le Chromium préinstallé ; `pip install .[dev]` résout
1.65, non disponible ici). Rien de cela n'est dans le dépôt : `pyproject.toml` est inchangé.
