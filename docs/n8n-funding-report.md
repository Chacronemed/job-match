# Rapport des levées de fonds : CLI, bouton Leads, envoi n8n du lundi (optionnel)

Un seul calcul, en Python (`src/job_match/funding/report.py`), à partir de la base locale et de
`config/companies.yaml` + `config/ats_boards.yaml`. Aucun appel réseau, rien d'inventé :
montant, tour et investisseurs n'apparaissent que si l'article contient la phrase qui les dit,
sinon « non communiqué ». Une levée n'est jamais une offre.

## 1. En local : `job-match funding-report`

```powershell
.venv\Scripts\job-match funding-report
```

```powershell
.venv\Scripts\job-match funding-report --since 90d --format html
```

- `--since` : `30d` (par défaut `funding.report.since_days`) ou une date `YYYY-MM-DD`.
- `--format` : `md` (par défaut) ou `html` (page autonome, sans script).
- Sortie : `data/reports/funding-report-<date>.<ext>` (gitignoré), ou `--out CHEMIN`.

Contenu : résumé (levées — une entreprise compte une fois —, montant total vérifié par devise,
répartition par tour, secteur, mois), top `funding.report.top` des leads dans l'ordre du digest
(recrutement d'abord, puis pre-seed → série B, puis le plus récent ; les filtres
`funding.lead_filters` s'appliquent), et « À contacter ».

Signal de recrutement d'un lead :

| Statut | Condition |
|---|---|
| recrute DevOps | une offre ouverte de l'entreprise, collectée dans `jobs.max_age_days`, a un titre `title_relevance.core` |
| recrute tech | sinon une offre a un titre `near` ou `relevance.dev_titles`, ou la phrase de recrutement de l'article contient un mot de `funding.report.tech_hiring_terms` |
| aucun signal | sinon (une page carrière ou un ATS connu est affiché mais n'est pas un signal) |

## 2. Dashboard, vue Leads : « Télécharger le rapport »

Le bouton construit le Markdown dans le navigateur (`assets/leadsreport.js`) à partir des leads
de `data.json`, déjà enrichis à la génération du dashboard (signal, page carrière, ATS, rang du
digest, filtre). Aucune requête, rien dans le Worker ; le fichier est enregistré depuis un Blob,
la CSP ne change pas. Il couvre tous les leads affichés (pas seulement les 30 derniers jours).

## 3. Optionnel, non activé : `GET /api/funding/report` pour n8n

`job-match dashboard` écrit aussi `site/funding-report.md` (fenêtre `since_days`). La route le
renvoie tel quel en `text/markdown` : aucun calcul dans le Worker (limite CPU 10 ms). Elle est
**désactivée** : tant que la variable `FUNDING_REPORT_ROUTE` ne vaut pas `on`, elle répond 404
et le jeton de service n8n reçoit 403.

Pour la brancher :

1. **Worker** : dans `wrangler.jsonc` (racine du dépôt), ajouter
   `"FUNDING_REPORT_ROUTE": "on"` sous `vars` (une option, pas un secret), puis redéployer
   comme d'habitude (`npx wrangler deploy`).
2. **Cloudflare Access** : rien de nouveau. Le jeton de service d'ADR 0018 (secret Worker
   `ACCESS_SERVICE_CN`, politique *Service Auth* sur l'application du dashboard) suffit ; le
   Worker l'autorise sur cette route dès qu'elle est activée.
3. **n8n**, un flux de trois nœuds :
   - *Schedule Trigger* : chaque lundi, 8 h (cron `0 8 * * 1`, fuseau Europe/Paris).
   - *HTTP Request* : `GET https://<domaine du dashboard>/api/funding/report`, en-têtes
     `CF-Access-Client-Id` et `CF-Access-Client-Secret` depuis l'identifiant n8n existant,
     réponse en texte.
   - *Send Email* (ou Gmail) : sujet « Levées de fonds — semaine du {{ $now.toFormat('yyyy-MM-dd') }} »,
     corps = la réponse (Markdown lisible tel quel, ou converti avec le nœud *Markdown → HTML*).
4. **Vérifier** : un `GET` avec le jeton doit répondre 200 ; sans la variable, 404 ; avec le
   jeton sur une autre route, 403. Le rapport a l'âge du dernier build du dashboard (le run
   quotidien) : le lundi matin, il date du dimanche soir au plus tard.

Pour la couper : retirer la variable et redéployer. Le fichier `funding-report.md` reste
derrière Access, comme `data.json`, qui contient déjà les mêmes leads.
