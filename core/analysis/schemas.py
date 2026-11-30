"""Schémas de l'analyse d'une notification (règles locales et extraction structurée par IA).

Ces données sont des PROPOSITIONS : rien n'est enregistré sans validation humaine, et la date de
réception n'est jamais extraite automatiquement (règle non négociable n° 2).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class ExtractedAdjustment(BaseModel):
    """Chef de redressement lu dans le courrier."""

    title: str = Field(description="Intitulé court du chef de redressement, tel que formulé par l'administration")
    legal_basis: str | None = Field(default=None, description="Base légale invoquée (ex. « CGI art. 57 »)")
    fiscal_year: str | None = Field(default=None, description="Exercice ou période concernés (ex. « 2022 »)")
    tax: str | None = Field(default=None, description="Impôt : IS, TVA, RAS, CVAE, IR ou Autre")
    base_amount: float | None = Field(default=None, description="Base rectifiée, en euros")
    duties: float | None = Field(default=None, description="Droits rappelés, en euros")
    interest: float | None = Field(default=None, description="Intérêt de retard, en euros")
    penalties: float | None = Field(default=None, description="Montant des majorations, en euros")
    penalty_rate: float | None = Field(default=None, description="Taux de majoration en pourcentage (ex. 40)")
    penalty_basis: str | None = Field(default=None, description="Fondement de la majoration (ex. « CGI art. 1729 a »)")


class NotificationExtraction(BaseModel):
    """Éléments lus dans le courrier. Les dates sont au format AAAA-MM-JJ."""

    type_code: str | None = Field(default=None, description="Code du type de notification, pris dans la liste fournie")
    issued_on: str | None = Field(default=None, description="Date d'émission figurant sur le courrier, AAAA-MM-JJ")
    form_number: str | None = Field(default=None, description="Numéro d'imprimé (ex. « 3924-SD »)")
    tax_office: str | None = Field(default=None, description="Service émetteur")
    signatory: str | None = Field(default=None, description="Signataire (nom et qualité)")
    fiscal_years: list[str] = Field(default_factory=list, description="Exercices ou périodes visés")
    taxes: list[str] = Field(default_factory=list, description="Impôts visés (IS, TVA, RAS, CVAE, IR, Autre)")
    adjustments: list[ExtractedAdjustment] = Field(default_factory=list,
                                                   description="Chefs de redressement, un par rehaussement")
    penalties_summary: str | None = Field(default=None, description="Pénalités appliquées et leur fondement")
    response_delay_text: str | None = Field(default=None, description="Délai de réponse mentionné, cité tel quel")
    attention_points: list[str] = Field(default_factory=list,
                                        description="Points d'attention de procédure relevés dans le courrier")

    def issued_on_date(self) -> date | None:
        if not self.issued_on:
            return None
        try:
            return date.fromisoformat(self.issued_on)
        except ValueError:
            return None


class Candidate(BaseModel):
    code: str
    score: float
    reasons: list[str] = []


class AnalysisResult(BaseModel):
    """Résultat stocké sur la notification (JSON) jusqu'à la validation humaine."""

    source: Literal["regles", "ia"]
    candidates: list[Candidate] = []
    extraction: NotificationExtraction = NotificationExtraction()
    warnings: list[str] = []
    model: str | None = None
    redacted_terms: int = 0

    @property
    def best_type(self) -> str | None:
        if self.extraction.type_code:
            return self.extraction.type_code
        return self.candidates[0].code if self.candidates else None
