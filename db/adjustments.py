"""Services du suivi des chefs de redressement par étape, du risque et des exports."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from core.adjustments import AdjustmentTrack, Alert, Stage, StageRecord, StageStatus, alerts_for
from core.penalties import RiskSummary, assess_risk
from db.models import Adjustment, AdjustmentStage, Case
from db.services import ServiceError, add_event, get_settings


def set_stage(
    session: Session,
    adjustment: Adjustment,
    stage: str,
    *,
    status: str,
    duties: float | Decimal | None = None,
    motivated: bool | None = None,
    decided_on: date | None = None,
    note: str | None = None,
) -> AdjustmentStage:
    """Crée ou met à jour la situation d'un chef à une étape."""
    try:
        stage_value, status_value = Stage(stage), StageStatus(status)
    except ValueError as exc:
        raise ServiceError(f"Étape ou statut inconnu : {stage} / {status}") from exc
    record = next((s for s in adjustment.stages if s.stage == stage_value.value), None)
    if record is None:
        record = AdjustmentStage(adjustment=adjustment, stage=stage_value.value, status=status_value.value)
        session.add(record)
    record.status = status_value.value
    record.duties = float(duties) if duties is not None else None
    record.motivated = motivated
    record.decided_on = decided_on
    record.note = note
    session.flush()
    return record


def remove_stage(session: Session, adjustment: Adjustment, stage: str) -> None:
    for record in list(adjustment.stages):
        if record.stage == stage:
            adjustment.stages.remove(record)  # suppression par cascade « delete-orphan »
    session.flush()


def track_of(adjustment: Adjustment) -> AdjustmentTrack:
    return AdjustmentTrack(
        title=adjustment.title,
        position=adjustment.position,
        argument=adjustment.argument,
        records=[StageRecord(Stage(s.stage), StageStatus(s.status), float(s.duties) if s.duties is not None else None,
                             s.motivated, s.decided_on, s.note) for s in adjustment.stages],
    )


def case_alerts(case: Case) -> list[Alert]:
    return alerts_for([track_of(a) for a in case.adjustments])


def initialize_from_pr(session: Session, case: Case, on: date | None = None) -> int:
    """Ouvre l'étape « Proposition de rectification » pour les chefs qui n'ont encore aucune étape."""
    created = 0
    for adj in case.adjustments:
        if not adj.stages:
            set_stage(session, adj, Stage.PR.value, status=StageStatus.MAINTENU.value,
                      duties=float(adj.duties) if adj.duties is not None else None, decided_on=on)
            created += 1
    if created:
        add_event(session, case, on or date.today(), "chefs", "Suivi par étape initialisé",
                  f"{created} chef(s) ouvert(s) au stade de la proposition de rectification.", automatic=True)
    return created


def adjustment_rows(case: Case) -> list[dict[str, Any]]:
    return [{
        "title": a.title, "duties": a.duties, "interest": a.interest, "penalties": a.penalties,
        "success_probability": a.success_probability, "provision": a.provision, "position": a.position,
    } for a in case.adjustments]


def case_risk(session: Session, case: Case) -> RiskSummary:
    return assess_risk(adjustment_rows(case), get_settings(session).success_probabilities)
