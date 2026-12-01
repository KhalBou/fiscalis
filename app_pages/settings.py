"""Paramètres : marge de sécurité, rappels, utilisateur, IA ; consultation du référentiel des délais."""

import os

import pandas as pd
import streamlit as st

from core.analysis import ai
from core.deadlines import calendar_fr as cal
from db import referentials as refs
from db import services as svc
from db.models import RuleRevision
from ui import components as ui
from ui.state import db

ui.page_header("Paramètres", "Fiscalis", action=False)

with db() as session:
    settings = svc.get_settings(session)


def _secret_key() -> bool:
    try:
        return bool(st.secrets.get("ANTHROPIC_API_KEY"))
    except Exception:
        return False


tab_general, tab_rules, tab_edit = st.tabs(["Général", "Référentiel des délais", "Édition des référentiels"])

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
        checklist_margin = c1.number_input("Marge des pièces à fournir (jours ouvrés)", min_value=0, max_value=60,
                                           value=settings.checklist_margin,
                                           help="Date cible d'une pièce = date de sécurité de l'échéance moins cette "
                                                "marge.")
        st.markdown("**Simulateur de risque** — probabilité de succès du contribuable (hypothèses de travail)")
        p1, p2, p3 = st.columns(3)
        probs = settings.success_probabilities
        p_low = p1.slider("Faible", 0, 100, round(probs.get("faible", 0.25) * 100), format="%d %%")
        p_mid = p2.slider("Moyenne", 0, 100, round(probs.get("moyenne", 0.5) * 100), format="%d %%")
        p_high = p3.slider("Forte", 0, 100, round(probs.get("forte", 0.75) * 100), format="%d %%")
        server_off = ai.globally_disabled()
        ai_enabled = st.toggle(
            "Analyse assistée par IA (Claude, API Anthropic)", value=settings.ai_enabled and not server_off,
            disabled=server_off,
            help="Désactivée par défaut. Même activée, l'IA n'est appelée que sur un clic explicite, courrier par "
                 "courrier ; le texte est pseudonymisé et l'envoi est tracé dans la chronologie du dossier. "
                 "FISCALIS_AI_DISABLED=1 la désactive pour tout le serveur.",
        )
        if server_off:
            st.caption("IA désactivée pour tout le serveur (FISCALIS_AI_DISABLED).")
        elif not (os.environ.get("ANTHROPIC_API_KEY") or _secret_key()):
            st.caption("Aucune clé ANTHROPIC_API_KEY détectée (variable d'environnement ou .streamlit/secrets.toml) : "
                       "le SDK tentera les autres identifiants configurés sur le serveur.")
        if st.form_submit_button("Enregistrer", type="primary"):
            with db() as session:
                svc.save_setting(session, "user_name", user_name.strip() or "Utilisateur")
                svc.save_setting(session, "safety_margin", int(margin))
                svc.save_setting(session, "reminder_days", sorted(reminders, reverse=True))
                svc.save_setting(session, "imminent_days", int(imminent))
                svc.save_setting(session, "checklist_margin", int(checklist_margin))
                svc.save_setting(session, "success_probabilities",
                                 {"faible": p_low / 100, "moyenne": p_mid / 100, "forte": p_high / 100})
                svc.save_setting(session, "ai_enabled", bool(ai_enabled) and not server_off)
            st.toast("Paramètres enregistrés (modification tracée au journal d'audit).", icon=":material/check:")

with tab_rules:
    rules = svc.rules()
    st.caption(f"Référentiel version {rules.version}, mis à jour le {cal.format_date_fr(rules.mis_a_jour_le)}. "
               "Modification : onglet « Édition des référentiels ». Décisions de computation : "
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

with tab_edit:
    st.warning("Toute modification est validée (aucune règle sans source datée), exige un commentaire et est "
               "historisée. Vérifiez la source sur Légifrance ou le BOFiP avant de modifier un délai.",
               icon=":material/gavel:")
    file_name = st.selectbox("Référentiel", list(refs.REFERENTIALS),
                             format_func=lambda f: f"{refs.REFERENTIALS[f].label} ({f})")
    current = refs.read(file_name)
    content = st.text_area("Contenu YAML", value=current, height=480, key=f"yaml_{file_name}")
    comment = st.text_input("Motif de la modification (obligatoire)",
                            placeholder="Ex. : report appliqué après vérification de Cass. civ. 3e 29/11/2000")
    c1, c2, _ = st.columns([1, 1, 2])
    if c1.button("Valider sans enregistrer", icon=":material/rule:"):
        error = refs.validate(file_name, content)
        if error:
            st.error(error)
        else:
            st.success("Contenu valide.")
            if file_name == "delais.yaml" and content != current:
                changes = refs.changed_rules(current, content)
                st.caption(" · ".join(f"{k} : {', '.join(v)}" for k, v in changes.items() if v))
    if c2.button("Enregistrer", type="primary", icon=":material/save:"):
        try:
            with db() as session:
                refs.save(session, file_name, content, comment=comment, user=settings.user_name)
        except svc.ServiceError as exc:
            st.error(str(exc))
        else:
            st.toast("Référentiel enregistré ; les prochains calculs l'utilisent.", icon=":material/check:")
            st.rerun()
    if content != current:
        with st.expander("Différences avec la version enregistrée"):
            st.code(refs.unified_diff(current, content, file_name) or "(aucune)", language="diff")

    st.markdown("#### Historique des modifications")
    with db() as session:
        revisions = [(r.id, r.at, r.user, r.file_name, r.comment, r.content_before, r.content_after)
                     for r in refs.history(session)]
    if not revisions:
        st.caption("Aucune modification enregistrée depuis l'application.")
    for rev_id, at, user, fname, rev_comment, before, after in revisions:
        with st.expander(f"N° {rev_id} · {at:%d/%m/%Y %H:%M} · {user} · {fname}"):
            st.markdown(rev_comment)
            st.code(refs.unified_diff(before, after, fname), language="diff")
            if st.button("Rétablir l'état antérieur à cette modification", key=f"restore_{rev_id}"):
                try:
                    with db() as session:
                        refs.restore(session, session.get(RuleRevision, rev_id), user=settings.user_name)
                except svc.ServiceError as exc:
                    st.error(str(exc))
                else:
                    st.toast("État antérieur rétabli (modification tracée).", icon=":material/history:")
                    st.rerun()
