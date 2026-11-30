"""Pièces (GED) — itération 2."""

import streamlit as st

from ui import components as ui

ui.page_header("Pièces", "Fiscalis")
st.info(
    "La gestion documentaire arrive à l'itération 2 : dépôt des pièces, arborescence Dossier / Phase / Catégorie / "
    "Chef de redressement, recherche plein texte, aperçu PDF, hash SHA-256 et bordereau de communication numéroté.",
    icon=":material/description:",
)
