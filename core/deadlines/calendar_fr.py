"""Calendrier français : jours fériés, jours ouvrés, jours ouvrables, report.

Liste des jours fériés : liste nationale (France métropolitaine), conforme à la remarque du
BOI-CTX-ADM-10-20-20 § 240 (vérifié le 30/11/2026). Le calendrier Alsace-Moselle (Vendredi saint,
26 décembre) n'est pas appliqué par défaut : c'est le choix prudent (moins de reports).

Aucune dépendance à Streamlit.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import holidays


@lru_cache(maxsize=64)
def _holidays_for_year(year: int) -> frozenset[date]:
    return frozenset(holidays.France(years=year, language="fr").keys())


def holiday_name(day: date) -> str | None:
    """Nom du jour férié, ou None."""
    return holidays.France(years=day.year, language="fr").get(day)


def is_holiday(day: date) -> bool:
    return day in _holidays_for_year(day.year)


def is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def is_business_day(day: date) -> bool:
    """Jour ouvré : du lundi au vendredi, hors jours fériés."""
    return not is_weekend(day) and not is_holiday(day)


def is_working_day_civil(day: date) -> bool:
    """Jour ouvrable au sens de l'article 642 du CPC : ni samedi, ni dimanche, ni férié."""
    return is_business_day(day)


def next_business_day(day: date) -> date:
    """Premier jour ouvrable à partir de `day` inclus (report CPC art. 642)."""
    current = day
    while not is_working_day_civil(current):
        current += timedelta(days=1)
    return current


def subtract_business_days(day: date, count: int) -> date:
    """Recule de `count` jours ouvrés à partir de `day` (exclu).

    Exemple : 5 jours ouvrés avant le samedi 14/02/2026 = lundi 09/02/2026.
    """
    if count < 0:
        raise ValueError("count doit être positif")
    current = day
    remaining = count
    while remaining:
        current -= timedelta(days=1)
        if is_business_day(current):
            remaining -= 1
    return current


def business_days_between(start: date, end: date) -> int:
    """Nombre de jours ouvrés dans l'intervalle ]start, end]. Négatif si end < start."""
    if end < start:
        return -business_days_between(end, start)
    count = 0
    current = start
    while current < end:
        current += timedelta(days=1)
        if is_business_day(current):
            count += 1
    return count


WEEKDAYS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)


def format_date_fr(day: date, with_weekday: bool = False) -> str:
    """Format JJ/MM/AAAA, éventuellement précédé du jour de la semaine."""
    text = day.strftime("%d/%m/%Y")
    if with_weekday:
        return f"{WEEKDAYS_FR[day.weekday()]} {text}"
    return text


def format_date_long_fr(day: date) -> str:
    """Exemple : samedi 14 février 2026."""
    return f"{WEEKDAYS_FR[day.weekday()]} {day.day} {MONTHS_FR[day.month - 1]} {day.year}"


def non_working_reason(day: date) -> str | None:
    """Explique pourquoi un jour n'est pas ouvrable (samedi, dimanche, nom du férié)."""
    name = holiday_name(day)
    if name:
        return f"jour férié ({name})"
    if day.weekday() == 5:
        return "samedi"
    if day.weekday() == 6:
        return "dimanche"
    return None
