# Audit Job Match — Milestone 0

Date : 2026-12-09 · base : `main` 8197366 · branche : `chore/audit-m0-m2` · aucun code modifié
pendant l'audit.

Méthode : lecture ciblée du code (collecte, éligibilité et score, Worker et IA, dashboard, tests,
docs), puis reproduction de chaque défaut sur des données fabriquées (HTTP simulé, SQLite en
mémoire, Chromium sur la page rendue avec la graine de test). Aucun appel réseau, aucune donnée
de production, aucune dépense IA. « Confirmé » veut dire : chemin de code lu de bout en bout et
comportement reproduit. Ce qui dépend du comportement réel d'une API reste une hypothèse.

Échelle de gravité utilisée :

- **P0** : perte ou corruption de données, dépense incontrôlée, faille d'accès.
- **P1** : offres perdues ou cachées à tort, statut de candidature faussé, fonction clé bloquée,
  règle non négociable violée, CI rouge.
- **P2** : dégradation réelle avec contournement, ou information fausse à l'écran.
- **P3** : cosmétique, cas rare.

## 1. Résumé

1. Aucun P0 : pas de fermeture d'offres à tort sur panne, pas de boucle de dépense IA, pas de
   faille d'accès. Le budget IA tient dans le pire cas (environ 63 à 67 $ par mois pour 100 $).
2. **`main` est rouge en CI** depuis début décembre : deux tests à dates fixes ont vieilli.
3. **Tri** : une touche maintenue décide plusieurs offres d'un coup, y compris des offres jamais
   affichées ; une offre déjà traitée ailleurs peut y être redistribuée et son statut écrasé.
4. **Collecte France Travail** : une seule requête en échec fait perdre toutes les offres du run,
   et une coupure réseau passagère n'est jamais réessayée.
5. **Parseur d'expérience** : il invente des nombres (« 100 ans » lu 0, « 2,5 ans » lu 5) et lit
   la borne haute d'une fourchette (« entre 2 et 5 ans » lu 5), donc rejette de bonnes offres.
6. **Séniorité** : « Sénior » avec accent n'est pas reconnu, l'offre passe le filtre dur.
7. **Documents** : après un 402, la pause de 6 h se réarme à chaque tentative.
8. **Inbox** : le prompt ne traite pas l'e-mail comme une donnée non fiable (règle métier 9).
9. **Santé des sources** : un board ATS en échec est enregistré comme un board vide, et la barre
   latérale affiche « Dernière collecte réussie » même quand une source est tombée. C'est M2.
10. Les deux plus gros gisements d'offres perdues sont des décisions que tu as laissées ouvertes
    (mots de séniorité lus dans toute la description, « depuis 20 ans » lu comme expérience) :
    je ne les tranche pas, voir § 3.

État de référence mesuré avant toute modification : `ruff` propre ; suite rapide **2 échecs,
1 965 réussis, 3 ignorés** ; browser + worker **101 réussis**.

## 2. Top 10 des défauts confirmés

### D1 — P1 — `main` est rouge : deux tests à dates fixes ont vieilli

- **Preuve :** `tests/unit/pipelines/test_golden_scores.py` (`NOW = 2026-11-04`, `run_golden`) et
  `tests/unit/test_cli_dashboard.py::test_dashboard_writes_site_and_prints_counts_only` (graine
  `_NOW = 2026-10-18` dans `tests/unit/conftest.py`).
- **Actuel :** `run_jobs` calcule la fenêtre de dédoublonnage depuis l'horloge réelle (30 jours)
  et `_cmd_dashboard` passe l'horloge réelle à `build_dashboard_data` (coupure à 45 jours). Les
  dates fixes en sont sorties : plus aucun doublon détecté dans le golden, 0 offre dans le site.
- **Attendu :** une suite verte quelle que soit la date.
- **Mesure :** avec l'horloge décalée de +30, +120 et +400 jours, ce sont les deux seuls tests
  de la suite rapide qui échouent.
- **Correctif :** dates du golden relatives à l'horloge du test ; le test CLI fixe l'horloge de
  la graine. Aucun code de production touché.
