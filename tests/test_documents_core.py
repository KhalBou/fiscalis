import io
import sqlite3
from datetime import UTC, datetime

import docx
import pytest
from fpdf import FPDF

from core import documents as docs


def make_pdf(text: str = "Proposition de rectification - prix de transfert") -> bytes:
    pdf = FPDF()
    pdf.set_creation_date(datetime(2026, 1, 1, tzinfo=UTC))  # octets déterministes (détection des doublons)
    pdf.add_page()
    pdf.set_font("helvetica", size=12)
    pdf.multi_cell(0, 8, text=text)
    return bytes(pdf.output())


def make_docx(text: str = "Convention d'intégration fiscale") -> bytes:
    d = docx.Document()
    d.add_paragraph(text)
    table = d.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Société"
    table.rows[0].cells[1].text = "Filiale A"
    buffer = io.BytesIO()
    d.save(buffer)
    return buffer.getvalue()


def test_categories_et_confidentialite():
    assert docs.default_confidentiality("analyse_interne") == "confidentiel"
    assert docs.default_confidentiality("justificatif") == "standard"
    assert "secret professionnel" in docs.CATEGORY_LABELS["analyse_interne"]
    with pytest.raises(docs.DocumentError):
        docs.category("inconnue")


def test_empreinte_et_chemin():
    h = docs.sha256_hex(b"abc")
    assert h == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert docs.storage_relpath(3, h, "PR.PDF") == f"3/{h}.pdf"
    assert docs.safe_download_name("Réponse aux observations n° 3926", "x.pdf") == "Reponse_aux_observations_n_3926.pdf"
    assert docs.safe_download_name("***", "x.docx") == "piece.docx"


def test_controle_upload():
    assert docs.check_upload("a.pdf", b"x") == "application/pdf"
    with pytest.raises(docs.DocumentError, match="Format non accepté"):
        docs.check_upload("a.exe", b"x")
    with pytest.raises(docs.DocumentError, match="vide"):
        docs.check_upload("a.pdf", b"")
    with pytest.raises(docs.DocumentError, match="volumineux"):
        docs.check_upload("a.pdf", b"x" * 11, max_bytes=10)


def test_extraction_pdf_docx_texte():
    assert "prix de transfert" in docs.extract_text("pr.pdf", make_pdf())
    text = docs.extract_text("conv.docx", make_docx())
    assert "intégration fiscale" in text and "Filiale A" in text
    assert docs.extract_text("note.txt", "Acte anormal de gestion".encode("cp1252")) == "Acte anormal de gestion"
    assert docs.extract_text("note.txt", "Réponse".encode()) == "Réponse"
    assert docs.extract_text("image.png", b"\x89PNG") is None
    assert docs.extract_text("casse.pdf", b"pas un pdf") is None
    assert docs.extract_text("vide.txt", b"   ") is None


def test_requete_plein_texte_sure():
    assert docs.fts_query("prix transfert") == '"prix"* AND "transfert"*'
    assert docs.fts_query('"acte anormal" gestion') == '"acte anormal" AND "gestion"*'
    assert docs.fts_query("a") is None
    assert docs.fts_query('NEAR( OR * "') is not None
    # La requête produite est toujours acceptée par FTS5
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE t USING fts5(body, tokenize = 'unicode61 remove_diacritics 2')")
    conn.execute("INSERT INTO t VALUES ('Réponse aux observations : acte anormal de gestion')")
    for raw in ['NEAR( OR * "', "reponse", "ACTE anormal", "l'acte", '"acte anormal"', "AND OR NOT"]:
        q = docs.fts_query(raw)
        if q:
            conn.execute("SELECT * FROM t WHERE t MATCH ?", (q,)).fetchall()
    assert conn.execute("SELECT count(*) FROM t WHERE t MATCH ?", (docs.fts_query("reponse"),)).fetchone()[0] == 1


def test_apercu_pdf():
    data = make_pdf()
    assert docs.pdf_page_count(data) == 1
    images = docs.render_pdf_pages(data, count=3, scale=0.5)
    assert len(images) == 1 and images[0].startswith(b"\x89PNG")
