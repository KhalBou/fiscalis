"""Nouvelle notification : rattachement, type, dates, validation humaine, génération des échéances.

Règle non négociable n° 2 : aucune échéance n'est créée sans confirmation explicite de la date de
réception par l'utilisateur. Deux modes : analyse d'un courrier déposé (classification par règles, IA
optionnelle, validation champ par champ) ou saisie manuelle.
"""

from datetime import date

import streamlit as st

from core.deadlines import calendar_fr as cal
from core.deadlines.engine import compute_for_trigger
from core.workflow import DIRECTION_LABELS, Direction
from db import ged
from db import services as svc
from db.models import Case, Notification
from ui import components as ui
from ui.analysis_flow import render as render_analysis
from ui.state import db, open_case, today

TODAY = today()
ui.page_header("Nouvelle notification", "Fiscalis", action=False)

with db() as session:
    settings = svc.get_settings(session)
    cases = {f"{c.reference} — {c.title}": c.id for c in svc.list_cases(session)}
    pending = [(n.id, n.case.reference, n.title, n.received_on, svc.catalog().get(n.type_code).date_saisie)
               for n in svc.pending_confirmations(session)]

# --- Notifications en attente de confirmation --------------------------------------------------
if pending:
    st.markdown("### Dates de réception à confirmer")
    st.caption("Ces notifications sont enregistrées mais n'ont généré aucune échéance.")
    for nid, ref, title, received, label in pending:
        with st.form(f"confirm_{nid}"):
            c1, c2, c3 = st.columns([2.2, 1.2, 1], vertical_alignment="bottom")
            c1.markdown(f"**{title}**  \n{ref}")
            day = c2.date_input(label, value=received or TODAY, format="DD/MM/YYYY", key=f"d_{nid}")
            ok = c1.checkbox("Je confirme cette date, vérifiée sur le pli ou l'avis de réception", key=f"c_{nid}")
            if c3.form_submit_button("Confirmer", type="primary", disabled=False):
                if not ok:
                    st.error("Cochez la case de confirmation.")
                else:
                    try:
                        with db() as s:
                            created = svc.confirm_reception(s, s.get(Notification, nid), day,
                                                            user=settings.user_name)
                            n_created = len([d for d in created if d.applicable])
                    except (svc.ServiceError, ValueError) as exc:
                        st.error(str(exc))
                    else:
                        st.toast(f"Date confirmée : {n_created} échéance(s) générée(s).", icon=":material/check:")
                        st.rerun()
    st.divider()

mode = st.segmented_control("Mode", ["Analyser un courrier", "Saisie manuelle"], default="Analyser un courrier",
                            label_visibility="collapsed", key="notif_mode")