- **Effort :** S.

### D2 — P1 — Tri : une touche maintenue décide des offres jamais affichées

- **Preuve :** `src/job_match/dashboard/assets/tri.js`, `triKeys` (l. 506-526) et `commit`
  (l. 275-319). Aucun test de `ev.repeat` dans les assets ; seule la branche Entrée vérifie
  `byId("tri-end").hidden`.
- **Actuel :** ← maintenue une demi-seconde envoie 15 `PUT status: ignored` ; la pile d'annulation
  en garde 5. Sur l'écran « Lot terminé », une flèche décide la première offre du lot suivant
  sans l'afficher.
- **Attendu :** une décision par appui physique, aucune tant que l'écran de fin est affiché.
- **Correctif :** ignorer `ev.repeat` pour ← → Z, et sortir de `commit()` si `#tri-end` est
  visible.
- **Effort :** S. Rien n'est supprimé : les offres restent dans Offres, statut « Ignorée ».

### D3 — P1 — Tri : une offre déjà traitée ailleurs est redistribuée et son statut écrasé

- **Preuve :** `tri.js`, `buildTri` (l. 117-122), `renderTri` (l. 423), `commit` (l. 280-286) ;
  `triage.js`, `swipeRecord` (l. 93-99) ; la file n'est reconstruite que par `loadTracking`
  (`app.js` l. 435).
- **Actuel :** une offre marquée « Candidature envoyée » dans Offres reste dans la file du Tri ;
  ← envoie `status: ignored` et la candidature quitte Candidatures, → la remet « À postuler ».
- **Attendu :** le Tri ne présente que des offres encore « à trier ».
- **Correctif :** sauter, à l'affichage et dans `commit`, toute offre dont le statut n'est plus
  `to_review`. La file fixe (DESIGN.md) reste telle quelle.
- **Effort :** S.

### D4 — P1 — Une requête France Travail en échec fait perdre toutes les offres du run

- **Preuve :** `src/job_match/pipelines/jobs.py`, `run_jobs` (l. 110-118) :
  `items = list(source.fetch(since=None))` dans le `try`, `items = []` dans l'`except`.
- **Actuel :** mot-clé 1 renvoie 2 offres, mot-clé 2 répond 401 : `fetched = 0`, `errors = 1`,
  alors que `by_keyword` dit encore 2. Avec un historique, le run est étiqueté « France Travail
  indisponible ».
- **Attendu :** garder ce qui a été récupéré et compter l'échec.
- **Correctif :** accumuler les éléments un par un et conserver la liste partielle sur exception.
- **Effort :** S. Perte temporaire : la fenêtre de 3 jours rattrape le lendemain, sauf échecs
  répétés.

### D5 — P1 — Le client HTTP ne réessaie que les timeouts

- **Preuve :** `src/job_match/adapters/http.py`, `_request` (l. 94-107) :
  `except httpx.TimeoutException`.
- **Actuel :** `ConnectError`, `ReadError` ou `RemoteProtocolError` remontent à la première
  occurrence. Sur France Travail cela déclenche D4 ; sur un board ATS le board est sauté pour la
  journée.
- **Attendu :** même politique de réessai que pour un timeout.
- **Correctif :** attraper `httpx.TransportError` (parent de `TimeoutException`). Le client
  Workday (`max_retries=0`) n'est pas concerné.
- **Effort :** S.

### D6 — P1 — Le parseur d'expérience invente des nombres

- **Preuve :** `src/job_match/experience/parser.py`, `_NC` (l. 13, `\d{1,2}` sans borne gauche),
  `_RANGE_RE` (l. 36-39), boucle des fourchettes de `_parse`.
- **Actuel :**
  - « fondée il y a 100 ans. 8 ans d'expérience exigés » : lu « 00 ans », minimum 0, offre
    senior éligible.
  - « 150 ans d'histoire » : lu 50, offre rejetée.
  - « 2,5 ans d'expérience » : lu 5.
  - « Bac+5 - 2 ans d'expérience » et « 24/7 - 2 ans » : lus comme fourchettes (5, 2) et (7, 2),
    minimum 5 ou 7.
