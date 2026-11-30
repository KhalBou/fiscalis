"""Schéma et chargement du référentiel des délais (rules/delais.yaml).

Règle non négociable n° 1 : aucune règle sans source ni date de vérification. Le chargement échoue
(RulesError) si une règle n'a pas au moins une source datée.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

DEFAULT_RULES_PATH = Path(__file__).resolve().parents[2] / "rules" / "delais.yaml"


class RulesError(Exception):
    """Référentiel de délais invalide."""


class ParamStatus(StrEnum):
    """Statut d'un paramètre de computation (voir docs/DECISIONS_JURIDIQUES.md)."""

    OUI = "oui"  # appliqué à la date légale (texte ou jurisprudence constante)
    NON = "non"  # non appliqué
    DOCTRINE = "doctrine"  # BOFiP seulement : affiché en information, non appliqué
    A_VALIDER = "a_valider"  # non tranché : affiché en information, non appliqué

    @property
    def applied(self) -> bool:
        return self is ParamStatus.OUI

    @property
    def informative(self) -> bool:
        return self in (ParamStatus.DOCTRINE, ParamStatus.A_VALIDER)


class Nature(StrEnum):
    CONTRIBUABLE = "contribuable"  # délai à respecter par le contribuable
    ADMINISTRATION = "administration"  # délai imposé à l'administration (vigilance)


class DateKind(StrEnum):
    LIMITE = "limite"  # date à ne pas dépasser
    OUVERTURE = "ouverture"  # date à partir de laquelle une action est possible
    VIGILANCE = "vigilance"  # expiration d'un délai de l'administration
    INFORMATION = "information"  # rappel sans date calculable


class StartPoint(StrEnum):
    RECEPTION = "reception"
    EMISSION = "emission"
    EVENEMENT = "evenement"
    ECHEANCE = "echeance"  # chaînage sur une autre échéance (parent)
    ANNEE = "annee"  # année au titre de laquelle l'imposition est due (prescription)


class DurationUnit(StrEnum):
    JOURS = "jours"
    JOURS_OUVRES = "jours_ouvres"
    MOIS = "mois"
    FIN_ANNEE = "fin_annee"  # 31/12 de l'année N + annees
    AUCUN = "aucun"  # pas de délai chiffré


class VerificationStatus(StrEnum):
    VERIFIE = "verifie"
    A_VERIFIER = "a_verifier"


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(_Base):
    ref: str = Field(min_length=3)
    url: str | None = None
    verifie_le: date
    statut: VerificationStatus


class Duration(_Base):
    unite: DurationUnit
    valeur: int = 0
    annees: int = 0
    modifiable: bool = False  # délai fixé dans l'acte (ex. L. 13 B) : saisie possible d'une autre durée
    minimum: int | None = None  # durée minimale légale quand le délai est fixé dans l'acte

    @model_validator(mode="after")
    def _check(self) -> Duration:
        if self.valeur < 0:
            raise ValueError("valeur négative")
        if self.unite is DurationUnit.FIN_ANNEE and self.annees < 0:
            raise ValueError("annees négatif")
        return self


class ComputationParam(_Base):
    statut: ParamStatus
    source: str | None = None  # référence justifiant le statut (ex. « BOI-CF-IOR-10-50-10 § 192 »)


class Computation(_Base):
    franc: ComputationParam = ComputationParam(statut=ParamStatus.NON)
    report: ComputationParam = ComputationParam(statut=ParamStatus.A_VALIDER)
    acte: str | None = None  # ce qui fait foi : envoi (L. 286), réception au greffe…


class Condition(_Base):
    champ: str
    egal: bool
    libelle: str


class Rule(_Base):
    id: str = Field(pattern=r"^[A-Z0-9_]+$")
    libelle: str
    phase: str
    declencheurs: list[str] = Field(min_length=1)
    nature: Nature
    type_date: DateKind
    point_de_depart: StartPoint
    parent: str | None = None
    meme_date_que_parent: bool = False
    duree: Duration
    computation: Computation = Computation()
    effet: str
    conditions: list[Condition] = []
    message_si_non_applicable: str | None = None
    sources: list[Source]
    notes: str | None = None

    @field_validator("sources")
    @classmethod
    def _at_least_one_source(cls, value: list[Source]) -> list[Source]:
        if not value:
            raise ValueError("règle non négociable n° 1 : au moins une source datée est obligatoire")
        return value

    @model_validator(mode="after")
    def _check_chain(self) -> Rule:
        if self.point_de_depart is StartPoint.ECHEANCE and not self.parent:
            raise ValueError("point_de_depart 'echeance' exige un parent")
        if self.meme_date_que_parent and not self.parent:
            raise ValueError("meme_date_que_parent exige un parent")
        if self.type_date is DateKind.INFORMATION and self.duree.unite is not DurationUnit.AUCUN:
            raise ValueError("une règle 'information' n'a pas de durée")
        return self

    @property
    def verification_status(self) -> VerificationStatus:
        if any(s.statut is VerificationStatus.A_VERIFIER for s in self.sources):
            return VerificationStatus.A_VERIFIER
        return VerificationStatus.VERIFIE

    @property
    def to_confirm(self) -> bool:
        """Badge « à confirmer » : source non vérifiée."""
        return self.verification_status is VerificationStatus.A_VERIFIER

    @property
    def last_verified(self) -> date:
        return max(s.verifie_le for s in self.sources)

    def sources_label(self) -> str:
        return " ; ".join(s.ref for s in self.sources)


class Defaults(_Base):
    marge_securite_jours_ouvres: int = 5


class RuleSet(_Base):
    version: int
    mis_a_jour_le: date
    defaults: Defaults = Defaults()
    regles: list[Rule]

    @model_validator(mode="after")
    def _check_ids(self) -> RuleSet:
        ids = [r.id for r in self.regles]
        duplicates = {i for i in ids if ids.count(i) > 1}
        if duplicates:
            raise ValueError(f"identifiants en double : {sorted(duplicates)}")
        known = set(ids)
        for rule in self.regles:
            if rule.parent and rule.parent not in known:
                raise ValueError(f"{rule.id} : parent inconnu {rule.parent}")
        return self

    def get(self, rule_id: str) -> Rule:
        for rule in self.regles:
            if rule.id == rule_id:
                return rule
        raise KeyError(rule_id)

    def for_trigger(self, trigger: str) -> list[Rule]:
        return [r for r in self.regles if trigger in r.declencheurs]

    @property
    def triggers(self) -> set[str]:
        return {t for r in self.regles for t in r.declencheurs}


def parse_rules(data: Any) -> RuleSet:
    try:
        return RuleSet.model_validate(data)
    except ValidationError as exc:
        raise RulesError(f"Référentiel des délais invalide :\n{exc}") from exc


def load_rules(path: Path | str = DEFAULT_RULES_PATH) -> RuleSet:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RulesError(f"Lecture impossible de {path} : {exc}") from exc
    return parse_rules(raw)
