<!-- Careers URLs fixed on 2026-12-15 (branch fix/careers-urls), then
`job-match discover-ats --only …` on the fixed companies. -->

# Pages carrière corrigées : 61 sur 78

Le 2026-12-15, 78 `careers_url` de `config/companies.yaml` répondaient 404.

Comment chaque URL a été trouvée puis vérifiée :
- **Recherche** : chaque URL candidate vient d'un résultat de recherche web. Quand aucun résultat ne convenait, elle vient du lien carrière de la page d'accueil officielle, dont le domaine figure dans l'ancienne URL. Aucune URL n'a été construite d'après un modèle.
- **Page d'une seule offre** : elle n'est jamais gardée. Seul le lien qu'elle porte vers la liste des offres l'est, après vérification.
- **Vérification** : robots.txt est lu à chaque redirection, puis un seul GET, une requête toutes les 2 s, sans relance (218 requêtes). Une URL n'est gardée que si elle répond 200 et que sa page parle de recrutement (titre ou vocabulaire). C'est l'URL finale, après redirection, qui est écrite.
- **Relecture** : chaque page gardée a été relue d'après son titre, et deux ont été écartées.
- **Sans page valide** : une entreprise sans page valide garde son ancienne URL, avec un commentaire qui en donne la raison.

| Entreprise | Pays | Ancienne URL | Nouvelle URL | Code vérifié | Note |
|---|---|---|---|---|---|
| AG2R La Mondiale | FR | https://www.ag2rlamondiale.fr/carrieres | https://www.ag2rlamondiale.fr/recrutement | 200 |  |
| Akeneo | FR | https://jobs.lever.co/akeneo | https://careers.akeneo.com/jobs | 200 |  |
| Akkodis | FR | https://www.akkodis.com/fr-fr/carrieres | https://careers.adeccogroup.com/en/akkodis | 200 | portail carrières d'Adecco Group |
| Alter Solutions | FR | https://www.alter-solutions.com/fr/carrieres | https://careers.smartrecruiters.com/AlterSolutions | 200 | board SmartRecruiters titré « act digital » |
| Amundi | FR | https://about.amundi.com/careers | https://jobs.amundi.com/accueil.aspx?LCID=2057 | 200 |  |
| Atos / Eviden | FR | https://atos.net/fr/carrieres | https://eviden.com/en/careers | 200 | URL finale après redirection |
| Canal+ | FR | https://www.canalplusgroup.com/fr/carrieres | https://www.canalplusgroup.com/fr/join-us | 200 | lien carrière de la page d'accueil |
| Claranet France | FR | https://www.claranet.com/fr/carrieres | https://www.claranet.com/fr/claranet/rejoindre-claranet/ | 200 | lien carrière de la page d'accueil |
| CNP Assurances | FR | https://www.cnp.fr/le-groupe-cnp-assurances/carrieres | https://www.cnp.fr/le-groupe-cnp-assurances/candidats/espace-carrieres/tous-nos-metiers | 200 |  |
| Contentful France | FR | https://jobs.lever.co/contentful | https://job-boards.greenhouse.io/contentful | 200 | paramètre ?error=true retiré de l'URL vue |
| Davidson Consulting | FR | https://www.davidson.fr/carrieres | https://www.davidson.fr/nos-offres | 200 | lien carrière de la page d'accueil |
| Deezer | FR | https://jobs.lever.co/deezer | https://deezer.teamtailor.com/ | 200 |  |
| Doctrine | FR | https://www.doctrine.fr/carrieres | https://www.doctrine.fr/recrutement | 200 | URL finale après redirection |
| Edenred | FR | https://www.edenred.com/fr/carrieres | https://www.edenred.fr/rejoignez-nous | 200 |  |
| Elastic France | FR | https://jobs.lever.co/elastic | https://www.elastic.co/careers | 200 |  |
| Electra | FR | https://www.go-electra.com/fr/carrieres/ | https://careers.go-electra.com/en | 200 |  |
| Enedis | FR | https://www.enedis.fr/recrutement | https://www.enedis.fr/hub-carriere | 200 | URL finale après redirection |
| Generali France | FR | https://www.generali.fr/carrieres | https://www.generali.fr/institutionnel/nous-rejoindre/ | 200 |  |
| Geodis | FR | https://geodis.com/fr/carrieres | https://injob.geodis.com/offre-de-emploi/liste-toutes-offres.aspx?mode=layer | 200 |  |
| Getlink | FR | https://www.getlinkgroup.com/fr/carrieres/ | https://jobs.getlinkgroup.com/l/en/ | 200 |  |
| GitLab France | FR | https://jobs.ashbyhq.com/gitlab | https://about.gitlab.com/jobs/all-jobs/ | 200 | URL finale après redirection |
| Groupama | FR | https://www.groupama.com/fr/carrieres/ | https://www.groupama-gan-recrute.com/nos-offres/ | 200 | filtre ?sector=Commercial retiré de l'URL vue |
| Indy | FR | https://www.indy.fr/carrieres/ | https://jobs.indy.fr | 200 |  |
| Infotel | FR | https://infotel.com/carrieres/ | https://infotel.com/en/recruitment-process/ | 200 | page « processus de recrutement » ; l'offre trouvée répond 404 |
| Keolis | FR | https://www.keolis.com/fr/carrieres | https://www.keolis.com/p/carrieres | 200 | lien carrière de la page d'accueil |
| Kyriba | FR | https://jobs.lever.co/kyriba | https://www.kyriba.com/company/careers/ | 200 | URL finale après redirection |
| Legrand | FR | https://www.legrandgroup.com/fr/carrieres | https://www.legrand.com/fr/carrieres/rejoignez-nous/nos-offres-demploi | 200 | URL finale après redirection |
| M6 Group | FR | https://www.groupem6.fr/carrieres | https://recrutement.groupem6.fr/accueil.aspx?LCID=1036 | 200 | URL finale après redirection |
| Mangopay | FR | https://mangopay.com/careers | https://career.mangopay.com/ | 200 |  |
| Miro France | FR | https://jobs.lever.co/miro | https://miro.com/careers/ | 200 | URL finale après redirection |
| Mistral AI | FR | https://jobs.ashbyhq.com/mistral | https://mistral.ai/careers/ | 200 | URL finale après redirection |
| Neurones | FR | https://www.neurones.net/carrieres/ | https://www.neurones.net/fr/carrieres-temoignages-collaborateurs-collaboratrices-parcours | 200 | lien carrières de l'accueil : page témoignages |
| Nexthink France | FR | https://jobs.lever.co/nexthink | https://nexthink.com/en/company/careers | 200 | URL finale après redirection |
| Onepoint | FR | https://www.groupeonepoint.com/fr/carrieres/ | https://careers.smartrecruiters.com/onepoint | 200 |  |
| OpenClassrooms | FR | https://openclassrooms.com/fr/careers | https://jobs.openclassrooms.com/ | 200 |  |
| OVHcloud | FR | https://careers.ovhcloud.com/fr/jobs | https://us.ovhcloud.com/about/careers/ | 200 | page carrière du site US d'OVHcloud ; la page FR répond 404 |
| PayFit | FR | https://jobs.lever.co/payfit | https://careers.payfit.com/jobs | 200 |  |
| Platform.sh (Upsun) | FR | https://jobs.lever.co/platform | https://upsun.com/jobs/ | 200 | renommé Upsun |
| Smile | FR | https://www.smile.eu/fr/carrieres | https://jobs.smile.eu/en | 200 | lien « toutes les offres » d'une page de département |
| Snyk France | FR | https://jobs.lever.co/snyk | https://snyk.io/careers/ | 200 | URL finale après redirection |
| Soitec | FR | https://www.soitec.com/fr/carrieres | https://careers-soitec.icims.com/jobs/ | 200 |  |
| Spendesk | FR | https://jobs.lever.co/spendesk | https://career.spendesk.com/jobs | 200 |  |
| Squad | FR | https://www.squad.fr/carrieres/ | https://www.squadgroup.com/fr/emploi/ | 200 |  |
| Talend (Qlik) | FR | https://jobs.lever.co/talend | https://www.qlik.com/fr-fr/careers | 200 | offres passées chez Qlik |
| Teads | FR | https://jobs.lever.co/teads | https://www.teads.com/teads-careers/ | 200 | URL finale après redirection |
| TF1 | FR | https://www.groupe-tf1.fr/fr/carrieres | https://groupe-tf1.fr/fr/talents/nous-rejoindre | 200 | lien carrière de la page d'accueil |
| Vade (Hornetsecurity) | FR | https://jobs.lever.co/vade | https://www.hornetsecurity.com/en/career/ | 200 | offres passées chez Hornetsecurity |
| Verkor | FR | https://verkor.com/carrieres/ | https://verkor.com/en/discover-our-career/ | 200 |  |
| Viveris | FR | https://www.viveris.fr/carrieres/ | https://www.viveris.fr/nous-rejoindre/?keywords&eolia_search=Rechercher | 200 | lien « Nous rejoindre » de l'accueil, gardé tel quel |
| Younited | FR | https://www.younited.com/careers | https://younited.com/group/en/careers/ | 200 |  |
| Yousign | FR | https://yousign.com/fr-fr/carrieres | https://yousign.teamtailor.com/jobs | 200 | yousign.com/jobs renvoie vers Welcome to the Jungle ; board Teamtailor titré « Youtrust » |
| Argenta | BE | https://www.argenta.be/nl/jobs.html | https://www.argenta.be/nl/werken-bij-argenta.html | 200 | URL finale après redirection |
| Belfius | BE | https://www.belfius.be/about-us/en/careers | https://www.belfius.be/about-us/nl/werken-bij-belfius | 200 |  |
| Cegeka | BE | https://www.cegeka.com/en/be/careers | https://www.cegeka.com/en/be/jobs/all-jobs/page/1 | 200 |  |
| Inuits | BE | https://inuits.eu/jobs | https://inuits.eu/career/ | 200 | URL finale après redirection |
| Isabel Group | BE | https://www.isabelgroup.eu/careers | https://careers.isabel.eu/ | 200 | URL finale après redirection |
| KBC Group | BE | https://www.kbc.com/en/careers.html | https://www.kbc.be/jobs/en.html | 200 | paramètre zone=footer-3 retiré de l'URL vue |
| Lighthouse | BE | https://www.mylighthouse.com/careers | https://www.mylighthouse.com/company/careers | 200 |  |
| Materialise | BE | https://www.materialise.com/en/about/careers | https://www.materialise.com/en/careers | 200 | URL finale après redirection |
| Proximus | BE | https://www.proximus.com/careers | https://jobs.proximus.com/be/en/job-categories | 200 | proximus.be/jobs mène à une page 404 |
| Teamleader | BE | https://www.teamleader.eu/careers | https://careers.teamleader.eu/ | 200 |  |
| Alice & Bob | FR | https://alice-bob.com/careers/ | — (inchangée) | 404 | seule une offre Lever trouvée, supprimée (404) |
| Allianz France | FR | https://careers.allianz.com/fr_FR.html | — (inchangée) | robots.txt | allianz.fr/…/nous-rejoindre interdit par robots.txt |
| BoursoBank | FR | https://www.boursobank.com/recrutement | — (inchangée) | 200 | accueil lu (200), aucun lien carrière sur le domaine |
| Exotec | FR | https://jobs.lever.co/exotec | — (inchangée) | robots.txt | exotec.com/careers interdit par robots.txt |
| Livestorm | FR | https://livestorm.co/careers | — (inchangée) | 403 | jobs.livestorm.co renvoie vers Welcome to the Jungle (403) |
| Lucca | FR | https://www.lucca.fr/carrieres | — (inchangée) | 200 | rejetée : /recrutement est leur logiciel de recrutement |
| Lusis | FR | https://www.lusis.fr/fr/carrieres | — (inchangée) | robots.txt | lusis.jobs.net interdit par robots.txt |
| ManoMano | FR | https://jobs.lever.co/manomano | — (inchangée) | — | aucune page à elle dans les résultats (agrégateurs seulement) |
| Partoo | FR | https://www.partoo.co/fr/carrieres/ | — (inchangée) | 404 | careers.partoo.co interdit par robots.txt ; l'offre Lever répond 404 |
| Payplug | FR | https://www.payplug.com/fr/carrieres | — (inchangée) | 200 | accueil lu (200), aucun lien carrière sur le domaine |
| Shadow (OVHcloud group) | FR | https://jobs.lever.co/shadow | — (inchangée) | — | aucune page carrière dans les résultats |
| Sumeria (Lydia) | FR | https://lydia-app.com/careers | — (inchangée) | 410 | seule une offre trouvée, supprimée (410) |
| Withings | FR | https://jobs.lever.co/withings | — (inchangée) | 403 | withings.com/jobs répond 403 |
| Zenika | FR | https://www.zenika.com/carrieres | — (inchangée) | 410 | seule une offre trouvée, supprimée (410) |
| Combell | BE | https://www.combell.com/en/jobs | — (inchangée) | 410 | seule une offre team.blue trouvée, supprimée (410) |
| Cronos Groep | BE | https://www.cronos-groep.be/jobs | — (inchangée) | 200 | rejetée : le lien « jobs » mène à la page contact |
| itsme (Belgian Mobile ID) | BE | https://www.itsme-id.com/en-BE/jobs | — (inchangée) | 404 | seule une offre Recruitee trouvée, supprimée (404) |