def manual_entry() -> None:
    if not cases:
        st.info("Créez d'abord un dossier.", icon=":material/folder_open:")
        if st.button("Créer un dossier"):
            st.switch_page("app_pages/cases.py")
        return

    catalog = svc.catalog()
    progress = st.empty()

    # --- 1. Dossier ---------------------------------------------------------------------------------
    st.markdown("### 1. Dossier")
    preselected = st.query_params.get("case")
    labels = list(cases)
    default_idx = next((i for i, k in enumerate(labels) if str(cases[k]) == preselected), 0)
    case_label = st.selectbox("Rattacher au dossier", labels, index=default_idx)
    case_id = cases[case_label]

    # --- 2. Type ------------------------------------------------------------------------------------
    st.markdown("### 2. Type de notification")
    types = [t for t in catalog.types if t.code != "NON_CLASSEE"]
    type_code = st.selectbox(
        "Nature du courrier ou de l'événement", [t.code for t in types], index=None,
        format_func=lambda c: f"{catalog.get(c).libelle}  ·  {DIRECTION_LABELS[catalog.get(c).sens]}",
        placeholder="Choisir…",
    )
    step = 1 if type_code is None else 2

    received_on: date | None = None
    irregular = False
    duration_overrides: dict[str, int] = {}
    issued_on = delivery_mode = first_presentation = None
    notes = ""

    if type_code:
        ntype = catalog.get(type_code)
        if ntype.imprimes:
            st.caption(f"Imprimés usuels : {', '.join(ntype.imprimes)}")

        # --- 3. Dates ---------------------------------------------------------------------------------
        st.markdown("### 3. Dates")
        if ntype.sens is Direction.RECUE:
            c1, c2 = st.columns(2)
            issued_on = c1.date_input("Date d'émission (figurant sur le courrier)", value=None, format="DD/MM/YYYY")
            delivery_mode = c2.selectbox("Mode de notification", list(svc.DELIVERY_MODES),
                                         format_func=lambda m: svc.DELIVERY_MODES[m])
            if delivery_mode == "lrar":
                c1, c2 = st.columns(2)
                first_presentation = c1.date_input("Date de première présentation", value=None, format="DD/MM/YYYY")
                outcome = c2.radio("Sort du pli", ["Retiré ou remis", "Non retiré (avis d'instance)",
                                                   "Retourné sans avis d'instance ou pour une cause non imputable"],
                                   index=0)
                if outcome == "Retiré ou remis":
                    received_on = c1.date_input("Date du retrait ou de la remise effective", value=first_presentation,
                                                format="DD/MM/YYYY")
                    st.caption("Pli retiré : la date à retenir est celle du retrait effectif "
                               "(BOI-CF-IOR-10-50-10 § 191).")
                elif outcome.startswith("Non retiré"):
                    received_on = first_presentation
                    st.caption("Pli non retiré : la notification est réputée faite à la date de première présentation "
                               "(BOI-CF-IOR-10-50-10 § 191 ; BOI-CTX-ADM-10-20-20 § 190).")
                else:
                    irregular = True
                    st.error("Alerte de régularité : un pli retourné pour adresse erronée, décès, homonyme ou absence "
                             "d'avis d'instance ne vaut pas notification (BOI-CF-IOR-10-30 § 160). Aucune échéance ne "
                             "sera calculée ; analyser la régularité de la procédure.", icon=":material/report:")
            elif delivery_mode == "messagerie":
                received_on = st.date_input("Date de réception dans la messagerie sécurisée", value=None,
                                            format="DD/MM/YYYY")
                st.caption("Le BOFiP ne prévoit pas de règle spécifique : la date de réception saisie est retenue "
                           "(décision du 30/11/2026).")
            else:
                received_on = st.date_input("Date de réception ou de remise", value=None, format="DD/MM/YYYY")
        else:
            received_on = st.date_input(ntype.date_saisie, value=None, format="DD/MM/YYYY")

        modifiable = [r for r in svc.rules().for_trigger(type_code) if r.duree.modifiable]
        for rule in modifiable:
            duration_overrides[rule.id] = int(st.number_input(
                f"Délai fixé dans l'acte — {rule.libelle} (en {rule.duree.unite.value})",
                min_value=0, value=rule.duree.valeur, step=1,
                help=f"Minimum légal : {rule.duree.minimum} {rule.duree.unite.value}." if rule.duree.minimum else None,
            ))
        notes = st.text_area("Observations", height=70, placeholder="Signataire, références, points d'attention…")
        attachment = st.file_uploader(
            "Courrier numérisé (facultatif)", type=["pdf", "docx", "png", "jpg", "jpeg"],
            help="Classé automatiquement dans la GED du dossier, catégorie « Notifications de l'administration » ou "
                 "« Courriers de la société », phase atteinte. Pour une analyse automatique, utilisez le mode "
                 "« Analyser un courrier ».",
        )
        if received_on:
            step = 3

        # --- 4. Validation et aperçu ------------------------------------------------------------------
        st.markdown("### 4. Validation et échéances")
        preview_ok = False
        if irregular:
            st.caption("Aucune échéance : notification potentiellement irrégulière.")
        elif received_on is None:
            st.caption("Renseignez la date pour afficher l'aperçu des échéances.")
        else:
            with db() as session:
                case = session.get(Case, case_id)
                try:
                    preview = compute_for_trigger(
                        svc.rules(), type_code, received_on, profile=svc.case_profile(case),
                        safety_margin=settings.safety_margin, existing=svc._active_results(case),
                        duration_overrides=duration_overrides,
                    )
                    preview_ok = True
                except ValueError:
                    preview = []
                    st.error("Cette notification dépend d'une échéance antérieure absente du dossier (par exemple, la "
                             "proposition de rectification pour une demande de prorogation). Enregistrez-la d'abord.")
            if preview_ok:
                rows = []
                for r in preview:
                    if not r.applicable:
                        reason = r.not_applicable_reason or "Sans objet"
                        rows.append(ui.deadline_row(None, r.rule.libelle, reason, TODAY,
                                                    done=True, right_html=ui.badge("Sans objet", "neutral")))
                        continue
                    right = ui.badge(ui.KIND_LABELS[r.kind.value], "accent")
                    if r.to_confirm:
                        right += " " + ui.to_confirm_badge()
                    sub = r.rule.sources_label()
                    if r.kind.value == "limite" and r.legal_date:
                        sub = f"Date légale {cal.format_date_fr(r.legal_date)} · " + sub
                    rows.append(ui.deadline_row(r.display_date, r.rule.libelle, sub, TODAY, right_html=right))
                if not preview:
                    rows.append(ui.deadline_row(None, "Aucun délai associé à ce type de notification",
                                                "La notification sera versée à la chronologie.", TODAY, done=True))
                ui.rows_container(rows)
                for r in preview:
                    for w in r.warnings:
                        st.warning(f"{r.rule.libelle} : {w}", icon=":material/warning:")
                step = 4 if preview_ok else step

        confirm = st.checkbox(
            f"Je confirme la date retenue ({cal.format_date_fr(received_on) if received_on else '—'}), vérifiée sur "
            "le pli, l'avis de réception ou la pièce justificative.",
            disabled=received_on is None or irregular,
        )
        c1, c2, _ = st.columns([1.3, 1.3, 2])
        generate = c1.button("Générer les échéances", type="primary", disabled=not (confirm and preview_ok))
        save_only = c2.button("Enregistrer sans confirmer", help="La notification est enregistrée ; aucune échéance "
                              "n'est calculée tant que la date n'est pas confirmée.")
        if generate or save_only:
            with db() as session:
                case = session.get(Case, case_id)
                notif, created = svc.record_notification(
                    session, case, type_code, received_on=received_on, confirmed=bool(generate),
                    user=settings.user_name, issued_on=issued_on, delivery_mode=delivery_mode,
                    first_presentation_on=first_presentation, notes=notes or None,
                    duration_overrides=duration_overrides or None,
                )
                if attachment is not None:
                    category = "notification_admin" if ntype.sens.value == "recue" else "courrier_societe"
                    try:
                        ged.add_document(session, case, attachment.name, attachment.getvalue(),
                                         title=notif.title or ntype.libelle, category=category, user=settings.user_name,
                                         document_date=issued_on or received_on, notification=notif)
                    except svc.ServiceError as exc:
                        st.warning(str(exc))
                if irregular:
                    svc.add_event(session, case, first_presentation or TODAY, "alerte",
                                  "Alerte de régularité de la notification", "Pli retourné : notification à analyser.",
                                  automatic=True, notification=notif)
            n_created = len([d for d in created if d.applicable])
            st.toast(f"Notification enregistrée. {n_created} échéance(s) générée(s)." if generate
                     else "Notification enregistrée, date à confirmer.", icon=":material/check:")
            open_case(case_id)

    progress.progress(step / 4, text=f"Étape {step} sur 4")


if mode == "Saisie manuelle":
    manual_entry()
else:
    render_analysis(settings, TODAY)
