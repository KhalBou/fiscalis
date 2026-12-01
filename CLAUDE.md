# Fiscalis — pilotage des contrôles et contentieux fiscaux

Application Streamlit interne (2 à 10 utilisateurs) qui suit chaque dossier de contrôle ou de
contentieux fiscal, de l'avis de vérification jusqu'à la décision définitive. Le cœur juridique
est le **moteur de délais** (`core/deadlines/`).

## Règles non négociables

1. **Aucun délai sans source ni date de vérification.** Chaque règle de `rules/delais.yaml` porte
   au moins une source (article LPF / CGI / CJA ou paragraphe BOFiP) avec `verifie_le`. Le
   chargeur refuse de démarrer sinon. Une règle `a_verifier` s'affiche avec le badge « à confirmer ».
2. **Aucune échéance créée à partir d'une date extraite automatiquement sans validation humaine.**
   La date de réception doit être confirmée explicitement par l'utilisateur.
3. **En cas de doute, la date la plus prudente** : la plus tôt pour un délai à respecter
   (`limite`), la plus tardive pour une date d'ouverture (`ouverture`) ou pour invoquer
   l'expiration d'un délai de l'administration (`vigilance`). (Reformulation validée le 30/11/2026.)
4. **Les données réelles ne quittent jamais la machine ou le serveur interne.** L'IA ne s'utilise
   que sur action explicite et peut être désactivée globalement.
5. **Avertissement permanent en pied de page** : « Outil d'aide au suivi. Ne remplace pas l'analyse
   d'un professionnel. Délais à vérifier au regard des textes en vigueur et de la jurisprudence. »
6. **La logique métier vit dans `core/`, sans aucune dépendance à Streamlit**, et elle est testée
   (couverture ≥ 95 %, imposée en CI).

Toute question juridique ambiguë (point de départ, délai franc, report) est posée à l'utilisateur
(avocat fiscaliste) : on ne tranche jamais seul. Les choix validés sont consignés dans
`docs/DECISIONS_JURIDIQUES.md`.

## Architecture

```
streamlit_app.py        point d'entrée : thème, navigation (st.navigation / st.Page), pied de page
app_pages/              une page Streamlit par écran ; aucune règle métier ici (tour.py : présentation, mode démo)
assets/                 logos SVG (st.logo, variantes clair / sombre)
core/deadlines/         moteur de délais en Python pur
  calendar_fr.py        jours fériés (France métropolitaine), jours ouvrés, report
  rules.py              schéma Pydantic + chargement de rules/delais.yaml
  engine.py             calcul : date légale, variantes, date prudente, date de sécurité
core/workflow.py        phases de procédure et transitions déclenchées par les notifications
core/documents.py       GED : catégories, SHA-256, extraction de texte, requêtes FTS5 sûres, aperçu PDF
core/checklist.py       bibliothèque des pièces par nature de chef, dates cibles
core/penalties.py       intérêt de retard (1727), majorations (1728, 1729), risque (rules/penalites.yaml)
core/adjustments.py     suivi des chefs par étape (PR → CE) et alertes de cohérence
core/letters.py         modèles de courriers (catalogue, champs {{…}}, génération Word)
core/digest.py          contenu du récapitulatif quotidien ; core/auth.py : rôles et droits
core/analysis/          analyse des notifications : classifier.py (règles locales), ai.py (Claude,
                        optionnel, pseudonymisation), schemas.py (Pydantic)
core/exports/           exports (bordereau .docx / PDF, classeurs Excel, calendrier .ics)
db/                     SQLAlchemy 2.x (models.py, session.py) + journal d'audit ; Alembic
  services.py           dossiers, notifications, génération des échéances, paramètres
  ged.py                dépôt, versions, intégrité, recherche plein texte, bordereaux
  checklists.py         pièces à fournir ; referentials.py : édition des YAML avec historique
  analysis.py           parcours dépôt → classification → validation humaine → génération
  adjustments.py        étapes des chefs, alertes, risque du dossier
  users.py, letters.py  utilisateurs et identité ; contexte de fusion des courriers
rules/                  référentiels YAML (délais, pièces par chef, types de notification, pénalités)
ui/                     theme.py, components.py, auth.py, state.py, ged_widgets.py, case_ged.py,
                        case_adjustments.py, case_letters.py, calendar_export.py, analysis_flow.py
templates/courriers/    modèles Word versionnés (scripts/build_letter_templates.py)
uploads/                fichiers déposés (par dossier et empreinte) — jamais versionné
scripts/                seed_demo.py (données fictives ; scénario dans docs/PRESENTATION.md), daily_digest.py (récapitulatif, SMTP interne)
Dockerfile, docker-compose.yml   déploiement interne (services app et digest)
tests/                  pytest ; tests/test_deadlines.py = cas de test juridiques obligatoires
```

