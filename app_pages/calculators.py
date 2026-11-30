"""Calculateurs — itération 4."""

import streamlit as st

from ui import components as ui

ui.page_header("Calculateurs", "Fiscalis")
st.info(
    "Les calculateurs arrivent à l'itération 4 : intérêt de retard (CGI art. 1727, réductions L. 62 et 1727 V), "
    "majorations (CGI art. 1728 et 1729, taux à confirmer avant mise en production) et simulateur de risque par chef "
    "de redressement (provision IFRIC 23 / IAS 37 ou PCG).",
    icon=":material/calculate:",
)
