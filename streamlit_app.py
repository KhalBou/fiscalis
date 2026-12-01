"""Fiscalis — point d'entrée : thème, navigation, pied de page."""

from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Fiscalis", page_icon=":material/balance:", layout="wide")

from core.auth import can_admin, can_edit  # noqa: E402
from ui.auth import authenticate, sidebar_identity  # noqa: E402
from ui.components import footer  # noqa: E402
from ui.state import bootstrap, configure_demo_storage, demo_mode  # noqa: E402
from ui.theme import inject_theme, palette  # noqa: E402

configure_demo_storage()
inject_theme()
_mode = "dark" if palette()["bg"] != "#FAFAF7" else "light"
_assets = Path(__file__).parent / "assets"
st.logo(str(_assets / f"logo_{_mode}.svg"), icon_image=str(_assets / "mark.svg"), size="large")
identity = authenticate()
bootstrap()

if demo_mode():
    st.html('<div class="fx-demo"><span class="pill">Démo</span><span><b>Données fictives uniquement.</b> '
            "Ne saisissez et ne déposez aucune donnée réelle : cette instance est hébergée hors de votre "
            "infrastructure et son contenu peut être effacé à tout moment.</span></div>")

pages: list = []
if demo_mode():
    pages.append(st.Page("app_pages/tour.py", title="Présentation", icon=":material/auto_awesome:", default=True))
pages += [
    st.Page("app_pages/dashboard.py", title="Tableau de bord", icon=":material/space_dashboard:",
            default=not demo_mode()),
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

sidebar_identity(identity)

st.navigation(pages).run()
footer()
