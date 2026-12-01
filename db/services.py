"""Services applicatifs : dossiers, notifications, génération des échéances, paramètres.

Aucune dépendance à Streamlit : ces fonctions reçoivent une Session SQLAlchemy et sont testées.
Règle non négociable n° 2 : aucune échéance n'est créée tant que la date de réception n'a pas été
confirmée par un utilisateur.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from core.deadlines import calendar_fr as cal
from core.deadlines.engine import (
    DeadlineResult,
    DeadlineStatus,
    Variant,
    compute_for_trigger,
    deadline_status,
)
from core.deadlines.rules import RuleSet, load_rules
from core.workflow import (
    PROCEDURE_LABELS,
    NotificationCatalog,
    build_profile,
    load_catalog,
    next_phase,
    phase,
    recovery_phase,
)
from db.models import Adjustment, Case, Deadline, Entity, Event, Notification, Setting
from db.session import rules_dir

# Échéances remplacées par une nouvelle échéance (ex. délai prorogé)
SUPERSEDES: dict[str, tuple[str, ...]] = {
    "PROROGATION_PR": ("REPONSE_PR",),
    "DECISION_ADMIN_PROROGEE": ("DECISION_ADMIN",),
}

# Échéances satisfaites par l'enregistrement d'un acte du contribuable
SATISFIED_BY: dict[str, tuple[str, ...]] = {
    "DEMANDE_PROROGATION_PR_ENVOYEE": ("PROROGATION_PR_DEMANDE",),
    "OBSERVATIONS_RECUES_PAR_ADMINISTRATION": ("REPONSE_PR", "PROROGATION_PR", "PROROGATION_PR_DEMANDE"),
    "SAISINE_COMMISSION_DEMANDEE": ("SAISINE_COMMISSION", "SAISINE_CADF"),
    "RECLAMATION_DEPOSEE": ("RECLAMATION_GENERAL", "RECLAMATION_RECTIF", "SURSIS_PAIEMENT"),
    "REQUETE_TA_DEPOSEE": ("SAISINE_TA", "SAISINE_TA_SILENCE"),
    "CONTESTATION_POURSUITE_DEPOSEE": ("CONTESTATION_POURSUITE",),
}

# Délais de l'administration devenus sans objet à la réception de sa réponse
ANSWERED_BY: dict[str, tuple[str, ...]] = {
    "PREMIERE_INTERVENTION": ("AVIS_VERIF_DELAI",),
    "REPONSE_AUX_OBSERVATIONS": ("REPONSE_ADMIN_PME",),
    "PROPOSITION_RECTIFICATION": ("EXAMEN_PR_ADMIN", "DUREE_VERIF_PME"),
    "DECISION_REJET_RECLAMATION": ("DECISION_ADMIN", "DECISION_ADMIN_PROROGEE"),
    "DECISION_CHEF_SERVICE_RECUE": ("DECISION_CHEF_SERVICE", "SAISINE_JUGE_RECOUV_SILENCE"),
}

DELIVERY_MODES = {
    "lrar": "Lettre recommandée avec avis de réception",
    "main_propre": "Remise en main propre",
    "messagerie": "Messagerie sécurisée de l'espace professionnel",
    "autre": "Autre",
}


class ServiceError(Exception):
    pass


@lru_cache(maxsize=1)
def rules() -> RuleSet:
    return load_rules(rules_dir() / "delais.yaml")


@lru_cache(maxsize=1)
def catalog() -> NotificationCatalog:
    return load_catalog(rules_dir() / "notification_types.yaml")


# --------------------------------------------------------------------------- paramètres


@dataclass
class AppSettings:
    safety_margin: int = 5  # jours ouvrés
    reminder_days: list[int] = field(default_factory=lambda: [30, 15, 7, 3, 1])
    imminent_days: int = 7
    checklist_margin: int = 5  # jours ouvrés entre la date cible des pièces et la date de sécurité
    # Probabilités de succès du contribuable (simulateur de risque) : hypothèses paramétrables
    success_probabilities: dict = field(default_factory=lambda: {"faible": 0.25, "moyenne": 0.50, "forte": 0.75})
    ai_enabled: bool = False  # IA désactivée par défaut (règle n° 4)
    user_name: str = "Utilisateur"


def get_settings(session: Session) -> AppSettings:
    settings = AppSettings()
    for row in session.scalars(select(Setting)):
        if hasattr(settings, row.key):
            setattr(settings, row.key, row.value)
    return settings


def save_setting(session: Session, key: str, value: object) -> None:
    if not hasattr(AppSettings(), key):
        raise ServiceError(f"paramètre inconnu : {key}")
    row = session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value=value))
    else:
        row.value = value
    session.flush()


# --------------------------------------------------------------------------- dossiers


def create_entity(session: Session, name: str, **fields: object) -> Entity:
    entity = Entity(name=name, **fields)
    session.add(entity)
    session.flush()
    return entity


def create_case(
    session: Session,
    *,
    entity: Entity,
    reference: str,
    title: str,
    procedure_type: str,
    opened_on: date,
    **fields: object,
) -> Case:
    if session.scalar(select(Case).where(Case.reference == reference)):
        raise ServiceError(f"La référence « {reference} » existe déjà.")
    case = Case(
        entity=entity, reference=reference, title=title, procedure_type=procedure_type, opened_on=opened_on, **fields
    )
    session.add(case)
    session.flush()
    add_event(session, case, opened_on, "ouverture", "Ouverture du dossier",
              PROCEDURE_LABELS.get(procedure_type, procedure_type), automatic=True)
    return case


def add_event(
    session: Session,
    case: Case,
    occurred_on: date,
    kind: str,
    title: str,
    description: str | None = None,
    *,
    automatic: bool = False,
    notification: Notification | None = None,
) -> Event:
    ev = Event(case=case, occurred_on=occurred_on, kind=kind, title=title, description=description,
               automatic=automatic, notification_id=notification.id if notification else None)
    session.add(ev)
    session.flush()
    return ev


def case_profile(case: Case) -> dict[str, bool | None]:
    entity = case.entity
    return build_profile(
        procedure_type=case.procedure_type,
        ca_sous_seuil_l57a=entity.revenue_under_l57a,
        ca_sous_seuil_l52=entity.revenue_under_l52,
        titres_participation_ge_7_6m=entity.securities_over_7_6m,
        graves_irregularites=case.serious_irregularities,
        abus_de_droit=case.abuse_of_law,
    )


def list_cases(session: Session, *, include_closed: bool = False) -> list[Case]:
    stmt = select(Case).options(selectinload(Case.entity), selectinload(Case.deadlines),
                                selectinload(Case.adjustments)).order_by(Case.reference)
    if not include_closed:
        stmt = stmt.where(Case.status == "actif")
    return list(session.scalars(stmt))


# --------------------------------------------------------------------------- notifications


def record_notification(
    session: Session,
    case: Case,
    type_code: str,
    *,
    received_on: date | None,
    confirmed: bool,
    user: str,
    title: str | None = None,
    issued_on: date | None = None,
    delivery_mode: str | None = None,
    first_presentation_on: date | None = None,
    notes: str | None = None,
    duration_overrides: dict[str, int] | None = None,
) -> tuple[Notification, list[Deadline]]:
    """Enregistre une notification ; ne génère les échéances que si la réception est confirmée."""
    ntype = catalog().get(type_code)
    notif = Notification(
        case=case,
        type_code=type_code,
        direction=ntype.sens.value,
        title=title or ntype.libelle,
        issued_on=issued_on,
        delivery_mode=delivery_mode,
        first_presentation_on=first_presentation_on,
        received_on=received_on,
        notes=notes,
    )
    session.add(notif)
    session.flush()
    deadlines: list[Deadline] = []
    if confirmed:
        deadlines = confirm_reception(session, notif, received_on, user=user, duration_overrides=duration_overrides)
    else:
        add_event(session, case, received_on or date.today(), "notification", notif.title or ntype.libelle,
                  "Date de réception à confirmer : aucune échéance calculée.", automatic=True, notification=notif)
    return notif, deadlines


def pending_confirmations(session: Session) -> list[Notification]:
    stmt = select(Notification).where(Notification.reception_confirmed.is_(False),
                                      Notification.type_code != "NON_CLASSEE").options(
        selectinload(Notification.case))
    return list(session.scalars(stmt))


def confirm_reception(
    session: Session,
    notif: Notification,
    received_on: date | None,
    *,
    user: str,
    duration_overrides: dict[str, int] | None = None,
) -> list[Deadline]:
    """Validation humaine de la date de réception, puis calcul des échéances."""
    if received_on is None:
        raise ServiceError("La date de réception (ou d'événement) doit être renseignée avant confirmation.")
    if notif.reception_confirmed:
        raise ServiceError("La réception de cette notification a déjà été confirmée.")
    if notif.type_code == "NON_CLASSEE":
        raise ServiceError("Classez d'abord le courrier (type de notification) avant de confirmer sa réception.")
    if notif.first_presentation_on and received_on < notif.first_presentation_on:
        raise ServiceError("La date de réception ne peut pas précéder la date de première présentation.")
    case = notif.case
    ntype = catalog().get(notif.type_code)
    settings = get_settings(session)

    notif.received_on = received_on
    notif.reception_confirmed = True
    notif.confirmed_by = user
    notif.confirmed_at = datetime.now()

    existing = _active_results(case)
    results = compute_for_trigger(
        rules(), notif.type_code, received_on, profile=case_profile(case),
        safety_margin=settings.safety_margin, existing=existing, duration_overrides=duration_overrides,
    )
    created = [_store_result(session, case, notif, r) for r in results]

    _apply_side_effects(session, case, notif, received_on)

    case.phase = next_phase(case.phase, ntype)
    case.recovery_phase = recovery_phase(case.recovery_phase, ntype)
    description = f"{ntype.date_saisie} : {cal.format_date_fr(received_on)} (confirmée par {user})."
    if created:
        description += f" {len([d for d in created if d.applicable])} échéance(s) générée(s)."
    add_event(session, case, received_on, "notification", notif.title or ntype.libelle, description,
              automatic=True, notification=notif)
    session.flush()
    return created


def _active_results(case: Case) -> dict[str, DeadlineResult]:
    """Reconstitue les résultats de calcul des échéances actives (pour les règles chaînées)."""
    out: dict[str, DeadlineResult] = {}
    for d in sorted(case.deadlines, key=lambda x: x.id or 0):
        if d.superseded or not d.applicable or d.legal_date is None:
            continue
        rule = rules().get(d.rule_id)
        out[d.rule_id] = DeadlineResult(
            rule=rule, start_date=d.start_date, legal_date=d.legal_date, prudent_date=d.prudent_date,
            safety_date=d.safety_date,
            variants=[Variant(date.fromisoformat(v["date"]), v["label"]) for v in d.variants or []],
        )
    return out


def _store_result(session: Session, case: Case, notif: Notification, r: DeadlineResult) -> Deadline:
    d = Deadline(
        case=case,
        notification=notif,
        rule_id=r.rule_id,
        label=r.rule.libelle,
        kind=r.kind.value,
        nature=r.rule.nature.value,
        start_date=r.start_date,
        legal_date=r.legal_date,
        prudent_date=r.prudent_date,
        safety_date=r.safety_date,
        variants=[{"date": v.day.isoformat(), "label": v.label} for v in r.variants],
        explanations=list(r.explanations),
        warnings=list(r.warnings),
        sources=r.rule.sources_label(),
        effect=r.rule.effet,
        applicable=r.applicable,
        not_applicable_reason=r.not_applicable_reason,
        to_confirm=r.to_confirm,
    )
    session.add(d)
    session.flush()
    return d


def _apply_side_effects(session: Session, case: Case, notif: Notification, on: date) -> None:
    active = [d for d in case.deadlines if not d.superseded and not d.done and d.notification_id != notif.id]
    for new_rule, old_rules in SUPERSEDES.items():
        if any(d.rule_id == new_rule and d.notification_id == notif.id for d in case.deadlines):
            for d in active:
                if d.rule_id in old_rules:
                    d.superseded = True
    for d in active:
        if d.rule_id in SATISFIED_BY.get(notif.type_code, ()):
            mark_done(session, d, on, f"Satisfaite par l'enregistrement : {notif.title}", user=None)
        elif d.rule_id in ANSWERED_BY.get(notif.type_code, ()):
            d.done, d.done_on = True, on
            d.proof = f"Sans objet : {notif.title} reçue le {cal.format_date_fr(on)}"


def mark_done(session: Session, deadline: Deadline, done_on: date, proof: str | None, *, user: str | None) -> None:
    deadline.done = True
    deadline.done_on = done_on
    deadline.proof = proof
    reference = deadline.prudent_date if deadline.kind == "limite" else None
    late = reference is not None and done_on > reference
    title = f"Échéance satisfaite : {deadline.label}"
    description = proof or ""
    if late:
        description += f" ATTENTION : exécutée après la date légale prudente ({cal.format_date_fr(reference)})."
    if user:
        description += f" (par {user})"
    add_event(session, deadline.case, done_on, "echeance", title, description.strip(), automatic=True)


def reopen_deadline(deadline: Deadline) -> None:
    deadline.done, deadline.done_on, deadline.proof = False, None, None


# --------------------------------------------------------------------------- tableau de bord


def status_of(deadline: Deadline, today: date, imminent_days: int = 7) -> DeadlineStatus:
    if deadline.superseded:
        return DeadlineStatus.SANS_OBJET
    return deadline_status(deadline.display_date, today, done=deadline.done, applicable=deadline.applicable,
                           imminent_days=imminent_days)


def active_deadlines(session: Session) -> list[Deadline]:
    stmt = (
        select(Deadline)
        .join(Case)
        .where(Case.status == "actif", Deadline.superseded.is_(False), Deadline.applicable.is_(True))
        .options(selectinload(Deadline.case).selectinload(Case.entity))
    )
    return [d for d in session.scalars(stmt) if d.display_date is not None or d.kind == "information"]


def upcoming(deadlines: list[Deadline], today: date, horizon_days: int) -> list[Deadline]:
    limit = today + timedelta(days=horizon_days)
    rows = [d for d in deadlines if not d.done and d.display_date is not None and d.display_date <= limit]
    return sorted(rows, key=lambda d: d.display_date or date.max)


def next_deadline(case: Case, today: date) -> Deadline | None:
    rows = [d for d in case.deadlines if not d.done and not d.superseded and d.applicable
            and d.kind == "limite" and d.display_date is not None]
    rows.sort(key=lambda d: d.display_date or date.max)
    return rows[0] if rows else None


def case_stake(case: Case) -> dict[str, float]:
    contested = [a for a in case.adjustments if a.position != "accepte"]
    duties = sum(float(a.duties or 0) for a in contested)
    penalties = sum(float(a.interest or 0) + float(a.penalties or 0) for a in contested)
    return {"duties": duties, "penalties": penalties, "total": duties + penalties}


def stake_breakdown(cases: list[Case]) -> dict[str, dict[str, float]]:
    """Enjeu contesté par impôt, par entité et par phase."""
    out: dict[str, dict[str, float]] = {"impot": defaultdict(float), "entite": defaultdict(float),
                                        "phase": defaultdict(float)}
    for case in cases:
        for adj in case.adjustments:
            if adj.position == "accepte":
                continue
            amount = adj.total_at_stake
            out["impot"][adj.tax or "Non précisé"] += amount
            out["entite"][case.entity.name] += amount
            out["phase"][phase(case.phase).short] += amount
    return {k: dict(v) for k, v in out.items()}


def add_adjustment(session: Session, case: Case, title: str, **fields: object) -> Adjustment:
    adj = Adjustment(case=case, title=title, **fields)
    session.add(adj)
    session.flush()
    return adj
