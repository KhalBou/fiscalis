from datetime import date

from core import documents as docs
from core.letters import TEMPLATES_BY_CODE, render_letter
from db import letters
from db import services as svc


def test_contexte_du_dossier(session):
    entity = svc.create_entity(session, "Exemple Industrie SAS", siren="000000001")
    case = svc.create_case(session, entity=entity, reference="VC-1", title="Vérification",
                           procedure_type="verification_comptabilite", opened_on=date(2026, 1, 5), taxes="IS",
                           periods="2022, 2023", tax_office="DVNI")
    svc.record_notification(session, case, "PROPOSITION_RECTIFICATION", received_on=date(2026, 1, 15),
                            issued_on=date(2026, 1, 12), confirmed=True, user="Me")
    svc.add_adjustment(session, case, "Prix de transfert", duties=1000, penalties=400, legal_basis="CGI art. 57")
    svc.add_adjustment(session, case, "Charges", duties=50, position="accepte")
    ctx = letters.letter_context(case, today=date(2026, 2, 1), signatory="Me Exemple")
    assert ctx.values["date_pr"] == "12/01/2026" and ctx.values["date_reception_pr"] == "15/01/2026"
    assert ctx.values["echeance_reponse_pr"] == "14/02/2026"
    assert ctx.values["montant_conteste"] == "1 400,00 €"
    assert ctx.values["procedure"] == "Vérification de comptabilité" and ctx.values["signataire"] == "Me Exemple"
    assert [c.title for c in ctx.chefs] == ["Prix de transfert"]  # chef accepté exclu
    text = docs.extract_text("c.docx", render_letter(TEMPLATES_BY_CODE["prorogation_pr"], ctx))
    assert "expire le 14/02/2026" in text and "DVNI" in text
    svc.record_notification(session, case, "DEMANDE_PROROGATION_PR_ENVOYEE", received_on=date(2026, 2, 5),
                            confirmed=True, user="Me")
    assert letters.letter_context(case, today=date(2026, 2, 6)).values["echeance_reponse_pr"] == "16/03/2026"
