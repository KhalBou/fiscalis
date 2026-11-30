"""Classification et extraction par règles locales (aucun envoi de données à l'extérieur).

- type de notification : numéros d'imprimés (vérifiés) et mots-clés du catalogue ;
- éléments simples : date d'émission, exercices, impôts, délai de réponse mentionné, imprimé.

Les chefs de redressement ne sont pas extraits par règles (trop variables) : saisie manuelle ou
option IA. Aucune date de réception n'est jamais proposée.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from core.analysis.schemas import AnalysisResult, Candidate, NotificationExtraction
from core.workflow import NotificationCatalog

MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
          "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}

TAX_PATTERNS = {
    "IS": [r"impot sur les societes", r"\bi\.?s\.?\b(?= ?[0-9]| ?[,.;:)])"],
    "TVA": [r"taxe sur la valeur ajoutee", r"\btva\b"],
    "RAS": [r"retenue a la source"],
    "CVAE": [r"\bcvae\b", r"cotisation sur la valeur ajoutee des entreprises"],
    "IR": [r"impot sur le revenu"],
}

FORM_WEIGHT = 10.0
MIN_TEXT_CHARS = 80


def normalize(text: str) -> str:
    stripped = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", stripped.lower().replace("’", "'")).strip()


def _form_regex(form: str) -> re.Pattern[str]:
    base = re.escape(form.lower()).replace(r"\-", r"[\s-]?")
    return re.compile(rf"(?<![0-9]){base}(?:[\s-]?sd)?(?![0-9])")


def classify(text: str, catalog: NotificationCatalog) -> list[Candidate]:
    """Types de notification classés par score décroissant (vide si aucun indice)."""
    haystack = normalize(text)
    out: list[Candidate] = []
    for ntype in catalog.types:
        if ntype.code == "NON_CLASSEE":
            continue
        score, reasons = 0.0, []
        for form in ntype.imprimes:
            if _form_regex(form).search(haystack):
                score += FORM_WEIGHT
                reasons.append(f"imprimé n° {form}")
        for keyword in ntype.mots_cles:
            if normalize(keyword) in haystack:
                score += 2 + len(keyword.split())
                reasons.append(f"« {keyword} »")
        if score:
            out.append(Candidate(code=ntype.code, score=score, reasons=reasons))
    return sorted(out, key=lambda c: c.score, reverse=True)


_DATE_LONG = re.compile(r"\b(1er|[0-3]?\d)\s+(" + "|".join(MONTHS) + r")\s+((?:19|20)\d{2})\b")
_DATE_NUM = re.compile(r"\b([0-3]?\d)[/.]([01]?\d)[/.]((?:19|20)\d{2})\b")


def find_dates(text: str) -> list[date]:
    """Dates en toutes lettres ou numériques, dans l'ordre d'apparition."""
    haystack = normalize(text)
    found: list[tuple[int, date]] = []
    for m in _DATE_LONG.finditer(haystack):
        day = 1 if m.group(1) == "1er" else int(m.group(1))
        try:
            found.append((m.start(), date(int(m.group(3)), MONTHS[m.group(2)], day)))
        except ValueError:
            continue
    for m in _DATE_NUM.finditer(haystack):
        try:
            found.append((m.start(), date(int(m.group(3)), int(m.group(2)), int(m.group(1)))))
        except ValueError:
            continue
    return [d for _, d in sorted(found, key=lambda x: x[0])]


def _issued_on(text: str) -> date | None:
    """Date d'émission : première date de l'en-tête (« Le 12 janvier 2026 », « …, le 12/01/2026 »)."""
    head = text[:2500]
    m = re.search(r"\ble\s+(1er|[0-3]?\d\s|[0-3]?\d[/.])", normalize(head))
    if m:
        dates = find_dates(normalize(head)[m.start():])
        if dates:
            return dates[0]
    dates = find_dates(head)
    return dates[0] if dates else None


def _fiscal_years(text: str) -> list[str]:
    haystack = normalize(text)
    years: set[str] = set()
    for m in re.finditer(r"(exercices?|periodes?|annees?|clos le|au titre de)([^.;\n]{0,80})", haystack):
        years.update(re.findall(r"\b(20\d{2})\b", m.group(2)))
    return sorted(years)


def _taxes(text: str) -> list[str]:
    haystack = normalize(text)
    return [tax for tax, patterns in TAX_PATTERNS.items() if any(re.search(p, haystack) for p in patterns)]


def _delay_text(text: str) -> str | None:
    flat = re.sub(r"\s+", " ", text)
    m = re.search(r"(dans un |d'un |un )?d[ée]lai (de |d')[^.;:]{3,90}?(?=[.;:]| à compter| pour )", flat, re.I)
    return m.group(0).strip() if m else None


def _form_number(text: str, catalog: NotificationCatalog) -> str | None:
    haystack = normalize(text)
    for ntype in catalog.types:
        for form in ntype.imprimes:
            if _form_regex(form).search(haystack):
                return f"{form}-SD" if not form.endswith("SD") else form
    return None


def analyze_with_rules(text: str | None, catalog: NotificationCatalog) -> AnalysisResult:
    """Analyse locale complète d'un courrier."""
    warnings: list[str] = []
    if not text or len(text.strip()) < MIN_TEXT_CHARS:
        warnings.append("Aucun texte exploitable (document scanné ou image ?) : classez le courrier manuellement. "
                        "La reconnaissance de caractères (OCR) est prévue en v2.")
        return AnalysisResult(source="regles", warnings=warnings)
    candidates = classify(text, catalog)
    if not candidates:
        warnings.append("Type de courrier non reconnu par les règles : choisissez-le manuellement.")
    elif len(candidates) > 1 and candidates[1].score >= candidates[0].score * 0.8:
        warnings.append("Plusieurs types de courrier sont plausibles : vérifiez la proposition.")
    issued = _issued_on(text)
    extraction = NotificationExtraction(
        type_code=None,
        issued_on=issued.isoformat() if issued else None,
        form_number=_form_number(text, catalog),
        fiscal_years=_fiscal_years(text),
        taxes=_taxes(text),
        response_delay_text=_delay_text(text),
    )
    return AnalysisResult(source="regles", candidates=candidates[:5], extraction=extraction, warnings=warnings)
