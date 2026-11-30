# Fiscalis

Outil interne de pilotage des contrôles et contentieux fiscaux (nom provisoire).

> Outil d'aide au suivi. Ne remplace pas l'analyse d'un professionnel. Délais à vérifier au regard
> des textes en vigueur et de la jurisprudence.

**Confidentialité** : les données sont couvertes par le secret professionnel et le secret fiscal.
Hébergement local ou sur serveur interne uniquement. `data/`, `uploads/` et les bases SQLite ne
sont jamais versionnés.

Voir `CLAUDE.md` (architecture et règles) et `docs/DECISIONS_JURIDIQUES.md` (choix de computation).

## Démarrage (démonstration, données fictives)

```bash
cd fiscalis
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
- Itérations suivantes : GED et pièces (2), analyse de notification (3), chefs de redressement et
  calculateurs (4), courriers, ICS, digest e-mail, authentification et Dockerfile (5).
