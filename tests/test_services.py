from datetime import date

import pytest
from sqlalchemy import select

from db import services as svc
from db.models import AuditLog, Deadline


def _case(session, **entity_fields):
    entity = svc.create_entity(session, "Société Démo SAS", siren="123456789", **entity_fields)
    return svc.create_case(session, entity=entity, reference="VC-2026-01", title="Vérification IS 2022-2023",
                           procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5))


def test_aucune_echeance_sans_confirmation(session):
    case = _case(session)
    notif, deadlines = svc.record_notification(session, case, "PROPOSITION_RECTIFICATION",
                                               received_on=date(2026, 1, 15), confirmed=False, user="Me Test")
    assert deadlines == []
    assert not notif.reception_confirmed
    assert case.phase == "0_PRE_CONTROLE"
    assert svc.pending_confirmations(session) == [notif]
    with pytest.raises(svc.ServiceError):
        svc.confirm_reception(session, notif, None, user="Me Test")
    created = svc.confirm_reception(session, notif, date(2026, 1, 15), user="Me Test")
    assert {d.rule_id for d in created} >= {"REPONSE_PR", "PROROGATION_PR_DEMANDE"}
    assert notif.confirmed_by == "Me Test"
    assert case.phase == "3_PR_RECUE"
    with pytest.raises(svc.ServiceError, match="déjà"):
        svc.confirm_reception(session, notif, date(2026, 1, 15), user="Me Test")


def test_premiere_presentation_coherente(session):
    case = _case(session)
    notif, _ = svc.record_notification(session, case, "PROPOSITION_RECTIFICATION", received_on=None,
                                       confirmed=False, user="x", first_presentation_on=date(2026, 1, 15))
    with pytest.raises(svc.ServiceError, match="première présentation"):
        svc.confirm_reception(session, notif, date(2026, 1, 10), user="x")


def test_pr_puis_prorogation_puis_observations(session):
    case = _case(session)
    _, created = svc.record_notification(session, case, "PROPOSITION_RECTIFICATION",
                                         received_on=date(2026, 1, 15), confirmed=True, user="Me Test")
    pr = next(d for d in created if d.rule_id == "REPONSE_PR")
    assert pr.legal_date == date(2026, 2, 14) and pr.safety_date == date(2026, 2, 9)
    assert pr.variants == [{"date": "2026-02-16", "label": pr.variants[0]["label"]}]
    regul = next(d for d in created if d.rule_id == "REGUL_L62")
    assert not regul.applicable  # vérification de comptabilité

    _, pro = svc.record_notification(session, case, "DEMANDE_PROROGATION_PR_ENVOYEE",
                                     received_on=date(2026, 2, 10), confirmed=True, user="Me Test")
    assert pro[0].rule_id == "PROROGATION_PR" and pro[0].legal_date == date(2026, 3, 16)
    assert pr.superseded
    demande = next(d for d in case.deadlines if d.rule_id == "PROROGATION_PR_DEMANDE")
    assert demande.done and demande.done_on == date(2026, 2, 10)

    svc.record_notification(session, case, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION",
                            received_on=date(2026, 3, 20), confirmed=True, user="Me Test")
    prorogee = next(d for d in case.deadlines if d.rule_id == "PROROGATION_PR")
    assert prorogee.done
    events = [e.description or "" for e in case.events]
    assert any("ATTENTION" in e for e in events)  # observations après le 16/03 : alerte de retard


def test_l57a_selon_profil_entite(session):
    case = _case(session, revenue_under_l57a=True, securities_over_7_6m=True)
    case.serious_irregularities = False
    _, created = svc.record_notification(session, case, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION",
                                         received_on=date(2026, 3, 2), confirmed=True, user="x")
    l57a = next(d for d in created if d.rule_id == "REPONSE_ADMIN_PME")
    assert not l57a.applicable and "7 600 000" in l57a.not_applicable_reason
    _, created = svc.record_notification(session, case, "REPONSE_AUX_OBSERVATIONS",
                                         received_on=date(2026, 4, 1), confirmed=True, user="x")
    assert case.phase == "5_REPONSE_OBSERVATIONS"


