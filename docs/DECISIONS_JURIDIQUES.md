# Décisions juridiques de computation

Registre des choix validés par l'utilisateur (avocat fiscaliste) et des vérifications faites sur
les textes. Toute modification d'une règle de computation doit être consignée ici.

Corpus consulté le **30/11/2026** : Légifrance (version en vigueur) et BOFiP-Impôts (flux DGFiP
appliqués jusqu'au 30/09/2026).

## Principes généraux (validés le 30/11/2026)

| # | Question | Décision | Fondement |
|---|---|---|---|
| A | Date prudente | La plus tôt pour un délai à respecter ; la plus tardive pour une date d'ouverture ou pour invoquer l'expiration d'un délai de l'administration | Validé par l'utilisateur |
| B | Silence de l'administration sur une réclamation | Aucune échéance de forclusion devant le TA : seul un rejet exprès régulièrement notifié fait courir le délai | LPF R*199-1 ; CE 7/12/2016 n° 384309, cité au BOI-CTX-ADM-10-20-20 § 25 |
| C | Délai spécial R*196-3 | Jusqu'au 31/12 de la 3e année suivant celle de la notification de la PR (délai de reprise de droit commun de 3 ans), uniquement pour les impositions visées par la procédure de reprise ou de rectification | BOI-CTX-PREA-10-40 § 40 et 50 |
| C bis | Délai général / délai spécial | Le contribuable bénéficie toujours du délai qui expire en dernier | BOI-CTX-PREA-10-20 (introduction) |
| D | Notification par la messagerie sécurisée de l'espace professionnel | La date de réception est celle saisie par l'utilisateur. Le BOFiP ne prévoit pas de règle spécifique (recherche du 30/11/2026) | Choix de l'utilisateur |
| E | Pli recommandé non retiré | Notification à la date de première présentation (avis d'instance). Pli retiré : date du retrait effectif. Pli retourné pour adresse erronée, décès, homonyme ou absence d'avis d'instance : alerte de régularité, aucune échéance | BOI-CF-IOR-10-50-10 § 191 ; BOI-CF-IOR-10-30 § 130-170 ; BOI-CTX-ADM-10-20-20 § 180-190 |
| F | Mois sans quantième identique | Le délai expire le dernier jour du mois | CPC art. 641 ; BOI-REC-EVTS-20-10-20 § 90 |
| G | Jours fériés | Liste nationale (France métropolitaine) : 1er janvier, lundi de Pâques, 1er mai, 8 mai, Ascension, lundi de Pentecôte, 14 juillet, 15 août, 1er novembre, 11 novembre, 25 décembre. Pas de calendrier Alsace-Moselle par défaut (choix prudent : moins de reports) | BOI-CTX-ADM-10-20-20 § 240 (remarque) |
| H | Date de sécurité | Date légale moins 5 jours **ouvrés** (lundi à vendredi hors jours fériés), paramétrable | Validé par l'utilisateur |

## Statut des paramètres de computation

Chaque paramètre (`franc`, `report`) d'une règle prend l'une des valeurs suivantes :

- `oui` : appliqué à la date légale. Réservé aux règles posées par un texte ou une jurisprudence constante.
- `non` : non appliqué.
- `doctrine` : prévu par le BOFiP seulement. La doctrine relative à la procédure n'est pas
  opposable à l'administration au titre de l'article L. 80 A du LPF. Le paramètre n'est donc pas
  appliqué à la date légale, mais affiché en information (« date selon le BOFiP »), avec la référence du paragraphe.
- `a_valider` : non tranché. Il est affiché en information, jamais appliqué à la date légale.

Pour une échéance `limite`, la date légale affichée est donc la plus courte. Pour une `ouverture`
ou une `vigilance`, la date prudente est la plus tardive des variantes.

## Points vérifiés sur le BOFiP le 30/11/2026

| Règle | Constat | Référence | Traitement |
|---|---|---|---|
| REPONSE_PR (30 j) | Délai franc ; report au premier jour ouvrable ; recevabilité appréciée à la date d'envoi (L. 286) | BOI-CF-IOR-10-50-10 § 192 et 194 | `franc: doctrine`, `report: doctrine` |
| PROROGATION_PR | Demande « présentée ou expédiée avant l'expiration du délai initial », cachet de La Poste faisant foi | BOI-CF-IOR-10-50-10 § 260 | Date limite de demande = date légale de REPONSE_PR |
| SAISINE_COMMISSION (30 j) | Délai franc ; report si le dernier jour est un samedi ou un jour férié ; L. 286 | BOI-CF-CMSS-20-30 § 100 et 130 | `franc: doctrine`, `report: doctrine` |
| REPONSE_ADMIN_PME (60 j) | Délai franc (le jour de départ et le jour d'arrivée sont exclus) | BOI-CF-IOR-10-50-30 § 310 | Vigilance, `franc: doctrine` |
| FEC_EXAMEN (15 j) | Délai franc | BOI-CF-DG-40-20 § 310 | `franc: doctrine`, `report: a_valider` |
| EXAMEN_PR_ADMIN (6 mois) | Délai franc | BOI-CF-PGR-20-30 | Vigilance, `franc: doctrine` |
| ECLAIRCISSEMENTS (2 mois) | De quantième à quantième ; report au premier jour ouvrable | BOI-CF-IOR-50-30 § 90 | `franc: non`, `report: doctrine` |
| SAISINE_TA (2 mois) | Délai franc (jurisprudence CE) ; report au premier jour ouvrable (CPC art. 642) | BOI-CTX-ADM-10-20-20 § 240 ; CE 14/05/1980 n° 12040 | `franc: oui`, `report: oui` |
| DECISION_ADMIN (6 mois) | Saisine du tribunal possible « dès l'expiration » ; une requête prématurée est régularisée si le délai expire avant le jugement | LPF R*199-1 al. 2 ; BOI-CTX-ADM-10-20-20 § 20 et 40 | Ouverture le lendemain de l'expiration, `report: non` |
| CONTESTATION_POURSUITE (2 mois) | CPC art. 641 et 642 : de quantième à quantième, non franc, report au premier jour ouvrable ; L. 286 | BOI-REC-EVTS-20-10-20 § 90 et 110 (Cass. civ. 3e 29/11/2000 n° 99-11022) | `franc: non`, `report: doctrine`. À relever en `oui` sur décision de l'utilisateur |
| SAISINE_JUGE_RECOUV | Non franc devant le juge judiciaire ; délai franc devant le TA | BOI-REC-EVTS-20-10-30 § 330-350 | Paramétré selon la juridiction |

## Validations du 30/11/2026 (fin de l'itération 1)

- **Traitement de la doctrine procédurale validé** : les paramètres prévus par le seul BOFiP
  (`doctrine`) restent affichés en information et ne modifient pas la date légale (PR : 14/02
  légale, 16/02 selon le BOFiP).
- **Points laissés en l'état, la solution prudente étant conservée** jusqu'à décision contraire :
  - CONTESTATION_POURSUITE : report au premier jour ouvrable maintenu en `doctrine` (31/10 légale, 02/11 en
    information), bien que le BOFiP cite Cass. civ. 3e 29/11/2000 ;
  - PROROGATION_PR : calcul à partir de la date légale non reportée du délai initial (16/03). Les
    lectures « 60 jours francs » (17/03) et « à partir du 16/02 » (18/03) ne sont pas retenues ;
  - incidence de la prorogation R*198-10 sur la saisine anticipée du tribunal : à valider (note sur la règle).

## Imprimés reconnus par l'analyse automatique (vérifiés le 30/11/2026)

| Imprimé | Courrier | Référence |
|---|---|---|
| 3927-SD | Avis de vérification de comptabilité | BOI-CF-PGR-20-20 § 65 |
| 3923-EC-SD | Avis d'examen de comptabilité | BOI-CF-PGR-20-20 § 65 |
| 2120-SD, 3924-SD | Proposition de rectification (3924 : vérification de comptabilité) | BOI-CF-IOR-50-20 ; BOI-CF-IOR-10-30 § 40 |
| 2126-EC-SD | Proposition de rectification (examen de comptabilité) | BOI-CF-IOR-20-10 § 110 |
| 3905, 3906 | Propositions de rectification (valeur vénale) | BOI-CF-IOR-10-30 § 40 |
| 3926 | Réponse aux observations du contribuable | BOI-CF-IOR-10-30 § 40 |

Non retenus faute de confirmation sur le BOFiP : le numéro d'imprimé de l'avis de mise en
recouvrement, et le n° 3909 cité dans le prompt initial. Ces courriers sont reconnus par mots-clés
seulement.

## Calculateurs (itération 4, textes relus le 01/12/2026)

| Élément | Retenu | Source | Statut |
|---|---|---|---|
| Taux de l'intérêt de retard | 0,20 % par mois, au mois entier | CGI art. 1727, III | À confirmer : Légifrance signale l'article en « abrogation différée » (version en vigueur depuis le 16/02/2025). Relu le 01/12/2026 : taux de 0,20 % inchangé, état toujours « abrogation différée », ni date d'effet ni texte de remplacement connus. **Décision du 01/12/2026** : maintenu « à confirmer » jusqu'à identification du texte de remplacement |
| Point de départ | 1er jour du mois suivant l'exigibilité ; IR : 1er juillet N+1 (hors plus-values immobilières) | CGI art. 1727, IV, 1 ; BOI-CF-INF-10-10-20 § 60-70 | Vérifié |
| Point d'arrêt | **Choisi par l'utilisateur** : mois de la PR (1728/1729 appliqués, période PR → mise en recouvrement neutralisée), mois du dépôt (déclaration rectificative, L. 62), mois du paiement (principe) | CGI art. 1727, IV, 1, 3 et 4 ; BOI-CF-INF-10-10-20 § 110-130 | Vérifié. **Tranché le 01/12/2026** : en cas de rectification, y compris de bonne foi sans majoration, point d'arrêt au dernier jour du mois de la PR (aligné sur le BOI-CF-INF-10-10-20 § 150) ; option par défaut du calculateur |
| Réductions | L. 62 : 70 % de l'intérêt ; 1727 V : réduction de 50 % | LPF L. 62 ; CGI art. 1727, V | Vérifié (1727 V : à confirmer avec l'article) |
| Majorations 1728 | 10 % / 40 % / 80 % | CGI art. 1728, 1 (version en vigueur depuis le 21/02/2026) | Vérifié |
| Majorations 1729 | 40 % manquement délibéré ; 80 % abus de droit (40 % si ni initiateur principal ni principal bénéficiaire) ; 80 % manœuvres frauduleuses | CGI art. 1729 | Vérifié |
| Cumul | L'intérêt de retard s'ajoute aux majorations ; base = droits hors majorations | BOI-CF-INF-10-10-20 § 30-40 et 150 | Vérifié |
| Arrondi | Aucun (montants au centime) | — | Choix technique |

Alertes de suivi des chefs de redressement : réponse aux observations non motivée (LPF L. 57, cité au
BOI-CF-IOR-10-30 § 180) ; imposition excédant les bases proposées (BOI-CF-IOR-10-50-10 § 840).

Simulateur de risque : probabilités de succès par défaut (faible 25 %, moyenne 50 %, forte 75 %)
**purement indicatives et paramétrables** ; deux lectures IFRIC 23 (valeur attendue, montant le plus
probable) ; un chef sans probabilité est retenu pour son enjeu total.

## Itération 5 (01/12/2026)

- **Récapitulatif quotidien** : exécuté sur le serveur interne (cron ou service `digest`) et envoyé par
  le SMTP de l'organisation, et non par GitHub Actions comme envisagé dans le prompt initial : la base
  ne quitte jamais le serveur (règle n° 4).
- **Courriers** : contenus obligatoires repris des textes relus le 01/12/2026 — prorogation reçue avant
  l'expiration du délai initial (L. 57 al. 2) ; sursis expressément demandé avec le montant ou les
  bases du dégrèvement, garanties au-delà du seuil réglementaire (L. 277 ; seuil R*277-1 à vérifier) ;
  réclamation : imposition contestée, exposé sommaire des moyens, conclusions, signature, avis joint
  (R*197-3 ; BOI-CTX-PREA-10-50 § 100) ; contestation des poursuites adressée au chef de service avec
  toutes justifications utiles (R*281-1). Chaque courrier porte l'avertissement « Projet à relire par
  un professionnel ».
