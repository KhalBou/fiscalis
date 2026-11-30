"""Fiche dossier : Synthèse · Chronologie · Chefs de redressement · Échéances · Pièces · Courriers ·
Intervenants · Notes."""

from html import escape

import pandas as pd
import streamlit as st

from core.deadlines import calendar_fr as cal
from core.workflow import PROCEDURE_LABELS, RECOVERY_TRACK, phase, stepper
from db import checklists as chk
from db import services as svc
from db.models import Actor, Adjustment, Case, Deadline
from ui import components as ui
from ui.case_ged import render as render_ged_tab
from ui.state import db, today

TODAY = today()
TRI = {"Non renseigné": None, "Oui": True, "Non": False}
TRI_REV = {v: k for k, v in TRI.items()}

case_id = st.query_params.get("id")
if not case_id:
    st.switch_page("app_pages/cases.py")

with db() as session:
    case = session.get(Case, int(case_id))
    if case is None:
        st.error("Dossier introuvable.")
        st.stop()
    settings = svc.get_settings(session)
    title, reference = case.title, case.reference
    entity_name = case.entity.name

ui.page_header(title, "Fiscalis", "Dossiers", reference)


def render_deadline_detail(d: Deadline) -> None:
    status = svc.status_of(d, TODAY, settings.imminent_days)
    badges = ui.status_badge(status) + " " + ui.badge(ui.KIND_LABELS[d.kind], "accent")
    if d.to_confirm:
        badges += " " + ui.to_confirm_badge()
    head = f"{cal.format_date_fr(d.display_date) if d.display_date else '—'} · {d.label}"
    with st.expander(head, expanded=False):
        ui.html(badges)
        if not d.applicable:
            st.info(d.not_applicable_reason or "Sans objet.", icon=":material/info:")
        else:
            c1, c2, c3 = st.columns(3)
            if d.kind == "limite":
                c1.metric("Date de sécurité", cal.format_date_fr(d.safety_date) if d.safety_date else "—")
                c2.metric("Date légale prudente", cal.format_date_fr(d.legal_date) if d.legal_date else "—")
            else:
                label = "Ouverture prudente" if d.kind == "ouverture" else "Expiration prudente"
                c1.metric(label, cal.format_date_fr(d.prudent_date) if d.prudent_date else "—")
                c2.metric("Date calculée", cal.format_date_fr(d.legal_date) if d.legal_date else "—")
            c3.metric("Point de départ", cal.format_date_fr(d.start_date) if d.start_date else "—")
            for w in d.warnings or []:
                st.warning(w, icon=":material/warning:")
        st.markdown("**Calcul**")
        for line in d.explanations or []:
            st.markdown(f"- {line}")
        st.markdown(f"**Effet** : {d.effect or '—'}")
        st.markdown(f"**Sources** : {d.sources}")
        if d.done:
            st.success(f"Satisfaite le {cal.format_date_fr(d.done_on) if d.done_on else '—'}. {d.proof or ''}",
                       icon=":material/task_alt:")
            if st.button("Rouvrir", key=f"reopen_{d.id}"):
                with db() as s:
                    svc.reopen_deadline(s.get(Deadline, d.id))
                st.rerun()
        elif d.applicable and d.kind in ("limite", "ouverture"):
            with st.form(f"done_{d.id}"):
                c1, c2 = st.columns([1, 2])
                done_on = c1.date_input("Exécutée le", value=TODAY, format="DD/MM/YYYY")
                proof = c2.text_input("Preuve d'exécution", placeholder="LRAR n°…, accusé Télérecours…")
                if st.form_submit_button("Marquer comme satisfaite"):
                    with db() as s:
                        svc.mark_done(s, s.get(Deadline, d.id), done_on, proof or None, user=settings.user_name)
                    st.toast("Échéance satisfaite.", icon=":material/check:")
                    st.rerun()


tabs = st.tabs(["Synthèse", "Chronologie", "Chefs de redressement", "Échéances", "Pièces", "Courriers",
                "Intervenants", "Notes"])