def test_reponse_administration_rend_vigilance_sans_objet(session):
    case = _case(session, revenue_under_l57a=True, securities_over_7_6m=False)
    case.serious_irregularities = False
    svc.record_notification(session, case, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION",
                            received_on=date(2026, 3, 2), confirmed=True, user="x")
    svc.record_notification(session, case, "REPONSE_AUX_OBSERVATIONS", received_on=date(2026, 4, 1),
                            confirmed=True, user="x")
    l57a = next(d for d in case.deadlines if d.rule_id == "REPONSE_ADMIN_PME")
    assert l57a.done and "Sans objet" in l57a.proof


def test_statuts_et_tableau_de_bord(session):
    case = _case(session)
    svc.record_notification(session, case, "PROPOSITION_RECTIFICATION", received_on=date(2026, 1, 15),
                            confirmed=True, user="x")
    deadlines = svc.active_deadlines(session)
    pr = next(d for d in deadlines if d.rule_id == "REPONSE_PR")
    assert svc.status_of(pr, date(2026, 2, 3)).value == "imminente"
    assert svc.status_of(pr, date(2026, 1, 20)).value == "a_venir"
    assert svc.status_of(pr, date(2026, 2, 10)).value == "depassee"
    soon = svc.upcoming(deadlines, date(2026, 2, 1), 30)
    assert soon[0].rule_id in ("REPONSE_PR", "PROROGATION_PR_DEMANDE")
    assert svc.next_deadline(case, date(2026, 2, 1)).display_date == date(2026, 2, 9)
    svc.mark_done(session, pr, date(2026, 2, 5), "Envoi LRAR n° 1A", user="x")
    assert svc.status_of(pr, date(2026, 2, 10)).value == "satisfaite"
    svc.reopen_deadline(pr)
    assert not pr.done
    pr.superseded = True
    assert svc.status_of(pr, date(2026, 2, 10)).value == "sans_objet"


def test_enjeu(session):
    case = _case(session)
    svc.add_adjustment(session, case, "Prix de transfert", tax="IS", duties=100_000, interest=10_000, penalties=40_000)
    svc.add_adjustment(session, case, "Charges", tax="IS", duties=5_000, position="accepte")
    svc.add_adjustment(session, case, "TVA déductible", tax="TVA", duties=20_000)
    stake = svc.case_stake(case)
    assert stake == {"duties": 120_000, "penalties": 50_000, "total": 170_000}
    breakdown = svc.stake_breakdown([case])
    assert breakdown["impot"] == {"IS": 150_000, "TVA": 20_000}
    assert breakdown["entite"] == {"Société Démo SAS": 170_000}
    assert svc.list_cases(session) == [case]


def test_reference_unique(session):
    case = _case(session)
    with pytest.raises(svc.ServiceError, match="existe déjà"):
        svc.create_case(session, entity=case.entity, reference="VC-2026-01", title="x",
                        procedure_type="examen_comptabilite", opened_on=date(2026, 1, 1))


def test_parametres(session):
    assert svc.get_settings(session).safety_margin == 5
    assert svc.get_settings(session).ai_enabled is False
    svc.save_setting(session, "safety_margin", 7)
    svc.save_setting(session, "safety_margin", 8)
    assert svc.get_settings(session).safety_margin == 8
    with pytest.raises(svc.ServiceError):
        svc.save_setting(session, "inconnu", 1)
    case = _case(session)
    _, created = svc.record_notification(session, case, "PROPOSITION_RECTIFICATION",
                                         received_on=date(2026, 1, 15), confirmed=True, user="x")
    pr = next(d for d in created if d.rule_id == "REPONSE_PR")
    assert pr.safety_date == date(2026, 2, 4)  # 8 jours ouvrés avant le 14/02


def test_journal_audit(session):
    case = _case(session)
    session.commit()
    case.title = "Nouveau titre"
    session.commit()
    logs = list(session.scalars(select(AuditLog).where(AuditLog.table_name == "cases")))
    actions = [log.action for log in logs]
    assert actions == ["create", "update"]
    assert logs[0].user == "Me Test"
    assert logs[1].changes["title"] == ["Vérification IS 2022-2023", "Nouveau titre"]
    d = Deadline(case=case, rule_id="X", label="x", kind="limite", nature="contribuable")
    session.add(d)
    session.commit()
    session.delete(d)
    session.commit()
    deleted = session.scalars(select(AuditLog).where(AuditLog.action == "delete")).all()
    assert deleted and deleted[0].changes["rule_id"] == "X"
