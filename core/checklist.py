"""Bibliothèque des pièces par nature de chef de redressement et calcul des dates cibles.

Python pur, sans dépendance à Streamlit.
"""

from __future__ import annotations

import unicodedata
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from core.deadlines.calendar_fr import subtract_business_days

DEFAULT_LIBRARY_PATH = Path(__file__).resolve().parents[1] / "rules" / "pieces_par_chef.yaml"
PENALTIES_CODE = "penalites"


class ChecklistStatus(StrEnum):
    A_DEMANDER = "a_demander"
    RECUE = "recue"
    VALIDEE = "validee"
    PRODUITE = "produite"


STATUS_LABELS = {
    ChecklistStatus.A_DEMANDER: "À demander",
    ChecklistStatus.RECUE: "Reçue",
    ChecklistStatus.VALIDEE: "Validée",
    ChecklistStatus.PRODUITE: "Produite",
}


class LibraryError(Exception):
    pass


class Nature(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(pattern=r"^[a-z0-9_]+$")
    libelle: str
    mots_cles: list[str] = []
    pieces: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_pieces(self) -> Nature:
        if len(set(self.pieces)) != len(self.pieces):
            raise ValueError(f"{self.code} : pièce en double")
        return self


class Library(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int
    mis_a_jour_le: date
    natures: list[Nature] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_codes(self) -> Library:
        codes = [n.code for n in self.natures]
        if len(set(codes)) != len(codes):
            raise ValueError("codes de nature en double")
        return self

    def get(self, code: str) -> Nature:
        for nature in self.natures:
            if nature.code == code:
                return nature
        raise KeyError(code)

    @property
    def labels(self) -> dict[str, str]:
        return {n.code: n.libelle for n in self.natures}

    def suggest(self, title: str, legal_basis: str | None = None) -> str | None:
        """Propose la nature dont les mots-clés apparaissent le plus dans l'intitulé et la base légale.

        Les pénalités ne sont jamais proposées comme nature principale.
        """
        haystack = _normalize(f"{title} {legal_basis or ''}")
        best, best_score = None, 0
        for nature in self.natures:
            if nature.code == PENALTIES_CODE:
                continue
            score = sum(len(k) for k in nature.mots_cles if _normalize(k) in haystack)
            if score > best_score:
                best, best_score = nature.code, score
        return best

    def pieces_for(self, code: str, *, with_penalties: bool = False) -> list[tuple[str, str]]:
        """(nature, pièce) pour une nature, avec les pièces relatives aux pénalités si demandé."""
        items = [(code, p) for p in self.get(code).pieces]
        if with_penalties and code != PENALTIES_CODE and any(n.code == PENALTIES_CODE for n in self.natures):
            items += [(PENALTIES_CODE, p) for p in self.get(PENALTIES_CODE).pieces]
        return items


def _normalize(value: str) -> str:
    stripped = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return " ".join(stripped.lower().replace("’", "'").split())


def parse_library(data: Any) -> Library:
    try:
        return Library.model_validate(data)
    except ValidationError as exc:
        raise LibraryError(f"Bibliothèque des pièces invalide :\n{exc}") from exc


def load_library(path: Path | str = DEFAULT_LIBRARY_PATH) -> Library:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise LibraryError(f"Lecture impossible de {path} : {exc}") from exc
    return parse_library(raw)


def target_date(reference: date | None, margin_business_days: int) -> date | None:
    """Date cible d'une pièce : date de sécurité de l'échéance de la phase moins la marge (jours ouvrés)."""
    if reference is None:
        return None
    return subtract_business_days(reference, margin_business_days)
