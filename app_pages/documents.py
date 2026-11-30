"""Pièces : recherche plein texte dans la GED de tous les dossiers, dépôt."""

import streamlit as st

from core import documents as docs
from core.workflow import PHASES
from db import ged
from db import services as svc
from ui import components as ui
from ui.ged_widgets import PHASE_LABELS, document_card, upload_form
from ui.state import db

ui.page_header("Pièces", "Fiscalis")

with db() as session:
    settings = svc.get_settings(session)
    cases = {f"{c.reference} — {c.title}": c.id for c in svc.list_cases(session, include_closed=True)}

tab_search, tab_upload = st.tabs(["Recherche", "Déposer des pièces"])

with tab_search:
    query = st.text_input("Rechercher dans les pièces", placeholder='prix de transfert, "acte anormal", 2058-A…',
                          help="Recherche dans l'intitulé et le texte extrait des PDF et documents Word, sans "
                               "tenir compte des accents. Les guillemets délimitent une expression exacte.")
    c1, c2, c3, c4 = st.columns(4)
    case_label = c1.selectbox("Dossier", ["Tous", *cases])
    category = c2.selectbox("Catégorie", ["Toutes", *[c.code for c in docs.CATEGORIES]],
                            format_func=lambda c: c if c == "Toutes" else docs.CATEGORY_LABELS[c])
    phase_code = c3.selectbox("Phase", ["Toutes", *[p.code for p in PHASES]],
                              format_func=lambda p: p if p == "Toutes" else PHASE_LABELS[p])
    old = c4.toggle("Inclure les anciennes versions")
    with db() as session:
        hits = ged.search(
            session, query or None,
            case_id=cases.get(case_label), category=None if category == "Toutes" else category,
            phase=None if phase_code == "Toutes" else phase_code, include_old_versions=old,
        )
        results = [(h.document.id, h.snippet) for h in hits]
    st.caption(f"{len(results)} pièce(s)" + (" correspondant à la recherche" if query else ""))
    if not results:
        st.markdown('<div class="fx-empty">Aucune pièce.</div>', unsafe_allow_html=True)
    for doc_id, snippet in results[:100]:
        document_card(doc_id, f"s{doc_id}", snippet=snippet, show_case=True)
    if len(results) > 100:
        st.caption("Seules les 100 premières pièces sont affichées : affinez la recherche.")

with tab_upload:
    if not cases:
        st.info("Créez d'abord un dossier.", icon=":material/folder_open:")
    else:
        target = st.selectbox("Dossier de rattachement", list(cases), key="upload_case")
        upload_form(cases[target], "global", user=settings.user_name)
