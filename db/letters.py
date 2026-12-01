"""Contexte de fusion des courriers à partir des données du dossier."""

from __future__ import annotations

from datetime import date

from core.deadlines import calendar_fr as cal
from core.letters import ChefLine, LetterContext
from core.workflow import PROCEDURE_LABELS
from db.models import Case, Notification


def _latest(case: Case, type_code: str) -> Notification | None:
    rows = [n for n in case.notifications if n.type_code == type_code]
    rows.sort(key=lambda n: (n.received_on or n.issued_on or date.min, n.id))
    return rows[-1] if rows else None


def _fmt(day: date | None) -> str:
    return cal.format_date_fr(day) if day else ""


def _euros(amount: float) -> str:
    return f"{amount:,.2f} €".replace(",", " ").replace(".", ",")


def letter_context(case: Case, *, today: date, signatory: str = "") -> LetterContext:
    pr = _latest(case, "PROPOSITION_RECTIFICATION")
    roc = _latest(case, "REPONSE_AUX_OBSERVATIONS")
    amr = _latest(case, "AVIS_MISE_EN_RECOUVREMENT")
    acte = _latest(case, "ACTE_DE_POURSUITE")
    deadlines = {d.rule_id: d for d in case.deadlines if not d.superseded and d.applicable}
    reply = deadlines.get("PROROGATION_PR") or deadlines.get("REPONSE_PR")
    contested = [a for a in case.adjustments if a.position != "accepte"]
    total = sum(float(a.duties or 0) + float(a.interest or 0) + float(a.penalties or 0) for a in contested)
    values = {
        "date_jour": _fmt(today),
        "lieu": "",
        "societe": case.entity.name,
        "siren": case.entity.siren or "",
        "adresse_societe": "",
        "dossier_reference": case.reference,
        "procedure": PROCEDURE_LABELS.get(case.procedure_type, case.procedure_type),  # type: ignore[call-overload]
        "impots": case.taxes or "",
        "exercices": case.periods or "",
        "service": case.tax_office or "",
        "service_adresse": "",
        "signataire": signatory,
        "qualite_signataire": "",
        "conseil": case.external_counsel or "",
        "date_pr": _fmt(pr.issued_on) if pr else "",
        "date_reception_pr": _fmt(pr.received_on) if pr else "",
        "echeance_reponse_pr": _fmt(reply.legal_date) if reply else "",
        "date_roc": _fmt(roc.issued_on) if roc else "",
        "date_reception_roc": _fmt(roc.received_on) if roc else "",
        "date_amr": _fmt(amr.issued_on) if amr else "",
        "date_reception_amr": _fmt(amr.received_on) if amr else "",
        "montant_conteste": _euros(total) if total else "",
        "date_acte_poursuite": _fmt(acte.received_on) if acte else "",
        "nature_acte": (acte.title or "") if acte else "",
    }
    chefs = [ChefLine(a.title, a.legal_basis, a.fiscal_year, float(a.duties) if a.duties is not None else None,
                      float(a.penalties) if a.penalties is not None else None, a.argument) for a in contested]
    return LetterContext(values=values, chefs=chefs)
