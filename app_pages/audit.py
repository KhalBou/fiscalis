"""Journal d'audit : qui a créé, modifié ou supprimé quoi, et quand (administrateurs)."""

import json
from datetime import timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.auth import can_admin
from db.models import AuditLog
from ui import components as ui
from ui.state import db, identity, today

ui.page_header("Journal d'audit", "Fiscalis", action=False)
if not can_admin(identity().role):
    st.error("Réservé aux administrateurs.", icon=":material/lock:")
    st.stop()

TABLE_LABELS = {
    "cases": "Dossiers", "entities": "Entités", "notifications": "Notifications", "deadlines": "Échéances",
    "adjustments": "Chefs de redressement", "adjustment_stages": "Suivi des chefs", "documents": "Pièces",
    "checklist_items": "Pièces à fournir", "exhibit_lists": "Bordereaux", "exhibit_items": "Lignes de bordereau",
    "events": "Chronologie", "actors": "Intervenants", "settings": "Paramètres", "users": "Utilisateurs",
    "rule_revisions": "Référentiels", "document_adjustments": "Liens pièce / chef",
}
ACTION_LABELS = {"create": "Création", "update": "Modification", "delete": "Suppression"}

c1, c2, c3, c4 = st.columns(4)
start = c1.date_input("Du", value=today() - timedelta(days=30), format="DD/MM/YYYY")
end = c2.date_input("Au", value=today(), format="DD/MM/YYYY")
tables = c3.multiselect("Objet", list(TABLE_LABELS), format_func=lambda t: TABLE_LABELS[t])
actions = c4.multiselect("Action", list(ACTION_LABELS), format_func=lambda a: ACTION_LABELS[a])

with db() as session:
    stmt = select(AuditLog).where(AuditLog.at >= pd.Timestamp(start).to_pydatetime(),
                                  AuditLog.at < pd.Timestamp(end + timedelta(days=1)).to_pydatetime())
    if tables:
        stmt = stmt.where(AuditLog.table_name.in_(tables))
    if actions:
        stmt = stmt.where(AuditLog.action.in_(actions))
    rows = [{
        "Date": log.at, "Utilisateur": log.user, "Action": ACTION_LABELS.get(log.action, log.action),
        "Objet": TABLE_LABELS.get(log.table_name, log.table_name), "N°": log.record_id,
        "Détail": json.dumps(log.changes, ensure_ascii=False)[:400],
    } for log in session.scalars(stmt.order_by(AuditLog.at.desc()).limit(2000))]

users = sorted({r["Utilisateur"] for r in rows})
who = st.multiselect("Utilisateur", users)
if who:
    rows = [r for r in rows if r["Utilisateur"] in who]
st.caption(f"{len(rows)} entrée(s) (2 000 au plus). Le journal est alimenté automatiquement à chaque enregistrement ; "
           "il n'est pas modifiable depuis l'application.")
if rows:
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, use_container_width=True,
                 column_config={"Date": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm:ss"),
                                "Détail": st.column_config.TextColumn(width="large")})
    st.download_button("Exporter (CSV)", data=df.to_csv(index=False, sep=";").encode("utf-8-sig"),
                       file_name=f"Fiscalis_journal_{today():%Y%m%d}.csv", mime="text/csv",
                       icon=":material/download:", on_click="ignore")
