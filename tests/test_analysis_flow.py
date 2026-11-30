from datetime import date

import pytest

from core.analysis.schemas import AnalysisResult, ExtractedAdjustment, NotificationExtraction
from core.exports.bordereau import _latin1
from db import analysis
from db import services as svc
from tests.test_analysis_core import PR_TEXT
from tests.test_documents_core import make_pdf


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("FISCALIS_UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.delenv("FISCALIS_AI_DISABLED", raising=False)


@pytest.fixture()
def case(session):
    entity = svc.create_entity(session, "Exemple Industrie SAS", siren="000000001")
    return svc.create_case(session, entity=entity, reference="VC-1", title="Vérification",
                           procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5))


def test_depot_et_analyse_par_regles(session, case):
    notif = analysis.start_analysis(session, case, "pr.pdf", make_pdf(_latin1(PR_TEXT)), user="Me")
    assert notif.type_code == "NON_CLASSEE" and notif.analysis_status == "analysee_regles"
    result = analysis.result_of(notif)
    assert result.best_type == "PROPOSITION_RECTIFICATION"
    assert result.extraction.issued_on == "2026-01-12"
    assert analysis.pending_analyses(session) == [notif]
    # Un courrier non classé n'apparaît pas dans les dates à confirmer et ne peut pas être confirmé
    assert svc.pending_confirmations(session) == []
    with pytest.raises(svc.ServiceError, match="Classez"):
        svc.confirm_reception(session, notif, date(2026, 1, 15), user="Me")
    assert len(case.deadlines) == 0
    with pytest.raises(svc.ServiceError, match="déjà été déposé"):
        analysis.start_analysis(session, case, "copie.pdf", make_pdf(_latin1(PR_TEXT)), user="Me")


def test_validation_genere_echeances_chefs_et_pieces(session, case):
    notif = analysis.start_analysis(session, case, "pr.pdf", make_pdf(_latin1(PR_TEXT)), user="Me")
    with pytest.raises(svc.ServiceError, match="date de réception"):
        analysis.validate(session, notif, type_code="PROPOSITION_RECTIFICATION", user="Me", received_on=None,
                          confirmed=True)
    with pytest.raises(svc.ServiceError, match="type"):
        analysis.validate(session, notif, type_code="NON_CLASSEE", user="Me", received_on=None, confirmed=False)
    outcome = analysis.validate(
        session, notif, type_code="PROPOSITION_RECTIFICATION", user="Me", received_on=date(2026, 1, 15),
        confirmed=True, issued_on=date(2026, 1, 12), delivery_mode="lrar", first_presentation_on=date(2026, 1, 14),
        adjustments=[analysis.ValidatedAdjustment(title="Prix de transfert — redevance", legal_basis="CGI art. 57",
                                                  duties=1_250_000, penalty_rate=40),
                     analysis.ValidatedAdjustment(title="  ")],
        generate_checklists=True,
    )
    assert notif.analysis_status == "validee" and notif.reception_confirmed
    assert case.phase == "3_PR_RECUE"
    pr = next(d for d in outcome.deadlines if d.rule_id == "REPONSE_PR")
    assert pr.legal_date == date(2026, 2, 14)
    assert len(outcome.adjustments) == 1 and outcome.adjustments[0].nature_code == "prix_transfert"
    assert outcome.checklist_items > 0
    doc = case.documents[0]
    assert doc.title == "Proposition de rectification" and doc.phase == "3_PR_RECUE"
    assert doc.document_date == date(2026, 1, 12)
    assert [a.title for a in doc.adjustments] == ["Prix de transfert — redevance"]
    assert analysis.pending_analyses(session) == []
    with pytest.raises(svc.ServiceError, match="déjà été validé"):
        analysis.validate(session, notif, type_code="PROPOSITION_RECTIFICATION", user="Me",
                          received_on=date(2026, 1, 15), confirmed=True)


def test_validation_sans_confirmation(session, case):
    notif = analysis.start_analysis(session, case, "avis.txt", b"Avis de mise en recouvrement. " * 10, user="Me")
    outcome = analysis.validate(session, notif, type_code="AVIS_MISE_EN_RECOUVREMENT", user="Me",
                                received_on=date(2026, 3, 1), confirmed=False)
    assert outcome.deadlines == [] and outcome.warnings
    assert svc.pending_confirmations(session) == [notif]


def test_ia_desactivee_puis_activee(session, case, monkeypatch):
    notif = analysis.start_analysis(session, case, "pr.txt", PR_TEXT.encode(), user="Me")
    with pytest.raises(svc.ServiceError, match="désactivée"):
        analysis.run_ai(session, notif, user="Me")
    svc.save_setting(session, "ai_enabled", True)
    seen = {}

    def fake_extractor(text, *, type_labels, sensitive_terms, client, api_key):
        seen.update(text=text, sensitive=sensitive_terms, labels=type_labels)
        return AnalysisResult(source="ia", model="claude-opus-5-5", redacted_terms=2, extraction=NotificationExtraction(
            type_code="PROPOSITION_RECTIFICATION",
            adjustments=[ExtractedAdjustment(title="Redevance de marque", duties=10)]))

    result = analysis.run_ai(session, notif, user="Me", extractor=fake_extractor)
    assert seen["sensitive"] == ["Exemple Industrie SAS", "000000001"]
    assert "NON_CLASSEE" not in seen["labels"]
    assert result.extraction.issued_on == "2026-01-12"  # complété par les règles
    assert result.candidates and notif.analysis_status == "analysee_ia"
    assert any(e.kind == "analyse_ia" and "Anthropic" in e.description for e in case.events)
    monkeypatch.setenv("FISCALIS_AI_DISABLED", "1")
    with pytest.raises(svc.ServiceError, match="serveur"):
        analysis.run_ai(session, notif, user="Me", extractor=fake_extractor)


def test_ia_erreur_et_sans_texte(session, case):
    from core.analysis.ai import AIUnavailableError

    svc.save_setting(session, "ai_enabled", True)
    notif = analysis.start_analysis(session, case, "pr.txt", PR_TEXT.encode(), user="Me")

    def failing(*_a, **_k):
        raise AIUnavailableError("Appel à l'API Anthropic impossible")

    with pytest.raises(svc.ServiceError, match="impossible"):
        analysis.run_ai(session, notif, user="Me", extractor=failing)
    scan = analysis.start_analysis(session, case, "scan.png", b"\x89PNG fake", user="Me")
    assert "scanné" in analysis.result_of(scan).warnings[0]
    with pytest.raises(svc.ServiceError, match="Aucun texte"):
        analysis.run_ai(session, scan, user="Me")


def test_abandon(session, case):
    notif = analysis.start_analysis(session, case, "pr.txt", PR_TEXT.encode(), user="Me")
    analysis.discard(session, notif)
    assert analysis.pending_analyses(session) == []
    assert case.documents[0].notification_id is None
    with pytest.raises(svc.ServiceError):
        done = analysis.start_analysis(session, case, "autre.txt", b"Avis de mise en recouvrement. " * 9, user="Me")
        analysis.validate(session, done, type_code="AVIS_MISE_EN_RECOUVREMENT", user="Me", received_on=None,
                          confirmed=False)
        analysis.discard(session, done)
