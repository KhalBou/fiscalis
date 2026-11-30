"""Gestion documentaire : catégories, empreinte, extraction de texte, recherche, aperçu.

Python pur, sans dépendance à Streamlit. Aucune donnée ne quitte la machine : l'extraction de texte
et le rendu des aperçus sont locaux (pdfplumber, python-docx, pypdfium2).
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class Category:
    code: str
    label: str
    confidential_by_default: bool = False


CATEGORIES: tuple[Category, ...] = (
    Category("notification_admin", "Notifications de l'administration"),
    Category("courrier_societe", "Courriers de la société"),
    Category("justificatif", "Pièces justificatives"),
    Category("analyse_interne", "Analyses internes et consultations (secret professionnel)", True),
    Category("juridictionnel", "Procédure juridictionnelle (requêtes, mémoires, jugements)"),
    Category("recouvrement", "Recouvrement et garanties"),
)
CATEGORY_LABELS = {c.code: c.label for c in CATEGORIES}

CONFIDENTIALITY_LABELS = {
    "standard": "Standard",
    "confidentiel": "Confidentiel — secret professionnel",
}

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".doc": "application/msword",
    ".xls": "application/vnd.ms-excel",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".eml": "message/rfc822",
    ".msg": "application/vnd.ms-outlook",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".zip": "application/zip",
}

MAX_EXTRACTED_CHARS = 2_000_000


class DocumentError(Exception):
    pass


def category(code: str) -> Category:
    for c in CATEGORIES:
        if c.code == code:
            return c
    raise DocumentError(f"catégorie inconnue : {code}")


def default_confidentiality(category_code: str) -> str:
    return "confidentiel" if category(category_code).confidential_by_default else "standard"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extension(filename: str) -> str:
    return PurePosixPath(filename.lower()).suffix


def check_upload(filename: str, data: bytes, max_bytes: int = 50 * 1024 * 1024) -> str:
    """Contrôle l'extension et la taille ; renvoie le type MIME."""
    ext = extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise DocumentError(f"Format non accepté ({ext or 'sans extension'}). Formats acceptés : {allowed}.")
    if not data:
        raise DocumentError("Le fichier est vide.")
    if len(data) > max_bytes:
        raise DocumentError(f"Fichier trop volumineux ({len(data) / 1_048_576:.1f} Mo ; maximum "
                            f"{max_bytes / 1_048_576:.0f} Mo).")
    return ALLOWED_EXTENSIONS[ext]


def storage_relpath(case_id: int, sha256: str, filename: str) -> str:
    """Chemin de stockage relatif : un fichier par empreinte et par dossier (déduplication naturelle)."""
    return f"{case_id}/{sha256}{extension(filename)}"


def safe_download_name(title: str, filename: str) -> str:
    """Nom de fichier lisible et sûr pour le téléchargement."""
    base = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9._ -]+", "", base).strip().replace(" ", "_")[:80] or "piece"
    return base + extension(filename)


# --------------------------------------------------------------------------- extraction


def extract_text(filename: str, data: bytes) -> str | None:
    """Texte brut d'une pièce, pour la recherche plein texte. None si non extractible.

    Les PDF scannés (images) ne contiennent pas de texte : l'OCR est prévu en v2.
    """
    ext = extension(filename)
    try:
        if ext == ".pdf":
            text = _pdf_text(data)
        elif ext == ".docx":
            text = _docx_text(data)
        elif ext in (".txt", ".csv", ".eml"):
            text = _decode(data)
        else:
            return None
    except Exception:  # fichier corrompu ou protégé : la pièce est conservée, sans texte
        return None
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    return text[:MAX_EXTRACTED_CHARS] or None


def _pdf_text(data: bytes) -> str:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages)


def _docx_text(data: bytes) -> str:
    import docx

    document = docx.Document(io.BytesIO(data))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")  # pragma: no cover - latin-1 décode tout


# --------------------------------------------------------------------------- recherche


_TOKEN = re.compile(r"[\w'’-]+", re.UNICODE)


def fts_query(user_input: str) -> str | None:
    """Transforme une saisie libre en requête FTS5 sûre (termes en préfixe, combinés par ET).

    Les guillemets délimitent une expression exacte : « "acte anormal" provision ».
    Aucun opérateur FTS n'est interprété depuis la saisie (pas d'injection de syntaxe).
    """
    phrases = re.findall(r'"([^"]+)"', user_input)
    rest = re.sub(r'"[^"]*"', " ", user_input)
    parts: list[str] = []
    for phrase in phrases:
        words = [w for w in _TOKEN.findall(phrase)]
        if words:
            parts.append('"' + " ".join(w.replace('"', "") for w in words) + '"')
    for word in _TOKEN.findall(rest):
        word = word.strip("'’-")
        if len(word) >= 2:
            parts.append(f'"{word}"*')
    return " AND ".join(parts) if parts else None


# --------------------------------------------------------------------------- aperçu


def pdf_page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    return len(pdfium.PdfDocument(data))


def render_pdf_pages(data: bytes, first: int = 0, count: int = 3, scale: float = 1.4) -> list[bytes]:
    """Rend des pages PDF en PNG (aperçu intégré, local)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    images: list[bytes] = []
    for index in range(first, min(first + count, len(pdf))):
        buffer = io.BytesIO()
        pdf[index].render(scale=scale).to_pil().save(buffer, format="PNG")
        images.append(buffer.getvalue())
    return images
