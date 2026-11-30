from datetime import date
from types import SimpleNamespace

import pytest

from core.analysis import ai
from core.analysis.classifier import analyze_with_rules, classify, find_dates, normalize
from core.analysis.schemas import AnalysisResult, ExtractedAdjustment, NotificationExtraction
from core.workflow import load_catalog

CATALOG = load_catalog()

PR_TEXT = """DIRECTION DES VÉRIFICATIONS NATIONALES ET INTERNATIONALES
Paris, le 12 janvier 2026
N° 3924-SD
PROPOSITION DE RECTIFICATION
Société Exemple Industrie SAS — SIREN : 000 000 001
Exercices clos les 31 décembre 2022 et 31 décembre 2023.
Impôt sur les sociétés et taxe sur la valeur ajoutée.
Les rectifications envisagées sont motivées ci-après.
Vous disposez d'un délai de trente jours à compter de la réception de la présente pour faire parvenir
votre acceptation ou vos observations. Contact : verif@dgfip.finances.gouv.fr, 01 23 45 67 89.
Rappel de droits : 125 000 000 euros.
"""

AVIS_EXAMEN = """Le 20/11/2026
AVIS D'EXAMEN DE COMPTABILITÉ (n° 3923-EC-SD)
Vous devez adresser une copie du fichier des écritures comptables dans un délai de quinze jours à compter
de la réception du présent avis (article L. 47 AA du livre des procédures fiscales). Période : 2024."""

ACTE = """Le 31 août 2026, mise en demeure de payer valant commandement : à défaut de paiement, saisie
administrative à tiers détenteur. Cet acte de poursuite peut être contesté dans un délai de deux mois."""


def test_normalisation():
    assert normalize("Délai  de TRENTE\njours") == "delai de trente jours"


def test_classification_pr_par_imprime_et_mots_cles():
    candidates = classify(PR_TEXT, CATALOG)
    assert candidates[0].code == "PROPOSITION_RECTIFICATION"
    assert "imprimé n° 3924" in candidates[0].reasons


def test_classification_avis_examen_et_poursuite():
    assert classify(AVIS_EXAMEN, CATALOG)[0].code == "AVIS_EXAMEN_COMPTABILITE"
    assert classify(ACTE, CATALOG)[0].code == "ACTE_DE_POURSUITE"
    assert classify("Texte sans rapport avec la fiscalité.", CATALOG) == []


def test_extraction_par_regles():
    result = analyze_with_rules(PR_TEXT, CATALOG)
    assert result.source == "regles"
    ex = result.extraction
    assert ex.issued_on == "2026-01-12"
    assert ex.issued_on_date() == date(2026, 1, 12)
    assert ex.form_number == "3924-SD"
    assert ex.fiscal_years == ["2022", "2023"]
    assert set(ex.taxes) == {"IS", "TVA"}
    assert "trente jours" in ex.response_delay_text
    assert ex.adjustments == []  # jamais extraits par règles
    assert result.best_type == "PROPOSITION_RECTIFICATION"
    exam = analyze_with_rules(AVIS_EXAMEN, CATALOG).extraction
    assert exam.issued_on == "2026-11-20" and exam.form_number == "3923-EC-SD"


def test_texte_absent_ou_ambigu():
    empty = analyze_with_rules("", CATALOG)
    assert empty.best_type is None and "scanné" in empty.warnings[0]
    unknown = analyze_with_rules("x" * 200, CATALOG)
    assert any("non reconnu" in w for w in unknown.warnings)


def test_dates():
    assert find_dates("le 1er mars 2026 puis le 31/02/2026 et le 15.04.2026") == [date(2026, 3, 1),
                                                                                    date(2026, 4, 15)]
    assert find_dates("le 30 février 2026") == []
    assert NotificationExtraction(issued_on="2026-13-01").issued_on_date() is None


# --------------------------------------------------------------------------- pseudonymisation


