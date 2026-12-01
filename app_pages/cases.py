"""Liste des dossiers et création d'un dossier."""

from html import escape

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.deadlines import calendar_fr as cal
from core.deadlines.engine import countdown_label, days_left
from core.workflow import PROCEDURE_LABELS, StepState, phase, stepper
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


top_left, top_mid, top_right = st.columns([1.6, 1.4, 1], vertical_alignment="bottom")
with top_left:
    show_closed = st.toggle("Afficher les dossiers clos", value=False)
with top_mid:
    view = st.segmented_control("Affichage", ["Cartes", "Tableau"], default="Cartes",
                                label_visibility="collapsed") or "Cartes"
with top_right:
    if st.button("Nouveau dossier", icon=":material/create_new_folder:", width="stretch"):
        new_case_dialog()

with db() as session:
    cases = svc.list_cases(session, include_closed=show_closed)
    data = []
    for c in cases:
        nxt = svc.next_deadline(c, TODAY)
        steps = stepper(c.phase)
        done_steps = sum(1 for _, state in steps if state is not StepState.TODO)
        data.append({
            "_progress": done_steps / len(steps) if steps else 0,
            "_next_date": nxt.display_date if nxt else None,
            "_next_label": nxt.label if nxt else None,
            "_status": c.status,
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
elif view == "Cartes":
    cols = st.columns(3, gap="medium")
    for index, row in enumerate(data):
        with cols[index % 3], st.container(key=f"casecard_{row['id']}"):
            nd = row["_next_date"]
            if nd:
                n = days_left(nd, TODAY)
                tone = ui.tone_for_days(n)
                next_value = (f'<div class="v {tone}">{cal.format_date_fr(nd)} '
                              f'{ui.badge(countdown_label(nd, TODAY), tone)}</div>')
                next_label = f'<div class="fx-case-next">{escape(row["_next_label"] or "")}</div>'
            else:
                next_value = '<div class="v">—</div>'
                next_label = '<div class="fx-case-next">Aucun délai en cours</div>'
            status = ui.badge("Clos", "neutral") if row["_status"] == "clos" else ui.badge(row["Procédure"], "accent")
            stake = ui.euros(row["Enjeu contesté"]) if row["Enjeu contesté"] else "—"
            pct = 100 if row["_status"] == "clos" else round(row["_progress"] * 100)
            ui.html(
                f'<div class="fx-case-head"><div class="fx-case-ref">{escape(row["Référence"])}</div>{status}</div>'
                f'<div class="fx-case-title">{escape(row["Dossier"])}</div>'
                f'<div class="fx-case-entity">{escape(row["Entité"])}'
                f'{" · " + escape(row["Responsable"]) if row["Responsable"] else ""}</div>'
                f'<div class="fx-progress" title="Avancement de la procédure"><span style="width:{pct}%"></span></div>'
                f'<div class="fx-case-phase"><span>{escape(row["Phase"])}</span><span>{pct} %</span></div>'
                f'<div class="fx-case-grid"><div><div class="k">Prochaine échéance</div>{next_value}{next_label}</div>'
                f'<div><div class="k">Enjeu contesté</div><div class="v">{stake}</div>'
                f"</div></div>"
            )
            if st.button("Ouvrir la fiche", key=f"open_{row['id']}", icon=":material/arrow_forward:",
                         type="tertiary"):
                open_case(row["id"])
else:
    df = pd.DataFrame(data).drop(columns=["_progress", "_next_date", "_next_label", "_status"])
    event = st.dataframe(
        df.drop(columns=["id"]),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        column_config={"Enjeu contesté": st.column_config.NumberColumn(format="%.0f €")},
    )
    st.caption("Sélectionnez une ligne pour ouvrir la fiche du dossier.")
    selected = event.selection.rows if event and event.selection else []
    if selected:
        open_case(int(df.iloc[selected[0]]["id"]))
