"""Parcours d'analyse d'une notification : dépôt → classification → validation humaine → génération.

1. `start_analysis` : le courrier est versé à la GED et rattaché à une notification « à classer » ;
   l'analyse locale par règles est lancée immédiatement (aucun envoi extérieur).
2. `run_ai` : complément facultatif par IA, uniquement sur action explicite et si l'IA est activée.
3. `validate` : l'utilisateur valide chaque champ ; les échéances ne sont générées que si la date de
   réception est confirmée (règle non négociable n° 2) ; chefs de redressement et pièces à fournir.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from core.analysis import ai
from core.analysis.classifier import analyze_with_rules
from core.analysis.schemas import AnalysisResult
from db import checklists as chk
from db import ged
from db.models import Adjustment, Case, Deadline, Document, Event, Notification
from db.services import ServiceError, add_adjustment, add_event, catalog, confirm_reception, get_settings

PENDING_STATUSES = ("a_analyser", "analysee_regles", "analysee_ia")


def start_analysis(session: Session, case: Case, filename: str, data: bytes, *, user: str) -> Notification:
    """Verse le courrier à la GED et lance l'analyse par règles."""
    notif = Notification(case=case, type_code="NON_CLASSEE", direction="recue", title=f"Courrier à classer — "
                         f"{filename}", analysis_status="a_analyser")
    session.add(notif)
    session.flush()
    try:
        doc = ged.add_document(session, case, filename, data, title=f"Courrier à classer — {filename}",
                               category="notification_admin", user=user, notification=notif)
    except ged.DuplicateDocumentError as exc:
        raise ServiceError(f"{exc} Ce courrier a déjà été déposé dans le dossier.") from exc
    notif.file_path = doc.storage_path
    notif.extracted_text = doc.extracted_text
    result = analyze_with_rules(doc.extracted_text, catalog())
    notif.analysis_json = result.model_dump(mode="json")
    notif.analysis_status = "analysee_regles"
    session.flush()
    return notif


def result_of(notif: Notification) -> AnalysisResult | None:
    return AnalysisResult.model_validate(notif.analysis_json) if notif.analysis_json else None


def rules_result_of(notif: Notification) -> AnalysisResult:
    """Analyse par règles (recalculée : elle est locale et instantanée)."""
    return analyze_with_rules(notif.extracted_text, catalog())


def run_ai(
    session: Session,
    notif: Notification,
    *,
    user: str,
    client: Any = None,
    api_key: str | None = None,
    extractor: Callable[..., AnalysisResult] = ai.extract_with_claude,
) -> AnalysisResult:
    """Complément par IA, sur action explicite. Trace l'envoi dans la chronologie du dossier."""
    if not get_settings(session).ai_enabled:
        raise ServiceError("L'analyse par IA est désactivée (Paramètres).")
    if ai.globally_disabled():
        raise ServiceError("L'analyse par IA est désactivée sur ce serveur.")
    if not notif.extracted_text:
        raise ServiceError("Aucun texte extrait de ce courrier : analyse par IA impossible.")
    entity = notif.case.entity
    sensitive = [entity.name] + ([entity.siren] if entity.siren else [])
    try:
        result = extractor(notif.extracted_text, type_labels={t.code: t.libelle for t in catalog().types
                                                              if t.code != "NON_CLASSEE"},
                           sensitive_terms=sensitive, client=client, api_key=api_key)
    except ai.AIUnavailableError as exc:
        raise ServiceError(str(exc)) from exc
    rules = rules_result_of(notif)
    result.candidates = rules.candidates
    if not result.extraction.issued_on:
        result.extraction.issued_on = rules.extraction.issued_on
    notif.analysis_json = result.model_dump(mode="json")
    notif.analysis_status = "analysee_ia"
    add_event(session, notif.case, date.today(), "analyse_ia", "Analyse par IA d'un courrier",
              f"Texte pseudonymisé ({result.redacted_terms} donnée(s) masquée(s)) envoyé à l'API Anthropic "
              f"({result.model or ai.MODEL}) à la demande de {user}.", automatic=True, notification=notif)
    session.flush()
    return result