def test_pseudonymisation():
    text, mapping = ai.redact(PR_TEXT, ["Exemple Industrie SAS", "000000001"])
    assert "Exemple Industrie" not in text and "[SOCIETE_1]" in text
    assert "000 000 001" not in text
    assert "verif@dgfip" not in text and "01 23 45 67 89" not in text
    assert "125 000 000" in text  # les montants ne sont pas masqués
    assert ai.restore("Signé pour [SOCIETE_1]", mapping) == "Signé pour Exemple Industrie SAS"
    assert ai.restore(["[SOCIETE_1]", 3], mapping) == ["Exemple Industrie SAS", 3]
    t2, m2 = ai.redact("SIRET n° 123 456 789 00012 ; IBAN FR76 3000 6000 0112 3456 7890 189")
    assert "123 456 789" not in t2 and "FR76" not in t2
    assert {k.split("_")[0] for k in m2} == {"[SIRET", "[IBAN"}


# --------------------------------------------------------------------------- IA (client simulé)


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def fake_client(response=None, error=None):
    messages = FakeMessages(response, error)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


LABELS = {t.code: t.libelle for t in CATALOG.types}


def test_extraction_ia_validee_et_depseudonymisee():
    parsed = NotificationExtraction(
        type_code="PROPOSITION_RECTIFICATION", issued_on="2026-01-12", signatory="Inspecteur, [SOCIETE_1]",
        adjustments=[ExtractedAdjustment(title="Redevance de marque versée à [SOCIETE_1]",
                                         legal_basis="CGI art. 57", duties=1_250_000, penalty_rate=40)],
    )
    client, messages = fake_client(SimpleNamespace(parsed_output=parsed, stop_reason="end_turn",
                                                   model="claude-opus-5-5"))
    result = ai.extract_with_claude(PR_TEXT, type_labels=LABELS, sensitive_terms=["Exemple Industrie SAS"],
                                    client=client)
    assert isinstance(result, AnalysisResult) and result.source == "ia"
    assert result.extraction.adjustments[0].title == "Redevance de marque versée à Exemple Industrie SAS"
    assert result.extraction.adjustments[0].duties == 1_250_000
    assert result.best_type == "PROPOSITION_RECTIFICATION"
    assert result.redacted_terms >= 1
    call = messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"] is NotificationExtraction
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    sent = call["messages"][0]["content"]
    assert "Exemple Industrie" not in sent and "<courrier>" in sent and "PROPOSITION_RECTIFICATION" in sent


def test_ia_refus_erreurs_et_garde_fous(monkeypatch):
    client, _ = fake_client(SimpleNamespace(parsed_output=None, stop_reason="refusal"))
    with pytest.raises(ai.AIUnavailableError, match="décliné"):
        ai.extract_with_claude("texte", type_labels=LABELS, client=client)
    client, _ = fake_client(SimpleNamespace(parsed_output=None, stop_reason="max_tokens"))
    with pytest.raises(ai.AIUnavailableError, match="tronquée"):
        ai.extract_with_claude("texte", type_labels=LABELS, client=client)
    client, _ = fake_client(SimpleNamespace(parsed_output=None, stop_reason="end_turn"))
    with pytest.raises(ai.AIUnavailableError, match="non conforme"):
        ai.extract_with_claude("texte", type_labels=LABELS, client=client)
    client, _ = fake_client(error=ConnectionError("réseau indisponible"))
    with pytest.raises(ai.AIUnavailableError, match="impossible"):
        ai.extract_with_claude("texte", type_labels=LABELS, client=client)
    with pytest.raises(ai.AIUnavailableError, match="Aucun texte"):
        ai.extract_with_claude("  ", type_labels=LABELS, client=client)
    with pytest.raises(ai.AIUnavailableError, match="trop long"):
        ai.extract_with_claude("x" * (ai.MAX_TEXT_CHARS + 1), type_labels=LABELS, client=client)
    monkeypatch.setenv("FISCALIS_AI_DISABLED", "1")
    assert ai.globally_disabled()
    with pytest.raises(ai.AIUnavailableError, match="désactivée"):
        ai.extract_with_claude("texte", type_labels=LABELS, client=client)


def test_type_inconnu_ignore():
    parsed = NotificationExtraction(type_code="INVENTE")
    client, _ = fake_client(SimpleNamespace(parsed_output=parsed, stop_reason="end_turn"))
    result = ai.extract_with_claude("texte", type_labels=LABELS, client=client)
    assert result.extraction.type_code is None
    assert any("inconnu" in w for w in result.warnings)