## Découverte des ATS : 61 entreprises

- proposé : **17** · déjà lu : **0** · bloqué : **0** · sans flux public : **9** · site maison : **35** · introuvable : **0** · 233 requêtes
- 48 entreprises déjà lues ou vérifiées, non revues
- Proposés par ATS : Teamtailor 10, Greenhouse 2, Workday 2, Ashby 1, SmartRecruiters 1, Lever 1
- Proposés par pays : 🇫🇷 FR 17
- Offres visibles sur les flux proposés (tous pays) : 1344

À noter avant de coller une ligne `board` :
- **Edenred** : son board `wd3.myworkdaysite.com/…` est refusé par le chargeur, car l'adaptateur Workday ne lit que les hôtes `*.myworkdayjobs.com`.
- **GitLab** : vérifier le board Greenhouse `gitlabcrm`, qui ne compte que 22 offres.
- **Isabel Group, Teamleader, Getlink** : sites Recruitee sur leur propre domaine, que l'adaptateur ne lit pas. D'où le statut « sans flux public ».

| Entreprise | Pays | ATS détecté | Identifiant | Offres visibles | Statut |
|---|---|---|---|---:|---|
| AG2R La Mondiale | 🇫🇷 FR | Workday | `ag2rlamondiale.wd3.myworkdayjobs.com/ag2rlamondiale/Candidats` | 118 | proposé |
| Akeneo | 🇫🇷 FR | Teamtailor | `careers.akeneo.com` | 12 | proposé |
| Alter Solutions | 🇫🇷 FR | SmartRecruiters | `AlterSolutions` | 261 | proposé |
| Contentful France | 🇫🇷 FR | Greenhouse | `contentful` | 47 | proposé |
| Deezer | 🇫🇷 FR | Teamtailor | `deezer.teamtailor.com` | 9 | proposé |
| Doctrine | 🇫🇷 FR | Lever | `doctrine` | 46 | proposé |
| Edenred | 🇫🇷 FR | Workday | `wd3.myworkdaysite.com/edenpeople/Edenred_Careers` | 310 | proposé |
| Electra | 🇫🇷 FR | Teamtailor | `careers.go-electra.com` | 54 | proposé |
| GitLab France | 🇫🇷 FR | Greenhouse | `gitlabcrm` | 22 | proposé |
| Indy | 🇫🇷 FR | Teamtailor | `jobs.indy.fr` | 8 | proposé |
| Mangopay | 🇫🇷 FR | Teamtailor | `career.mangopay.com` | 14 | proposé |
| Mistral AI | 🇫🇷 FR | Ashby | `mistral.ai` | 295 | proposé |
| OpenClassrooms | 🇫🇷 FR | Teamtailor | `jobs.openclassrooms.com` | 2 | proposé |
| PayFit | 🇫🇷 FR | Teamtailor | `careers.payfit.com` | 12 | proposé |
| Smile | 🇫🇷 FR | Teamtailor | `jobs.smile.eu` | 100 | proposé |
| Spendesk | 🇫🇷 FR | Teamtailor | `career.spendesk.com` | 16 | proposé |
| Yousign | 🇫🇷 FR | Teamtailor | `yousign.teamtailor.com` | 18 | proposé |
| Isabel Group | 🇧🇪 BE | recruitee | — | — | sans flux public |
| Proximus | 🇧🇪 BE | phenom | — | — | sans flux public |
| Teamleader | 🇧🇪 BE | recruitee | — | — | sans flux public |
| Claranet France | 🇫🇷 FR | talentsoft | — | — | sans flux public |
| CNP Assurances | 🇫🇷 FR | talentsoft | — | — | sans flux public |
| Enedis | 🇫🇷 FR | talentsoft | — | — | sans flux public |
| Getlink | 🇫🇷 FR | recruitee | — | — | sans flux public |
| Legrand | 🇫🇷 FR | oracle_hcm | — | — | sans flux public |
| Soitec | 🇫🇷 FR | icims | — | — | sans flux public |
| Argenta | 🇧🇪 BE | — | — | — | site maison |
| Belfius | 🇧🇪 BE | — | — | — | site maison |
| Cegeka | 🇧🇪 BE | — | — | — | site maison |
| Inuits | 🇧🇪 BE | — | — | — | site maison |
| KBC Group | 🇧🇪 BE | — | — | — | site maison |
| Lighthouse | 🇧🇪 BE | — | — | — | site maison |
| Materialise | 🇧🇪 BE | — | — | — | site maison |
| Akkodis | 🇫🇷 FR | — | — | — | site maison |
| Amundi | 🇫🇷 FR | — | — | — | site maison |
| Atos / Eviden | 🇫🇷 FR | — | — | — | site maison |
| Canal+ | 🇫🇷 FR | — | — | — | site maison |
| Davidson Consulting | 🇫🇷 FR | — | — | — | site maison |
| Elastic France | 🇫🇷 FR | — | — | — | site maison |
| Generali France | 🇫🇷 FR | — | — | — | site maison |
| Geodis | 🇫🇷 FR | — | — | — | site maison |
| Groupama | 🇫🇷 FR | — | — | — | site maison |
| Infotel | 🇫🇷 FR | — | — | — | site maison |
| Keolis | 🇫🇷 FR | — | — | — | site maison |
| Kyriba | 🇫🇷 FR | — | — | — | site maison |
| M6 Group | 🇫🇷 FR | — | — | — | site maison |
| Miro France | 🇫🇷 FR | — | — | — | site maison |
| Neurones | 🇫🇷 FR | — | — | — | site maison |
| Nexthink France | 🇫🇷 FR | — | — | — | site maison |
| Onepoint | 🇫🇷 FR | — | — | — | site maison |
| OVHcloud | 🇫🇷 FR | — | — | — | site maison |
| Platform.sh (Upsun) | 🇫🇷 FR | — | — | — | site maison |
| Snyk France | 🇫🇷 FR | — | — | — | site maison |
| Squad | 🇫🇷 FR | — | — | — | site maison |
| Talend (Qlik) | 🇫🇷 FR | — | — | — | site maison |
| Teads | 🇫🇷 FR | — | — | — | site maison |
| TF1 | 🇫🇷 FR | — | — | — | site maison |
| Vade (Hornetsecurity) | 🇫🇷 FR | — | — | — | site maison |
| Verkor | 🇫🇷 FR | — | — | — | site maison |
| Viveris | 🇫🇷 FR | — | — | — | site maison |
| Younited | 🇫🇷 FR | — | — | — | site maison |

