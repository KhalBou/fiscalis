"""Composants Streamlit de la GED : dépôt, fiche pièce (aperçu, téléchargement, intégrité)."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from core import documents as docs
from core.deadlines import calendar_fr as cal
from core.workflow import PHASES
from db import ged
from db import services as svc
from db.models import Case, Document, Notification
from ui import components as ui
from ui.state import db

PHASE_LABELS = {p.code: p.label for p in PHASES}


@st.cache_data(show_spinner=False, max_entries=64)
def _preview(path: str, sha256: str, first: int, count: int) -> list[bytes]:
    return docs.render_pdf_pages(Path(path).read_bytes(), first=first, count=count)


@st.cache_data(show_spinner=False, max_entries=256)
def _page_count(path: str, sha256: str) -> int:
    return docs.pdf_page_count(Path(path).read_bytes())


def upload_form(case_id: int, key: str, *, default_category: str = "justificatif", notification_id: int | None = None,
                user: str) -> None:
    """Formulaire de dépôt d'une pièce (avec option « nouvelle version »)."""
    with db() as session:
        case = session.get(Case, case_id)
        adjustments = {a.title: a.id for a in case.adjustments}
        current_docs = {f"{d.title} (v{d.version})": d.id for d in case.documents if d.is_current}
        case_phase = case.phase
    with st.form(f"upload_{key}", clear_on_submit=True):
        files = st.file_uploader("Pièces à déposer", type=[e.lstrip(".") for e in docs.ALLOWED_EXTENSIONS],
                                 accept_multiple_files=True,
                                 help="Plusieurs fichiers possibles ; chacun reçoit les métadonnées ci-dessous.")
        c1, c2 = st.columns(2)
        title = c1.text_input("Intitulé", help="Laissé vide : nom du fichier. Avec plusieurs fichiers, l'intitulé "
                                               "est suivi du nom de chaque fichier.")
        cats = [c.code for c in docs.CATEGORIES]
        category = c2.selectbox("Catégorie", cats, index=cats.index(default_category),
                                format_func=lambda c: docs.CATEGORY_LABELS[c])
        c1, c2, c3 = st.columns(3)
        phase_codes = [p.code for p in PHASES]
        doc_phase = c1.selectbox("Phase", phase_codes, index=phase_codes.index(case_phase),
                                 format_func=lambda p: PHASE_LABELS[p])
        doc_date = c2.date_input("Date de la pièce", value=None, format="DD/MM/YYYY")
        conf_options = ["auto", *docs.CONFIDENTIALITY_LABELS]
        confidentiality = c3.selectbox("Confidentialité", conf_options,
                                       format_func=lambda c: "Selon la catégorie" if c == "auto"
                                       else docs.CONFIDENTIALITY_LABELS[c])
        chefs = st.multiselect("Chef(s) de redressement concerné(s)", list(adjustments))
        c1, c2 = st.columns(2)
        author = c1.text_input("Auteur / émetteur")
        version_of = c2.selectbox("Nouvelle version de…", ["—", *current_docs],
                                  help="Remplace une pièce existante : l'ancienne version reste consultable.")
        submitted = st.form_submit_button("Déposer", type="primary", icon=":material/upload_file:")
    if not submitted:
        return
    if not files:
        st.error("Sélectionnez au moins un fichier.")
        return
    if version_of != "—" and len(files) > 1:
        st.error("Une nouvelle version se dépose fichier par fichier.")
        return
    added, errors = 0, []
    for f in files:
        doc_title = title.strip() or Path(f.name).stem
        if title.strip() and len(files) > 1:
            doc_title = f"{title.strip()} — {Path(f.name).stem}"
        try:
            with db() as session:
                case = session.get(Case, case_id)
                previous = session.get(Document, current_docs[version_of]) if version_of != "—" else None
                notification = session.get(Notification, notification_id) if notification_id else None
                ged.add_document(
                    session, case, f.name, f.getvalue(), title=doc_title, category=category, user=user,
                    phase=doc_phase, document_date=doc_date, author=author or None,
                    confidentiality=None if confidentiality == "auto" else confidentiality,
                    adjustment_ids=[adjustments[c] for c in chefs], new_version_of=previous,
                    notification=notification,
                )
            added += 1
        except svc.ServiceError as exc:
            errors.append(f"{f.name} : {exc}")
    for e in errors:
        st.error(e)
    if added:
        st.toast(f"{added} pièce(s) déposée(s) et indexée(s).", icon=":material/check:")
        if not errors:
            st.rerun()


