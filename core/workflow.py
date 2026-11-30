"""Phases de la procédure (machine à états) et types de notifications.

Chaque transition est déclenchée par l'enregistrement d'une notification ; le moteur de délais
calcule ensuite les échéances associées au type de notification (déclencheur).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

DEFAULT_TYPES_PATH = Path(__file__).resolve().parents[1] / "rules" / "notification_types.yaml"


class Branch(StrEnum):
    PRE_CONTENTIEUX = "pre_contentieux"
    ASSIETTE = "assiette"
    RECOUVREMENT = "recouvrement"


@dataclass(frozen=True)
class Phase:
    code: str
    label: str
    short: str
    branch: Branch
    order: int


_PC, _AS, _RC = Branch.PRE_CONTENTIEUX, Branch.ASSIETTE, Branch.RECOUVREMENT

PHASES: tuple[Phase, ...] = (
    Phase("0_PRE_CONTROLE", "Pré-contrôle et demandes de l'administration", "Pré-contrôle", _PC, 0),
    Phase("1_AVIS_RECU", "Avis de vérification ou d'examen reçu", "Avis", _PC, 1),
    Phase("2_CONTROLE_EN_COURS", "Opérations de contrôle en cours", "Contrôle", _PC, 2),
    Phase("3_PR_RECUE", "Proposition de rectification reçue", "Proposition", _PC, 3),
    Phase("4_OBSERVATIONS_ENVOYEES", "Observations du contribuable envoyées", "Observations", _PC, 4),
    Phase("5_REPONSE_OBSERVATIONS", "Réponse aux observations reçue", "Réponse", _PC, 5),
    Phase("6_RECOURS_HIERARCHIQUE", "Recours hiérarchique et interlocution", "Interlocution", _PC, 6),
    Phase("7_COMMISSION", "Commission (CDI, CNI, Comité de l'abus de droit)", "Commission", _PC, 7),
    Phase("8_MISE_EN_RECOUVREMENT", "Mise en recouvrement (AMR ou rôle)", "Recouvrement", _PC, 8),
    Phase("9_RECLAMATION", "Réclamation préalable", "Réclamation", _AS, 9),
    Phase("10_DECISION_ADMIN", "Décision de l'administration", "Décision", _AS, 10),
    Phase("11_TRIBUNAL_ADMINISTRATIF", "Tribunal administratif", "Tribunal", _AS, 11),
    Phase("12_COUR_ADMINISTRATIVE_APPEL", "Cour administrative d'appel", "Cour d'appel", _AS, 12),
    Phase("13_CONSEIL_ETAT", "Conseil d'État", "Conseil d'État", _AS, 13),
    Phase("14_CLOTURE", "Clôture du dossier", "Clôture", _AS, 14),
    Phase("R1_ACTE_POURSUITE", "Acte de poursuite reçu", "Poursuite", _RC, 101),
    Phase("R2_CONTESTATION", "Contestation auprès du chef de service", "Contestation", _RC, 102),
    Phase("R3_JUGE", "Saisine du juge du recouvrement", "Juge", _RC, 103),
)

PHASES_BY_CODE = {p.code: p for p in PHASES}
INITIAL_PHASE = "0_PRE_CONTROLE"
MAIN_TRACK = tuple(p for p in PHASES if p.branch is not Branch.RECOUVREMENT)
RECOVERY_TRACK = tuple(p for p in PHASES if p.branch is Branch.RECOUVREMENT)


def phase(code: str) -> Phase:
    try:
        return PHASES_BY_CODE[code]
    except KeyError as exc:
        raise KeyError(f"phase inconnue : {code}") from exc


class ProcedureType(StrEnum):
    VERIFICATION = "verification_comptabilite"
    EXAMEN = "examen_comptabilite"
    CONTROLE_PIECES = "controle_sur_pieces"
    ESFP = "esfp"
    ABUS_DE_DROIT = "abus_de_droit"
    TAXATION_OFFICE = "taxation_office"
    CONTENTIEUX_ASSIETTE = "contentieux_assiette"
    CONTENTIEUX_RECOUVREMENT = "contentieux_recouvrement"


PROCEDURE_LABELS = {
    ProcedureType.VERIFICATION: "Vérification de comptabilité",
    ProcedureType.EXAMEN: "Examen de comptabilité",
    ProcedureType.CONTROLE_PIECES: "Contrôle sur pièces",
    ProcedureType.ESFP: "Examen de situation fiscale personnelle",
    ProcedureType.ABUS_DE_DROIT: "Procédure d'abus de droit",
    ProcedureType.TAXATION_OFFICE: "Taxation d'office",
    ProcedureType.CONTENTIEUX_ASSIETTE: "Contentieux d'assiette",
    ProcedureType.CONTENTIEUX_RECOUVREMENT: "Contentieux du recouvrement",
}


class Direction(StrEnum):
    RECUE = "recue"
    EMISE = "emise"
    EVENEMENT = "evenement"


DIRECTION_LABELS = {
    Direction.RECUE: "Courrier reçu",
    Direction.EMISE: "Courrier émis",
    Direction.EVENEMENT: "Événement de procédure",
}


class NotificationType(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    libelle: str
    sens: Direction
    date_saisie: str
    phase: str | None = None
    imprimes: list[str] = []
    mots_cles: list[str] = []

    @model_validator(mode="after")
    def _known_phase(self) -> NotificationType:
        if self.phase is not None and self.phase not in PHASES_BY_CODE:
            raise ValueError(f"{self.code} : phase inconnue {self.phase}")
        return self


class NotificationCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int
    types: list[NotificationType]

    @model_validator(mode="after")
    def _unique(self) -> NotificationCatalog:
        codes = [t.code for t in self.types]
        if len(codes) != len(set(codes)):
            raise ValueError("codes de notification en double")
        return self

    def get(self, code: str) -> NotificationType:
        for t in self.types:
            if t.code == code:
                return t
        raise KeyError(code)

    @property
    def codes(self) -> set[str]:
        return {t.code for t in self.types}


class WorkflowError(Exception):
    pass


def parse_catalog(data: Any) -> NotificationCatalog:
    try:
        return NotificationCatalog.model_validate(data)
    except ValidationError as exc:
        raise WorkflowError(f"Catalogue des notifications invalide :\n{exc}") from exc


def load_catalog(path: Path | str = DEFAULT_TYPES_PATH) -> NotificationCatalog:
    return parse_catalog(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def next_phase(current: str, notification: NotificationType) -> str:
    """Phase du dossier après enregistrement d'une notification.

    Le recouvrement est une branche parallèle : un acte de poursuite ne fait pas reculer la phase
    d'assiette, et inversement. Sur une même branche, la phase ne recule jamais (un courrier tardif
    enregistré après coup ne remet pas le dossier en arrière).
    """
    target_code = notification.phase
    if target_code is None:
        return current
    current_phase, target = phase(current), phase(target_code)
    if target.branch is Branch.RECOUVREMENT:
        return current if current_phase.branch is not Branch.RECOUVREMENT else _max(current_phase, target)
    if current_phase.branch is Branch.RECOUVREMENT:
        return target.code
    return _max(current_phase, target)


def _max(a: Phase, b: Phase) -> str:
    return (b if b.order > a.order else a).code


def recovery_phase(current_recovery: str | None, notification: NotificationType) -> str | None:
    """Phase de la branche recouvrement (suivie séparément sur le dossier)."""
    if notification.phase is None or phase(notification.phase).branch is not Branch.RECOUVREMENT:
        return current_recovery
    target = phase(notification.phase)
    if current_recovery is None:
        return target.code
    return _max(phase(current_recovery), target)


class StepState(StrEnum):
    DONE = "done"
    CURRENT = "current"
    TODO = "todo"


def stepper(current: str, track: tuple[Phase, ...] = MAIN_TRACK) -> list[tuple[Phase, StepState]]:
    """États des étapes pour le stepper horizontal de la fiche dossier."""
    current_phase = phase(current)
    steps: list[tuple[Phase, StepState]] = []
    for p in track:
        if p.code == current:
            state = StepState.CURRENT
        elif (p.order < current_phase.order and p.branch is current_phase.branch) or (
            current_phase.branch is Branch.ASSIETTE and p.branch is Branch.PRE_CONTENTIEUX
        ):
            state = StepState.DONE
        else:
            state = StepState.TODO
        steps.append((p, state))
    return steps


def build_profile(
    *,
    procedure_type: str | None,
    ca_sous_seuil_l57a: bool | None = None,
    ca_sous_seuil_l52: bool | None = None,
    titres_participation_ge_7_6m: bool | None = None,
    graves_irregularites: bool | None = None,
    abus_de_droit: bool | None = None,
) -> dict[str, bool | None]:
    """Profil utilisé par les conditions des règles de délais (entité + dossier).

    Une valeur None signifie « non renseigné » : l'échéance conditionnelle est alors générée par
    prudence, avec un avertissement.
    """
    pieces_ou_examen: bool | None = None
    if procedure_type is not None:
        pieces_ou_examen = procedure_type in (ProcedureType.EXAMEN, ProcedureType.CONTROLE_PIECES)
    if abus_de_droit is None and procedure_type is not None:
        abus_de_droit = procedure_type == ProcedureType.ABUS_DE_DROIT
    return {
        "ca_sous_seuil_l57a": ca_sous_seuil_l57a,
        "ca_sous_seuil_l52": ca_sous_seuil_l52,
        "titres_participation_ge_7_6m": titres_participation_ge_7_6m,
        "graves_irregularites": graves_irregularites,
        "procedure_pieces_ou_examen": pieces_ou_examen,
        "procedure_abus_de_droit": abus_de_droit,
    }
