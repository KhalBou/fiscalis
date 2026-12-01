"""Onglet « Courriers » de la fiche dossier : choix du modèle, champs, génération Word, versement à la GED."""

from __future__ import annotations

from datetime import date

import streamlit as st

from core import documents as docs
from core.letters import FIELD_LABELS, TEMPLATES, TEMPLATES_BY_CODE, LetterContext, missing_fields, render_letter
from db import ged
from db import letters as letters_svc
from db import services as svc
from db.models import Case
from ui.state import db, editable, identity

EDITABLE_FIELDS = ("lieu", "adresse_societe", "service", "service_adresse", "signataire", "qualite_signataire",
                   "date_pr", "date_reception_pr", "echeance_reponse_pr", "date_roc", "date_reception_roc", "date_amr",
                   "date_reception_amr", "montant_conteste", "date_acte_poursuite", "nature_acte")


def render(case_id: int, today: date) -> None:
    st.caption("Chaque courrier est un projet à relire par un professionnel. Les modèles Word se trouvent dans "
               "templates/courriers/ et peuvent être retouchés dans Word (champs {{…}}).")
    code = st.selectbox("Modèle", [t.code for t in TEMPLATES], format_func=lambda c: TEMPLATES_BY_CODE[c].title)
    template = TEMPLATES_BY_CODE[code]
    refs = template.legal_refs.replace("*", "\\*")  # « R*57-1 » : astérisque littéral, pas d'italique
    st.markdown(f"{template.description}  \nRéférences : {refs}")

    with db() as session:
        case = session.get(Case, case_id)
        context = letters_svc.letter_context(case, today=today, signatory=identity().label)
        chef_titles = [c.title for c in context.chefs]
        reference = case.reference

    used = {f for f in EDITABLE_FIELDS if "{{" + f + "}}" in "".join(template.paragraphs)}
    with st.form(f"letter_{code}"):
        st.markdown("**Champs du courrier** (pré-remplis depuis le dossier, modifiables)")
        values = dict(context.values)
        cols = st.columns(2)
        for index, key in enumerate(sorted(used, key=EDITABLE_FIELDS.index)):
            label = FIELD_LABELS[key]
            values[key] = cols[index % 2].text_input(label[:1].upper() + label[1:], value=values.get(key, ""),
                                                     key=f"lf_{code}_{key}")
        selected = st.multiselect("Chefs de redressement repris", chef_titles, default=chef_titles,
                                  help="Chefs contestés du dossier ; décochez ceux qui ne sont pas concernés.")
        generate = st.form_submit_button("Préparer le courrier", type="primary", icon=":material/edit_document:")
    if generate:
        final = LetterContext(values=values, chefs=[c for c in context.chefs if c.title in selected])
        st.session_state[f"letter_{case_id}"] = (code, render_letter(template, final),
                                                 missing_fields(template, values))

    prepared = st.session_state.get(f"letter_{case_id}")
    if not prepared or prepared[0] != code:
        return
    _, data, missing = prepared
    if missing:
        st.warning("Champs à compléter dans le courrier : " + ", ".join(missing) + ".", icon=":material/edit_note:")
    filename = docs.safe_download_name(f"{reference} {template.title} {today:%Y%m%d}", "courrier.docx")
    c1, c2, _ = st.columns([1, 1.4, 1.6])
    c1.download_button("Télécharger (Word)", data=data, file_name=filename,
                       mime=docs.ALLOWED_EXTENSIONS[".docx"], icon=":material/download:", on_click="ignore")
    if editable() and c2.button("Enregistrer dans les pièces du dossier", icon=":material/save:"):
        try:
            with db() as session:
                ged.add_document(session, session.get(Case, case_id), filename, data,
                                 title=f"Projet — {template.title}", category="courrier_societe",
                                 user=identity().label, document_date=today, notes="Projet généré par Fiscalis")
        except svc.ServiceError as exc:
            st.error(str(exc))
        else:
            st.toast("Projet de courrier versé aux pièces (catégorie « Courriers de la société »).",
                     icon=":material/check:")