<details><summary>Essais sans résultat</summary>

- Akkodis : sitemap jsonld:careers.adeccogroup.com → no JobPosting markup
- Amundi : sitemap jsonld:jobs.amundi.com → no offer page in the sitemap
- Argenta : sitemap jsonld:www.argenta.be → no JobPosting markup
- Atos / Eviden : sitemap jsonld:eviden.com → no offer page in the sitemap
- Belfius : sitemap jsonld:www.belfius.be → no offer page in the sitemap
- Canal+ : sitemap jsonld:www.canalplusgroup.com → no JobPosting markup
- Cegeka : sitemap jsonld:www.cegeka.com → no JobPosting markup
- Claranet France : page talentsoft:www.claranet.com → HTTP 404; sitemap jsonld:www.claranet.com → no offer page in the sitemap
- CNP Assurances : page talentsoft:www.cnp.fr → HTTP 404; sitemap jsonld:www.cnp.fr → no offer page in the sitemap
- Davidson Consulting : sitemap jsonld:www.davidson.fr → no offer page in the sitemap
- Elastic France : sitemap jsonld:www.elastic.co → no JobPosting markup; slug lever:elasticfrance → HTTP 404; slug lever:elastic-france → HTTP 404
- Enedis : page talentsoft:www.enedis.fr → HTTP 404; sitemap jsonld:www.enedis.fr → no JobPosting markup
- Generali France : sitemap jsonld:www.generali.fr → no offer page in the sitemap
- Geodis : sitemap jsonld:injob.geodis.com → no offer page in the sitemap
- Getlink : sitemap jsonld:jobs.getlinkgroup.com → no offer page in the sitemap
- Groupama : sitemap jsonld:www.groupama-gan-recrute.com → no offer page in the sitemap
- Infotel : sitemap jsonld:infotel.com → no offer page in the sitemap
- Inuits : sitemap jsonld:inuits.eu → no offer page in the sitemap
- Isabel Group : sitemap jsonld:careers.isabel.eu → no offer page in the sitemap
- KBC Group : sitemap jsonld:www.kbc.be → no offer page in the sitemap
- Keolis : sitemap jsonld:www.keolis.com → no offer page in the sitemap
- Kyriba : page workday:kyriba.wd5.myworkdayjobs.com/kyriba/Kyriba-Careers → HTTPStatusError; sitemap jsonld:www.kyriba.com → no offer page in the sitemap; slug lever:kyriba → HTTP 404
- Legrand : sitemap jsonld:www.legrand.com → no JobPosting markup
- Lighthouse : sitemap jsonld:www.mylighthouse.com → no offer page in the sitemap
- M6 Group : sitemap jsonld:recrutement.groupem6.fr → no offer page in the sitemap
- Materialise : page workday:materialise.wd103.myworkdayjobs.com/materialise/Materialise_Jobs → HTTPStatusError; sitemap jsonld:www.materialise.com → no offer page in the sitemap
- Miro France : sitemap jsonld:miro.com → no offer page in the sitemap; slug lever:mirofrance → HTTP 404; slug lever:miro-france → HTTP 404
- Neurones : sitemap jsonld:www.neurones.net → no offer page in the sitemap
- Nexthink France : sitemap jsonld:nexthink.com → no offer page in the sitemap; slug lever:nexthinkfrance → HTTP 404; slug lever:nexthink-france → HTTP 404
- Onepoint : url smartrecruiters:onepoint → 0 offers; sitemap jsonld:careers.smartrecruiters.com → no offer page in the sitemap
- OVHcloud : sitemap jsonld:us.ovhcloud.com → no offer page in the sitemap; slug smartrecruiters:ovhcloud → 0 offers
- Platform.sh (Upsun) : sitemap jsonld:upsun.com → no offer page in the sitemap; slug lever:platformsh → HTTP 404; slug lever:platform-sh → HTTP 404
- Proximus : sitemap jsonld:jobs.proximus.com → no JobPosting markup
- Snyk France : sitemap jsonld:snyk.io → no JobPosting markup; slug lever:snykfrance → HTTP 404; slug lever:snyk-france → HTTP 404
- Soitec : sitemap jsonld:careers-soitec.icims.com → no JobPosting markup
- Squad : sitemap jsonld:www.squadgroup.com → no offer page in the sitemap
- Talend (Qlik) : sitemap jsonld:www.qlik.com → no offer page in the sitemap; slug lever:talend → HTTP 404
- Teads : sitemap jsonld:www.teads.com → no offer page in the sitemap; slug lever:teads → HTTP 404
- Teamleader : sitemap jsonld:careers.teamleader.eu → no offer page in the sitemap
- TF1 : sitemap jsonld:groupe-tf1.fr → no JobPosting markup
- Vade (Hornetsecurity) : sitemap jsonld:www.hornetsecurity.com → no offer page in the sitemap; slug lever:vade → HTTP 404
- Verkor : page lever:verkor → HTTPStatusError; sitemap jsonld:verkor.com → no offer page in the sitemap
- Viveris : sitemap jsonld:www.viveris.fr → no JobPosting markup
- Younited : sitemap jsonld:younited.com → no offer page in the sitemap

</details>
