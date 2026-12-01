"""Présentation guidée (mode démonstration) : un parcours pas à pas des fonctionnalités, sur données fictives."""

from html import escape

import streamlit as st
from sqlalchemy import func, select

from core.auth import can_admin
from db import services as svc
from db.models import Case, Document
from ui import components as ui
from ui.state import db, identity, open_case, today

TODAY = today()

with db() as session:
    cases = svc.list_cases(session)
    ids = {c.reference: c.id for c in session.scalars(select(Case))}
    n_deadlines = sum(1 for d in svc.active_deadlines(session) if d.kind == "limite" and not d.done)
    n_docs = session.scalar(select(func.count(Document.id))) or 0
    stake = sum(svc.case_stake(c)["total"] for c in cases)

ui.breadcrumb("Fiscalis", "Présentation")
ui.html(
    '<div class="fx-hero"><h2>Fiscalis, du premier avis à la décision définitive</h2>'
    "<p>Un parcours de démonstration sur un groupe fictif : vérification en cours, contentieux devant le "
    "tribunal, recouvrement, pièces et courriers. Chaque délai est calculé à partir d'une règle sourcée et datée ; "
    "aucune échéance n'est créée sans validation humaine de la date de réception.</p>"
    f'<div class="stats"><div><b>{len(cases)}</b>dossiers actifs</div><div><b>{n_deadlines}</b>délais suivis</div>'
    f'<div><b>{n_docs}</b>pièces en GED</div><div><b>{escape(ui.euros(stake))}</b>enjeu contesté</div></div></div>'
)

STEPS: list[tuple[str, str, str, str]] = [
    ("Tableau de bord", "Les priorités du jour : prochaine échéance avec compte à rebours, actions à traiter, "
     "frise des 90 prochains jours, répartition de l'enjeu par impôt, entité ou phase.", "page",
     "app_pages/dashboard.py"),
    ("Dossier phare — proposition de rectification reçue", "VC-2026-01 : avancement de la procédure, date de "
     "sécurité et date légale, détail du calcul avec ses sources (onglet Échéances), chefs suivis par étape, "
     "pièces liées aux chefs et bordereau numéroté.", "case", "VC-2026-01"),
    ("Analyse d'un courrier de l'administration", "Une réponse aux observations (3926) attend : classement par "
     "règles locales, extraction des montants, puis validation humaine obligatoire de la date de réception avant "
     "tout calcul de délai.", "page", "app_pages/new_notification.py"),
    ("Courriers prêts à relire", "Dans l'onglet Courriers du dossier VC-2026-01 : réponse à la proposition de "
     "rectification, demande de prorogation, saisine de la commission — générés en Word et versés aux pièces.",
     "case", "VC-2026-01"),
    ("Cohérence des chefs et recouvrement", "CT-2025-07 : un chef abandonné en commission figure encore dans "
     "l'avis de mise en recouvrement, un autre n'a pas été repris dans la réclamation — deux alertes. "
     "Saisie administrative à tiers détenteur et délai de contestation.", "case", "CT-2025-07"),
    ("Contentieux juridictionnel", "CT-2024-03 : réclamation rejetée, délai de saisine du tribunal administratif. "
     "TA-2023-11 : jugement partiellement favorable, délai d'appel et chefs dégrevés.", "case", "CT-2024-03"),
    ("Date de réception non confirmée", "VC-2025-04 : la réponse aux observations est enregistrée, mais tant que "
     "la date de réception n'est pas confirmée, aucune échéance n'est calculée.", "case", "VC-2025-04"),
    ("Échéances et agenda", "Toutes les échéances, filtrables par dossier et par statut, avec export vers "
     "l'agenda (.ics) et règles « à confirmer » signalées.", "page", "app_pages/deadlines.py"),
    ("Calculateurs", "Intérêt de retard (CGI art. 1727), majorations (1728, 1729) avec le détail du calcul et ses "
     "sources ; risque du portefeuille pondéré par la probabilité de succès.", "page", "app_pages/calculators.py"),
    ("Pièces et recherche plein texte", "Toute la GED du cabinet : recherche dans le texte des pièces (essayer "
     "« redevance »), empreinte d'intégrité, versions, aperçu.", "page", "app_pages/documents.py"),
]
if can_admin(identity().role):
    STEPS += [
        ("Référentiels sourcés et datés", "Délais, pièces par chef, types de notification et pénalités : chaque "
         "règle porte sa source et sa date de vérification ; modifications historisées. Utilisateurs et rôles.",
         "page", "app_pages/settings.py"),
        ("Journal d'audit", "Qui a créé, modifié ou supprimé quoi, et quand — pour chaque dossier.", "page",
         "app_pages/audit.py"),
    ]

cols = st.columns(2, gap="medium")
for index, (title, text, kind, target) in enumerate(STEPS, start=1):
    with cols[(index - 1) % 2], st.container(key=f"tour_{index}"):
        ui.html(f'<div class="fx-tour-title"><span class="fx-step-num">{index}</span>{escape(title)}</div>'
                f'<div class="fx-tour-text">{escape(text)}</div>')
        label = f"Ouvrir {target}" if kind == "case" else "Voir"
        if st.button(label, key=f"go_step_{index}", icon=":material/arrow_forward:", type="tertiary",
                     disabled=kind == "case" and target not in ids):
            if kind == "case":
                open_case(ids[target])
            else:
                st.switch_page(target)
