"""Fiscalis — point d'entrée : thème, navigation, pied de page."""

import streamlit as st

st.set_page_config(page_title="Fiscalis", page_icon=":material/balance:", layout="wide")

from core.auth import can_admin, can_edit  # noqa: E402
from ui.auth import authenticate, sidebar_identity  # noqa: E402
from ui.components import footer  # noqa: E402
from ui.state import bootstrap, demo_mode  # noqa: E402
from ui.theme import inject_theme  # noqa: E402

inject_theme()
identity = authenticate()
bootstrap()

if demo_mode():
    st.warning("Démonstration — données fictives uniquement. Ne saisissez et ne déposez aucune donnée réelle : "
               "cette instance est hébergée hors de votre infrastructure et son contenu est effacé à chaque "
               "redémarrage.", icon=":material/science:")

pages = [
    st.Page("app_pages/dashboard.py", title="Tableau de bord", icon=":material/space_dashboard:", default=True),
    st.Page("app_pages/cases.py", title="Dossiers", icon=":material/folder_open:"),
    st.Page("app_pages/deadlines.py", title="Échéances", icon=":material/event:"),
]
if can_edit(identity.role):
    pages.append(st.Page("app_pages/new_notification.py", title="Nouvelle notification",
                         icon=":material/mark_email_unread:"))
pages += [
    st.Page("app_pages/documents.py", title="Pièces", icon=":material/description:"),
    st.Page("app_pages/calculators.py", title="Calculateurs", icon=":material/calculate:"),
]
if can_admin(identity.role):
    pages += [st.Page("app_pages/settings.py", title="Paramètres", icon=":material/tune:"),
              st.Page("app_pages/audit.py", title="Journal d'audit", icon=":material/history:")]
pages.append(st.Page("app_pages/case_detail.py", title="Fiche dossier", icon=":material/gavel:", visibility="hidden"))

with st.sidebar:
    st.markdown("### Fiscalis")
    st.caption("Pilotage des contrôles et contentieux fiscaux")
sidebar_identity(identity)

st.navigation(pages).run()
footer()
