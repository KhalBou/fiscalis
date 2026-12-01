import io
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from core.adjustments import STAGE_LABELS, STAGES, AlertKind
from core.exports.excel import case_workbook, deadlines_workbook
from db import adjustments as adj_svc
from db import services as svc


@pytest.fixture()
def case(session):
    entity = svc.create_entity(session, "Société Démo SAS")
    case = svc.create_case(session, entity=entity, reference="VC-1", title="Vérification",
                           procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5))
    svc.add_adjustment(session, case, "Prix de transfert", duties=100_000, interest=7_000, penalties=40_000,
                       success_probability="moyenne", argument="Étude de comparables")
    svc.add_adjustment(session, case, "Provisions", duties=50_000, success_probability="forte",
                       argument="Test de dépréciation")
    return case


def test_suivi_par_etape_et_alertes(session, case):
    assert adj_svc.initialize_from_pr(session, case, date(2026, 1, 15)) == 2
    assert adj_svc.initialize_from_pr(session, case) == 0  # pas de doublon
    tp, prov = case.adjustments
    assert tp.stages[0].stage == "pr" and float(tp.stages[0].duties) == 100_000
    adj_svc.set_stage(session, tp, "roc", status="maintenu", duties=100_000, motivated=True)
    adj_svc.set_stage(session, prov, "commission", status="abandonne", duties=0)
    adj_svc.set_stage(session, prov, "amr", status="maintenu", duties=50_000)
    adj_svc.set_stage(session, tp, "amr", status="maintenu", duties=100_000)
    adj_svc.set_stage(session, tp, "reclamation", status="maintenu", duties=100_000)
    kinds = {(a.adjustment, a.kind) for a in adj_svc.case_alerts(case)}
    assert ("Provisions", AlertKind.ABANDON_PUIS_REPRISE) in kinds
    assert ("Provisions", AlertKind.OUBLI_RECLAMATION) in kinds
    assert not any(a == "Prix de transfert" for a, _ in kinds)
    # Mise à jour d'une étape existante, puis suppression
    adj_svc.set_stage(session, prov, "amr", status="abandonne", duties=0)
    assert len([s for s in prov.stages if s.stage == "amr"]) == 1
    assert ("Provisions", AlertKind.ABANDON_PUIS_REPRISE) not in {(a.adjustment, a.kind)
                                                                  for a in adj_svc.case_alerts(case)}
    adj_svc.remove_stage(session, prov, "amr")
    assert all(s.stage != "amr" for s in prov.stages)
    with pytest.raises(svc.ServiceError, match="inconnu"):
        adj_svc.set_stage(session, tp, "etape", status="maintenu")


def test_risque_du_dossier_avec_probabilites_parametrees(session, case):
    summary = adj_svc.case_risk(session, case)
    assert summary.total_expected == Decimal("86000.00")  # 147 000 × 50 % + 50 000 × 25 %
    svc.save_setting(session, "success_probabilities", {"faible": 0.1, "moyenne": 0.4, "forte": 0.9})
    assert adj_svc.case_risk(session, case).total_expected == Decimal("93200.00")


def test_exports_excel(session, case):
    adj_svc.initialize_from_pr(session, case, date(2026, 1, 15))
    rows = [{**r, "nature": None, "tax": "IS", "fiscal_year": "2023", "legal_basis": "CGI art. 57",
             "penalty_rate": 40, "status": None, "argument": "x"} for r in adj_svc.adjustment_rows(case)]
    data = case_workbook(
        case_label="VC-1 — Vérification", adjustments=rows,
        stage_labels=[STAGE_LABELS[s] for s in STAGES], stage_matrix=[["Maintenu"] + [""] * 8] * 2,
        risk_lines=[{"title": "Prix de transfert", "at_stake": 147000, "probability": "50 %", "expected": 73500,
                     "most_likely": 0, "provision": None}],
        deadlines=[{"label": "Réponse à la PR", "kind": "Délai à respecter", "display": date(2026, 2, 9),
                    "legal": date(2026, 2, 14), "status": "À venir", "sources": "LPF R*57-1"}],
        generated_on=date(2026, 12, 1),
    )
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Chefs de redressement", "Suivi par étape", "Risque", "Échéances", "Informations"]
    assert wb["Chefs de redressement"]["A2"].value == "Prix de transfert"
    assert wb["Chefs de redressement"]["F2"].number_format.startswith("#,##0.00")
    assert wb["Échéances"]["D2"].value.date() == date(2026, 2, 14)
    assert "Ne remplace pas" in wb["Informations"]["B3"].value
    flat = deadlines_workbook([{"case": "VC-1", "entity": "Démo", "label": "x", "kind": "y", "display": None,
                                "legal": None, "status": "À venir", "to_confirm": "", "sources": "s"}],
                              date(2026, 12, 1))
    assert load_workbook(io.BytesIO(flat))["Échéances"]["A2"].value == "VC-1"
