from datetime import date

import pytest

from db import ged
from db import services as svc
from tests.test_documents_core import make_docx, make_pdf


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("FISCALIS_UPLOADS_DIR", str(tmp_path / "uploads"))
    return tmp_path / "uploads"


@pytest.fixture()
def case(session):
    entity = svc.create_entity(session, "Société Démo SAS")
    return svc.create_case(session, entity=entity, reference="VC-1", title="Vérification",
                           procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5))


def test_depot_empreinte_indexation(session, case, uploads):
    tp = svc.add_adjustment(session, case, "Prix de transfert", tax="IS")
    doc = ged.add_document(session, case, "pr.pdf", make_pdf(), title="Proposition de rectification",
                           category="notification_admin", user="Me", adjustment_ids=[tp.id],
                           document_date=date(2026, 1, 15))
    assert doc.version == 1 and doc.is_current
    assert doc.phase == case.phase
    assert doc.confidentiality == "standard"
    assert (uploads / doc.storage_path).exists()
    assert ged.verify_integrity(doc)
    assert ged.read_bytes(doc).startswith(b"%PDF")
    assert [a.title for a in doc.adjustments] == ["Prix de transfert"]
    hits = ged.search(session, "transfert")
    assert [h.document.id for h in hits] == [doc.id]
    assert "[transfert]" in hits[0].snippet
    assert ged.search(session, "inexistant") == []
    assert ged.search(session, "?") == []
    assert any("Pièce ajoutée" in e.title for e in case.events)


def test_recherche_insensible_aux_accents_et_filtres(session, case):
    ged.add_document(session, case, "conv.docx", make_docx("Convention d'intégration fiscale"),
                     title="Convention", category="justificatif", user="Me")
    note = ged.add_document(session, case, "note.txt", b"Analyse du risque", title="Note interne",
                            category="analyse_interne", user="Me")
    assert note.is_confidential
    assert len(ged.search(session, "integration")) == 1
    assert len(ged.search(session, case_id=case.id)) == 2
    assert [h.document.title for h in ged.search(session, category="analyse_interne")] == ["Note interne"]
    assert ged.search(session, phase="9_RECLAMATION") == []


def test_doublon_et_versions(session, case, uploads):
    first = make_pdf("v1")  # mêmes octets réutilisés : le PDF généré contient un horodatage
    v1 = ged.add_document(session, case, "pr.pdf", first, title="Mémoire", category="juridictionnel", user="Me")
    with pytest.raises(ged.DuplicateDocumentError) as err:
        ged.add_document(session, case, "copie.pdf", first, title="Copie", category="juridictionnel", user="Me")
    assert err.value.existing.id == v1.id
    v2 = ged.add_document(session, case, "pr2.pdf", make_pdf("v2"), title="Mémoire", category="juridictionnel",
                          user="Me", new_version_of=v1)
    assert v2.version == 2 and v2.version_group == v1.version_group
    assert not v1.is_current
    assert [d.version for d in ged.versions(session, v2)] == [2, 1]
    assert len(ged.search(session, case_id=case.id)) == 1
    assert len(ged.search(session, case_id=case.id, include_old_versions=True)) == 2
    # Suppression de la version courante : la précédente redevient courante, le fichier est effacé
    path = uploads / v2.storage_path
    ged.delete_document(session, v2)
    assert v1.is_current and not path.exists()


def test_refus_formats_et_confidentialite(session, case):
    with pytest.raises(svc.ServiceError, match="Format"):
        ged.add_document(session, case, "virus.exe", b"MZ", title="x", category="justificatif", user="Me")
    with pytest.raises(svc.ServiceError, match="confidentialité"):
        ged.add_document(session, case, "a.txt", b"x", title="x", category="justificatif", user="Me",
                         confidentiality="secret")
    other = svc.create_case(session, entity=case.entity, reference="VC-2", title="Autre",
                            procedure_type="examen_comptabilite", opened_on=date(2026, 1, 5))
    doc = ged.add_document(session, case, "a.txt", b"abc", title="A", category="justificatif", user="Me")
    with pytest.raises(svc.ServiceError, match="même dossier"):
        ged.add_document(session, other, "b.txt", b"abcd", title="B", category="justificatif", user="Me",
                         new_version_of=doc)


