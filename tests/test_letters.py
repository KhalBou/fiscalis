import io

import docx
import pytest

from core import documents as docs
from core.letters import (
    TEMPLATES,
    TEMPLATES_BY_CODE,
    ChefLine,
    LetterContext,
    build_template_docx,
    chef_paragraphs,
    missing_fields,
    render_letter,
)

CONTEXT = LetterContext(
    values={"date_jour": "01/12/2026", "lieu": "Paris", "societe": "Exemple Industrie SAS", "siren": "000000001",
            "dossier_reference": "VC-2026-01", "procedure": "Vérification de comptabilité", "impots": "IS",
            "exercices": "2022, 2023", "service": "DVNI", "date_pr": "06/11/2026", "date_reception_pr": "10/11/2026",
            "echeance_reponse_pr": "10/12/2026", "signataire": "Me Exemple"},
    chefs=[ChefLine("Prix de transfert", "CGI art. 57", "2022", 1_250_000, 500_000, "Étude de comparables"),
           ChefLine("Provisions")],
)


def text_of(data: bytes) -> str:
    return docs.extract_text("courrier.docx", data)


def test_catalogue_complet_et_source():
    assert {t.code for t in TEMPLATES} == {"prorogation_pr", "observations_pr", "recours_hierarchique",
                                           "saisine_commission", "saisine_cadf", "reclamation_sursis",
                                           "contestation_poursuite", "regularisation_l62"}
    for t in TEMPLATES:
        assert t.legal_refs and t.path.exists(), t.code  # modèles Word versionnés
    assert "R*197-3" in TEMPLATES_BY_CODE["reclamation_sursis"].legal_refs
    assert "L. 57, al. 2" in TEMPLATES_BY_CODE["prorogation_pr"].legal_refs


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.code)
def test_chaque_courrier_genere_avec_avertissement(template):
    text = text_of(render_letter(template, CONTEXT))
    assert "PROJET À RELIRE PAR UN PROFESSIONNEL" in text
    assert "{{" not in text and "}}" not in text
    assert "Exemple Industrie SAS" in text


def test_prorogation_reprend_dates_et_signale_les_manques():
    text = text_of(render_letter(TEMPLATES_BY_CODE["prorogation_pr"], CONTEXT))
    assert "reçue le 10/11/2026" in text and "expire le 10/12/2026" in text
    assert "[à compléter : adresse de la société]" in text
    missing = missing_fields(TEMPLATES_BY_CODE["prorogation_pr"], CONTEXT.values)
    assert "adresse de la société" in missing and "date de la proposition de rectification" not in missing


def test_observations_chef_par_chef():
    text = text_of(render_letter(TEMPLATES_BY_CODE["observations_pr"], CONTEXT))
    assert "1. Prix de transfert (exercice 2022 ; fondement invoqué : CGI art. 57)" in text
    assert "Observations : Étude de comparables" in text
    assert "2. Provisions" in text and "Droits : [à compléter : montant]" in text
    d = docx.Document(io.BytesIO(render_letter(TEMPLATES_BY_CODE["observations_pr"], CONTEXT)))
    bold = [p.text for p in d.paragraphs if p.runs and p.runs[0].bold]
    assert any(t.startswith("1. Prix de transfert") for t in bold)


def test_sans_chef_et_modele_personnalise():
    assert chef_paragraphs([], "summary") == [("[à compléter : chefs de redressement concernés]", False)]
    summary = chef_paragraphs([ChefLine("TVA", argument="Preuve du transport")], "summary")
    assert ("Motifs : Preuve du transport", False) in summary
    # Modèle retouché : champ coupé en plusieurs segments par Word, tableau, pied de page
    d = docx.Document()
    p = d.add_paragraph()
    p.add_run("Société : {{soc")
    p.add_run("iete}}")
    d.add_table(rows=1, cols=1).rows[0].cells[0].text = "SIREN {{siren}}"
    d.sections[0].footer.paragraphs[0].text = "Réf. {{dossier_reference}}"
    buffer = io.BytesIO()
    d.save(buffer)
    out = docx.Document(io.BytesIO(render_letter(buffer.getvalue(), CONTEXT)))
    assert out.paragraphs[0].text == "Société : Exemple Industrie SAS"
    assert out.tables[0].rows[0].cells[0].text == "SIREN 000000001"
    assert out.sections[0].footer.paragraphs[0].text == "Réf. VC-2026-01"


def test_modele_absent_regenere(tmp_path, monkeypatch):
    template = TEMPLATES_BY_CODE["saisine_cadf"]
    monkeypatch.setattr("core.letters.TEMPLATES_DIR", tmp_path)
    assert not template.path.exists()
    assert "Comité de l'abus de droit fiscal" in text_of(render_letter(template, CONTEXT))
    path = tmp_path / "modele.docx"
    path.write_bytes(build_template_docx(template))
    assert "Comité" in text_of(render_letter(path, CONTEXT))
