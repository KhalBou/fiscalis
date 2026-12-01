"""Calculateurs : intérêt de retard (CGI art. 1727), majorations (CGI art. 1728, 1729), risque résiduel.

Python pur. Les taux viennent de rules/penalites.yaml (sourcés et datés). Le calculateur ne tranche
aucune question juridique : le point de départ (date d'exigibilité) et le point d'arrêt sont choisis
par l'utilisateur parmi des options sourcées. Aucun arrondi n'est appliqué (montants au centime).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.deadlines.rules import Source, VerificationStatus

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "rules" / "penalites.yaml"
CENT = Decimal("0.01")


class PenaltiesError(Exception):
    pass


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Reduction(_Base):
    code: str
    libelle: str
    coefficient: float = Field(gt=0, le=1)
    sources: list[Source] = Field(min_length=1)


class StopPoint(_Base):
    code: str
    libelle: str
    note: str | None = None
    sources: list[Source] = Field(min_length=1)


class InterestRule(_Base):
    taux_mensuel_pct: float = Field(gt=0)
    sources: list[Source] = Field(min_length=1)
    note: str | None = None
    reductions: list[Reduction] = []
    points_arret: list[StopPoint] = Field(min_length=1)


class Surcharge(_Base):
    code: str
    libelle: str
    taux_pct: float = Field(ge=0, le=100)
    sources: list[Source] = Field(min_length=1)

    @property
    def to_confirm(self) -> bool:
        return any(s.statut is VerificationStatus.A_VERIFIER for s in self.sources)


class PenaltyRules(_Base):
    version: int
    mis_a_jour_le: date
    interet_retard: InterestRule
    majorations: list[Surcharge] = Field(min_length=1)

    def surcharge(self, code: str) -> Surcharge:
        for s in self.majorations:
            if s.code == code:
                return s
        raise KeyError(code)

    def reduction(self, code: str) -> Reduction:
        for r in self.interet_retard.reductions:
            if r.code == code:
                return r
        raise KeyError(code)

    def stop_point(self, code: str) -> StopPoint:
        for p in self.interet_retard.points_arret:
            if p.code == code:
                return p
        raise KeyError(code)

    @property
    def interest_to_confirm(self) -> bool:
        return any(s.statut is VerificationStatus.A_VERIFIER for s in self.interet_retard.sources)


def parse_penalties(data: Any) -> PenaltyRules:
    try:
        return PenaltyRules.model_validate(data)
    except ValidationError as exc:
        raise PenaltiesError(f"Référentiel des pénalités invalide :\n{exc}") from exc


def load_penalties(path: Path | str = DEFAULT_PATH) -> PenaltyRules:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PenaltiesError(f"Lecture impossible de {path} : {exc}") from exc
    return parse_penalties(raw)


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fr_money(value: Decimal | float) -> str:
    """Montant au format français : 100 000,00 €."""
    text = f"{Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP):,.2f}"
    return text.replace(",", "\u202f").replace(".", ",") + " €"


def fr_pct(value: Decimal | float) -> str:
    """Pourcentage au format français : 8,60 %."""
    return f"{Decimal(str(value)):.2f}".replace(".", ",") + " %"


# --------------------------------------------------------------------------- intérêt de retard


def months_between(start_month: date, stop_month: date) -> int:
    """Nombre de mois entiers du 1er jour de `start_month` au dernier jour de `stop_month` inclus."""
    count = (stop_month.year * 12 + stop_month.month) - (start_month.year * 12 + start_month.month) + 1
    return max(count, 0)


def first_day_next_month(day: date) -> date:
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


@dataclass
class InterestResult:
    base: Decimal
    start: date  # premier jour du premier mois décompté
    stop: date  # mois du point d'arrêt (jour quelconque du mois)
    months: int
    monthly_rate_pct: Decimal
    rate_pct: Decimal  # taux cumulé
    gross: Decimal
    reduction: Reduction | None
    amount: Decimal
    explanations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def compute_interest(
    rules: PenaltyRules,
    base: float | Decimal,
    *,
    due_date: date,
    stop_date: date,
    stop_point: str,
    reduction: str | None = None,
    income_tax_year: int | None = None,
) -> InterestResult:
    """Intérêt de retard.

    - point de départ : 1er jour du mois suivant la date d'exigibilité (`due_date`) ; en matière
      d'impôt sur le revenu (hors plus-values immobilières), 1er juillet de l'année suivant celle au
      titre de laquelle l'imposition est établie (`income_tax_year`) — CGI art. 1727, IV, 1 ;
    - point d'arrêt : dernier jour du mois de `stop_date`, selon l'option choisie (`stop_point`).
    """
    amount_base = Decimal(str(base))
    if amount_base < 0:
        raise PenaltiesError("La base de calcul ne peut pas être négative.")
    stop = rules.stop_point(stop_point)
    red = rules.reduction(reduction) if reduction else None
    result_warnings: list[str] = []
    if income_tax_year is not None:
        start = date(income_tax_year + 1, 7, 1)
        start_label = (f"1er juillet {income_tax_year + 1} (impôt sur le revenu établi au titre de {income_tax_year},"
                       " CGI art. 1727, IV, 1)")
    else:
        start = first_day_next_month(due_date)
        start_label = (f"1er jour du mois suivant l'exigibilité du {due_date:%d/%m/%Y} : {start:%d/%m/%Y} "
                       "(CGI art. 1727, IV, 1)")
    months = months_between(start, stop_date)
    if months == 0:
        result_warnings.append("Le point d'arrêt précède le point de départ : aucun intérêt décompté.")
    monthly = Decimal(str(rules.interet_retard.taux_mensuel_pct))
    rate = monthly * months
    gross = _money(amount_base * rate / 100)
    amount = _money(gross * Decimal(str(red.coefficient))) if red else gross
    last_day = (first_day_next_month(stop_date) - date.resolution) if months else stop_date
    explanations = [
        f"Base : {fr_money(amount_base)} de droits en principal (hors majorations).",
        f"Point de départ : {start_label}.",
        f"Point d'arrêt : {stop.libelle.lower()}, soit le {last_day:%d/%m/%Y} ({stop.sources[0].ref}).",
        f"{months} mois × {fr_pct(monthly)} = {fr_pct(rate)}.",
        f"Intérêt brut : {fr_money(gross)}.",
    ]
    if red:
        explanations.append(f"{red.libelle} : {fr_money(amount)}.")
    if stop.note:
        explanations.append(stop.note)
    if rules.interet_retard.note:
        result_warnings.append(rules.interet_retard.note)
    return InterestResult(base=amount_base, start=start, stop=stop_date, months=months, monthly_rate_pct=monthly,
                          rate_pct=rate, gross=gross, reduction=red, amount=amount, explanations=explanations,
                          warnings=result_warnings)


# --------------------------------------------------------------------------- majorations


@dataclass
class SurchargeResult:
    surcharge: Surcharge
    base: Decimal
    amount: Decimal


def compute_surcharge(rules: PenaltyRules, base: float | Decimal, code: str) -> SurchargeResult:
    """Majoration assise sur les droits (l'intérêt de retard s'y ajoute : BOI-CF-INF-10-10-20 § 150)."""
    amount_base = Decimal(str(base))
    if amount_base < 0:
        raise PenaltiesError("La base de calcul ne peut pas être négative.")
    surcharge = rules.surcharge(code)
    return SurchargeResult(surcharge, amount_base, _money(amount_base * Decimal(str(surcharge.taux_pct)) / 100))


# --------------------------------------------------------------------------- risque


DEFAULT_SUCCESS_PROBABILITIES = {"faible": 0.25, "moyenne": 0.50, "forte": 0.75}


@dataclass
class RiskLine:
    title: str
    at_stake: Decimal
    success_probability: float | None  # probabilité de succès du contribuable
    expected_risk: Decimal  # valeur attendue : enjeu × (1 − p)
    most_likely: Decimal  # montant le plus probable : enjeu si p < 50 %, sinon 0
    provision: Decimal | None  # montant provisionné saisi


@dataclass
class RiskSummary:
    lines: list[RiskLine]
    total_at_stake: Decimal
    total_expected: Decimal
    total_most_likely: Decimal
    total_provision: Decimal
    unassessed: list[str]


def assess_risk(
    adjustments: list[dict[str, Any]],
    probabilities: dict[str, float] | None = None,
) -> RiskSummary:
    """Risque résiduel par chef contesté.

    Chaque chef : {title, duties, interest, penalties, success_probability (faible|moyenne|forte|None),
    provision, position}. Les chefs acceptés ne sont pas des positions incertaines : risque = enjeu.
    Deux lectures sont fournies (IFRIC 23 : valeur attendue ou montant le plus probable) ; le choix
    de la méthode et des probabilités relève de l'appréciation de l'utilisateur.
    """
    probs = probabilities or DEFAULT_SUCCESS_PROBABILITIES
    lines: list[RiskLine] = []
    unassessed: list[str] = []
    for adj in adjustments:
        stake = Decimal(str(adj.get("duties") or 0)) + Decimal(str(adj.get("interest") or 0)) + Decimal(
            str(adj.get("penalties") or 0))
        if adj.get("position") == "accepte":
            p: float | None = 0.0
        else:
            label = adj.get("success_probability")
            p = probs.get(label) if label else None
        if p is None:
            unassessed.append(adj["title"])
            expected = most_likely = _money(stake)  # par prudence, risque total tant que non apprécié
        else:
            expected = _money(stake * Decimal(str(1 - p)))
            most_likely = _money(stake) if p < 0.5 else Decimal("0.00")
        provision = adj.get("provision")
        lines.append(RiskLine(adj["title"], _money(stake), p, expected, most_likely,
                              _money(Decimal(str(provision))) if provision not in (None, "") else None))
    return RiskSummary(
        lines=lines,
        total_at_stake=sum((line.at_stake for line in lines), Decimal("0.00")),
        total_expected=sum((line.expected_risk for line in lines), Decimal("0.00")),
        total_most_likely=sum((line.most_likely for line in lines), Decimal("0.00")),
        total_provision=sum((line.provision or Decimal("0.00") for line in lines), Decimal("0.00")),
        unassessed=unassessed,
    )