with db() as session:
    case = session.get(Case, int(case_id))
    entity = case.entity

    # ------------------------------------------------------------------ Synthèse
    with tabs[0]:
        ui.stepper(stepper(case.phase))
        if case.recovery_phase:
            st.caption("Contentieux du recouvrement (branche parallèle)")
            ui.stepper(stepper(case.recovery_phase, RECOVERY_TRACK))
        c1, c2 = st.columns([1.5, 1], gap="large")
        with c1:
            nxt = svc.next_deadline(case, TODAY)
            if nxt and nxt.display_date and nxt.legal_date:
                ui.next_deadline_card(nxt.label, phase(case.phase).label, nxt.display_date, nxt.legal_date, TODAY,
                                      nxt.to_confirm)
            else:
                ui.card('<div class="fx-kpi-label">Prochaine échéance</div><div class="fx-muted">Aucun délai à '
                        "respecter en cours.</div>", accent=True)
        with c2:
            stake = svc.case_stake(case)
            ui.kpi_card("Enjeu contesté", ui.euros(stake["total"]),
                        f"droits {ui.euros(stake['duties'])} · pénalités et intérêts {ui.euros(stake['penalties'])}",
                        index=1)
        info = [
            ("Entité", f"{entity.name}" + (f" (SIREN {entity.siren})" if entity.siren else "")),
            ("Procédure", PROCEDURE_LABELS.get(case.procedure_type, case.procedure_type)),
            ("Impôts", case.taxes or "—"), ("Exercices", case.periods or "—"),
            ("Service vérificateur", case.tax_office or "—"), ("Responsable", case.owner or "—"),
            ("Conseil externe", case.external_counsel or "—"),
            ("Ouvert le", cal.format_date_fr(case.opened_on)),
        ]
        ui.card("".join(f'<div class="fx-small"><span class="fx-muted">{k} : </span>{escape(v)}</div>'
                        for k, v in info))

        with st.expander("Profil pour les délais conditionnels (L. 52, L. 57 A, L. 62, L. 64)"):
            with st.form("profile"):
                p1, p2 = st.columns(2)
                l57a = p1.selectbox("CA sous les seuils L. 57 A", list(TRI), index=list(TRI).index(
                    TRI_REV[entity.revenue_under_l57a]))
                titres = p2.selectbox("Titres de placement ou de participation ≥ 7,6 M€", list(TRI),
                                      index=list(TRI).index(TRI_REV[entity.securities_over_7_6m]))
                l52 = p1.selectbox("CA sous les seuils L. 52", list(TRI),
                                   index=list(TRI).index(TRI_REV[entity.revenue_under_l52]))
                graves = p2.selectbox("Graves irrégularités relevées", list(TRI),
                                      index=list(TRI).index(TRI_REV[case.serious_irregularities]))
                abus = p1.selectbox("Rectifications fondées sur L. 64 (abus de droit)", list(TRI),
                                    index=list(TRI).index(TRI_REV[case.abuse_of_law]))
                st.caption("Le profil s'applique aux prochaines notifications ; les échéances déjà calculées ne "
                           "sont pas modifiées.")
                if st.form_submit_button("Enregistrer le profil"):
                    entity.revenue_under_l57a, entity.securities_over_7_6m = TRI[l57a], TRI[titres]
                    entity.revenue_under_l52 = TRI[l52]
                    case.serious_irregularities, case.abuse_of_law = TRI[graves], TRI[abus]
                    st.toast("Profil enregistré.", icon=":material/check:")

    # ------------------------------------------------------------------ Chronologie
    with tabs[1]:
        events = sorted(case.events, key=lambda e: (e.occurred_on, e.id), reverse=True)
        ui.timeline([(e.occurred_on, e.title, e.description, e.automatic) for e in events])
        with st.expander("Ajouter un événement (réunion, appel, envoi…)"), st.form("event"):
            c1, c2 = st.columns([1, 2])
            on = c1.date_input("Date", value=TODAY, format="DD/MM/YYYY")
            kind = c1.selectbox("Nature", ["reunion", "appel", "envoi", "decision", "note"],
                                format_func=lambda k: {"reunion": "Réunion", "appel": "Appel", "envoi": "Envoi",
                                                       "decision": "Décision", "note": "Note"}[k])
            ev_title = c2.text_input("Intitulé")
            desc = c2.text_area("Description", height=80)
            if st.form_submit_button("Ajouter") and ev_title:
                svc.add_event(session, case, on, kind, ev_title, desc or None)
                st.toast("Événement ajouté.", icon=":material/check:")
                st.rerun()

    # ------------------------------------------------------------------ Chefs de redressement
    with tabs[2]:
        st.caption("Suivi détaillé par phase (PR, réponse, commission, AMR, réclamation, jugement) et alertes de "
                   "cohérence : itération 4.")
        lib = chk.library()
        cols = ["title", "nature_code", "tax", "fiscal_year", "legal_basis", "duties", "interest", "penalty_rate",
                "penalties", "position", "success_probability", "status"]
        df = pd.DataFrame([{c: getattr(a, c) for c in ["id", *cols]} for a in case.adjustments],
                          columns=["id", *cols])
        df["nature_code"] = [lib.labels.get(c, "") if c else "" for c in df["nature_code"]]
        for c in ("duties", "interest", "penalties", "penalty_rate"):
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
                "position": st.column_config.SelectboxColumn("Position", options=["conteste", "partiel", "accepte"]),
                "success_probability": st.column_config.SelectboxColumn("Succès",
                                                                         options=["faible", "moyenne", "forte"]),
                "status": st.column_config.TextColumn("Statut"),
            },
        )
        if st.button("Enregistrer les chefs de redressement", icon=":material/save:"):
            keep_ids = set()
            for row in edited.to_dict("records"):
                if not row.get("title"):
                    continue
                values = {c: (None if pd.isna(row[c]) else row[c]) for c in cols}
                label_to_code = {v: k for k, v in lib.labels.items()}
                values["nature_code"] = label_to_code.get(values["nature_code"] or "") or (
                    lib.suggest(values["title"], values["legal_basis"]))
                if values["position"] is None:
                    values["position"] = "conteste"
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

    # ------------------------------------------------------------------ Échéances
    with tabs[3]:
        active = [d for d in case.deadlines if not d.superseded]
        active.sort(key=lambda d: (d.done, not d.applicable, d.display_date or d.legal_date or TODAY))
        if not active:
            st.caption("Aucune échéance : enregistrez une notification et confirmez sa date de réception.")
        for d in active:
            render_deadline_detail(d)
        superseded = [d for d in case.deadlines if d.superseded]
        if superseded:
            with st.expander(f"Échéances remplacées ({len(superseded)})"):
                for d in superseded:
                    st.caption(f"{d.label} — {cal.format_date_fr(d.legal_date) if d.legal_date else '—'} (remplacée)")

    # ------------------------------------------------------------------ Pièces, courriers
    with tabs[4]:
        render_ged_tab(case.id, TODAY, settings.user_name)
    with tabs[5]:
        st.info("Les modèles de courriers (prorogation, observations, saisine de la commission, réclamation avec "
                "sursis…) arrivent à l'itération 5.", icon=":material/edit_document:")

    # ------------------------------------------------------------------ Intervenants
    with tabs[6]:
        actors = pd.DataFrame([{"Rôle": a.role, "Nom": a.name, "Organisation": a.organisation or "",
                                "E-mail": a.email or "", "Téléphone": a.phone or ""} for a in case.actors])
        if not actors.empty:
            st.dataframe(actors, hide_index=True, use_container_width=True)
        with st.form("actor"):
            c1, c2, c3 = st.columns(3)
            role = c1.selectbox("Rôle", ["Vérificateur", "Inspecteur principal", "Inspecteur divisionnaire",
                                         "Interlocuteur", "Conciliateur", "Avocat", "Commissaire aux comptes",
                                         "Responsable interne", "Autre"])
            name = c2.text_input("Nom")
            org = c3.text_input("Organisation / service")
            email = c1.text_input("E-mail")
            phone = c2.text_input("Téléphone")
            if st.form_submit_button("Ajouter l'intervenant") and name:
                session.add(Actor(case=case, role=role, name=name, organisation=org or None, email=email or None,
                                  phone=phone or None))
                st.toast("Intervenant ajouté.", icon=":material/check:")
                st.rerun()

    # ------------------------------------------------------------------ Notes
    with tabs[7]:
        notes = st.text_area("Notes du dossier", value=case.notes or "", height=260)
        c1, c2 = st.columns([1, 3])
        if c1.button("Enregistrer les notes", icon=":material/save:"):
            case.notes = notes
            st.toast("Notes enregistrées.", icon=":material/check:")
        if case.status == "actif" and c2.button("Clore le dossier", type="tertiary"):
            case.status, case.closed_on = "clos", TODAY
            svc.add_event(session, case, TODAY, "cloture", "Clôture du dossier", automatic=True)
            st.rerun()
