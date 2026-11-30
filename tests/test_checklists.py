from datetime import date

import pytest

from db import checklists as chk
from db import ged
from db import services as svc


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("FISCALIS_UPLOADS_DIR", str(tmp_path / "uploads"))


@pytest.fixture()
def case(session):
    entity = svc.create_entity(session, "Société Démo SAS")
    case = svc.create_case(session, entity=entity, reference="VC-1", title="Vérification",
                           procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5))
    svc.record_notification(session, case, "PROPOSITION_RECTIFICATION", received_on=date(2026, 1, 15),
                            confirmed=True, user="Me")
    return case


def test_generation_calee_sur_l_echeance(session, case):
    adj = svc.add_adjustment(session, case, "Prix de transfert — redevance", legal_basis="CGI art. 57",
                             penalty_rate=40)
    items = chk.generate_for_adjustment(session, adj, owner="Juriste", today=date(2026, 1, 20))
    assert adj.nature_code == "prix_transfert"
    labels = [i.label for i in items]
    assert labels[0].startswith("Documentation prix de transfert")
    assert "Éléments démontrant la bonne foi" in labels  # majoration de 40 %
    # Échéance : réponse à la PR, date de sécurité 09/02/2026 ; marge 5 jours ouvrés -> 02/02/2026
    assert {i.target_date for i in items} == {date(2026, 2, 2)}
    assert all(i.deadline.rule_id in ("REPONSE_PR", "PROROGATION_PR_DEMANDE") for i in items)
    assert all(i.owner == "Juriste" for i in items)
    # Pas de doublon à la régénération
    assert chk.generate_for_adjustment(session, adj, today=date(2026, 1, 20)) == []


def test_nature_imposee_ou_inconnue(session, case):
    adj = svc.add_adjustment(session, case, "Chef sans indice")
    with pytest.raises(svc.ServiceError, match="à préciser"):
        chk.generate_for_adjustment(session, adj)
    with pytest.raises(svc.ServiceError, match="inconnue"):
        chk.generate_for_adjustment(session, adj, nature_code="zzz")
    items = chk.generate_for_adjustment(session, adj, nature_code="tva", today=date(2026, 1, 20))
    assert not any("bonne foi" in i.label for i in items)
    assert chk.progress(items) == (0, len(items))


def test_statuts_documents_et_retards(session, case):
    adj = svc.add_adjustment(session, case, "TVA déductible", legal_basis="CGI art. 271")
    items = chk.generate_for_adjustment(session, adj, today=date(2026, 1, 20))
    doc = ged.add_document(session, case, "f.txt", b"factures", title="Factures", category="justificatif", user="Me")
    chk.link_document(items[0], doc)
    assert items[0].status == "recue"
    chk.set_status(items[1], "validee")
    with pytest.raises(ValueError):
        chk.set_status(items[2], "inconnu")
    assert chk.progress(items)[0] == 2
    late = chk.overdue_items(session, date(2026, 2, 3))
    assert len(late) == len(items) - 2
    assert chk.overdue_items(session, date(2026, 2, 2)) == []
    manual = chk.add_manual_item(session, case, " Attestation du CAC ", target=date(2026, 1, 25))
    assert manual.label == "Attestation du CAC"
    other = svc.create_case(session, entity=case.entity, reference="VC-2", title="Autre",
                            procedure_type="examen_comptabilite", opened_on=date(2026, 1, 5))
    foreign = ged.add_document(session, other, "g.txt", b"autre", title="Autre", category="justificatif", user="Me")
    with pytest.raises(svc.ServiceError, match="même dossier"):
        chk.link_document(items[3], foreign)
    chk.link_document(items[3], None)
    assert items[3].document is None


def test_sans_echeance_pas_de_date_cible(session):
    entity = svc.create_entity(session, "X")
    case = svc.create_case(session, entity=entity, reference="EC-1", title="Examen",
                           procedure_type="examen_comptabilite", opened_on=date(2026, 1, 5))
    adj = svc.add_adjustment(session, case, "Provision pour risque", legal_basis="CGI art. 39, 1-5°")
    items = chk.generate_for_adjustment(session, adj)
    assert all(i.target_date is None for i in items)
