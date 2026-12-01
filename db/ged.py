"""Services de la GED : dépôt, versions, intégrité, recherche plein texte, arborescence, bordereaux.

Les fichiers sont stockés sous `uploads/<dossier>/<sha256>.<ext>` (jamais versionnés). Aucune
dépendance à Streamlit.
"""

from __future__ import annotations

import os
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from core import documents as docs
from db.models import Adjustment, Case, Document, ExhibitItem, ExhibitList, Notification
from db.services import ServiceError, add_event
from db.session import APP_DIR


def uploads_dir() -> Path:
    return Path(os.environ.get("FISCALIS_UPLOADS_DIR", APP_DIR / "uploads"))


class DuplicateDocumentError(ServiceError):
    def __init__(self, existing: Document) -> None:
        super().__init__(f"Cette pièce est déjà dans le dossier : « {existing.title} » (version {existing.version}).")
        self.existing = existing


# --------------------------------------------------------------------------- dépôt


def add_document(
    session: Session,
    case: Case,
    filename: str,
    data: bytes,
    *,
    title: str,
    category: str,
    user: str,
    phase: str | None = None,
    document_date: date | None = None,
    author: str | None = None,
    confidentiality: str | None = None,
    adjustment_ids: list[int] | tuple[int, ...] = (),
    notification: Notification | None = None,
    notes: str | None = None,
    new_version_of: Document | None = None,
) -> Document:
    """Dépose une pièce : contrôle, empreinte, stockage, extraction du texte, indexation."""
    try:
        mime = docs.check_upload(filename, data)
        docs.category(category)
    except docs.DocumentError as exc:
        raise ServiceError(str(exc)) from exc
    if confidentiality not in (None, *docs.CONFIDENTIALITY_LABELS):
        raise ServiceError(f"niveau de confidentialité inconnu : {confidentiality}")
    digest = docs.sha256_hex(data)

    duplicate = session.scalar(select(Document).where(Document.case_id == case.id, Document.sha256 == digest,
                                                      Document.is_current.is_(True)))
    if duplicate is not None:
        raise DuplicateDocumentError(duplicate)

    relpath = docs.storage_relpath(case.id, digest, filename)
    _write_file(relpath, data)

    version, group = 1, str(uuid.uuid4())
    if new_version_of is not None:
        if new_version_of.case_id != case.id:
            raise ServiceError("La nouvelle version doit appartenir au même dossier.")
        group = new_version_of.version_group
        version = (session.scalar(select(func.max(Document.version)).where(Document.version_group == group)) or 0) + 1
        for old in session.scalars(select(Document).where(Document.version_group == group)):
            old.is_current = False

    doc = Document(
        case=case,
        notification_id=notification.id if notification else None,
        title=title.strip(),
        category=category,
        phase=phase or case.phase,
        document_date=document_date,
        author=author,
        confidentiality=confidentiality or docs.default_confidentiality(category),
        original_filename=filename,
        storage_path=relpath,
        mime_type=mime,
        size_bytes=len(data),
        sha256=digest,
        version=version,
        version_group=group,
        is_current=True,
        extracted_text=docs.extract_text(filename, data),
        uploaded_by=user,
        notes=notes,
    )
    if adjustment_ids:
        with session.no_autoflush:  # la pièce n'est pas encore dans la session
            doc.adjustments = list(session.scalars(select(Adjustment).where(Adjustment.id.in_(adjustment_ids),
                                                                             Adjustment.case_id == case.id)))
    session.add(doc)
    session.flush()
    _index(session, doc)
    label = f"Nouvelle version (v{version}) : {doc.title}" if version > 1 else f"Pièce ajoutée : {doc.title}"
    add_event(session, case, date.today(), "piece", label, docs.CATEGORY_LABELS[category], automatic=True,
              notification=notification)
    return doc


def _write_file(relpath: str, data: bytes) -> None:
    path = uploads_dir() / relpath
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def file_path(doc: Document) -> Path:
    return uploads_dir() / doc.storage_path


