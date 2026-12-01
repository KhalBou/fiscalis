from datetime import date
from decimal import Decimal

import pytest

from core.penalties import (
    PenaltiesError,
    assess_risk,
    compute_interest,
    compute_surcharge,
    first_day_next_month,
    load_penalties,
    months_between,
    parse_penalties,
)

RULES = load_penalties()


def test_referentiel_source_et_date():
    assert RULES.interet_retard.taux_mensuel_pct == 0.20
    assert RULES.interest_to_confirm  # abrogation différée signalée par Légifrance
    for s in RULES.majorations:
        assert s.sources and s.sources[0].verifie_le == date(2026, 12, 1)
    assert {s.code: s.taux_pct for s in RULES.majorations} == {
        "1728_a": 10, "1728_b": 40, "1728_c": 80, "1729_a": 40, "1729_b": 80, "1729_b_reduit": 40, "1729_c": 80}
    assert not RULES.surcharge("1729_a").to_confirm
    with pytest.raises(KeyError):
        RULES.surcharge("inconnue")
    with pytest.raises(KeyError):
        RULES.reduction("inconnue")
    with pytest.raises(KeyError):
        RULES.stop_point("inconnu")


def test_referentiel_invalide(tmp_path):
    with pytest.raises(PenaltiesError):
        parse_penalties({"version": 1})
    with pytest.raises(PenaltiesError, match="Lecture impossible"):
        load_penalties(tmp_path / "absent.yaml")


def test_mois():
    assert months_between(date(2023, 6, 1), date(2026, 4, 15)) == 35
    assert months_between(date(2026, 1, 1), date(2026, 4, 30)) == 4  # BOI-CF-INF-10-10-20 § 100
    assert months_between(date(2026, 5, 1), date(2026, 4, 30)) == 0
    assert first_day_next_month(date(2026, 12, 15)) == date(2027, 1, 1)


def test_point_d_arret_par_defaut_mois_de_la_pr():
    # Décision validée le 01/12/2026 : rectification de bonne foi sans majoration -> mois de la PR
    first = RULES.interet_retard.points_arret[0]
    assert first.code == "mois_pr" and "bonne foi" in first.note
    assert not any(s.statut.value == "a_verifier" for s in first.sources)


def test_interet_is_arrete_au_mois_de_la_pr():
    # Solde d'IS exigible le 15/05/2023, PR notifiée en avril 2026 : 35 mois × 0,20 % = 7 %
    r = compute_interest(RULES, 100_000, due_date=date(2023, 5, 15), stop_date=date(2026, 4, 15),
                         stop_point="mois_pr")
    assert r.start == date(2023, 6, 1) and r.months == 35
    assert r.rate_pct == Decimal("7.00")
    assert r.amount == Decimal("7000.00")
    assert any("30/04/2026" in e for e in r.explanations)
    assert any("35 mois × 0,20 % = 7,00 %" in e for e in r.explanations)
    assert any("100\u202f000,00 €" in e for e in r.explanations)
    assert r.warnings  # abrogation différée


def test_interet_reductions():
    l62 = compute_interest(RULES, 100_000, due_date=date(2023, 5, 15), stop_date=date(2026, 4, 15),
                           stop_point="mois_depot", reduction="L62")
    assert l62.gross == Decimal("7000.00") and l62.amount == Decimal("4900.00")
    v = compute_interest(RULES, 100_000, due_date=date(2023, 5, 15), stop_date=date(2026, 4, 15),
                         stop_point="mois_depot", reduction="V1727")
    assert v.amount == Decimal("3500.00")


def test_interet_impot_sur_le_revenu_et_cas_limites():
    ir = compute_interest(RULES, 10_000, due_date=date(2025, 9, 15), stop_date=date(2026, 10, 3),
                          stop_point="mois_paiement", income_tax_year=2024)
    assert ir.start == date(2025, 7, 1) and ir.months == 16  # juillet 2025 à octobre 2026
    assert ir.amount == Decimal("320.00")
    none = compute_interest(RULES, 10_000, due_date=date(2026, 5, 15), stop_date=date(2026, 5, 31),
                            stop_point="mois_paiement")
    assert none.months == 0 and none.amount == Decimal("0.00")
    assert any("précède" in w for w in none.warnings)
    with pytest.raises(PenaltiesError):
        compute_interest(RULES, -1, due_date=date(2026, 1, 1), stop_date=date(2026, 3, 1), stop_point="mois_pr")


def test_majorations():
    assert compute_surcharge(RULES, 1_250_000, "1729_a").amount == Decimal("500000.00")
    assert compute_surcharge(RULES, 333.33, "1728_a").amount == Decimal("33.33")
    with pytest.raises(PenaltiesError):
        compute_surcharge(RULES, -5, "1728_a")


def test_risque_residuel():
    summary = assess_risk([
        {"title": "Prix de transfert", "duties": 1_000_000, "interest": 70_000, "penalties": 400_000,
         "success_probability": "moyenne", "provision": 700_000, "position": "conteste"},
        {"title": "Provisions", "duties": 100_000, "success_probability": "forte", "position": "conteste"},
        {"title": "TVA", "duties": 50_000, "success_probability": "faible", "position": "partiel"},
        {"title": "Charges", "duties": 10_000, "position": "accepte"},
        {"title": "Chef non apprécié", "duties": 20_000, "position": "conteste"},
    ])
    by = {line.title: line for line in summary.lines}
    assert by["Prix de transfert"].expected_risk == Decimal("735000.00")
    assert by["Prix de transfert"].most_likely == Decimal("0.00")  # p = 50 % : pas « plus probable que non »
    assert by["Provisions"].expected_risk == Decimal("25000.00")
    assert by["TVA"].expected_risk == Decimal("37500.00") and by["TVA"].most_likely == Decimal("50000.00")
    assert by["Charges"].expected_risk == Decimal("10000.00")  # accepté : risque total
    assert by["Chef non apprécié"].expected_risk == Decimal("20000.00")  # prudence
    assert summary.unassessed == ["Chef non apprécié"]
    assert summary.total_at_stake == Decimal("1650000.00")
    assert summary.total_provision == Decimal("700000.00")
    custom = assess_risk([{"title": "X", "duties": 100, "success_probability": "forte", "position": "conteste"}],
                         {"faible": 0.1, "moyenne": 0.5, "forte": 0.9})
    assert custom.total_expected == Decimal("10.00")