## Conventions

- Python 3.11+. Code et identifiants en anglais ; **interface 100 % en français**, vocabulaire du
  métier (« Proposition de rectification », jamais « document type PR »).
- Dates : `datetime.date`, fuseau Europe/Paris. Délais en mois de quantième à quantième
  (`relativedelta` : sans quantième identique, dernier jour du mois).
- Base SQLite dans `data/`, fichiers dans `uploads/` (jamais versionnés). Migrations Alembic pour tout
  changement de schéma ; l'index plein texte `documents_fts` (FTS5) est géré hors ORM.
- Variables d'environnement : `FISCALIS_DATABASE_URL`, `FISCALIS_UPLOADS_DIR`, `FISCALIS_RULES_DIR`,
  `FISCALIS_AI_DISABLED=1` (coupe l'IA pour tout le serveur), `FISCALIS_DEMO=1` (démonstration :
  données fictives chargées si la base est vide, bandeau d'avertissement ; actif par défaut sur Community Cloud, `FISCALIS_DEMO=0` pour l'en exclure ; sans base imposée,
  `data/demo_vN.db` où N = `DEMO_VERSION` de scripts/seed_demo.py, à incrémenter à chaque évolution de l'exemple), `ANTHROPIC_API_KEY` (ou
  `.streamlit/secrets.toml`, jamais versionné), `FISCALIS_ADMIN_EMAILS` (administrateurs d'amorçage),
  `FISCALIS_SMTP_*` et `FISCALIS_DIGEST_*` (récapitulatif) — voir `.env.example`.
- Accès : section `[auth]` des secrets → connexion OIDC obligatoire (`st.login`) et rôles
  admin / fiscaliste / lecteur ; sans elle, mode poste local (administrateur). La lecture seule des
  lecteurs est imposée par `session.info["read_only"]` (refus avant tout enregistrement).
- Toute écriture de l'interface passe par `ui.state.db()` (transaction, lecture seule, audit).
- IA : modèle `claude-opus-5-5` via `client.beta.messages.parse` (sortie validée par Pydantic,
  repli serveur `fallbacks="default"`). Jamais d'appel sans clic explicite, texte pseudonymisé,
  envoi tracé dans la chronologie, aucune date de réception demandée au modèle ni pré-remplie.
- Les tests n'appellent jamais l'API : le client Anthropic est injecté (faux client).
- Dans les pages, ne jamais utiliser un dossier nommé `pages/` (navigation automatique de Streamlit) :
  les pages vivent dans `app_pages/`.
- Pièces « Analyses internes et consultations » : confidentielles par défaut (secret professionnel) ;
  leur inclusion dans un bordereau exige une confirmation expresse.
- Charte : fond `#FAFAF7`, cartes blanches bordure `#E7E5E0` rayon 12 px ; bleu encre `#1F2A44` ;
  accent unique bordeaux `#7A2E3A` ; statuts uniquement : sauge `#5B8C6B`, ambre `#C08A2E`,
  brique `#B23B3B`. Inter + Source Serif 4. Icônes Material Symbols, **pas d'emojis dans l'UI**.
  Animations CSS pures, désactivées sous `prefers-reduced-motion`.
- Un commit par fonctionnalité, messages en français.

## Commandes

```bash
cd fiscalis   # racine du dépôt cloné
pip install -r requirements-dev.txt
pytest --cov=core                 # tests + couverture
ruff check . && mypy              # qualité
alembic upgrade head              # schéma de base
python scripts/seed_demo.py       # données fictives de démonstration
streamlit run streamlit_app.py    # lancer l'application
```