def read_bytes(doc: Document) -> bytes:
    path = file_path(doc)
    if not path.exists():
        raise ServiceError(f"Fichier introuvable pour la pièce « {doc.title} » ({doc.storage_path}).")
    return path.read_bytes()


def verify_integrity(doc: Document) -> bool:
    """Recalcule l'empreinte SHA-256 du fichier stocké et la compare à celle enregistrée au dépôt."""
    try:
        return docs.sha256_hex(read_bytes(doc)) == doc.sha256
    except ServiceError:
        return False


# --------------------------------------------------------------------------- index plein texte


def _index(session: Session, doc: Document) -> None:
    session.execute(text("DELETE FROM documents_fts WHERE rowid = :id"), {"id": doc.id})
    session.execute(text("INSERT INTO documents_fts(rowid, title, body) VALUES (:id, :title, :body)"),
                    {"id": doc.id, "title": doc.title, "body": doc.extracted_text or ""})


def _unindex(session: Session, doc_id: int) -> None:
    session.execute(text("DELETE FROM documents_fts WHERE rowid = :id"), {"id": doc_id})


@dataclass
class SearchHit:
    document: Document
    snippet: str | None


def search(
    session: Session,
    query: str | None = None,
    *,
    case_id: int | None = None,
    category: str | None = None,
    phase: str | None = None,
    adjustment_id: int | None = None,
    include_old_versions: bool = False,
    limit: int = 200,
) -> list[SearchHit]:
    """Recherche plein texte (titre et texte extrait) combinée aux filtres."""
    snippets: dict[int, str] = {}
    stmt = select(Document).options(selectinload(Document.case), selectinload(Document.adjustments))
    fts = docs.fts_query(query) if query else None
    if query and fts is None:
        return []
    if fts:
        rows = session.execute(
            text("SELECT rowid, snippet(documents_fts, 1, '[', ']', ' … ', 14) FROM documents_fts "
                 "WHERE documents_fts MATCH :q ORDER BY rank LIMIT :lim"),
            {"q": fts, "lim": limit},
        ).all()
        if not rows:
            return []
        snippets = {r[0]: r[1] for r in rows}
        stmt = stmt.where(Document.id.in_(snippets))
    if case_id is not None:
        stmt = stmt.where(Document.case_id == case_id)
    if category:
        stmt = stmt.where(Document.category == category)
    if phase:
        stmt = stmt.where(Document.phase == phase)
    if adjustment_id is not None:
        stmt = stmt.where(Document.adjustments.any(Adjustment.id == adjustment_id))
    if not include_old_versions:
        stmt = stmt.where(Document.is_current.is_(True))
    found = list(session.scalars(stmt.limit(limit)))
    if fts:
        order = list(snippets)
        found.sort(key=lambda d: order.index(d.id))
    else:
        found.sort(key=lambda d: (d.document_date or date.min, d.id), reverse=True)
    return [SearchHit(d, snippets.get(d.id) or None) for d in found]


# --------------------------------------------------------------------------- gestion


def versions(session: Session, doc: Document) -> list[Document]:
    return list(session.scalars(select(Document).where(Document.version_group == doc.version_group)
                                .order_by(Document.version.desc())))


def update_document(session: Session, doc: Document, *, title: str | None = None, category: str | None = None,
                    phase: str | None = None, confidentiality: str | None = None,
                    document_date: date | None = None, adjustment_ids: list[int] | None = None) -> None:
    if category is not None:
        docs.category(category)
        doc.category = category
    if confidentiality is not None:
        if confidentiality not in docs.CONFIDENTIALITY_LABELS:
            raise ServiceError(f"niveau de confidentialité inconnu : {confidentiality}")
        doc.confidentiality = confidentiality
    if title:
        doc.title = title.strip()
    if phase is not None:
        doc.phase = phase
    if document_date is not None:
        doc.document_date = document_date
    if adjustment_ids is not None:
        doc.adjustments = list(session.scalars(select(Adjustment).where(Adjustment.id.in_(adjustment_ids),
                                                                         Adjustment.case_id == doc.case_id)))
    session.flush()
    _index(session, doc)


