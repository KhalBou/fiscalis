"""Services des pièces à fournir (checklists par chef de redressement)."""

from __future__ import annotations

from datetime import date
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from core.checklist import ChecklistStatus, Library, load_library, target_date
from db.models import Adjustment, Case, ChecklistItem, Deadline, Document
from db.services import ServiceError, get_settings, next_deadline
from db.session import rules_dir


@lru_cache(maxsize=1)
def library() -> Library:
    return load_library(rules_dir() / "pieces_par_chef.yaml")


def needs_penalty_pieces(adjustment: Adjustment) -> bool:
    """Pièces « bonne foi » si une majoration pour manquement délibéré (≥ 40 %) ou des pénalités sont en jeu."""
    return bool(adjustment.penalties) or float(adjustment.penalty_rate or 0) >= 40


def generate_for_adjustment(
    session: Session,
    adjustment: Adjustment,
    *,
    nature_code: str | None = None,
    deadline: Deadline | None = None,
    owner: str | None = None,
    today: date | None = None,
) -> list[ChecklistItem]:
    """Crée la checklist d'un chef de redressement, calée sur l'échéance de la phase.

    Les pièces déjà présentes pour ce chef ne sont pas dupliquées.
    """
    lib = library()
    code = nature_code or adjustment.nature_code or lib.suggest(adjustment.title, adjustment.legal_basis)
    if code is None:
        raise ServiceError(f"Nature du chef « {adjustment.title} » à préciser pour générer les pièces à fournir.")
    try:
        lib.get(code)
    except KeyError as exc:
        raise ServiceError(f"Nature inconnue : {code}") from exc
    adjustment.nature_code = code
    case = adjustment.case
    if deadline is None:
        deadline = next_deadline(case, today or date.today())
    margin = get_settings(session).checklist_margin
    target = target_date(deadline.safety_date if deadline else None, margin)

    existing = {i.label for i in adjustment.checklist_items}
    created: list[ChecklistItem] = []
    for item_code, label in lib.pieces_for(code, with_penalties=needs_penalty_pieces(adjustment)):
        if label in existing:
            continue
        item = ChecklistItem(case=case, adjustment=adjustment, deadline=deadline, label=label, nature_code=item_code,
                             owner=owner, target_date=target)
        session.add(item)
        created.append(item)
    session.flush()
    return created


def set_status(item: ChecklistItem, status: str) -> None:
    item.status = ChecklistStatus(status).value


def link_document(item: ChecklistItem, document: Document | None) -> None:
    """Rattache une pièce de la GED ; une pièce à demander devient « reçue »."""
    if document is not None and document.case_id != item.case_id:
        raise ServiceError("La pièce doit appartenir au même dossier.")
    item.document = document
    if document is not None and item.status == ChecklistStatus.A_DEMANDER:
        item.status = ChecklistStatus.RECUE.value


def add_manual_item(session: Session, case: Case, label: str, *, adjustment: Adjustment | None = None,
                    owner: str | None = None, target: date | None = None) -> ChecklistItem:
    item = ChecklistItem(case=case, adjustment=adjustment, label=label.strip(), owner=owner, target_date=target)
    session.add(item)
    session.flush()
    return item


def overdue_items(session: Session, today: date) -> list[ChecklistItem]:
    """Pièces non encore reçues dont la date cible est dépassée (dossiers actifs)."""
    stmt = (
        select(ChecklistItem).join(Case)
        .where(Case.status == "actif", ChecklistItem.status == ChecklistStatus.A_DEMANDER.value,
               ChecklistItem.target_date.is_not(None), ChecklistItem.target_date < today)
        .options(selectinload(ChecklistItem.case), selectinload(ChecklistItem.adjustment))
        .order_by(ChecklistItem.target_date)
    )
    return list(session.scalars(stmt))


def progress(items: list[ChecklistItem]) -> tuple[int, int]:
    """(pièces reçues, validées ou produites ; total)."""
    done = sum(1 for i in items if i.status != ChecklistStatus.A_DEMANDER.value)
    return done, len(items)
