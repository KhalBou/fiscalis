"""Parcours « Analyser un courrier » : dépôt → classification → validation → génération.

La date de réception n'est jamais pré-remplie : elle est saisie et confirmée par l'utilisateur.
"""

from __future__ import annotations

import os
from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy import select

from core.analysis import ai
from core.deadlines import calendar_fr as cal
from core.deadlines.engine import compute_for_trigger
from core.workflow import DIRECTION_LABELS, PROCEDURE_LABELS
from db import analysis
from db import checklists as chk
from db import services as svc
from db.models import Case, Document, Notification
from ui import components as ui
from ui.ged_widgets import document_card
from ui.state import db, open_case

STEPS = ("Dépôt", "Classification", "Validation", "Génération")
FIELD_LABELS = {
    "issued_on": "Date d'émission", "form_number": "Imprimé", "tax_office": "Service émetteur",
    "signatory": "Signataire", "fiscal_years": "Exercices", "taxes": "Impôts",
    "response_delay_text": "Délai mentionné", "penalties_summary": "Pénalités",
}


def _api_key() -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    try:
        return st.secrets.get("ANTHROPIC_API_KEY")  # .streamlit/secrets.toml, jamais versionné
    except Exception:
        return None


def _progress(slot, step: int) -> None:
    slot.progress(step / len(STEPS), text=f"Étape {step} sur {len(STEPS)} — {STEPS[step - 1]}")


def render(settings: svc.AppSettings, today: date) -> None:
    slot = st.empty()
    state = st.session_state
    with db() as session:
        cases = {f"{c.reference} — {c.title}": c.id for c in svc.list_cases(session)}
        pending = {f"{n.case.reference} · {n.title}": n.id for n in analysis.pending_analyses(session)}

    current = state.get("analysis_id")
    if current is None:
        _step_upload(slot, cases, pending, settings)
        return

    with db() as session:
        notif = session.get(Notification, current)
        if notif is None or notif.analysis_status == "validee":
            state.pop("analysis_id", None)
            st.rerun()
        result = analysis.result_of(notif) or analysis.rules_result_of(notif)
        case_id, case_ref, case_title = notif.case_id, notif.case.reference, notif.case.title
        doc_ids = list(session.scalars(select(Document.id).where(Document.notification_id == notif.id)))
        status = notif.analysis_status
        existing = svc._active_results(notif.case)
        profile = svc.case_profile(notif.case)

    c1, c2, c3 = st.columns([3, 1, 1], vertical_alignment="bottom")
    c1.markdown(f"**Dossier** : {case_ref} — {case_title}")
    if c2.button("Autre courrier", icon=":material/swap_horiz:"):
        state.pop("analysis_id", None)
        st.rerun()
    if c3.button("Abandonner", icon=":material/delete:", help="Le courrier reste dans la GED du dossier."):
        with db() as session:
            analysis.discard(session, session.get(Notification, current))
        state.pop("analysis_id", None)
        st.toast("Analyse abandonnée ; le courrier reste dans les pièces du dossier.", icon=":material/info:")
        st.rerun()
    for doc_id in doc_ids:
        document_card(doc_id, f"an{doc_id}")

    _step_classification(result, status, current, settings)
    _step_validation(slot, result, current, case_id, settings, today, existing, profile)


# --------------------------------------------------------------------------- 1. dépôt


