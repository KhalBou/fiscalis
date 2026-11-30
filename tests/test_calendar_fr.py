from datetime import date

import pytest

from core.deadlines import calendar_fr as cal


def test_jours_feries_nationaux_2026():
    for d in [
        date(2026, 1, 1), date(2026, 4, 6), date(2026, 5, 1), date(2026, 5, 8), date(2026, 5, 14),
        date(2026, 5, 25), date(2026, 7, 14), date(2026, 8, 15), date(2026, 11, 1),
        date(2026, 11, 11), date(2026, 12, 25),
    ]:
        assert cal.is_holiday(d), d
    # Pas de calendrier Alsace-Moselle par défaut
    assert not cal.is_holiday(date(2026, 4, 3))  # Vendredi saint
    assert not cal.is_holiday(date(2026, 12, 26))


def test_jour_ouvre():
    assert cal.is_business_day(date(2026, 2, 13))  # vendredi
    assert not cal.is_business_day(date(2026, 2, 14))  # samedi
    assert not cal.is_business_day(date(2026, 2, 15))  # dimanche
    assert not cal.is_business_day(date(2026, 5, 1))  # férié


def test_report_premier_jour_ouvrable():
    assert cal.next_business_day(date(2026, 2, 14)) == date(2026, 2, 16)
    # samedi 31/10, dimanche 1/11 Toussaint -> lundi 2/11
    assert cal.next_business_day(date(2026, 10, 31)) == date(2026, 11, 2)
    assert cal.next_business_day(date(2026, 2, 16)) == date(2026, 2, 16)
    # Pentecôte 2026 : samedi 23, dimanche 24, lundi 25 férié -> mardi 26
    assert cal.next_business_day(date(2026, 5, 23)) == date(2026, 5, 26)


def test_recul_jours_ouvres():
    assert cal.subtract_business_days(date(2026, 2, 14), 5) == date(2026, 2, 9)
    assert cal.subtract_business_days(date(2026, 2, 16), 5) == date(2026, 2, 9)
    # traverse le 1er mai et le 8 mai 2026 (vendredis)
    assert cal.subtract_business_days(date(2026, 5, 11), 5) == date(2026, 4, 30)
    assert cal.subtract_business_days(date(2026, 2, 14), 0) == date(2026, 2, 14)
    with pytest.raises(ValueError):
        cal.subtract_business_days(date(2026, 2, 14), -1)


def test_jours_ouvres_entre():
    assert cal.business_days_between(date(2026, 2, 9), date(2026, 2, 14)) == 4
    assert cal.business_days_between(date(2026, 2, 14), date(2026, 2, 9)) == -4
    assert cal.business_days_between(date(2026, 2, 9), date(2026, 2, 9)) == 0


def test_formats():
    assert cal.format_date_fr(date(2026, 2, 14)) == "14/02/2026"
    assert cal.format_date_fr(date(2026, 2, 14), with_weekday=True) == "samedi 14/02/2026"
    assert cal.format_date_long_fr(date(2026, 8, 6)) == "jeudi 6 août 2026"


def test_motif_jour_non_ouvrable():
    assert cal.non_working_reason(date(2026, 2, 14)) == "samedi"
    assert cal.non_working_reason(date(2026, 2, 15)) == "dimanche"
    assert cal.non_working_reason(date(2026, 11, 1)) == "jour férié (Toussaint)"
    assert cal.non_working_reason(date(2026, 2, 16)) is None
    assert cal.holiday_name(date(2026, 2, 16)) is None
