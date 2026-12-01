# Présenter Fiscalis — scénario de démonstration (15 à 20 minutes)

Toutes les données sont **fictives** (sociétés « Exemple … », SIREN 000000001 à 000000004, services fictifs).
Les dates sont calculées par rapport au jour de la démonstration : le tableau de bord est toujours « vivant ».

En mode démonstration (`FISCALIS_DEMO=1`), l'application s'ouvre sur la page **Présentation**, qui reprend ce
parcours avec un bouton par étape. En local : `python scripts/seed_demo.py --reset` puis
`streamlit run streamlit_app.py`.

## Le portefeuille fictif

| Dossier | Situation | Ce qu'il montre |
|---|---|---|
| VC-2026-01 | Vérification IS/TVA, proposition de rectification reçue il y a 20 jours | Dossier phare : échéance à J-3, date de sécurité, calcul sourcé, 4 chefs suivis par étape, pièces, checklist, bordereau, courrier 3926 à analyser |
| EC-2026-02 | Examen de comptabilité, avis reçu il y a 5 jours | Envoi du FEC (15 jours) |
| CP-2026-06 | Demande de documentation prix de transfert (L. 13 B) | Phase de pré-contrôle |
| VC-2025-04 | Réponse aux observations enregistrée, date non confirmée | Règle n° 2 : aucune échéance sans validation humaine |
| CT-2025-07 | Réclamation sans réponse, saisie à tiers détenteur | Alertes de cohérence des chefs, recouvrement en parallèle |
| CT-2024-03 | Réclamation rejetée il y a 35 jours | Délai de saisine du tribunal administratif |
| TA-2023-11 | Jugement du tribunal administratif partiellement favorable | Délai d'appel, chef dégrevé, chef maintenu |
| VC-2022-05 | Contrôle clos sans rectification | Historique (« Afficher les dossiers clos ») |

## Déroulé conseillé

1. **Tableau de bord** (2 min) — quatre indicateurs (échéances à 7 jours, dossiers, enjeu, risque attendu), la
   prochaine échéance avec son compte à rebours, « À traiter aujourd'hui », la frise des 90 jours.
2. **Dossiers** (1 min) — vue en cartes : avancement de chaque procédure, prochaine échéance, enjeu.
3. **VC-2026-01** (5 min)
   - *Synthèse* : étapes de la procédure, date de sécurité et date légale.
   - *Échéances* : ouvrir « Observations ou acceptation de la proposition de rectification » — point de départ,
     computation, report, sources (LPF, BOFiP) et date de vérification.
   - *Chefs de redressement* : tableau, suivi par étape, risque ; export Excel.
   - *Pièces* : pièces rattachées aux chefs, checklist par nature de chef, bordereau numéroté (Word / PDF),
     confidentialité des analyses internes.
   - *Courriers* : préparer la réponse à la proposition de rectification, la télécharger en Word.
4. **Nouvelle notification** (3 min) — la réponse aux observations (3926) déposée : classement par règles
   locales, champs extraits, puis **confirmation obligatoire** de la date de réception avant toute échéance. L'IA
   est facultative, pseudonymisée et ne s'utilise que sur clic.
5. **CT-2025-07** (2 min) — deux alertes : chef abandonné en commission mais repris dans l'avis de mise en
   recouvrement ; chef non repris dans la réclamation. Branche « recouvrement » en parallèle.
6. **CT-2024-03 et TA-2023-11** (1 min) — délais de saisine du tribunal et d'appel.
7. **Calculateurs** (2 min) — intérêt de retard (35 mois × 0,20 %), majoration 40 % ; détail et sources.
8. **Pièces** (1 min) — recherche plein texte (« redevance »).
9. **Paramètres et journal d'audit** (1 min) — référentiels YAML sourcés, historisés ; rôles ; traçabilité.

## Messages clés

- Chaque délai a une **source** et une **date de vérification** ; une règle douteuse porte le badge « à confirmer ».
- **En cas de doute, la date la plus prudente**, et une date de sécurité en jours ouvrés avant la date légale.
- **Aucune échéance** n'est créée à partir d'une date extraite automatiquement sans validation humaine.
- Les données réelles restent sur le serveur interne ; l'instance Community Cloud ne sert qu'à la démonstration.