def _step_upload(slot, cases: dict[str, int], pending: dict[str, int], settings: svc.AppSettings) -> None:
    _progress(slot, 1)
    if pending:
        st.markdown("### Courriers déposés à valider")
        for label, nid in pending.items():
            if st.button(label, key=f"resume_{nid}", icon=":material/play_arrow:", type="tertiary"):
                st.session_state["analysis_id"] = nid
                st.rerun()
        st.divider()
    st.markdown("### 1. Dépôt du courrier")
    with st.expander("Rattacher à un nouveau dossier", expanded=not cases):
        with st.form("quick_case"):
            c1, c2 = st.columns(2)
            entity_name = c1.text_input("Société contrôlée")
            reference = c2.text_input("Référence interne du dossier")
            title = c1.text_input("Intitulé du dossier")
            procedure = c2.selectbox("Type de procédure", list(PROCEDURE_LABELS),
                                     format_func=lambda p: PROCEDURE_LABELS[p])
            if st.form_submit_button("Créer le dossier"):
                if not (entity_name and reference and title):
                    st.error("Société, référence et intitulé sont obligatoires.")
                else:
                    try:
                        with db() as session:
                            entity = svc.create_entity(session, entity_name.strip())
                            svc.create_case(session, entity=entity, reference=reference.strip(),
                                            title=title.strip(), procedure_type=procedure, opened_on=date.today())
                    except svc.ServiceError as exc:
                        st.error(str(exc))
                    else:
                        st.toast("Dossier créé. Complétez son profil (seuils L. 52, L. 57 A) dans sa fiche.",
                                 icon=":material/check:")
                        st.rerun()
    if not cases:
        st.info("Créez ou choisissez d'abord un dossier.", icon=":material/folder_open:")
        return
    case_label = st.selectbox("Dossier de rattachement", list(cases))
    upload = st.file_uploader("Courrier reçu (PDF, Word, texte ou image)",
                              type=["pdf", "docx", "txt", "png", "jpg", "jpeg"])
    st.caption("Le courrier est versé à la GED du dossier et analysé localement (aucun envoi extérieur). "
               "Les PDF scannés sans texte devront être classés manuellement (OCR prévu en v2).")
    if st.button("Déposer et analyser", type="primary", icon=":material/document_scanner:", disabled=upload is None):
        try:
            with db() as session:
                notif = analysis.start_analysis(session, session.get(Case, cases[case_label]), upload.name,
                                                upload.getvalue(), user=settings.user_name)
                st.session_state["analysis_id"] = notif.id
        except svc.ServiceError as exc:
            st.error(str(exc))
        else:
            st.rerun()


# --------------------------------------------------------------------------- 2. classification


def _step_classification(result, status: str, notif_id: int, settings: svc.AppSettings) -> None:
    catalog = svc.catalog()
    st.markdown("### 2. Classification")
    source = "règles locales et IA" if result.source == "ia" else "règles locales"
    st.caption(f"Proposition issue des {source}. Rien n'est enregistré avant votre validation.")
    if result.candidates:
        top = result.candidates[0].score
        rows = [ui.deadline_row(None, catalog.get(c.code).libelle, " · ".join(c.reasons[:4]), date.today(),
                                done=True, right_html=ui.badge(f"{round(100 * c.score / top)} %",
                                                               "accent" if i == 0 else "neutral"))
                for i, c in enumerate(result.candidates[:3])]
        ui.rows_container(rows)
    for w in result.warnings:
        st.warning(w, icon=":material/warning:")
    ex = result.extraction
    values = {k: getattr(ex, k) for k in FIELD_LABELS}
    if ex.issued_on_date():
        values["issued_on"] = cal.format_date_fr(ex.issued_on_date())
    shown = {FIELD_LABELS[k]: (", ".join(v) if isinstance(v, list) else v) for k, v in values.items() if v}
    if shown:
        st.dataframe(pd.DataFrame({"Élément": list(shown), "Valeur proposée": list(shown.values())}),
                     hide_index=True, use_container_width=True)
    if ex.attention_points:
        st.markdown("**Points d'attention relevés**\n" + "\n".join(f"- {p}" for p in ex.attention_points))

    if ai.globally_disabled():
        st.caption("Analyse par IA désactivée sur ce serveur.")
    elif not settings.ai_enabled:
        st.caption("Analyse par IA désactivée (Paramètres). Les chefs de redressement se saisissent ci-dessous.")
    elif status != "analysee_ia":
        st.info("L'option IA envoie le **texte extrait** du courrier, après pseudonymisation (raison sociale, SIREN, "
                "e-mails, téléphones, IBAN), à l'API Anthropic (Claude) pour proposer le type, les chefs de "
                "redressement et les montants. Le fichier lui-même n'est pas transmis. L'envoi est tracé dans la "
                "chronologie du dossier.", icon=":material/shield:")
        if st.button("Compléter par l'IA (Claude)", icon=":material/auto_awesome:"):
            with st.spinner("Analyse en cours…"):
                try:
                    with db() as session:
                        analysis.run_ai(session, session.get(Notification, notif_id), user=settings.user_name,
                                        api_key=_api_key())
                except svc.ServiceError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()