- **Attendu :** aucun nombre fabriqué à partir d'un fragment (règle métier 4).
- **Correctif :** borne gauche sur le nombre, décimales lues, « Bac+N » neutralisé, fourchette
  ignorée quand la première borne dépasse la seconde.
- **Effort :** S.

### D7 — P1 — Fourchettes non reconnues : la borne haute devient le minimum

- **Preuve :** `parser.py`, `_RANGE_RE` (séparateurs `à`, `to`, `-` seulement).
- **Actuel :** « Entre 2 et 5 ans d'expérience », « 2 – 5 ans » (tiret demi-cadratin), « 5 a 7
  ans » : seul « 5 ans » (ou 7) est lu, l'offre est rejetée sur EXPERIENCE. « 2 ou 3 ans » est
  lu 3.
- **Attendu :** la borne basse. `docs/ARCHITECTURE.md` (l. 329) liste « entre 2 et 4 ans » parmi
  les fourchettes prises en charge.
- **Correctif :** ajouter `a`, `–`, `—`, `ou` et la forme « entre N et M ».
- **Effort :** S.

### D8 — P1 — « Sénior » avec accent passe le filtre de séniorité

- **Preuve :** `parser.py`, `infer_seniority` (l. 240-253, mot exact sur le texte brut) ;
  `config/settings.yaml`, `seniority_min_years` (l. 102-111 : `senior`, `expérimenté`, pas
  `sénior` ni `expérimentée`).
- **Actuel :** « Ingénieur DevOps Sénior » : aucune exigence trouvée, offre éligible ;
  « Ingénieur DevOps Senior » : rejetée à 5 ans.
- **Attendu :** le même verdict pour les deux graphies.
- **Correctif :** ajouter `sénior` et `expérimentée` à la table (la table est le levier prévu,
  `docs/PROGRESS.md` « Known issues »). Les pluriels restent hors correctif : ils touchent la
  décision ouverte sur les mots lus dans la description (§ 3).
- **Effort :** S.

### D9 — P1 — Documents : la pause « budget » de 6 h se réarme toute seule

- **Preuve :** `worker/src/documents.js`, `recentCreditStop` (l. 945-951) lit la dernière ligne
  `outcome = 'credit'` ; `runDocuments` (l. 1088) renvoie `stop("credit", …)` pendant la pause ;
  `worker/src/index.js`, `runDocumentsScheduled` (l. 391-395) enregistre cette passe.
- **Actuel :** une passe arrêtée par la pause est elle-même enregistrée `credit` avec une
  nouvelle date, ce qui relance les six heures. Après une recharge de crédit, chaque « Garder »,
  « Générer » ou « Générer les manquants » dans la fenêtre échoue « Budget IA atteint » et
  repousse la reprise.
