"""Liste des échéances, filtrable."""

import pandas as pd
import streamlit as st

from core.deadlines import calendar_fr as cal
from core.deadlines.engine import STATUS_LABELS_FR, DeadlineStatus, countdown_label
from core.exports.excel import deadlines_workbook
from db import services as svc
from ui import components as ui
from ui.calendar_export import calendar_items, ics_button
from ui.state import db, open_case, today

TODAY = today()
ui.page_header("Échéances", "Fiscalis")

with db() as session:
    settings = svc.get_settings(session)
    rows = []
    all_deadlines = svc.active_deadlines(session)
    calendar = calendar_items(all_deadlines)
    for d in all_deadlines:
        status = svc.status_of(d, TODAY, settings.imminent_days)
        rows.append({
            "case_id": d.case_id,
            "Date mise en avant": d.display_date,
            "Compte à rebours": countdown_label(d.display_date, TODAY) if d.display_date and not d.done else "",
            "Échéance": d.label,
            "Nature": ui.KIND_LABELS[d.kind],
            "Dossier": d.case.reference,
            "Entité": d.case.entity.name,
            "Date légale": d.legal_date,
            "Statut": STATUS_LABELS_FR[status],
            "À confirmer": "oui" if d.to_confirm else "",
            "Sources": d.sources,
            "_status": status,
        })

if not rows:
    st.caption("Aucune échéance. Enregistrez une notification pour calculer les délais.")
    st.stop()

df = pd.DataFrame(rows)
c1, c2, c3 = st.columns(3)
default_status = [STATUS_LABELS_FR[s] for s in (DeadlineStatus.DEPASSEE, DeadlineStatus.IMMINENTE,
                                                DeadlineStatus.A_VENIR)]
statuses = c1.multiselect("Statut", [STATUS_LABELS_FR[s] for s in DeadlineStatus], default=default_status)
kinds = c2.multiselect("Nature", sorted(df["Nature"].unique()))
case_filter = c3.multiselect("Dossier", sorted(df["Dossier"].unique()))

view = df[df["Statut"].isin(statuses)] if statuses else df
if kinds:
    view = view[view["Nature"].isin(kinds)]
if case_filter:
    view = view[view["Dossier"].isin(case_filter)]
view = view.sort_values("Date mise en avant", na_position="last")

st.caption("Date mise en avant : date de sécurité pour un délai à respecter, date prudente pour une ouverture ou un "
           "délai de l'administration. Le détail du calcul figure dans la fiche du dossier.")
event = st.dataframe(
    view.drop(columns=["case_id", "_status"]),
    hide_index=True,
    use_container_width=True,
    on_select="rerun",
    selection_mode="single-row",
    column_config={
        "Date mise en avant": st.column_config.DateColumn(format="DD/MM/YYYY"),
        "Date légale": st.column_config.DateColumn(format="DD/MM/YYYY"),
        "Sources": st.column_config.TextColumn(width="medium"),
    },
)
selected = event.selection.rows if event and event.selection else []
if selected:
    open_case(int(view.iloc[selected[0]]["case_id"]))
st.caption(f"{len(view)} échéance(s) affichée(s) · aujourd'hui {cal.format_date_long_fr(TODAY)}")
export_rows = [{"case": r["Dossier"], "entity": r["Entité"], "label": r["Échéance"], "kind": r["Nature"],
                "display": r["Date mise en avant"], "legal": r["Date légale"], "status": r["Statut"],
                "to_confirm": r["À confirmer"], "sources": r["Sources"]} for r in view.to_dict("records")]
c_ics, c_xlsx, _ = st.columns([1, 1.3, 2])
with c_ics:
    selected_cases = set(view["Dossier"])
    ics_button([i for i in calendar if i.case_reference in selected_cases], reminder_days=settings.reminder_days,
               filename=f"Fiscalis_echeances_{TODAY:%Y%m%d}.ics", key="ics_all", today=TODAY)
c_xlsx.download_button("Exporter la sélection (Excel)", data=lambda: deadlines_workbook(export_rows, TODAY),
                   file_name=f"Fiscalis_echeances_{TODAY:%Y%m%d}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   icon=":material/table_view:", on_click="ignore")
