"""Onglet « Chefs de redressement » : tableau, suivi par étape, risque, export Excel."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core.adjustments import STAGE_LABELS, STAGE_SHORT, STAGES, STATUS_LABELS, Stage, StageStatus
from core.deadlines.engine import STATUS_LABELS_FR
from core.exports.excel import case_workbook
from db import adjustments as adj_svc
from db import checklists as chk
from db import services as svc
from db.models import Adjustment, Case
from ui import components as ui
from ui.state import db

POSITIONS = {"conteste": "Contesté", "partiel": "Partiellement contesté", "accepte": "Accepté"}
STATUS_BY_LABEL = {v: k.value for k, v in STATUS_LABELS.items()}


def render(case_id: int, today: date, settings: svc.AppSettings) -> None:
    with db() as session:
        case = session.get(Case, case_id)
        alerts = adj_svc.case_alerts(case)
    if alerts:
        rows = [ui.deadline_row(None, a.message, f"{a.adjustment}" + (f" · {a.source}" if a.source else ""), today,
                                done=True, right_html=ui.badge("Alerte", a.severity)) for a in alerts]
        st.markdown(f"**Alertes de cohérence ({len(alerts)})**")
        ui.rows_container(rows)
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    view = c1.segmented_control("Vue", ["Tableau", "Suivi par étape", "Risque"], default="Tableau",
                                label_visibility="collapsed", key="adj_view")
    with c2:
        _export_button(case_id, today, settings)
    if view == "Suivi par étape":
        _tracking(case_id, today)
    elif view == "Risque":
        _risk(case_id, settings)
    else:
        _table(case_id)


# --------------------------------------------------------------------------- tableau


def _table(case_id: int) -> None:
    lib = chk.library()
    cols = ["title", "nature_code", "tax", "fiscal_year", "legal_basis", "duties", "interest", "penalty_rate",
            "penalties", "position", "success_probability", "provision", "status", "argument"]
    with db() as session:
        case = session.get(Case, case_id)
        df = pd.DataFrame([{c: getattr(a, c) for c in ["id", *cols]} for a in case.adjustments],
                          columns=["id", *cols])
    df["nature_code"] = [lib.labels.get(c, "") if c else "" for c in df["nature_code"]]
    df["position"] = [POSITIONS.get(p, p) if p else "" for p in df["position"]]
    for c in ("duties", "interest", "penalties", "penalty_rate", "provision"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    edited = st.data_editor(
        df, num_rows="dynamic", hide_index=True, use_container_width=True, key="adjustments",
        column_config={
            "id": None,
            "title": st.column_config.TextColumn("Chef de redressement", required=True),
            "nature_code": st.column_config.SelectboxColumn("Nature", options=["", *lib.labels.values()],
                                                            help="Détermine les pièces à fournir"),
            "tax": st.column_config.SelectboxColumn("Impôt", options=["IS", "TVA", "RAS", "CVAE", "IR", "Autre"]),
            "fiscal_year": st.column_config.TextColumn("Exercice"),
            "legal_basis": st.column_config.TextColumn("Base légale invoquée"),
            "duties": st.column_config.NumberColumn("Droits (€)", format="%.0f"),
            "interest": st.column_config.NumberColumn("Intérêts (€)", format="%.0f"),
            "penalty_rate": st.column_config.NumberColumn("Majoration (%)", format="%.0f"),
            "penalties": st.column_config.NumberColumn("Majorations (€)", format="%.0f"),
            "position": st.column_config.SelectboxColumn("Position", options=list(POSITIONS.values())),
            "success_probability": st.column_config.SelectboxColumn("Succès", options=["faible", "moyenne", "forte"],
                                                                     help="Probabilité de succès du contribuable"),
            "provision": st.column_config.NumberColumn("Provision (€)", format="%.0f"),
            "status": st.column_config.TextColumn("Statut"),
            "argument": st.column_config.TextColumn("Argumentaire", width="large"),
        },
    )
    if st.button("Enregistrer les chefs de redressement", icon=":material/save:"):
        label_to_code = {v: k for k, v in lib.labels.items()}
        position_codes = {v: k for k, v in POSITIONS.items()}
        with db() as session:
            case = session.get(Case, case_id)
            keep_ids = set()
            for row in edited.to_dict("records"):
                if not row.get("title"):
                    continue
                values = {c: (None if pd.isna(row[c]) else row[c]) for c in cols}
                values["nature_code"] = label_to_code.get(values["nature_code"] or "") or (
                    lib.suggest(values["title"], values["legal_basis"]))
                values["position"] = position_codes.get(values["position"] or "", "conteste")
                if pd.notna(row.get("id")):
                    adj = session.get(Adjustment, int(row["id"]))
                    for k, v in values.items():
                        setattr(adj, k, v)
                    keep_ids.add(adj.id)
                else:
                    keep_ids.add(svc.add_adjustment(session, case, **values).id)
            for adj in list(case.adjustments):
                if adj.id not in keep_ids:
                    session.delete(adj)
        st.toast("Chefs de redressement enregistrés.", icon=":material/check:")
        st.rerun()


# --------------------------------------------------------------------------- suivi par étape


def _tracking(case_id: int, today: date) -> None:
    with db() as session:
        case = session.get(Case, case_id)
        chefs = [(a.id, a.title, {s.stage: (s.status, s.duties, s.motivated, s.decided_on, s.note) for s in a.stages})
                 for a in case.adjustments]
    if not chefs:
        st.caption("Saisissez d'abord les chefs de redressement (vue « Tableau »).")
        return
    matrix = pd.DataFrame(
        [[title, *[STATUS_LABELS[StageStatus(st_[0])] if (st_ := stages.get(s.value)) else "—" for s in STAGES]]
         for _, title, stages in chefs],
        columns=["Chef de redressement", *[STAGE_SHORT[s] for s in STAGES]],
    )
    st.dataframe(matrix, hide_index=True, use_container_width=True)
    if any(not stages for _, _, stages in chefs) and st.button(
            "Ouvrir le suivi au stade de la proposition de rectification", icon=":material/flag:",
            help="Crée l'étape « Proposition de rectification » (maintenu, droits du tableau) pour les chefs sans "
                 "étape."):
        with db() as session:
            n = adj_svc.initialize_from_pr(session, session.get(Case, case_id), today)
        st.toast(f"{n} chef(s) ouvert(s).", icon=":material/check:")
        st.rerun()

    st.markdown("#### Mettre à jour une étape")
    labels = {title: adj_id for adj_id, title, _ in chefs}
    c1, c2 = st.columns(2)
    chef = c1.selectbox("Chef de redressement", list(labels))
    stage = c2.selectbox("Étape", [s.value for s in STAGES], format_func=lambda s: STAGE_LABELS[Stage(s)])
    current = next(stages for adj_id, _, stages in chefs if adj_id == labels[chef]).get(stage)
    with st.form(f"stage_{labels[chef]}_{stage}"):
        c1, c2, c3 = st.columns(3)
        status_labels = list(STATUS_BY_LABEL)
        status = c1.selectbox("Situation", status_labels,
                              index=status_labels.index(STATUS_LABELS[StageStatus(current[0])]) if current else 0)
        duties = c2.number_input("Droits en jeu à ce stade (€)", min_value=0.0, step=1000.0,
                                 value=float(current[1]) if current and current[1] is not None else 0.0)
        decided_on = c3.date_input("Date de l'acte", value=current[3] if current else None, format="DD/MM/YYYY")
        motivated = None
        if stage == Stage.ROC.value:
            choice = st.radio("Réponse de l'administration motivée sur ce chef ?", ["Non renseigné", "Oui", "Non"],
                              index={None: 0, True: 1, False: 2}[current[2] if current else None], horizontal=True)
            motivated = {"Non renseigné": None, "Oui": True, "Non": False}[choice]
        note = st.text_input("Note", value=current[4] or "" if current else "")
        c1, c2, _ = st.columns([1, 1, 2])
        save = c1.form_submit_button("Enregistrer l'étape", type="primary")
        remove = c2.form_submit_button("Supprimer l'étape", disabled=current is None)
    if save or remove:
        with db() as session:
            adj = session.get(Adjustment, labels[chef])
            if remove:
                adj_svc.remove_stage(session, adj, stage)
            else:
                adj_svc.set_stage(session, adj, stage, status=STATUS_BY_LABEL[status], duties=duties,
                                  motivated=motivated, decided_on=decided_on, note=note or None)
        st.toast("Suivi mis à jour.", icon=":material/check:")
        st.rerun()


# --------------------------------------------------------------------------- risque


def _risk(case_id: int, settings: svc.AppSettings) -> None:
    with db() as session:
        summary = adj_svc.case_risk(session, session.get(Case, case_id))
    probs = settings.success_probabilities
    st.caption("Probabilités de succès du contribuable retenues (Paramètres) : " + ", ".join(
        f"{k} {round(v * 100)} %" for k, v in probs.items()) + ". Hypothèses de travail, à apprécier au cas par cas.")
    c1, c2, c3 = st.columns(3)
    with c1:
        ui.kpi_card("Enjeu", ui.euros(float(summary.total_at_stake)), "droits, intérêts et majorations")
    with c2:
        ui.kpi_card("Risque — valeur attendue", ui.euros(float(summary.total_expected)),
                    "enjeu × (1 − probabilité de succès)", index=1)
    with c3:
        ui.kpi_card("Montant le plus probable", ui.euros(float(summary.total_most_likely)),
                    f"provisionné : {ui.euros(float(summary.total_provision))}", index=2)
    if summary.unassessed:
        st.warning("Probabilité non renseignée (risque total retenu par prudence) : " + " ; ".join(summary.unassessed),
                   icon=":material/help:")
    st.dataframe(pd.DataFrame([{
        "Chef de redressement": line.title, "Enjeu (€)": float(line.at_stake),
        "Probabilité de succès": f"{round(line.success_probability * 100)} %" if line.success_probability is not None
        else "—",
        "Risque attendu (€)": float(line.expected_risk), "Montant le plus probable (€)": float(line.most_likely),
        "Provision (€)": float(line.provision) if line.provision is not None else None,
    } for line in summary.lines]), hide_index=True, use_container_width=True, column_config={
        c: st.column_config.NumberColumn(format="%.0f €") for c in ("Enjeu (€)", "Risque attendu (€)",
                                                                     "Montant le plus probable (€)", "Provision (€)")})
    st.caption("IFRIC 23 admet deux méthodes (valeur attendue ou montant le plus probable) ; le choix de la méthode, "
               "les probabilités et la provision relèvent de l'appréciation de l'entreprise et de ses conseils.")


# --------------------------------------------------------------------------- export


def _export_button(case_id: int, today: date, settings: svc.AppSettings) -> None:
    def build() -> bytes:
        lib = chk.library()
        with db() as session:
            case = session.get(Case, case_id)
            adjustments = [{
                "title": a.title, "nature": lib.labels.get(a.nature_code or "", None), "tax": a.tax,
                "fiscal_year": a.fiscal_year, "legal_basis": a.legal_basis, "duties": a.duties,
                "interest": a.interest, "penalty_rate": a.penalty_rate, "penalties": a.penalties,
                "position": POSITIONS.get(a.position, a.position), "success_probability": a.success_probability,
                "provision": a.provision, "status": a.status, "argument": a.argument,
            } for a in case.adjustments]
            matrix = [[STATUS_LABELS[StageStatus(s.status)] if (s := next((x for x in a.stages if x.stage == st_.value),
                                                                          None)) else "" for st_ in STAGES]
                      for a in case.adjustments]
            summary = adj_svc.case_risk(session, case)
            deadlines = [{
                "label": d.label, "kind": ui.KIND_LABELS[d.kind], "display": d.display_date, "legal": d.legal_date,
                "status": STATUS_LABELS_FR[svc.status_of(d, today, settings.imminent_days)], "sources": d.sources,
            } for d in sorted(case.deadlines, key=lambda d: d.display_date or date.max) if not d.superseded]
            label = f"{case.reference} — {case.title}"
        risk = [{"title": line.title, "at_stake": float(line.at_stake),
                 "probability": f"{round(line.success_probability * 100)} %" if line.success_probability is not None
                 else "non renseignée",
                 "expected": float(line.expected_risk), "most_likely": float(line.most_likely),
                 "provision": float(line.provision) if line.provision is not None else None}
                for line in summary.lines]
        return case_workbook(case_label=label, adjustments=adjustments,
                             stage_labels=[STAGE_LABELS[s] for s in STAGES], stage_matrix=matrix, risk_lines=risk,
                             deadlines=deadlines, generated_on=today)

    st.download_button("Export Excel", data=build, file_name=f"Fiscalis_dossier_{case_id}_{today:%Y%m%d}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       icon=":material/table_view:", on_click="ignore", key="xlsx_case", width="stretch")
