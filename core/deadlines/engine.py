"""Moteur de calcul des délais (Python pur, aucune dépendance à Streamlit).

Principes (docs/DECISIONS_JURIDIQUES.md) :
- le jour du point de départ n'est jamais compté ; mois de quantième à quantième ;
- un paramètre de computation (franc, report) n'est appliqué à la date légale que si son statut
  est « oui » ; les statuts « doctrine » et « a_valider » produisent une variante d'information ;
- date prudente : la plus tôt pour une `limite`, la plus tardive pour une `ouverture` ou une
  `vigilance` ;
- date de sécurité (limites seulement) : date légale moins N jours ouvrés.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

from dateutil.relativedelta import relativedelta

from core.deadlines import calendar_fr as cal
from core.deadlines.rules import (
    DateKind,
    Duration,
    DurationUnit,
    ParamStatus,
    Rule,
    RuleSet,
    StartPoint,
)

Profile = Mapping[str, bool | None]

_STATUS_LABEL = {
    ParamStatus.OUI: "appliqué",
    ParamStatus.NON: "non appliqué",
    ParamStatus.DOCTRINE: "prévu par la doctrine, non appliqué",
    ParamStatus.A_VALIDER: "à valider, non appliqué",
}


@dataclass(frozen=True)
class Variant:
    """Date alternative, affichée en information (jamais retenue comme date légale d'une limite)."""

    day: date
    label: str


@dataclass
class DeadlineResult:
    rule: Rule
    start_date: date | None
    applicable: bool = True
    not_applicable_reason: str | None = None
    legal_date: date | None = None
    prudent_date: date | None = None
    safety_date: date | None = None
    variants: list[Variant] = field(default_factory=list)
    explanations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def rule_id(self) -> str:
        return self.rule.id

    @property
    def kind(self) -> DateKind:
        return self.rule.type_date

    @property
    def to_confirm(self) -> bool:
        """Badge « à confirmer » : source à vérifier ou paramètre de computation non tranché."""
        comp = self.rule.computation
        return self.rule.to_confirm or ParamStatus.A_VALIDER in (comp.franc.statut, comp.report.statut)

    @property
    def display_date(self) -> date | None:
        """Date mise en avant dans l'interface : sécurité pour une limite, sinon date prudente."""
        return self.safety_date if self.kind is DateKind.LIMITE else self.prudent_date


class DeadlineStatus(StrEnum):
    A_VENIR = "a_venir"
    IMMINENTE = "imminente"
    DEPASSEE = "depassee"
    SATISFAITE = "satisfaite"
    SANS_OBJET = "sans_objet"


STATUS_LABELS_FR = {
    DeadlineStatus.A_VENIR: "À venir",
    DeadlineStatus.IMMINENTE: "Imminente",
    DeadlineStatus.DEPASSEE: "Dépassée",
    DeadlineStatus.SATISFAITE: "Satisfaite",
    DeadlineStatus.SANS_OBJET: "Sans objet",
}


def deadline_status(
    reference: date | None,
    today: date,
    *,
    done: bool = False,
    applicable: bool = True,
    imminent_days: int = 7,
) -> DeadlineStatus:
    """Statut d'une échéance au regard de sa date de référence (date de sécurité ou prudente)."""
    if not applicable or reference is None:
        return DeadlineStatus.SANS_OBJET
    if done:
        return DeadlineStatus.SATISFAITE
    if reference < today:
        return DeadlineStatus.DEPASSEE
    if (reference - today).days <= imminent_days:
        return DeadlineStatus.IMMINENTE
    return DeadlineStatus.A_VENIR


def days_left(reference: date, today: date) -> int:
    return (reference - today).days


def countdown_label(reference: date, today: date) -> str:
    """« J-12 », « J0 », « J+3 » (dépassée)."""
    n = days_left(reference, today)
    if n > 0:
        return f"J-{n}"
    if n == 0:
        return "J0"
    return f"J+{-n}"


# --------------------------------------------------------------------------- calcul


def _fmt(day: date) -> str:
    return cal.format_date_fr(day, with_weekday=True)


def add_duration(start: date, duration: Duration, override: int | None = None) -> date:
    """Ajoute la durée au point de départ (jour du point de départ non compté)."""
    value = duration.valeur if override is None else override
    unit = duration.unite
    if unit is DurationUnit.JOURS:
        return start + timedelta(days=value)
    if unit is DurationUnit.JOURS_OUVRES:
        current, remaining = start, value
        while remaining:
            current += timedelta(days=1)
            if cal.is_business_day(current):
                remaining -= 1
        return current
    if unit is DurationUnit.MOIS:
        return start + relativedelta(months=value)
    if unit is DurationUnit.FIN_ANNEE:
        return date(start.year + duration.annees, 12, 31)
    raise ValueError("durée non calculable (unité « aucun »)")


def _duration_label(duration: Duration, override: int | None) -> str:
    value = duration.valeur if override is None else override
    unit = duration.unite
    if unit is DurationUnit.JOURS:
        return f"{value} jours"
    if unit is DurationUnit.JOURS_OUVRES:
        return f"{value} jours ouvrés"
    if unit is DurationUnit.MOIS:
        return f"{value} mois"
    return f"31 décembre de la {duration.annees}e année suivante"


_START_LABEL = {
    StartPoint.RECEPTION: "réception",
    StartPoint.EMISSION: "émission",
    StartPoint.EVENEMENT: "événement",
    StartPoint.ANNEE: "année d'imposition",
}


def _check_conditions(rule: Rule, profile: Profile | None, result: DeadlineResult) -> bool:
    profile = profile or {}
    for cond in rule.conditions:
        value = profile.get(cond.champ)
        if value is None:
            result.warnings.append(
                f"Condition non renseignée dans le profil : {cond.libelle}. "
                "Échéance générée par prudence : compléter le profil de l'entité ou du dossier."
            )
        elif value != cond.egal:
            result.applicable = False
            reason = rule.message_si_non_applicable or "Règle non applicable au profil."
            result.not_applicable_reason = f"{reason} (condition non remplie : {cond.libelle})"
            return False
    return True


def compute_deadline(
    rule: Rule,
    start: date | None,
    *,
    profile: Profile | None = None,
    safety_margin: int = 5,
    duration_override: int | None = None,
    parent: DeadlineResult | None = None,
) -> DeadlineResult:
    """Calcule une échéance à partir de sa date de départ (ou de l'échéance parente)."""
    if rule.point_de_depart is StartPoint.ECHEANCE:
        if parent is None or parent.legal_date is None:
            raise ValueError(f"{rule.id} : l'échéance parente {rule.parent} est requise")
        start = parent.legal_date
    if start is None:
        raise ValueError(f"{rule.id} : date de départ requise")

    result = DeadlineResult(rule=rule, start_date=start)
    if not _check_conditions(rule, profile, result):
        return result

    if rule.type_date is DateKind.INFORMATION:
        result.explanations.append("Rappel sans délai chiffré.")
        if rule.notes:
            result.explanations.append(rule.notes)
        return result

    comp = rule.computation

    # --- Échéance miroir (ex. date limite de demande de prorogation = fin du délai initial)
    if rule.meme_date_que_parent:
        assert parent is not None and parent.legal_date is not None
        result.legal_date = parent.legal_date
        result.variants = list(parent.variants)
        result.explanations.append(
            f"Même date que l'échéance « {parent.rule.libelle} » : {_fmt(parent.legal_date)}."
        )
        result.warnings.extend(w for w in parent.warnings if w not in result.warnings)
        return _finalize(rule, result, safety_margin)

    # --- Durée
    if duration_override is not None:
        if not rule.duree.modifiable:
            raise ValueError(f"{rule.id} : la durée de ce délai n'est pas modifiable")
        if rule.duree.minimum is not None and duration_override < rule.duree.minimum:
            result.warnings.append(
                f"Durée saisie ({_duration_label(rule.duree, duration_override)}) inférieure au minimum "
                f"légal ({_duration_label(rule.duree, rule.duree.minimum)}) : vérifier l'acte. "
                "La durée saisie, plus courte, est retenue par prudence."
            )

    if rule.point_de_depart is StartPoint.ECHEANCE:
        assert parent is not None
        result.explanations.append(
            f"Point de départ : date légale de l'échéance « {parent.rule.libelle} », {_fmt(start)}."
        )
    elif rule.point_de_depart is StartPoint.ANNEE:
        result.explanations.append(f"Imposition due au titre de {start.year}.")
    else:
        result.explanations.append(
            f"Point de départ : {_START_LABEL[rule.point_de_depart]} le {_fmt(start)} (jour non compté)."
        )

    base = add_duration(start, rule.duree, duration_override)
    result.explanations.append(f"Délai de {_duration_label(rule.duree, duration_override)} : {_fmt(base)}.")

    is_year_end = rule.duree.unite is DurationUnit.FIN_ANNEE
    legal = base

    # --- Paramètres appliqués (statut « oui »)
    if comp.franc.statut.applied and not is_year_end:
        legal = legal + timedelta(days=1)
        result.explanations.append(
            f"Délai franc ({comp.franc.source or 'appliqué'}) : jour d'échéance non compté, {_fmt(legal)}."
        )
    if comp.report.statut.applied and not cal.is_working_day_civil(legal):
        reason = cal.non_working_reason(legal)
        legal = cal.next_business_day(legal)
        result.explanations.append(
            f"Report au premier jour ouvrable ({reason} ; {comp.report.source or 'appliqué'}) : {_fmt(legal)}."
        )

    # --- Variante d'information (statuts « doctrine » / « a_valider »)
    if comp.franc.statut.informative or comp.report.statut.informative:
        alt = base
        notes: list[str] = []
        if comp.franc.statut is not ParamStatus.NON and not is_year_end:
            alt = alt + timedelta(days=1)
            if comp.franc.statut.informative:
                notes.append(_param_note("délai franc", comp.franc.statut, comp.franc.source))
        if comp.report.statut is not ParamStatus.NON and not cal.is_working_day_civil(alt):
            reason = cal.non_working_reason(alt)
            alt = cal.next_business_day(alt)
            if comp.report.statut.informative:
                notes.append(
                    _param_note(f"report au premier jour ouvrable ({reason})", comp.report.statut,
                                comp.report.source)
                )
        if alt != legal and notes:
            result.variants.append(Variant(alt, "; ".join(notes)))

    result.legal_date = legal
    if rule.type_date is DateKind.LIMITE and not cal.is_working_day_civil(legal):
        result.warnings.append(
            f"L'échéance tombe un {cal.non_working_reason(legal)} : la date légale prudente "
            f"{_fmt(legal)} est retenue."
        )
    return _finalize(rule, result, safety_margin)


def _param_note(name: str, status: ParamStatus, source: str | None) -> str:
    src = f" — {source}" if source else ""
    return f"{name} : {_STATUS_LABEL[status]}{src}"


def _finalize(rule: Rule, result: DeadlineResult, safety_margin: int) -> DeadlineResult:
    assert result.legal_date is not None
    kind = rule.type_date
    if kind is DateKind.OUVERTURE:
        # L'action est possible le lendemain de l'expiration du délai.
        result.legal_date = result.legal_date + timedelta(days=1)
        result.variants = [Variant(v.day + timedelta(days=1), v.label) for v in result.variants]
        result.explanations.append(f"Action possible à compter du {_fmt(result.legal_date)}.")

    candidates = [result.legal_date, *(v.day for v in result.variants)]
    if kind is DateKind.LIMITE:
        result.prudent_date = min(candidates)
        result.safety_date = cal.subtract_business_days(result.prudent_date, safety_margin)
        for v in result.variants:
            result.explanations.append(f"Information : {_fmt(v.day)} ({v.label}).")
        if safety_margin:
            result.explanations.append(
                f"Date de sécurité : {safety_margin} jours ouvrés avant, {_fmt(result.safety_date)}."
            )
    else:
        result.prudent_date = max(candidates)
        if result.prudent_date != result.legal_date:
            label = "ouverture" if kind is DateKind.OUVERTURE else "expiration"
            result.explanations.append(
                f"Date prudente d'{label} retenue : {_fmt(result.prudent_date)} (la plus tardive des variantes)."
            )
        if kind is DateKind.VIGILANCE:
            result.explanations.append(
                "Délai de l'administration : son dépassement peut ouvrir un argument ; ne l'invoquer qu'après "
                f"le {_fmt(result.prudent_date)}."
            )
    return result


def _ordered(rules: Iterable[Rule]) -> list[Rule]:
    """Ordonne les règles pour que chaque parent précède ses enfants."""
    pending = list(rules)
    ordered: list[Rule] = []
    ids = {r.id for r in pending}
    while pending:
        progressed = False
        for rule in list(pending):
            if rule.parent is None or rule.parent not in ids or rule.parent in {r.id for r in ordered}:
                ordered.append(rule)
                pending.remove(rule)
                progressed = True
        if not progressed:  # pragma: no cover - cycle impossible avec des parents uniques
            raise ValueError("cycle dans les règles chaînées")
    return ordered


def compute_for_trigger(
    ruleset: RuleSet,
    trigger: str,
    event_date: date,
    *,
    profile: Profile | None = None,
    safety_margin: int | None = None,
    existing: Mapping[str, DeadlineResult] | None = None,
    duration_overrides: Mapping[str, int] | None = None,
) -> list[DeadlineResult]:
    """Calcule toutes les échéances déclenchées par un événement (notification reçue ou émise)."""
    margin = ruleset.defaults.marge_securite_jours_ouvres if safety_margin is None else safety_margin
    known: dict[str, DeadlineResult] = dict(existing or {})
    overrides = duration_overrides or {}
    results: list[DeadlineResult] = []
    for rule in _ordered(ruleset.for_trigger(trigger)):
        parent = known.get(rule.parent) if rule.parent else None
        result = compute_deadline(
            rule,
            event_date,
            profile=profile,
            safety_margin=margin,
            duration_override=overrides.get(rule.id),
            parent=parent,
        )
        known[rule.id] = result
        results.append(result)
    return results