def test_integrite_fichier_altere(session, case, uploads):
    doc = ged.add_document(session, case, "a.txt", b"original", title="A", category="justificatif", user="Me")
    (uploads / doc.storage_path).write_bytes(b"modifie")
    assert not ged.verify_integrity(doc)
    (uploads / doc.storage_path).unlink()
    assert not ged.verify_integrity(doc)
    with pytest.raises(svc.ServiceError, match="introuvable"):
        ged.read_bytes(doc)


def test_mise_a_jour_et_arborescence(session, case):
    tp = svc.add_adjustment(session, case, "Prix de transfert")
    doc = ged.add_document(session, case, "a.txt", b"facture", title="Facture", category="justificatif", user="Me")
    ged.add_document(session, case, "b.txt", b"courrier", title="Courrier", category="courrier_societe", user="Me")
    ged.update_document(session, doc, title="Facture 2022", adjustment_ids=[tp.id], phase="3_PR_RECUE",
                        confidentiality="confidentiel", category="justificatif", document_date=date(2022, 5, 1))
    assert doc.is_confidential and doc.document_date == date(2022, 5, 1)
    assert ged.search(session, "facture 2022")[0].document.id == doc.id
    t = ged.tree(case)
    assert t["3_PR_RECUE"]["justificatif"]["Prix de transfert"][0].title == "Facture 2022"
    assert t["0_PRE_CONTROLE"]["courrier_societe"]["Sans chef de redressement"][0].title == "Courrier"
    with pytest.raises(svc.ServiceError):
        ged.update_document(session, doc, confidentiality="autre")


def test_bordereau(session, case):
    d1 = ged.add_document(session, case, "a.txt", b"a", title="Contrat", category="justificatif", user="Me",
                          document_date=date(2021, 3, 1))
    d2 = ged.add_document(session, case, "b.txt", b"b", title="Factures", category="justificatif", user="Me")
    note = ged.add_document(session, case, "c.txt", b"c", title="Consultation", category="analyse_interne", user="Me")
    assert ged.next_exhibit_number(session, case, "Commission") == 1
    with pytest.raises(svc.ServiceError, match="secret professionnel"):
        ged.create_exhibit_list(session, case, title="B1", recipient="Commission", produced_on=date(2026, 3, 1),
                                document_ids=[d1.id, note.id], user="Me")
    with pytest.raises(svc.ServiceError, match="deux fois"):
        ged.create_exhibit_list(session, case, title="B1", recipient="Commission", produced_on=date(2026, 3, 1),
                                document_ids=[d1.id, d1.id], user="Me")
    with pytest.raises(svc.ServiceError, match="au moins"):
        ged.create_exhibit_list(session, case, title="B1", recipient="Commission", produced_on=date(2026, 3, 1),
                                document_ids=[], user="Me")
    b1 = ged.create_exhibit_list(session, case, title="Pièces communiquées", recipient="Commission",
                                 produced_on=date(2026, 3, 1), document_ids=[d2.id, d1.id], user="Me")
    assert [(i.number, i.label) for i in b1.items] == [(1, "Factures"), (2, "Contrat")]
    assert ged.next_exhibit_number(session, case, "Commission") == 3
    assert ged.next_exhibit_number(session, case, "Tribunal administratif") == 1
    assert ged.exhibit_numbers(session, d1) == [("Commission", 2)]
    with pytest.raises(svc.ServiceError, match="bordereau"):
        ged.delete_document(session, d1)
    b2 = ged.create_exhibit_list(session, case, title="Complément", recipient="Commission",
                                 produced_on=date(2026, 3, 10), document_ids=[note.id], user="Me", start_number=3,
                                 allow_confidential=True)
    assert b2.items[0].number == 3
    other = svc.create_case(session, entity=case.entity, reference="VC-3", title="Autre",
                            procedure_type="examen_comptabilite", opened_on=date(2026, 1, 5))
    with pytest.raises(svc.ServiceError, match="n'appartiennent pas"):
        ged.create_exhibit_list(session, other, title="X", recipient="TA", produced_on=date(2026, 3, 1),
                                document_ids=[d1.id], user="Me")
