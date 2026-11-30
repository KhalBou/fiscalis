"""Onglet « Pièces » de la fiche dossier : arborescence, pièces à fournir, bordereaux, dépôt."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core import documents as docs
from core.checklist import STATUS_LABELS, ChecklistStatus
from core.deadlines import calendar_fr as cal
from core.exports.bordereau import Exhibit, ExhibitSheet, to_docx, to_pdf
from core.workflow import PHASES
from db import checklists as chk
from db import ged
from db import services as svc
from db.models import Adjustment, Case, ChecklistItem, Document, ExhibitList
from ui import components as ui
from ui.ged_widgets import PHASE_LABELS, document_card, upload_form
from ui.state import db

RECIPIENTS = [
    "Administration (service vérificateur)",
    "Supérieur hiérarchique / interlocuteur",
    "Commission départementale des impôts",
    "Commission nationale des impôts",
    "Comité de l'abus de droit fiscal",
    "Tribunal administratif",
    "Cour administrative d'appel",
    "Conseil d'État",
]
STATUS_BY_LABEL = {v: k.value for k, v in STATUS_LABELS.items()}


def render(case_id: int, today: date, user: str) -> None:
    view = st.segmented_control("Vue", ["Arborescence", "Pièces à fournir", "Bordereaux", "Déposer"],
                                default="Arborescence", label_visibility="collapsed", key="ged_view")
    if view == "Pièces à fournir":
        _checklists(case_id, today)
    elif view == "Bordereaux":
        _exhibits(case_id, today, user)
    elif view == "Déposer":
        upload_form(case_id, "case", user=user)
    else:
        _tree(case_id)


# --------------------------------------------------------------------------- arborescence


def _tree(case_id: int) -> None:
    with db() as session:
        case = session.get(Case, case_id)
        tree = {p: {c: {chef: [d.id for d in ds] for chef, ds in chefs.items()} for c, chefs in cats.items()}
                for p, cats in ged.tree(case).items()}
        notifications = [(n.received_on, n.title, n.reception_confirmed) for n in case.notifications]
    if not tree:
        ui.card('<div class="fx-kpi-label">Aucune pièce</div><div class="fx-muted">Déposez les notifications, '
                "courriers et justificatifs du dossier depuis la vue « Déposer ».</div>")
    order = [p.code for p in PHASES]
    for p_index, phase_code in enumerate(sorted(tree, key=lambda p: order.index(p) if p in order else 999)):
        n_docs = len({i for cats in tree[phase_code].values() for ids in cats.values() for i in ids})
        st.markdown(f"#### {PHASE_LABELS.get(phase_code, phase_code)} · {n_docs} pièce(s)")
        for c_index, (cat_code, chefs) in enumerate(sorted(tree[phase_code].items(),
                                                           key=lambda kv: docs.CATEGORY_LABELS[kv[0]])):
            st.caption(docs.CATEGORY_LABELS[cat_code].upper())
            for h_index, (chef, ids) in enumerate(sorted(chefs.items())):
                if len(chefs) > 1 or chef != "Sans chef de redressement":
                    st.markdown(f"**{chef}**")
                for doc_id in ids:
                    document_card(doc_id, f"t{p_index}_{c_index}_{h_index}_{doc_id}")
    if notifications:
        with st.expander(f"Notifications enregistrées ({len(notifications)})"):
            for received, title, confirmed in sorted(notifications, key=lambda n: n[0] or date.min, reverse=True):
                state = "date confirmée" if confirmed else "date à confirmer"
                st.caption(f"{cal.format_date_fr(received) if received else '—'} · {title} · {state}")


# --------------------------------------------------------------------------- pièces à fournir


def _checklists(case_id: int, today: date) -> None:
    lib = chk.library()
    with db() as session:
        case = session.get(Case, case_id)
        adjustments = [(a.id, a.title, a.nature_code or lib.suggest(a.title, a.legal_basis),
                        chk.needs_penalty_pieces(a)) for a in case.adjustments]
        nxt = svc.next_deadline(case, today)
        deadline_label = (f"{nxt.label} — date de sécurité {cal.format_date_fr(nxt.safety_date)}"
                          if nxt and nxt.safety_date else None)
        margin = svc.get_settings(session).checklist_margin

    if not adjustments:
        st.info("Saisissez d'abord les chefs de redressement (onglet « Chefs de redressement ») : la liste des "
                "pièces est générée par nature de chef.", icon=":material/checklist:")
    else:
        st.caption(f"Les dates cibles sont calées sur la prochaine échéance ({deadline_label or 'aucune échéance'}) "
                   f"moins {margin} jours ouvrés (paramétrable).")
        with st.form("gen_checklist"):
            codes = list(lib.labels)
            rows = []
            for adj_id, title, suggested, penalties in adjustments:
                c1, c2 = st.columns([2, 1.4])
                c1.markdown(f"**{title}**" + ("  \n*pièces relatives aux pénalités incluses*" if penalties else ""))
                choice = c2.selectbox("Nature", ["—", *codes], key=f"nat_{adj_id}",
                                      index=codes.index(suggested) + 1 if suggested in codes else 0,
                                      format_func=lambda c: "À préciser" if c == "—" else lib.labels[c],
                                      label_visibility="collapsed")
                rows.append((adj_id, choice))
            owner = st.text_input("Responsable interne des pièces", placeholder="Juriste fiscal")
            if st.form_submit_button("Générer les pièces à fournir", icon=":material/playlist_add:"):
                created, skipped = 0, []
                with db() as session:
                    for adj_id, choice in rows:
                        adj = session.get(Adjustment, adj_id)
                        if choice == "—":
                            skipped.append(adj.title)
                            continue
                        created += len(chk.generate_for_adjustment(session, adj, nature_code=choice,
                                                                   owner=owner or None, today=today))
                if skipped:
                    st.warning("Nature à préciser pour : " + " ; ".join(skipped))
                st.toast(f"{created} pièce(s) ajoutée(s) à la liste.", icon=":material/check:")
                st.rerun()

    with db() as session:
        case = session.get(Case, case_id)
        items = sorted(case.checklist_items, key=lambda i: (i.adjustment.title if i.adjustment else "~", i.id))
        doc_titles = {d.id: f"{d.title} (v{d.version})" for d in case.documents if d.is_current}
        data = [{
            "id": i.id,
            "Pièce": i.label,
            "Chef de redressement": i.adjustment.title if i.adjustment else "—",
            "Responsable": i.owner or "",
            "Date cible": i.target_date,
            "Statut": STATUS_LABELS[ChecklistStatus(i.status)],
            "Pièce GED": doc_titles.get(i.document_id, "") if i.document_id else "",
            "Notes": i.notes or "",
        } for i in items]
        done, total = chk.progress(items)
    if not data:
        return
    st.progress(done / total if total else 0.0, text=f"{done} pièce(s) reçue(s) sur {total}")
    df = pd.DataFrame(data)
    late = df[(df["Statut"] == STATUS_LABELS[ChecklistStatus.A_DEMANDER]) & df["Date cible"].notna()
              & (df["Date cible"] < today)]
    if not late.empty:
        st.warning(f"{len(late)} pièce(s) non reçue(s) dont la date cible est dépassée.", icon=":material/schedule:")
    edited = st.data_editor(
        df, hide_index=True, use_container_width=True, key="checklist_editor", disabled=["Pièce",
                                                                                         "Chef de redressement"],
        column_config={
            "id": None,
            "Date cible": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Statut": st.column_config.SelectboxColumn(options=list(STATUS_BY_LABEL), required=True),
            "Pièce GED": st.column_config.SelectboxColumn(options=["", *doc_titles.values()]),
            "Notes": st.column_config.TextColumn(width="medium"),
        },
    )
    if st.button("Enregistrer la liste des pièces", icon=":material/save:"):
        by_title = {v: k for k, v in doc_titles.items()}
        with db() as session:
            for row in edited.to_dict("records"):
                item = session.get(ChecklistItem, int(row["id"]))
                item.owner = row["Responsable"] or None
                item.target_date = None if pd.isna(row["Date cible"]) else pd.Timestamp(row["Date cible"]).date()
                item.notes = row["Notes"] or None
                chk.set_status(item, STATUS_BY_LABEL[row["Statut"]])
                doc_id = by_title.get(row["Pièce GED"] or "")
                if doc_id != item.document_id:
                    chk.link_document(item, session.get(Document, doc_id) if doc_id else None)
        st.toast("Liste des pièces enregistrée.", icon=":material/check:")
        st.rerun()
    with st.expander("Ajouter une pièce hors bibliothèque"):
        with st.form("manual_item"):
            c1, c2, c3 = st.columns([2, 1, 1])
            label = c1.text_input("Pièce")
            owner = c2.text_input("Responsable")
            target = c3.date_input("Date cible", value=None, format="DD/MM/YYYY")
            if st.form_submit_button("Ajouter") and label.strip():
                with db() as session:
                    chk.add_manual_item(session, session.get(Case, case_id), label, owner=owner or None,
                                        target=target)
                st.rerun()


# --------------------------------------------------------------------------- bordereaux


def _sheet(exhibit: ExhibitList, signatory: str | None) -> ExhibitSheet:
    return ExhibitSheet(
        title=exhibit.title, recipient=exhibit.recipient, produced_on=exhibit.produced_on,
        case_reference=exhibit.case.reference, case_title=exhibit.case.title, entity=exhibit.case.entity.name,
        items=[Exhibit(i.number, i.label, i.document_date) for i in exhibit.items], signatory=signatory,
    )


def _exhibits(case_id: int, today: date, user: str) -> None:
    with db() as session:
        case = session.get(Case, case_id)
        sheets = [(e.id, _sheet(e, None)) for e in sorted(case.exhibit_lists, key=lambda e: e.id, reverse=True)]
        current = [d for d in case.documents if d.is_current]
        doc_rows = [{"id": d.id, "Inclure": False, "Ordre": None, "Pièce": d.title,
                     "Date": d.document_date, "Catégorie": docs.CATEGORY_LABELS[d.category],
                     "Confidentiel": d.is_confidential} for d in sorted(current, key=lambda d: (d.document_date
                                                                                                or date.min, d.id))]

    for ex_id, sheet in sheets:
        with st.expander(f"{sheet.title} · {sheet.recipient} · {cal.format_date_fr(sheet.produced_on)} · "
                         f"{sheet.range_label}"):
            st.dataframe(pd.DataFrame([{"N°": i.number, "Intitulé": i.label,
                                        "Date": cal.format_date_fr(i.document_date) if i.document_date else "—"}
                                       for i in sheet.items]), hide_index=True, use_container_width=True)
            base = docs.safe_download_name(f"Bordereau {sheet.title}", "x")[:-1]
            c1, c2, _ = st.columns([1, 1, 2])
            c1.download_button("Word", data=lambda s=sheet: to_docx(s), file_name=f"{base}.docx",
                               mime=docs.ALLOWED_EXTENSIONS[".docx"], key=f"bx_docx_{ex_id}",
                               icon=":material/description:", on_click="ignore")
            c2.download_button("PDF", data=lambda s=sheet: to_pdf(s), file_name=f"{base}.pdf",
                               mime="application/pdf", key=f"bx_pdf_{ex_id}", icon=":material/picture_as_pdf:",
                               on_click="ignore")

    st.markdown("#### Nouveau bordereau")
    if not doc_rows:
        st.caption("Aucune pièce dans le dossier.")
        return
    c1, c2 = st.columns([2, 1])
    recipient = c1.selectbox("Destinataire", [*RECIPIENTS, "Autre…"])
    if recipient == "Autre…":
        recipient = c1.text_input("Destinataire (autre)")
    with db() as session:
        suggested = ged.next_exhibit_number(session, session.get(Case, case_id), recipient) if recipient else 1
    start = int(c2.number_input("Numéro de la première pièce", min_value=1, value=suggested,
                                help="Numérotation continue proposée pour ce destinataire."))
    c1, c2 = st.columns([2, 1])
    title = c1.text_input("Intitulé du bordereau", value="Pièces communiquées")
    produced_on = c2.date_input("Date", value=today, format="DD/MM/YYYY")
    st.caption("Cochez les pièces et indiquez l'ordre (1, 2, 3…). Sans ordre, l'ordre chronologique est retenu.")
    selection = pd.DataFrame(doc_rows)
    selection["Ordre"] = pd.array([pd.NA] * len(selection), dtype="Int64")
    edited = st.data_editor(
        selection, hide_index=True, use_container_width=True, key="exhibit_selection",
        disabled=["Pièce", "Date", "Catégorie", "Confidentiel"],
        column_config={"id": None, "Ordre": st.column_config.NumberColumn(min_value=1, step=1),
                       "Date": st.column_config.DateColumn(format="DD/MM/YYYY")},
    )
    selected = edited[edited["Inclure"]].copy()
    allow_conf = False
    if selected["Confidentiel"].any():
        st.error("Pièces couvertes par le secret professionnel sélectionnées : leur production lève le secret.",
                 icon=":material/lock_open:")
        allow_conf = st.checkbox("Je confirme expressément la production de ces pièces confidentielles")
    if st.button("Créer le bordereau", type="primary", disabled=selected.empty or not recipient):
        selected["_o"] = selected["Ordre"].fillna(10_000)
        ordered = [int(i) for i in selected.sort_values(["_o"], kind="stable")["id"]]
        try:
            with db() as session:
                ged.create_exhibit_list(session, session.get(Case, case_id), title=title, recipient=recipient,
                                        produced_on=produced_on, document_ids=ordered, user=user, start_number=start,
                                        allow_confidential=allow_conf)
        except svc.ServiceError as exc:
            st.error(str(exc))
        else:
            st.toast("Bordereau créé : téléchargeable en Word et en PDF.", icon=":material/check:")
            st.rerun()
