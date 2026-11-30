from datetime import date

import pytest

from core.checklist import (
    PENALTIES_CODE,
    LibraryError,
    load_library,
    parse_library,
    target_date,
)

LIB = load_library()


def test_bibliotheque_chargee():
    assert {"prix_transfert", "acte_anormal", "provisions", "integration_fiscale", "tva", "retenue_source",
            "abus_de_droit", "penalites"} <= set(LIB.labels)
    assert "L. 13 AA" in LIB.get("prix_transfert").pieces[0]
    with pytest.raises(KeyError):
        LIB.get("inconnue")


@pytest.mark.parametrize(("title", "basis", "expected"), [
    ("Prix de transfert — redevance de marque", "CGI art. 57", "prix_transfert"),
    ("Dépréciation de titres de participation", "CGI art. 39, 1-5°", "provisions"),
    ("TVA déductible sur frais de siège", "CGI art. 271", "tva"),
    ("Abandon de créance à une filiale", None, "acte_anormal"),
    ("Montage artificiel", "LPF L. 64", "abus_de_droit"),
    ("Neutralisation intra-groupe", "CGI art. 223 A", "integration_fiscale"),
    ("Retenue à la source sur dividendes", None, "retenue_source"),
    ("Chef sans indice", None, None),
    ("Manquement délibéré", "CGI art. 1729", None),  # jamais proposé comme nature principale
])
def test_suggestion_de_nature(title, basis, expected):
    assert LIB.suggest(title, basis) == expected


def test_pieces_avec_penalites():
    base = LIB.pieces_for("tva")
    assert all(code == "tva" for code, _ in base)
    full = LIB.pieces_for("tva", with_penalties=True)
    assert len(full) == len(base) + len(LIB.get(PENALTIES_CODE).pieces)
    assert len(LIB.pieces_for(PENALTIES_CODE, with_penalties=True)) == len(LIB.get(PENALTIES_CODE).pieces)


def test_date_cible():
    assert target_date(date(2026, 2, 9), 5) == date(2026, 2, 2)
    assert target_date(None, 5) is None


def test_bibliotheque_invalide(tmp_path):
    with pytest.raises(LibraryError):
        parse_library({"version": 1, "mis_a_jour_le": "2026-11-30", "natures": []})
    nature = {"code": "x", "libelle": "X", "pieces": ["a", "a"]}
    with pytest.raises(LibraryError, match="double"):
        parse_library({"version": 1, "mis_a_jour_le": "2026-11-30", "natures": [nature]})
    ok = {"code": "x", "libelle": "X", "pieces": ["a"]}
    with pytest.raises(LibraryError, match="double"):
        parse_library({"version": 1, "mis_a_jour_le": "2026-11-30", "natures": [ok, ok]})
    with pytest.raises(LibraryError, match="Lecture impossible"):
        load_library(tmp_path / "absent.yaml")