def delete_document(session: Session, doc: Document) -> None:
    """Supprime une pièce. Refusé si elle figure dans un bordereau (pièce produite)."""
    if session.scalar(select(func.count(ExhibitItem.id)).where(ExhibitItem.document_id == doc.id)):
        raise ServiceError("Cette pièce figure dans un bordereau de communication : elle ne peut pas être supprimée.")
    doc_id, relpath, group, was_current = doc.id, doc.storage_path, doc.version_group, doc.is_current
    session.delete(doc)
    session.flush()
    _unindex(session, doc_id)
    if was_current:  # la version précédente redevient courante
        previous = session.scalar(select(Document).where(Document.version_group == group)
                                  .order_by(Document.version.desc()))
        if previous is not None:
            previous.is_current = True
    if not session.scalar(select(func.count(Document.id)).where(Document.storage_path == relpath)):
        (uploads_dir() / relpath).unlink(missing_ok=True)


def tree(case: Case) -> dict[str, dict[str, dict[str, list[Document]]]]:
    """Arborescence virtuelle : Phase → Catégorie → Chef de redressement → pièces (versions courantes)."""
    out: dict[str, dict[str, dict[str, list[Document]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for doc in case.documents:
        if not doc.is_current:
            continue
        chefs = [a.title for a in doc.adjustments] or ["Sans chef de redressement"]
        for chef in chefs:
            out[doc.phase or "Sans phase"][doc.category][chef].append(doc)
    return {p: {c: dict(a) for c, a in cats.items()} for p, cats in out.items()}


# --------------------------------------------------------------------------- bordereaux


def next_exhibit_number(session: Session, case: Case, recipient: str) -> int:
    """Numérotation continue des pièces produites devant un même destinataire."""
    stmt = (select(func.max(ExhibitItem.number)).join(ExhibitList)
            .where(ExhibitList.case_id == case.id, ExhibitList.recipient == recipient))
    return (session.scalar(stmt) or 0) + 1


def create_exhibit_list(
    session: Session,
    case: Case,
    *,
    title: str,
    recipient: str,
    produced_on: date,
    document_ids: list[int],
    user: str,
    start_number: int = 1,
    allow_confidential: bool = False,
) -> ExhibitList:
    if not document_ids:
        raise ServiceError("Sélectionnez au moins une pièce.")
    if len(set(document_ids)) != len(document_ids):
        raise ServiceError("Une pièce figure deux fois dans le bordereau.")
    found = {d.id: d for d in session.scalars(select(Document).where(Document.id.in_(document_ids)))}
    missing = [i for i in document_ids if i not in found or found[i].case_id != case.id]
    if missing:
        raise ServiceError("Certaines pièces n'appartiennent pas à ce dossier.")
    confidential = [found[i].title for i in document_ids if found[i].is_confidential]
    if confidential and not allow_confidential:
        raise ServiceError("Pièces couvertes par le secret professionnel sélectionnées : " + " ; ".join(confidential)
                           + ". Retirez-les ou confirmez expressément leur production.")
    exhibit = ExhibitList(case=case, title=title.strip(), recipient=recipient.strip(), produced_on=produced_on,
                          created_by=user)
    for offset, doc_id in enumerate(document_ids):
        d = found[doc_id]
        exhibit.items.append(ExhibitItem(document_id=d.id, number=start_number + offset, label=d.title,
                                         document_date=d.document_date))
    session.add(exhibit)
    session.flush()
    add_event(session, case, produced_on, "bordereau", f"Bordereau : {exhibit.title}",
              f"{len(document_ids)} pièce(s) n° {start_number} à {start_number + len(document_ids) - 1} — "
              f"{exhibit.recipient}", automatic=True)
    return exhibit


def exhibit_numbers(session: Session, doc: Document) -> list[tuple[str, int]]:
    """Numéros de pièce attribués à un document : (destinataire, numéro)."""
    rows = session.execute(select(ExhibitList.recipient, ExhibitItem.number).join(ExhibitList)
                           .where(ExhibitItem.document_id == doc.id)).all()
    return [(r[0], r[1]) for r in rows]