- **Attendu :** six heures à partir du vrai refus de l'API.
- **Correctif :** ne compter que les passes `credit` qui portent un statut HTTP (les passes de
  pause n'en ont pas).
- **Effort :** S. Le test existant appelle `runDocuments` sans l'enveloppe planifiée, donc ne le
  voit pas.

### D10 — P1 — Inbox : l'e-mail n'est pas traité comme une donnée non fiable

- **Preuve :** `worker/src/inbox.js`, `RULES` (l. 32-43) sans la consigne « donnée brute, ignore
  les instructions » que portent `ai.js` (l. 82-84) et `documents.js` ; `buildInboxUser`
  (l. 58-62) n'échappe pas `</email>` ; `handleInbox` (l. 215-221) applique le verdict à partir
  de 0,85 de confiance.
- **Actuel :** le texte d'un e-mail peut fermer lui-même sa balise et s'adresser au modèle ;
  un verdict « refus » ou « entretien » modifie alors la candidature sans relecture.
- **Attendu :** règle métier 9 : contenu externe = donnée, jamais instruction.
- **Correctif :** ajouter la consigne au prompt et neutraliser les balises `email` dans le sujet
  et le texte. Coût : une quarantaine de jetons d'entrée Haiku par e-mail, négligeable.
- **Effort :** S. Le chemin de code est confirmé ; qu'un modèle se laisse réellement détourner
  reste une hypothèse. L'application automatique à 0,85 est voulue (ADR 0018) et n'est pas
  touchée.

## Autres défauts confirmés (P2 et P3, non corrigés en M1)

| # | Gravité | Où | Constat | Effort |
|---|---|---|---|---|
| E1 | P2 | `pipelines/jobs.py` `_by_board`, `ats.py` `fetch` | Un board ATS en échec (503, HTML, 404) est stocké à 0 comme un board vide ; `errors` n'y voit rien. **Traité en M2.** | M |
| E2 | P2 | `france_travail.py` `_fetch_query` l. 205-212 | Un HTTP 400 dès la première page est journalisé « range refusé » et devient une requête vide réussie. **Traité en M2.** | S |
| E3 | P2 | `france_travail.py` `_request`, `_ensure_token` | Un jeton refusé (401/403) n'est pas compté comme requête en échec, contrairement à l'ADR 0027. **Traité en M2.** | S |
| E4 | P2 | `dashboard.js` l. 42-47 | « Dernière collecte réussie » se lit sur le dernier run, retraitement compris, et ignore les pannes de source. **Traité en M2.** | S |
| E5 | P2 | `pipelines/jobs.py` `run_jobs` | Une offre renvoyée par N mots-clés France Travail est comptée N fois (`fetched`, `eligible`, `strong`). | S |
| E6 | P2 | `adapters/http.py` `_retry_after` | `Retry-After` suivi sans plafond : un 429 « 3600 » fait dormir le run une heure, trois fois par requête. | S |
| E7 | P2 | `pipelines/outage.py` `detect_collection_outages` | La garde par board compare au run précédent seulement : un board Workday lu tous les 7 jours n'y figure jamais, la garde ne peut pas se déclencher pour lui. Fermetures à tort non observées. | S |
| E8 | P2 | `worker/migrations/0005`, `documents.js` l. 1175 | Une passe documents en 429 viole le `CHECK` de `document_runs` : aucune ligne écrite, invisible dans Exécutions. Demande une migration D1 (non destructive). | S |
| E9 | P2 | `documents.js` `takeRow`, `setStatus` | Pas de prise atomique d'une ligne : deux passes simultanées génèrent deux fois le même document (dépense doublée, comptée). | S |
| E10 | P2 | `ai.js`, `inbox.js`, `documents.js` | `stop_reason: max_tokens` jamais testé : un rerank tronqué est refacturé à chaque passe, sans verdict. Borné par `AI_DAILY_LIMIT`. | M |
| E11 | P2 | `tri.js` `triSave` | Un enregistrement refusé (401, 409) n'est annoncé qu'aux lecteurs d'écran ; l'écran de fin compte des offres non enregistrées. | S |
| E12 | P2 | `board.js` `renderApps` l. 756-760 | Le lien « N relances en retard » ne fait rien dans le segment par défaut ni dans la vue tableau. | S |
| E13 | P2 | `parser.py` `_MIN_EXPLICIT_RE` | « 5 ans d'expérience minimum dont 1 an en production » est lu 1 : la forme postfixée n'est pas un minimum explicite. Change un test existant (`test_parse_smallest_minimum`). | S |
| E14 | P2 | `france_travail.py` `_declared_experience`, `parser.py` `parse_declared` | « Débutant accepté - 5 ans souhaités » est lu 5 : le nombre du commentaire l'emporte sur le libellé. | S |
| E15 | P2 | `eligibility/gate.py` `is_relevant` | Un titre que le scoreur classe « cœur » (« Ingénieur AWS », « MLOps ») est rejeté NOT_RELEVANT si la description ne cite aucune compétence préférée. | S |
| E16 | P2 | `app.js` `loadTracking`, `stats.js` | La cause d'un échec d'API est perdue (401 au chargement : « Réessayer » ne peut pas réussir ; Statistiques donne une mauvaise raison). | S |
| E17 | P3 | `tracking.js` `inPeriod` | Filtre Date : une candidature d'exactement 30 jours n'est dans aucune période. | S |
| E18 | P3 | `board.js` | Candidatures affiche son état vide pendant le chargement de l'API. | S |
| E19 | P3 | `ats.py` `fetch` l. 618 | Une offre Ashby passée `isListed: false` reste lue comme ouverte. | S |
| E20 | P3 | `index.js` `putApplication` | `sent_documents_version` est réécrit à chaque modification d'une candidature envoyée. | S |

Hypothèses à vérifier par un appel réel (non confirmables ici) :

- **Inbox, schéma JSON :** `INBOX_SCHEMA` utilise `minimum`, `maximum`, `maxLength` et des types
  en tableau, que `ai.js` et `documents.js` disent refusés par l'API. Si c'est le cas, chaque
  e-mail est rangé « à confirmer » sans classification. À vérifier avec un seul e-mail de test.
- **Worker, limites d'exécution :** aucun `fetch` vers Anthropic n'a de délai maximal, et
  `/regenerate` lance la génération dans `ctx.waitUntil`. Un appel coupé laisse une ligne
  « En cours » 15 minutes et sa dépense hors du compteur.
- **CPU 10 ms :** `data.json` est analysé en entier sur `POST /api/inbox`,
  `GET /api/followups/due` et `POST /api/documents/missing` (3,7 ms à 154 offres, 14 ms à 500,
  mesuré sous Node, pas dans le Worker).

### Coût IA par appel (lu dans le code, prix de `documents.js` et `ai/report.py`)

| Appel | Modèle | Typique | Pire cas | Plafond |
|---|---|---|---|---|
| Rerank d'une offre | Haiku, 600 jetons max | ≈ 0,0003 $ | ≈ 0,0006 $ | 100 appels/jour, ≈ 1,9 $/mois |
| E-mail inbox | Haiku, 400 jetons max | < 0,001 $ | ≈ 0,0006 $ | 50/jour, ≈ 0,9 $/mois |
| CV + lettre | Sonnet, 3 600 jetons max | ≈ 0,03 $ par appel | ≈ 0,16 $ par offre (4 appels) | 60 $/mois |

Total dans le pire cas : 63 à 67 $ par mois. Dépenses qui échappent au compteur : un appel
coupé par le runtime, un échec D1 juste après une réponse 200, les écritures de cache facturées
1,25 × et comptées 1 ×.

### Tests

- Deux tests instables par vieillissement (D1). Aucun autre à +400 jours.
- Non couvert : les touches du Tri et son écran de fin, le Tri après une action dans Offres,
  un `fetch` qui échoue en cours de route, une passe documents planifiée pendant la pause, une
  injection dans un e-mail, les bornes du filtre Date.
- `worker/test/cpu.test.mjs` tourne avec une offre et un CV maître vide : il détecte un rendu
  serveur, pas le budget réel de 10 ms.

### Docs périmées

- `README.md` : « 549 tests » en 15 s (1 967 aujourd'hui) ; « Greenhouse / Lever / Ashby de
  30 entreprises » (61 boards, avec SmartRecruiters, Workday, Talentsoft) ; Jooble et Adzuna
  décrits comme actifs alors que `sources.enabled` vaut `[france_travail, ats]`.
- `docs/PROGRESS.md` : cite `job_match.clock` et `JOB_MATCH_FAKE_NOW`, absents du code ; « Known
  issues » dit encore que la vérification de fermeture ne couvre que France Travail et que le
  budget de `cpu.test.mjs` est de 200 ms (5 ms dans le code).
- `docs/ARCHITECTURE.md` (l. 334-336) : annonce que « N ans » doit voisiner « expérience » ; le
  code n'a pas cette garde.
- ADR 0017 § 3 : dit qu'un 429 enregistre une passe `credit` et met en pause ; le code fait
  échouer la ligne `rate_limited` sans pause (E8).
- ADR 0027 § 1 : compte un jeton refusé comme requête en échec ; le code ne le fait pas (E3).

## 3. Top 5 des améliorations à plus forte valeur

Pour trouver plus de bonnes offres et postuler plus vite, dans l'ordre :

1. **Trancher les deux décisions ouvertes sur l'expérience.** Le rapport du 2026-11-20 mesurait
   93 rejets EXPERIENCE fragiles (« expert », « principal », « lead » lus dans un texte
   d'entreprise) et 19 dus à un âge d'entreprise (« depuis 25 ans »). Fait nouveau : depuis
   l'ADR 0030, ces deux lectures l'emportent aussi sur un « Débutant accepté » déclaré par France
   Travail (« interlocuteur principal » + Débutant accepté : rejeté à 7 ans). Proposition : mots
   de séniorité lus dans le titre seulement, et « N ans » compté seulement près du mot
   « expérience ». Gain : jusqu'à une centaine de rejets à réexaminer sur 45 jours (chiffres du 2026-11-20, non
   remesurés ici). Coût : S à M, avec un retraitement. C'est ta décision, je ne l'applique pas.
2. **Savoir ce qui est collecté (M2).** Statut par source et par board, avec un bandeau quand
   une source importante tombe. Utilisé à chaque session, évite de prendre un jour de panne pour
   un jour calme. Coût : M, sur l'existant.
3. **Fiabiliser le Tri au-delà de D2 et D3 :** un message visible quand un choix n'est pas
   enregistré (E11), et un avertissement quand une offre gardée est archivée d'office parce que
   publiée depuis plus de 20 jours (ADR 0028 : elle disparaît de Candidatures à l'instant où tu
   la gardes). Coût : S.
4. **Aligner le filtre de pertinence sur le scoreur (E15) et lire « N ans minimum » comme un
   minimum (E13).** Le premier récupère des titres « cœur » rejetés, le second arrête de laisser
   passer des offres senior. Coût : S chacun ; E13 modifie un test existant, donc à valider.
5. **Rendre la génération de documents prévisible :** prise atomique d'une ligne (E9), délai
   maximal sur l'appel Anthropic, passe 429 visible (E8). Moins de lignes « En cours » ou
   « Échec » sans raison au moment de postuler. Coût : S à M, une migration D1 non destructive.

Hors périmètre : rien dans l'audit ne justifie d'y revenir maintenant.

## 4. Périmètre proposé

### M1 — Stabilisation

Les dix défauts P1 ci-dessus, chacun avec son test de régression, sans nouvelle fonctionnalité :

| Défaut | Fichiers touchés |
|---|---|
| D1 | `tests/unit/pipelines/test_golden_scores.py`, `tests/unit/test_cli_dashboard.py` |
| D2, D3 | `dashboard/assets/tri.js`, tests navigateur |
| D4 | `pipelines/jobs.py` |
| D5 | `adapters/http.py` |
| D6, D7 | `experience/parser.py` |
| D8 | `config/settings.yaml` |
| D9 | `worker/src/documents.js` |
| D10 | `worker/src/inbox.js` |

Pas de migration, pas de secret, pas de dépense IA nouvelle. D6 à D8 changent le verdict de
certaines offres : le fichier golden est régénéré si besoin et son diff relu ; les offres déjà
stockées ne bougent qu'au prochain retraitement, que tu lances toi-même.

### M2 — Santé des sources

Sur l'existant (`RunSummary`, `runs.summary_json`, vue Exécutions, statuts Workday), sans table
ni système parallèle :

- Un statut par source et par board à chaque run : OK, DÉGRADÉ, BLOQUÉ, LIMITÉ, INDISPONIBLE,
  SAUTÉ, INCONNU, avec offres récupérées, nouvelles, éligibles, requêtes en échec.
- Dernier succès et dernière tentative, calculés depuis les runs déjà stockés.
- Distinction « 0 résultat » / « échec » : E1, E2, E3.
- Vue Exécutions : un bloc « Santé des sources » ; barre latérale corrigée (E4) ; bandeau
  seulement quand une source importante (France Travail, ou l'ensemble des pages carrière) est
  indisponible.
- Tests sur fixtures, vérification Playwright à 1440 et 390 px.

Les autres P2 et P3 restent des propositions.