def document_card(doc_id: int, key: str, *, snippet: str | None = None, show_case: bool = False,
                  expanded: bool = False) -> None:
    """Fiche d'une pièce : métadonnées, aperçu, téléchargement, intégrité, versions, modification."""
    with db() as session:
        doc = session.get(Document, doc_id)
        if doc is None:
            return
        numbers = ged.exhibit_numbers(session, doc)
        all_versions = ged.versions(session, doc)
        chefs = [a.title for a in doc.adjustments]
        case_ref = doc.case.reference
        case_adjustments = {a.title: a.id for a in doc.case.adjustments}
        path = str(ged.file_path(doc))
        d = {k: getattr(doc, k) for k in ("id", "title", "category", "phase", "document_date", "author",
                                          "confidentiality", "original_filename", "mime_type", "size_bytes",
                                          "sha256", "version", "is_current", "uploaded_by", "created_at")}

    date_label = cal.format_date_fr(d["document_date"]) if d["document_date"] else "sans date"
    head = f"{d['title']} · {date_label}" + (f" · {case_ref}" if show_case else "")
    if d["confidentiality"] == "confidentiel":
        head += " · confidentiel"
    with st.expander(head, expanded=expanded):
        badges = [ui.badge(docs.CATEGORY_LABELS[d["category"]], "neutral")]
        if d["confidentiality"] == "confidentiel":
            badges.append(ui.badge("Confidentiel — secret professionnel", "danger"))
        badges.append(ui.badge(f"Version {d['version']}" + ("" if d["is_current"] else " (ancienne)"), "accent"))
        badges += [ui.badge(f"Pièce n° {n} — {r}", "ok") for r, n in numbers]
        ui.html(" ".join(badges))
        if snippet:
            st.caption("… " + snippet.replace("[", "**").replace("]", "**") + " …")
        meta = [
            ("Phase", PHASE_LABELS.get(d["phase"], d["phase"] or "—")),
            ("Chef(s)", ", ".join(chefs) or "—"),
            ("Auteur", d["author"] or "—"),
            ("Fichier", f"{d['original_filename']} ({d['size_bytes'] / 1024:.0f} Ko)"),
            ("Déposée", f"{d['created_at']:%d/%m/%Y} par {d['uploaded_by'] or '—'}"),
            ("SHA-256", d["sha256"]),
        ]
        st.markdown("  \n".join(f"**{k}** : {v}" for k, v in meta))

        c1, c2, _ = st.columns([1, 1, 2])
        c1.download_button("Télécharger", data=lambda: Path(path).read_bytes(),
                           file_name=docs.safe_download_name(d["title"], d["original_filename"]),
                           mime=d["mime_type"], key=f"dl_{key}", icon=":material/download:", on_click="ignore")
        if c2.button("Vérifier l'intégrité", key=f"int_{key}", icon=":material/verified:"):
            with db() as session:
                ok = ged.verify_integrity(session.get(Document, d["id"]))
            if ok:
                st.success("Intégrité vérifiée : l'empreinte du fichier stocké correspond à celle du dépôt.")
            else:
                st.error("Empreinte différente ou fichier absent : la pièce a pu être altérée.")

        if d["mime_type"] == "application/pdf" and Path(path).exists():
            show = st.toggle("Aperçu", key=f"prev_{key}")
            if show:
                total = _page_count(path, d["sha256"])
                first = 0
                if total > 3:
                    first = int(st.number_input(f"Première page affichée (sur {total})", 1, total, 1,
                                                key=f"pg_{key}")) - 1
                for png in _preview(path, d["sha256"], first, 3):
                    st.image(png, use_container_width=True)

        if len(all_versions) > 1:
            st.caption("Versions : " + " · ".join(
                f"v{v.version} du {v.created_at:%d/%m/%Y}" + (" (courante)" if v.is_current else "")
                for v in all_versions))

        with st.popover("Modifier ou supprimer", icon=":material/edit:"):
            with st.form(f"edit_{key}"):
                new_title = st.text_input("Intitulé", value=d["title"])
                cats = [c.code for c in docs.CATEGORIES]
                new_cat = st.selectbox("Catégorie", cats, index=cats.index(d["category"]),
                                       format_func=lambda c: docs.CATEGORY_LABELS[c])
                phase_codes = [p.code for p in PHASES]
                new_phase = st.selectbox("Phase", phase_codes,
                                         index=phase_codes.index(d["phase"]) if d["phase"] in phase_codes else 0,
                                         format_func=lambda p: PHASE_LABELS[p])
                confs = list(docs.CONFIDENTIALITY_LABELS)
                new_conf = st.selectbox("Confidentialité", confs, index=confs.index(d["confidentiality"]),
                                        format_func=lambda c: docs.CONFIDENTIALITY_LABELS[c])
                new_chefs = st.multiselect("Chef(s)", list(case_adjustments),
                                           default=[c for c in chefs if c in case_adjustments])
                new_date = st.date_input("Date de la pièce", value=d["document_date"], format="DD/MM/YYYY")
                if st.form_submit_button("Enregistrer"):
                    with db() as session:
                        ged.update_document(session, session.get(Document, d["id"]), title=new_title,
                                            category=new_cat, phase=new_phase, confidentiality=new_conf,
                                            document_date=new_date,
                                            adjustment_ids=[case_adjustments[c] for c in new_chefs])
                    st.toast("Pièce mise à jour.", icon=":material/check:")
                    st.rerun()
            confirm = st.checkbox("Je confirme la suppression définitive", key=f"delc_{key}")
            if st.button("Supprimer la pièce", key=f"del_{key}", disabled=not confirm):
                try:
                    with db() as session:
                        ged.delete_document(session, session.get(Document, d["id"]))
                except svc.ServiceError as exc:
                    st.error(str(exc))
                else:
                    st.toast("Pièce supprimée.", icon=":material/delete:")
                    st.rerun()
