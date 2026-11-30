from datetime import date, timedelta

import pytest

from core import documents as docs
from core.exports.bordereau import Exhibit, ExhibitSheet, _find_font, _latin1, to_docx, to_pdf


def sheet(n: int = 3) -> ExhibitSheet:
    return ExhibitSheet(
        title="Pièces communiquées à la commission départementale",
        recipient="Commission départementale des impôts",
        produced_on=date(2026, 3, 2),
        case_reference="VC-2026-01",
        case_title="Vérification de comptabilité IS 2022-2023",
        entity="Exemple Industrie SAS",
        items=[Exhibit(i + 1, f"Pièce n° {i + 1} — convention d'intégration fiscale",
                       date(2022, 1, 1) + timedelta(days=i)) for i in range(n)]
        + [Exhibit(n + 1, "Factures (montant 12 500 €)", None)],
        signatory="Me Exemple, avocat",
    )


def test_word():
    data = to_docx(sheet())
    text = docs.extract_text("b.docx", data)
    assert "BORDEREAU DE COMMUNICATION DE PIÈCES" in text
    assert "convention d'intégration fiscale" in text
    assert "01/01/2022" in text and "—" in text
    assert "pièces n° 1 à 4" in text


@pytest.mark.skipif(_find_font() is None, reason="aucune police Unicode système")
def test_pdf_unicode():
    data = to_pdf(sheet())
    text = docs.extract_text("b.pdf", data)
    assert "intégration fiscale" in text and "12 500 €" in text


def test_pdf_repli_helvetica():
    data = to_pdf(sheet(40), font_paths=False)  # plusieurs pages
    assert docs.pdf_page_count(data) >= 2
    text = docs.extract_text("b.pdf", data)
    assert "intégration fiscale" in text and "12 500 EUR" in text


def test_plage_et_translitteration():
    assert sheet(0).range_label == "pièce n° 1"
    empty = sheet()
    empty.items = []
    assert empty.range_label == "aucune pièce"
    assert _latin1("L’œuvre — 10 €") == "L'oeuvre - 10 EUR"