# --------------------------------------------------------------------------- 3 et 4. validation, génération


def _adjustment_rows(result) -> pd.DataFrame:
    lib = chk.library()
    rows = [{
        "Créer": True, "Intitulé": a.title, "Base légale": a.legal_basis, "Exercice": a.fiscal_year,
        "Impôt": a.tax, "Droits (€)": a.duties, "Intérêts (€)": a.interest, "Majoration (%)": a.penalty_rate,
        "Majorations (€)": a.penalties, "Fondement": a.penalty_basis,
        "Nature": lib.labels.get(lib.suggest(a.title, a.legal_basis) or "", ""),
    } for a in result.extraction.adjustments]
    columns = ["Créer", "Intitulé", "Base légale", "Exercice", "Impôt", "Droits (€)", "Intérêts (€)",
               "Majoration (%)", "Majorations (€)", "Fondement", "Nature"]
    df = pd.DataFrame(rows, columns=columns)
    for c in ("Droits (€)", "Intérêts (€)", "Majoration (%)", "Majorations (€)"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["Créer"] = df["Créer"].astype(bool)
    return df


def _step_validation(slot, result, notif_id: int, case_id: int, settings: svc.AppSettings, today: date,
                     existing, profile) -> None:
    _progress(slot, 3)
    catalog = svc.catalog()
    st.markdown("### 3. Validation")
    types = [t for t in catalog.types if t.code != "NON_CLASSEE"]
    codes = [t.code for t in types]
    best = result.best_type
    type_code = st.selectbox("Type de notification (à vérifier)", codes,
                             index=codes.index(best) if best in codes else None, placeholder="Choisir…",
                             format_func=lambda c: f"{catalog.get(c).libelle}  ·  "
                                                   f"{DIRECTION_LABELS[catalog.get(c).sens]}")
    if type_code is None:
        st.caption("Choisissez le type de courrier pour continuer.")
        return
    ntype = catalog.get(type_code)
    c1, c2 = st.columns(2)
    title = c1.text_input("Intitulé", value=ntype.libelle)
    issued_on = c2.date_input("Date d'émission (proposée, à vérifier)", value=result.extraction.issued_on_date(),
                              format="DD/MM/YYYY")
    c1, c2, c3 = st.columns(3)
    delivery = c1.selectbox("Mode de notification", list(svc.DELIVERY_MODES),
                            format_func=lambda m: svc.DELIVERY_MODES[m])
    first = c2.date_input("Première présentation (LRAR)", value=None, format="DD/MM/YYYY")
    received = c3.date_input(ntype.date_saisie, value=None, format="DD/MM/YYYY", key=f"an_received_{notif_id}",
                             help="Jamais pré-remplie. Pli retiré : date du retrait ; pli non retiré : date de "
                                  "première présentation (BOI-CF-IOR-10-50-10 § 191).")
    overrides: dict[str, int] = {}
    for rule in svc.rules().for_trigger(type_code):
        if rule.duree.modifiable:
            overrides[rule.id] = int(st.number_input(f"Délai fixé dans l'acte — {rule.libelle} "
                                                     f"({rule.duree.unite.value})", min_value=0,
                                                     value=rule.duree.valeur, key=f"ov_{rule.id}"))

    st.markdown("**Chefs de redressement**")
    st.caption("Vérifiez chaque ligne sur le courrier ; décochez « Créer » pour ignorer une ligne. Ajoutez les "
               "chefs manquants en fin de tableau.")
    lib = chk.library()
    edited = st.data_editor(
        _adjustment_rows(result), num_rows="dynamic", hide_index=True, use_container_width=True,
        key=f"adj_{notif_id}",
        column_config={
            "Impôt": st.column_config.SelectboxColumn(options=["IS", "TVA", "RAS", "CVAE", "IR", "Autre"]),
            "Nature": st.column_config.SelectboxColumn(options=["", *lib.labels.values()]),
            "Droits (€)": st.column_config.NumberColumn(format="%.0f"),
            "Intérêts (€)": st.column_config.NumberColumn(format="%.0f"),
            "Majorations (€)": st.column_config.NumberColumn(format="%.0f"),
        },
    )

    # --- 4. Génération : aperçu des échéances
    st.markdown("### 4. Génération")
    preview_ok = True
    if received is None:
        st.caption("Saisissez la date de réception pour afficher les échéances qui seront générées.")
    else:
        _progress(slot, 4)
        try:
            preview = compute_for_trigger(svc.rules(), type_code, received, profile=profile,
                                          safety_margin=settings.safety_margin, existing=existing,
                                          duration_overrides=overrides)
        except ValueError:
            preview, preview_ok = [], False
            st.error("Ce type de courrier dépend d'une échéance absente du dossier (par exemple la proposition de "
                     "rectification pour une prorogation).")
        rows = []
        for r in preview:
            if not r.applicable:
                rows.append(ui.deadline_row(None, r.rule.libelle, r.not_applicable_reason or "Sans objet", today,
                                            done=True, right_html=ui.badge("Sans objet", "neutral")))
                continue
            right = ui.badge(ui.KIND_LABELS[r.kind.value], "accent") + (" " + ui.to_confirm_badge()
                                                                         if r.to_confirm else "")
            legal = f"Date légale {cal.format_date_fr(r.legal_date)} · " if r.legal_date else ""
            sub = legal + r.rule.sources_label()
            rows.append(ui.deadline_row(r.display_date, r.rule.libelle, sub, today, right_html=right))
        if preview_ok:
            ui.rows_container(rows, "Aucun délai associé à ce type de courrier.")

    selected = edited[edited["Créer"] & edited["Intitulé"].fillna("").str.strip().astype(bool)]
    gen_checklists = st.checkbox(f"Générer les pièces à fournir pour les {len(selected)} chef(s) retenu(s)",
                                 value=not selected.empty, disabled=selected.empty)
    confirm = st.checkbox(f"Je confirme la date de réception ({cal.format_date_fr(received) if received else '—'}), "
                          "vérifiée sur le pli, l'avis de réception ou la pièce justificative.",
                          disabled=received is None)
    c1, c2, _ = st.columns([1.4, 1.4, 2])
    go = c1.button("Valider et générer les échéances", type="primary", disabled=not (confirm and preview_ok))
    save_only = c2.button("Valider sans confirmer la date")
    if not (go or save_only):
        return

    label_to_code = {v: k for k, v in lib.labels.items()}

    def num(v):
        return None if pd.isna(v) else float(v)

    def txt(v):
        return None if v is None or (isinstance(v, float) and pd.isna(v)) or not str(v).strip() else str(v).strip()

    items = [analysis.ValidatedAdjustment(
        title=str(r["Intitulé"]), legal_basis=txt(r["Base légale"]), fiscal_year=txt(r["Exercice"]),
        tax=txt(r["Impôt"]), duties=num(r["Droits (€)"]), interest=num(r["Intérêts (€)"]),
        penalty_rate=num(r["Majoration (%)"]), penalties=num(r["Majorations (€)"]), penalty_basis=txt(r["Fondement"]),
        nature_code=label_to_code.get(txt(r["Nature"]) or ""),
    ) for r in selected.to_dict("records")]
    try:
        with db() as session:
            outcome = analysis.validate(
                session, session.get(Notification, notif_id), type_code=type_code, user=settings.user_name,
                received_on=received, confirmed=bool(go), title=title, issued_on=issued_on,
                delivery_mode=delivery, first_presentation_on=first, adjustments=items,
                generate_checklists=gen_checklists, duration_overrides=overrides or None,
            )
    except (svc.ServiceError, ValueError) as exc:
        st.error(str(exc))
        return
    st.session_state.pop("analysis_id", None)
    n = len([d for d in outcome.deadlines if d.applicable])
    st.toast(f"Courrier validé : {n} échéance(s), {len(outcome.adjustments)} chef(s), "
             f"{outcome.checklist_items} pièce(s) à fournir.", icon=":material/check:")
    open_case(case_id)
