# Fiscalis

Outil interne de pilotage des contrôles et contentieux fiscaux (nom provisoire).

> Outil d'aide au suivi. Ne remplace pas l'analyse d'un professionnel. Délais à vérifier au regard
> des textes en vigueur et de la jurisprudence.

**Confidentialité** : les données sont couvertes par le secret professionnel et le secret fiscal.
Hébergement local ou sur serveur interne uniquement. `data/`, `uploads/` et les bases SQLite ne
sont jamais versionnés.

Dépôt extrait le 01/12/2026 du dépôt de veille fiscale (historique conservé).

Voir `CLAUDE.md` (architecture et règles) et `docs/DECISIONS_JURIDIQUES.md` (choix de computation).

## Démarrage depuis le navigateur (GitHub Codespaces — données fictives uniquement)

Sur la page du dépôt GitHub : bouton **Code** → onglet **Codespaces** → **Create codespace on main**.
L'environnement s'installe, charge les données de démonstration fictives et ouvre l'application
(port 8501). Le codespace est hébergé par GitHub : **n'y déposez aucune donnée réelle** (règle de
confidentialité n° 4) ; l'usage réel se fait sur un poste ou un serveur interne.

## Démarrage (démonstration, données fictives)

```bash
cd fiscalis   # racine du dépôt cloné
pip install -r requirements-dev.txt
python scripts/seed_demo.py --reset   # base de démonstration fictive dans data/
streamlit run app.py
```

Sans données de démonstration, `streamlit run app.py` crée une base vide et applique les migrations.

## Qualité

```bash
pytest --cov=core        # moteur de délais : couverture ≥ 95 % imposée en CI
ruff check . && mypy
```

## État d'avancement

- **Itération 1 (socle)** : moteur de délais et référentiel sourcé, workflow des phases, base de
  données avec journal d'audit, tableau de bord, dossiers, fiche dossier, saisie manuelle des
  notifications avec validation obligatoire de la date de réception, liste des échéances, thème.
- **Itération 2 (GED et pièces)** : dépôt avec empreinte SHA-256, versions et vérification
  d'intégrité, arborescence Phase / Catégorie / Chef, recherche plein texte (FTS5, sans accents),
  aperçu PDF local, bibliothèque des pièces par nature de chef et checklists calées sur les
  échéances, bordereaux numérotés (Word et PDF), édition des référentiels avec historique.
- **Itération 3 (analyse des notifications)** : dépôt du courrier, classification locale par
  imprimés et mots-clés, extraction des dates d'émission, exercices, impôts et délai mentionné,
  option IA (Claude) désactivée par défaut avec pseudonymisation, validation champ par champ,
  génération des échéances, chefs de redressement et pièces à fournir.
- Itérations suivantes : chefs de redressement et calculateurs (4), courriers, ICS, digest
  e-mail, authentification et Dockerfile (5).
