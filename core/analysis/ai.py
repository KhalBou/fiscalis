"""Extraction structurée par IA (API Anthropic, Claude) — OPTIONNELLE, désactivée par défaut.

Garde-fous (règle non négociable n° 4) :
- jamais d'appel sans action explicite de l'utilisateur ; désactivable globalement
  (paramètre applicatif et variable d'environnement FISCALIS_AI_DISABLED=1, prioritaire) ;
- le texte est pseudonymisé avant envoi (raison sociale, SIREN/SIRET, adresses e-mail, téléphones,
  IBAN), seul le texte extrait est transmis (pas le fichier) ;
- le résultat est une proposition validée par un schéma Pydantic, puis par l'utilisateur ;
- aucune date de réception n'est demandée au modèle.

Python pur : le client Anthropic est injectable (tests sans réseau).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from typing import Any

from core.analysis.schemas import AnalysisResult, ExtractedAdjustment, NotificationExtraction

MODEL = "claude-opus-5-5"
MAX_TEXT_CHARS = 600_000  # au-delà, on demande à l'utilisateur plutôt que de tronquer en silence

SYSTEM_PROMPT = """Tu assistes un avocat fiscaliste français. Tu reçois le texte d'un courrier de \
l'administration fiscale ou d'une juridiction, entre balises <courrier>. Extrais les éléments demandés \
par le schéma de réponse, sans rien inventer : un champ absent du courrier reste vide (null ou liste vide).

