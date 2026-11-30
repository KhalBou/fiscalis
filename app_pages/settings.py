"""Paramètres : marge de sécurité, rappels, utilisateur, IA ; consultation du référentiel des délais."""

import pandas as pd
import streamlit as st

from core.deadlines import calendar_fr as cal
from db import services as svc
from ui import components as ui
from ui.state import db

ui.page_header("Paramètres", "Fiscalis", action=False)

with db() as session:
    settings = svc.get_settings(session)

tab_general, tab_rules = st.tabs(["Général", "Référentiel des délais"])

with tab_general:
    with st.form("settings"):
        c1, c2 = st.columns(2)
        user_name = c1.text_input("Nom de l'utilisateur (journal d'audit)", value=settings.user_name,
                                  help="Remplacé par l'authentification à l'itération 5.")
        margin = c2.number_input("Marge de sécurité (jours ouvrés)", min_value=0, max_value=30,
                                 value=settings.safety_margin,
                                 help="Date de sécurité = date légale moins cette marge. S'applique aux échéances "
                                      "calculées après la modification.")
        reminders = c1.multiselect("Rappels avant échéance (jours)", [60, 45, 30, 21, 15, 10, 7, 5, 3, 2, 1],
                                   default=settings.reminder_days)
        imminent = c2.number_input("Seuil « imminente » (jours)", min_value=1, max_value=30,
                                   value=settings.imminent_days)
        st.toggle("Analyse assistée par IA", value=False, disabled=True,
                  help="Désactivée. Disponible à l'itération 3, uniquement sur action explicite, et désactivable "
                       "globalement : les données couvertes par le secret ne quittent pas le serveur sans votre "
                       "accord.")
        if st.form_submit_button("Enregistrer", type="primary"):
            with db() as session:
                svc.save_setting(session, "user_name", user_name.strip() or "Utilisateur")
                svc.save_setting(session, "safety_margin", int(margin))
                svc.save_setting(session, "reminder_days", sorted(reminders, reverse=True))
                svc.save_setting(session, "imminent_days", int(imminent))
            st.toast("Paramètres enregistrés (modification tracée au journal d'audit).", icon=":material/check:")

with tab_rules:
    rules = svc.rules()
    st.caption(f"Référentiel version {rules.version}, mis à jour le {cal.format_date_fr(rules.mis_a_jour_le)}. "
               "Édition dans l'application et historique des modifications : itération 2. Décisions de computation : "
               "docs/DECISIONS_JURIDIQUES.md.")
    data = [{
        "Identifiant": r.id,
        "Règle": r.libelle,
        "Durée": r.duree.unite.value if r.duree.unite.value in ("aucun",) else (
            f"{r.duree.annees} an(s) (31/12)" if r.duree.unite.value == "fin_annee"
            else f"{r.duree.valeur} {r.duree.unite.value.replace('_', ' ')}"),
        "Franc": r.computation.franc.statut.value,
        "Report": r.computation.report.statut.value,
        "Sources": r.sources_label(),
        "Vérifiée le": cal.format_date_fr(r.last_verified),
        "Statut": "à confirmer" if r.to_confirm else "vérifiée",
    } for r in rules.regles]
    df = pd.DataFrame(data)
    only_unconfirmed = st.toggle("Afficher seulement les règles à confirmer")
    if only_unconfirmed:
        df = df[df["Statut"] == "à confirmer"]
    st.dataframe(df, hide_index=True, use_container_width=True)