@dataclass
class ValidatedAdjustment:
    title: str
    legal_basis: str | None = None
    fiscal_year: str | None = None
    tax: str | None = None
    duties: float | None = None
    interest: float | None = None
    penalties: float | None = None
    penalty_rate: float | None = None
    penalty_basis: str | None = None
    nature_code: str | None = None


@dataclass
class ValidationOutcome:
    deadlines: list[Deadline] = field(default_factory=list)
    adjustments: list[Adjustment] = field(default_factory=list)
    checklist_items: int = 0
    warnings: list[str] = field(default_factory=list)


def validate(
    session: Session,
    notif: Notification,
    *,
    type_code: str,
    user: str,
    received_on: date | None,
    confirmed: bool,
    title: str | None = None,
    issued_on: date | None = None,
    delivery_mode: str | None = None,
    first_presentation_on: date | None = None,
    adjustments: list[ValidatedAdjustment] | None = None,
    generate_checklists: bool = False,
    duration_overrides: dict[str, int] | None = None,
    notes: str | None = None,
) -> ValidationOutcome:
    """Enregistre les éléments validés par l'utilisateur."""
    if notif.analysis_status == "validee":
        raise ServiceError("Ce courrier a déjà été validé.")
    if type_code == "NON_CLASSEE":
        raise ServiceError("Choisissez le type de notification.")
    ntype = catalog().get(type_code)
    if confirmed and received_on is None:
        raise ServiceError("Indiquez la date de réception avant de la confirmer.")
    case = notif.case
    outcome = ValidationOutcome()

    notif.type_code = type_code
    notif.direction = ntype.sens.value
    notif.title = (title or ntype.libelle).strip()
    notif.issued_on = issued_on
    notif.delivery_mode = delivery_mode
    notif.first_presentation_on = first_presentation_on
    notif.received_on = received_on
    if notes:
        notif.notes = notes

    for item in adjustments or []:
        if not item.title.strip():
            continue
        values = {k: v for k, v in vars(item).items() if k != "title"}
        if not values.get("nature_code"):
            values["nature_code"] = chk.library().suggest(item.title, item.legal_basis)
        outcome.adjustments.append(add_adjustment(session, case, item.title.strip(), status=f"{ntype.libelle}",
                                                  **values))

    if confirmed:
        outcome.deadlines = confirm_reception(session, notif, received_on, user=user,
                                              duration_overrides=duration_overrides)
    else:
        outcome.warnings.append("Date de réception non confirmée : aucune échéance calculée.")
        add_event(session, case, received_on or date.today(), "notification", notif.title,
                  "Courrier classé ; date de réception à confirmer.", automatic=True, notification=notif)

    # Le courrier déposé prend son intitulé définitif et la phase atteinte par le dossier
    for doc in session.scalars(select(Document).where(Document.notification_id == notif.id)):
        doc.title = notif.title
        doc.phase = case.phase
        doc.document_date = issued_on or doc.document_date
        if outcome.adjustments:
            doc.adjustments = list({*doc.adjustments, *outcome.adjustments})
        ged.update_document(session, doc)

    if generate_checklists:
        for adj in outcome.adjustments:
            try:
                outcome.checklist_items += len(chk.generate_for_adjustment(session, adj))
            except ServiceError as exc:
                outcome.warnings.append(str(exc))

    notif.analysis_status = "validee"
    session.flush()
    return outcome


def pending_analyses(session: Session) -> list[Notification]:
    stmt = (select(Notification).where(Notification.analysis_status.in_(PENDING_STATUSES))
            .options(selectinload(Notification.case)).order_by(Notification.id))
    return list(session.scalars(stmt))


def discard(session: Session, notif: Notification) -> None:
    """Abandonne une analyse non validée (le courrier reste dans la GED, rattaché au dossier)."""
    if notif.analysis_status not in PENDING_STATUSES:
        raise ServiceError("Seule une analyse en cours peut être abandonnée.")
    for doc in session.scalars(select(Document).where(Document.notification_id == notif.id)):
        doc.notification_id = None
    for event in session.scalars(select(Event).where(Event.notification_id == notif.id)):
        event.notification_id = None
    session.delete(notif)
    session.flush()