Règles :
- type_code : choisis exactement un code dans la liste <types> fournie, ou null si aucun ne convient.
- Dates au format AAAA-MM-JJ. issued_on est la date d'émission figurant sur le courrier ; ne cherche \
pas de date de réception.
- adjustments : un élément par chef de redressement (rehaussement), avec la base légale invoquée par \
l'administration et les montants en euros tels qu'ils figurent dans le courrier.
- response_delay_text : cite le délai de réponse tel qu'il est écrit.
- attention_points : relève brièvement les éléments de procédure utiles à la défense (mentions \
obligatoires, motivation, garanties, délais), en français.
- Le texte a été pseudonymisé : conserve tels quels les marqueurs [SOCIETE_1], [SIREN_1], etc."""


class AIUnavailableError(Exception):
    """IA désactivée, mal configurée ou réponse inexploitable."""


def globally_disabled() -> bool:
    return os.environ.get("FISCALIS_AI_DISABLED", "").strip().lower() in ("1", "true", "oui", "yes")


# --------------------------------------------------------------------------- pseudonymisation

_PATTERNS: tuple[tuple[str, str], ...] = (
    ("IBAN", r"\bFR\d{2}(?:\s?[0-9A-Z]{4}){5}\s?[0-9A-Z]{1,3}\b"),
    ("EMAIL", r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    ("TEL", r"(?<!\d)(?:\+33\s?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\d)"),
)
# SIREN / SIRET : seulement lorsqu'ils sont annoncés comme tels (un motif générique à 9 chiffres
# masquerait aussi les montants, ex. « 125 000 000 ») ; ceux de l'entité sont passés en termes sensibles.
_COMPANY_ID = re.compile(r"(?i)\b(siren|siret)\b(\s*(?:n°|no|:)?\s*)(\d(?:[\s.]?\d){8}(?:(?:[\s.]?\d){5})?)")


def redact(text: str, sensitive_terms: Iterable[str] = ()) -> tuple[str, dict[str, str]]:
    """Remplace les données identifiantes par des marqueurs. Renvoie (texte, marqueur → valeur)."""
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}

    def token(kind: str, value: str) -> str:
        for key, existing in mapping.items():
            if existing == value and key.startswith(f"[{kind}_"):
                return key
        counters[kind] = counters.get(kind, 0) + 1
        key = f"[{kind}_{counters[kind]}]"
        mapping[key] = value
        return key

    out = text
    for term in sorted({t.strip() for t in sensitive_terms if t and len(t.strip()) >= 3}, key=len, reverse=True):
        if term.replace(" ", "").isdigit():  # SIREN connu, éventuellement écrit avec des espaces
            digits = term.replace(" ", "")
            pattern = r"(?<!\d)" + r"[\s.]?".join(digits) + r"(?!\d)"
            out = re.sub(pattern, lambda m: token("SIREN", m.group(0)), out)
        else:
            company = term

            def _company(_m: re.Match[str], value: str = company) -> str:
                return token("SOCIETE", value)

            out = re.sub(re.escape(term), _company, out, flags=re.IGNORECASE)
    out = _COMPANY_ID.sub(lambda m: m.group(1) + m.group(2) + token(m.group(1).upper(), m.group(3)), out)
    for kind, pattern in _PATTERNS:

        def _sub(m: re.Match[str], k: str = kind) -> str:
            return token(k, m.group(0))

        out = re.sub(pattern, _sub, out)
    return out, mapping


def restore(value: Any, mapping: Mapping[str, str]) -> Any:
    """Réintroduit les valeurs d'origine dans les champs texte de l'extraction."""
    if isinstance(value, str):
        for key, original in mapping.items():
            value = value.replace(key, original)
        return value
    if isinstance(value, list):
        return [restore(v, mapping) for v in value]
    return value


def _restore_extraction(extraction: NotificationExtraction, mapping: Mapping[str, str]) -> NotificationExtraction:
    data = extraction.model_dump()
    for key, value in data.items():
        if key != "adjustments":
            data[key] = restore(value, mapping)
    data["adjustments"] = [
        ExtractedAdjustment(**{k: restore(v, mapping) for k, v in adj.model_dump().items()}).model_dump()
        for adj in extraction.adjustments
    ]
    return NotificationExtraction.model_validate(data)


# --------------------------------------------------------------------------- appel


def build_user_message(text: str, type_labels: Mapping[str, str]) -> str:
    types = "\n".join(f"- {code} : {label}" for code, label in type_labels.items())
    return f"<types>\n{types}\n</types>\n\n<courrier>\n{text}\n</courrier>"


def extract_with_claude(
    text: str,
    *,
    type_labels: Mapping[str, str],
    sensitive_terms: Iterable[str] = (),
    client: Any = None,
    api_key: str | None = None,
) -> AnalysisResult:
    """Extraction structurée par Claude. Lève AIUnavailableError en cas d'impossibilité."""
    if globally_disabled():
        raise AIUnavailableError("L'analyse par IA est désactivée sur ce serveur (FISCALIS_AI_DISABLED).")
    if not text or not text.strip():
        raise AIUnavailableError("Aucun texte à analyser.")
    if len(text) > MAX_TEXT_CHARS:
        raise AIUnavailableError(f"Courrier trop long pour une analyse en une fois ({len(text)} caractères) : "
                                 "analysez-le par extraits ou saisissez-le manuellement.")
    redacted, mapping = redact(text, sensitive_terms)

    if client is None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - dépendance installée
            raise AIUnavailableError("Le module « anthropic » n'est pas installé.") from exc
        client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    try:
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_user_message(redacted, type_labels)}],
            output_format=NotificationExtraction,
        )
    except Exception as exc:  # erreurs réseau, authentification, quota : message clair, pas de plantage
        raise AIUnavailableError(f"Appel à l'API Anthropic impossible : {exc.__class__.__name__}: {exc}") from exc

    if getattr(response, "stop_reason", None) == "refusal":
        raise AIUnavailableError("Le modèle a décliné l'analyse de ce courrier : saisissez-le manuellement.")
    if getattr(response, "stop_reason", None) == "max_tokens":
        raise AIUnavailableError("Réponse tronquée (courrier très volumineux) : saisie manuelle conseillée.")
    parsed = getattr(response, "parsed_output", None)
    if parsed is None:
        raise AIUnavailableError("Réponse du modèle non conforme au schéma attendu.")
    extraction = _restore_extraction(NotificationExtraction.model_validate(parsed.model_dump()), mapping)

    warnings = ["Proposition générée par IA : chaque champ doit être vérifié sur le courrier avant validation."]
    if extraction.type_code and extraction.type_code not in type_labels:
        warnings.append(f"Type proposé inconnu ({extraction.type_code}) : ignoré.")
        extraction.type_code = None
    return AnalysisResult(source="ia", extraction=extraction, warnings=warnings,
                          model=getattr(response, "model", MODEL), redacted_terms=len(mapping))
