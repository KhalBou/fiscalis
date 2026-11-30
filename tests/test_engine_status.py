from datetime import date

import pytest

from core.deadlines.engine import (
    DeadlineStatus,
    add_duration,
    compute_deadline,
    countdown_label,
    days_left,
    deadline_status,
)
from core.deadlines.rules import Duration, DurationUnit, load_rules

TODAY = date(2026, 11, 30)


def test_statuts():
    assert deadline_status(date(2026, 12, 20), TODAY) is DeadlineStatus.A_VENIR
    assert deadline_status(date(2026, 12, 7), TODAY) is DeadlineStatus.IMMINENTE
    assert deadline_status(TODAY, TODAY) is DeadlineStatus.IMMINENTE
    assert deadline_status(date(2026, 11, 29), TODAY) is DeadlineStatus.DEPASSEE
    assert deadline_status(date(2026, 11, 29), TODAY, done=True) is DeadlineStatus.SATISFAITE
    assert deadline_status(None, TODAY) is DeadlineStatus.SANS_OBJET
    assert deadline_status(date(2026, 12, 20), TODAY, applicable=False) is DeadlineStatus.SANS_OBJET


def test_compte_a_rebours():
    assert days_left(date(2026, 12, 12), TODAY) == 12
    assert countdown_label(date(2026, 12, 12), TODAY) == "J-12"
    assert countdown_label(TODAY, TODAY) == "J0"
    assert countdown_label(date(2026, 11, 27), TODAY) == "J+3"


def test_duree_non_calculable():
    with pytest.raises(ValueError):
        add_duration(TODAY, Duration(unite=DurationUnit.AUCUN))


def test_fin_de_mois_quantieme():
    assert add_duration(date(2026, 8, 31), Duration(unite=DurationUnit.MOIS, valeur=6)) == date(2027, 2, 28)
    assert add_duration(date(2027, 8, 31), Duration(unite=DurationUnit.MOIS, valeur=6)) == date(2028, 2, 29)


def test_echeance_information_avec_date_affichee_vide():
    rules = load_rules()
    r = compute_deadline(rules.get("RECOURS_HIERARCHIQUE"), TODAY)
    assert r.display_date is None
    assert r.kind.value == "information"
    assert any("charte" in e for e in r.explanations)
