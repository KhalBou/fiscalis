"""Suivi des chefs de redressement à travers les phases et alertes de cohérence (Python pur).

Étapes : proposition de rectification → réponse aux observations → interlocution → commission →
mise en recouvrement → décision sur réclamation → tribunal → cour → Conseil d'État.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum


class Stage(StrEnum):
    PR = "pr"
    ROC = "roc"
    INTERLOCUTION = "interlocution"
    COMMISSION = "commission"
    AMR = "amr"
    RECLAMATION = "reclamation"
    TA = "ta"
    CAA = "caa"
    CE = "ce"


STAGES: tuple[Stage, ...] = tuple(Stage)
STAGE_LABELS = {
    Stage.PR: "Proposition de rectification",
    Stage.ROC: "Réponse aux observations",
    Stage.INTERLOCUTION: "Recours hiérarchique / interlocution",
    Stage.COMMISSION: "Commission",
    Stage.AMR: "Mise en recouvrement",
    Stage.RECLAMATION: "Décision sur réclamation",
    Stage.TA: "Tribunal administratif",
    Stage.CAA: "Cour administrative d'appel",
    Stage.CE: "Conseil d'État",
}
STAGE_SHORT = {
    Stage.PR: "PR", Stage.ROC: "Réponse", Stage.INTERLOCUTION: "Interlocution", Stage.COMMISSION: "Commission",
    Stage.AMR: "AMR", Stage.RECLAMATION: "Réclamation", Stage.TA: "TA", Stage.CAA: "CAA", Stage.CE: "CE",
}


class StageStatus(StrEnum):
    MAINTENU = "maintenu"
    PARTIEL = "partiel"
    ABANDONNE = "abandonne"


STATUS_LABELS = {
    StageStatus.MAINTENU: "Maintenu",
    StageStatus.PARTIEL: "Partiellement abandonné",
    StageStatus.ABANDONNE: "Abandonné / dégrevé",
}


@dataclass(frozen=True)
class StageRecord:
    stage: Stage
    status: StageStatus
    duties: float | None = None  # droits en jeu à ce stade
    motivated: bool | None = None  # réponse motivée (réponse aux observations)
    decided_on: date | None = None
    note: str | None = None

    @property
    def still_at_stake(self) -> bool:
        return self.status is not StageStatus.ABANDONNE or bool(self.duties)


@dataclass
class AdjustmentTrack:
    title: str
    position: str = "conteste"  # accepte | conteste | partiel
    argument: str | None = None
    records: list[StageRecord] = field(default_factory=list)

    def ordered(self) -> list[StageRecord]:
        return sorted(self.records, key=lambda r: STAGES.index(r.stage))

    def record(self, stage: Stage) -> StageRecord | None:
        return next((r for r in self.records if r.stage is stage), None)

    @property
    def current(self) -> StageRecord | None:
        ordered = self.ordered()
        return ordered[-1] if ordered else None


class AlertKind(StrEnum):
    ABANDON_PUIS_REPRISE = "abandon_puis_reprise"
    SANS_MOTIVATION = "sans_motivation"
    AGGRAVATION = "aggravation"
    OUBLI_RECLAMATION = "oubli_reclamation"
    SANS_ARGUMENTAIRE = "sans_argumentaire"


@dataclass(frozen=True)
class Alert:
    adjustment: str
    kind: AlertKind
    message: str
    source: str | None = None
    severity: str = "danger"  # danger | warn


def alerts_for(tracks: list[AdjustmentTrack]) -> list[Alert]:
    """Contrôles de cohérence entre les étapes, pour l'ensemble des chefs d'un dossier."""
    out: list[Alert] = []
    claim_filed = any(t.record(Stage.RECLAMATION) for t in tracks)
    for track in tracks:
        ordered = track.ordered()
        # 1. Chef abandonné à une étape, puis encore présent à une étape ultérieure
        for i, rec in enumerate(ordered):
            if rec.status is StageStatus.ABANDONNE:
                later = next((r for r in ordered[i + 1:] if r.still_at_stake), None)
                if later:
                    out.append(Alert(
                        track.title, AlertKind.ABANDON_PUIS_REPRISE,
                        f"Abandonné au stade « {STAGE_LABELS[rec.stage]} » mais encore présent au stade "
                        f"« {STAGE_LABELS[later.stage]} » : vérifier l'acte et, le cas échéant, le contester.",
                    ))
                    break
        # 2. Maintenu sans réponse motivée
        roc = track.record(Stage.ROC)
        if roc and roc.status is not StageStatus.ABANDONNE and roc.motivated is not True:
            out.append(Alert(
                track.title, AlertKind.SANS_MOTIVATION,
                "Maintenu dans la réponse aux observations sans réponse motivée renseignée : la réponse de "
                "l'administration qui rejette les observations doit être motivée.",
                "LPF L. 57 (cité au BOI-CF-IOR-10-30 § 180)",
                "danger" if roc.motivated is False else "warn",
            ))
        # 3. Droits supérieurs à ceux de la première étape chiffrée (en principe la proposition)
        baseline = next((r for r in ordered if r.duties is not None), None)
        for rec in ordered:
            if baseline and rec is not baseline and rec.duties is not None and rec.duties > (baseline.duties or 0):
                out.append(Alert(
                    track.title, AlertKind.AGGRAVATION,
                    f"Droits plus élevés au stade « {STAGE_LABELS[rec.stage]} » ({rec.duties:,.0f} €) qu'au stade "
                    f"« {STAGE_LABELS[baseline.stage]} » ({baseline.duties or 0:,.0f} €) : une imposition établie sur "
                    "des bases excédant celles proposées est irrégulière pour l'excédent.".replace(",", " "),
                    "BOI-CF-IOR-10-50-10 § 840",
                ))
                break
        # 4. Chef mis en recouvrement mais absent de la réclamation
        amr = track.record(Stage.AMR)
        if (claim_filed and amr and amr.still_at_stake and not track.record(Stage.RECLAMATION)
                and track.position != "accepte"):
            out.append(Alert(
                track.title, AlertKind.OUBLI_RECLAMATION,
                "Mis en recouvrement et contesté, mais non repris dans la réclamation : vérifier qu'il figure dans la "
                "réclamation, ou la compléter tant que le délai de réclamation court.",
            ))
        # 5. Contesté sans argumentaire
        if track.position in ("conteste", "partiel") and not (track.argument or "").strip():
            out.append(Alert(track.title, AlertKind.SANS_ARGUMENTAIRE,
                             "Contesté sans argumentaire renseigné.", severity="warn"))
    return out
