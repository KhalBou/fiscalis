"""Liste des dossiers et création d'un dossier."""

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.deadlines import calendar_fr as cal
from core.workflow import PROCEDURE_LABELS, phase
from db import services as svc
from db.models import Entity
from ui import components as ui
from ui.state import db, open_case, today

TODAY = today()
ui.page_header("Dossiers", "Fiscalis")

TRI_STATE = {"Non renseigné": None, "Oui": True, "Non": False}


@st.dialog("Nouveau dossier", width="large")
def new_case_dialog() -> None:
    with db() as session:
        entities = {e.name: e.id for e in session.scalars(select(Entity).order_by(Entity.name))}
    with st.form("new_case"):
        st.markdown("**Société contrôlée**")
        options = ["Nouvelle société…", *entities]
        entity_choice = st.selectbox("Entité", options, index=1 if entities else 0)
        c1, c2 = st.columns(2)
        new_name = c1.text_input("Raison sociale (nouvelle société)")
        siren = c2.text_input("SIREN", max_chars=9)
        st.caption("Profil utilisé pour les délais conditionnels (L. 52, L. 57 A). « Non renseigné » : "
                   "l'échéance est générée par prudence, avec un avertissement.")
        p1, p2, p3 = st.columns(3)
        l57a = p1.selectbox("Chiffre d'affaires sous les seuils L. 57 A", list(TRI_STATE))
        l52 = p2.selectbox("Chiffre d'affaires sous les seuils L. 52", list(TRI_STATE))
        titres = p3.selectbox("Titres de participation ≥ 7,6 M€", list(TRI_STATE))
        st.divider()
        st.markdown("**Dossier**")
        c1, c2 = st.columns(2)
        reference = c1.text_input("Référence interne", placeholder="VC-2026-01")
        procedure = c2.selectbox("Type de procédure", list(PROCEDURE_LABELS),
                                 format_func=lambda p: PROCEDURE_LABELS[p])
        title = st.text_input("Intitulé", placeholder="Vérification de comptabilité IS et TVA 2022-2023")
        c1, c2, c3 = st.columns(3)
        taxes = c1.text_input("Impôts", placeholder="IS, TVA")
        periods = c2.text_input("Exercices / périodes", placeholder="2022, 2023")
        opened_on = c3.date_input("Date d'ouverture", value=TODAY, format="DD/MM/YYYY")
        c1, c2, c3 = st.columns(3)
        office = c1.text_input("Service vérificateur")
        owner = c2.text_input("Responsable interne")
        counsel = c3.text_input("Conseil externe")
        submitted = st.form_submit_button("Créer le dossier", type="primary")
    if submitted:
        if not reference or not title:
            st.error("La référence et l'intitulé sont obligatoires.")
            return
        if entity_choice == options[0] and not new_name:
            st.error("Indiquez la raison sociale de la nouvelle société.")
            return
        try:
            with db() as session:
                if entity_choice == options[0]:
                    entity = svc.create_entity(session, new_name, siren=siren or None,
                                               revenue_under_l57a=TRI_STATE[l57a], revenue_under_l52=TRI_STATE[l52],
                                               securities_over_7_6m=TRI_STATE[titres])
                else:
                    entity = session.get(Entity, entities[entity_choice])
                case = svc.create_case(session, entity=entity, reference=reference.strip(), title=title.strip(),
                                       procedure_type=procedure, opened_on=opened_on, taxes=taxes or None,
                                       periods=periods or None, tax_office=office or None, owner=owner or None,
                                       external_counsel=counsel or None)
                case_id = case.id
        except svc.ServiceError as exc:
            st.error(str(exc))
            return
        st.toast("Dossier créé.", icon=":material/check:")
        open_case(case_id)


top_left, top_right = st.columns([3, 1], vertical_alignment="bottom")
with top_left:
    show_closed = st.toggle("Afficher les dossiers clos", value=False)
with top_right:
    if st.button("Nouveau dossier", icon=":material/create_new_folder:", width="stretch"):
        new_case_dialog()

with db() as session:
    cases = svc.list_cases(session, include_closed=show_closed)
    data = []
    for c in cases:
        nxt = svc.next_deadline(c, TODAY)
        data.append({
            "id": c.id,
            "Référence": c.reference,
            "Dossier": c.title,
            "Entité": c.entity.name,
            "Procédure": PROCEDURE_LABELS.get(c.procedure_type, c.procedure_type),
            "Phase": phase(c.phase).label,
            "Prochaine échéance": f"{cal.format_date_fr(nxt.display_date)} — {nxt.label}" if nxt and nxt.display_date
            else "—",
            "Enjeu contesté": svc.case_stake(c)["total"],
            "Responsable": c.owner or "",
        })

if not data:
    ui.card('<div class="fx-next-title">Aucun dossier</div><div class="fx-muted">Créez votre premier dossier '
            "avec le bouton « Nouveau dossier ».</div>")
else:
    df = pd.DataFrame(data)
    event = st.dataframe(
        df.drop(columns=["id"]),
        hide_index=True,
        use_container_width=True,
        on_select="rerun",
        selection_mode="single-row",
        column_config={"Enjeu contesté": st.column_config.NumberColumn(format="%.0f €")},
    )
    st.caption("Sélectionnez une ligne pour ouvrir la fiche du dossier.")
    selected = event.selection.rows if event and event.selection else []
    if selected:
        open_case(int(df.iloc[selected[0]]["id"]))
