"""Modèles de courriers Word : catalogue, champs de fusion, génération (Python pur, python-docx).

Les modèles sont des fichiers .docx (templates/courriers/) contenant des champs {{nom}} ; le
paragraphe {{CHEFS}} est remplacé par la liste des chefs de redressement. Un champ inconnu ou vide
est rendu « [à compléter : …] ». Chaque courrier commence par l'avertissement « Projet à relire par
un professionnel ».
"""

from __future__ import annotations

import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates" / "courriers"
WARNING = ("PROJET À RELIRE PAR UN PROFESSIONNEL — généré par Fiscalis le {{date_jour}}. Vérifier les dates, les "
           "montants, les références et la rédaction avant tout envoi.")
PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")

FIELD_LABELS = {
    "date_jour": "date du courrier", "lieu": "lieu", "societe": "raison sociale", "siren": "SIREN",
    "adresse_societe": "adresse de la société", "dossier_reference": "référence du dossier",
    "procedure": "procédure", "impots": "impôts", "exercices": "exercices", "service": "service des impôts",
    "service_adresse": "adresse du service", "signataire": "signataire", "qualite_signataire": "qualité du signataire",
    "date_pr": "date de la proposition de rectification", "date_reception_pr": "date de réception de la proposition de rectification",
    "echeance_reponse_pr": "date limite de réponse à la proposition de rectification", "date_roc": "date de la réponse aux observations",
    "date_reception_roc": "date de réception de la réponse aux observations", "date_amr": "date de l'AMR",
    "date_reception_amr": "date de réception de l'AMR", "montant_conteste": "montant contesté",
    "date_acte_poursuite": "date de notification de l'acte de poursuite", "nature_acte": "nature de l'acte",
    "conseil": "conseil",
}


@dataclass(frozen=True)
class LetterTemplate:
    code: str
    title: str
    description: str
    legal_refs: str
    paragraphs: tuple[str, ...]
    filename: str = ""
    chef_detail: str = "summary"  # summary | observations

    @property
    def path(self) -> Path:
        return TEMPLATES_DIR / (self.filename or f"{self.code}.docx")


HEADER = (
    "{{societe}}",
    "SIREN {{siren}}",
    "{{adresse_societe}}",
    "",
    "{{service}}",
    "{{service_adresse}}",
    "",
    "{{lieu}}, le {{date_jour}}",
    "Lettre recommandée avec demande d'avis de réception",
    "Dossier : {{dossier_reference}} — {{procedure}} — {{impots}} — exercices {{exercices}}",
    "",
)
CLOSING = (
    "",
    "Nous vous prions d'agréer, Madame, Monsieur, l'expression de notre considération distinguée.",
    "",
    "{{signataire}}",
    "{{qualite_signataire}}",
)

TEMPLATES: tuple[LetterTemplate, ...] = (
    LetterTemplate(
        "prorogation_pr", "Demande de prorogation du délai de réponse à la proposition de rectification",
        "Prorogation de 30 jours du délai de réponse (demande à faire parvenir avant l'expiration du délai initial).",
        "LPF art. L. 57, al. 2 ; R*57-1 ; BOI-CF-IOR-10-50-10 § 250-270",
        (*HEADER,
         "Objet : demande de prorogation du délai de réponse à la proposition de rectification du {{date_pr}}",
         "",
         "Madame, Monsieur,",
         "Par proposition de rectification du {{date_pr}}, reçue le {{date_reception_pr}}, vous nous avez notifié des "
         "rectifications au titre de {{impots}}, exercices {{exercices}}.",
         "En application du deuxième alinéa de l'article L. 57 du livre des procédures fiscales, nous vous demandons de "
         "bien vouloir proroger de trente jours le délai qui nous est imparti pour vous faire parvenir notre acceptation "
         "ou nos observations.",
         "Cette demande vous est adressée avant l'expiration du délai initial de trente jours, qui expire le "
         "{{echeance_reponse_pr}}.",
         "[à compléter : motifs de la demande, le cas échéant — volume des rectifications, pièces à réunir]",
         *CLOSING),
    ),
    LetterTemplate(
        "observations_pr", "Observations en réponse à la proposition de rectification",
        "Trame structurée chef par chef, à compléter de l'argumentaire.",
        "LPF art. L. 57 ; R*57-1",
        (*HEADER,
         "Objet : observations en réponse à la proposition de rectification du {{date_pr}}",
         "",
         "Madame, Monsieur,",
         "Nous accusons réception de la proposition de rectification du {{date_pr}}, reçue le {{date_reception_pr}}, et "
         "vous prions de trouver ci-après nos observations, présentées chef par chef.",
         "{{CHEFS}}",
         "Sur les pénalités",
         "[à compléter : contestation des majorations et de leur motivation, éléments de bonne foi]",
         "Sur la procédure",
         "[à compléter : le cas échéant, moyens tirés de la régularité de la procédure]",
         "Pour l'ensemble de ces motifs, nous vous demandons d'abandonner les rectifications envisagées. À défaut, "
         "nous vous serions obligés de nous indiquer les points sur lesquels le désaccord persiste, par une réponse "
         "motivée, et nous nous réservons la faculté de solliciter la saisine de la commission compétente et "
         "l'intervention de l'interlocuteur.",
         *CLOSING),
        chef_detail="observations",
    ),
    LetterTemplate(
        "recours_hierarchique", "Demande de recours hiérarchique et d'interlocution",
        "Saisine du supérieur hiérarchique puis de l'interlocuteur, selon la charte du contribuable vérifié.",
        "Charte des droits et obligations du contribuable vérifié (LPF art. L. 10) ; BOI-CF-PGR-20-10",
        (*HEADER,
         "Objet : demande de recours hiérarchique — vérification de comptabilité ({{exercices}})",
         "",
         "Madame, Monsieur,",
         "Le désaccord persiste à la suite de la réponse aux observations du {{date_roc}}, reçue le "
         "{{date_reception_roc}}, sur les points suivants :",
         "{{CHEFS}}",
         "Conformément à la charte des droits et obligations du contribuable vérifié, nous sollicitons un entretien "
         "avec le supérieur hiérarchique du vérificateur, puis, si le désaccord persiste, avec l'interlocuteur "
         "désigné par le directeur.",
         "[à compléter : points précis soumis au recours et disponibilités]",
         *CLOSING),
    ),
    LetterTemplate(
        "saisine_commission", "Demande de saisine de la commission",
        "Saisine de la commission départementale ou nationale (désaccord persistant).",
        "LPF art. L. 59 et R*59-1 ; BOI-CF-CMSS-20-30",
        (*HEADER,
         "Objet : demande de saisine de la commission des impôts directs et des taxes sur le chiffre d'affaires",
         "",
         "Madame, Monsieur,",
         "Par réponse aux observations du contribuable du {{date_roc}}, reçue le {{date_reception_roc}}, vous avez "
         "maintenu tout ou partie des rectifications notifiées le {{date_pr}}.",
         "En application des articles L. 59 et R*59-1 du livre des procédures fiscales, nous vous demandons de soumettre "
         "à l'avis de la commission le désaccord qui persiste sur les points suivants :",
         "{{CHEFS}}",
         "[à compléter : vérifier que les points relèvent de la compétence de la commission (questions de fait) et "
         "préciser le cas échéant la commission compétente]",
         *CLOSING),
    ),
    LetterTemplate(
        "saisine_cadf", "Demande de saisine du Comité de l'abus de droit fiscal",
        "Saisine du Comité en cas de rectifications fondées sur l'article L. 64.",
        "LPF art. L. 64 et R*64-2",
        (*HEADER,
         "Objet : demande de saisine du Comité de l'abus de droit fiscal",
         "",
         "Madame, Monsieur,",
         "Par réponse aux observations du {{date_roc}}, reçue le {{date_reception_roc}}, vous avez maintenu les "
         "rectifications fondées sur l'article L. 64 du livre des procédures fiscales.",
         "En application de l'article R*64-2 du même livre, nous vous demandons de soumettre le désaccord au Comité de "
         "l'abus de droit fiscal, s'agissant des rectifications suivantes :",
         "{{CHEFS}}",
         "[à compléter : motifs, notamment existence de motifs autres que fiscaux et substance des opérations]",
         *CLOSING),
    ),
    LetterTemplate(
        "reclamation_sursis", "Réclamation préalable avec demande de sursis de paiement",
        "Réclamation contentieuse ; sursis de paiement expressément demandé avec le montant ou les bases du "
        "dégrèvement ; garanties.",
        "LPF art. R*196-1, R*197-3, L. 277 et R*277-1 ; BOI-CTX-PREA-10-50",
        (*HEADER,
         "Objet : réclamation contre l'avis de mise en recouvrement du {{date_amr}} — demande de sursis de paiement",
         "",
         "Madame, Monsieur le Directeur,",
         "Nous contestons les impositions mises en recouvrement par l'avis du {{date_amr}}, reçu le "
         "{{date_reception_amr}}, au titre de {{impots}}, exercices {{exercices}} (copie de l'avis jointe).",
         "Exposé des moyens",
         "{{CHEFS}}",
         "Conclusions",
         "Nous demandons la décharge des impositions contestées, en droits et pénalités, à hauteur de "
         "{{montant_conteste}} [à compléter : bases ou quotité du dégrèvement demandé].",
         "Demande de sursis de paiement",
         "En application de l'article L. 277 du livre des procédures fiscales, nous demandons expressément à "
         "bénéficier du sursis de paiement pour la partie contestée des impositions et des pénalités y afférentes, "
         "soit {{montant_conteste}}.",
         "[à compléter : garanties proposées — exigées au-delà du seuil fixé par l'article R*277-1, à vérifier]",
         "Pièces jointes : copie de l'avis de mise en recouvrement ; [à compléter]",
         *CLOSING),
    ),
    LetterTemplate(
        "contestation_poursuite", "Contestation d'un acte de poursuite",
        "Demande préalable adressée au chef de service, appuyée de toutes justifications utiles.",
        "LPF art. L. 281, R*281-1 et R*281-3-1 ; BOI-REC-EVTS-20-10-20",
        (*HEADER,
         "Objet : contestation de l'acte de poursuite notifié le {{date_acte_poursuite}} ({{nature_acte}})",
         "",
         "Madame, Monsieur le Directeur,",
         "En application des articles L. 281 et R*281-1 du livre des procédures fiscales, nous contestons l'acte de "
         "poursuite qui nous a été notifié le {{date_acte_poursuite}}.",
         "[à compléter : motif — régularité en la forme de l'acte, obligation au paiement, montant de la dette ou "
         "exigibilité de la somme réclamée — et justifications à l'appui]",
         "Pièces jointes : copie de l'acte de poursuite ; [à compléter]",
         *CLOSING),
    ),
    LetterTemplate(
        "regularisation_l62", "Demande de régularisation en cours de contrôle",
        "Régularisation avec intérêt de retard réduit à 70 % (déclaration complémentaire et paiement dans les "
        "30 jours de la demande).",
        "LPF art. L. 62 ; BOI-CF-IOR-20-10",
        (*HEADER,
         "Objet : demande de régularisation en application de l'article L. 62 du livre des procédures fiscales",
         "",
         "Madame, Monsieur,",
         "En application de l'article L. 62 du livre des procédures fiscales, nous demandons à régulariser les "
         "erreurs, inexactitudes, omissions ou insuffisances suivantes, relevées au titre de {{impots}}, exercices "
         "{{exercices}} :",
         "{{CHEFS}}",
         "Nous nous engageons à déposer une déclaration complémentaire dans les trente jours de la présente demande et "
         "à acquitter les droits simples ainsi que l'intérêt de retard dû, ramené à 70 %.",
         "[à compléter : vérifier le délai applicable — trente jours de la réception de la proposition de "
         "rectification (contrôle sur pièces, examen de comptabilité) ou avant toute proposition (vérification de "
         "comptabilité, ESFP)]",
         *CLOSING),
    ),
)
TEMPLATES_BY_CODE = {t.code: t for t in TEMPLATES}


@dataclass
class ChefLine:
    title: str
    legal_basis: str | None = None
    fiscal_year: str | None = None
    duties: float | None = None
    penalties: float | None = None
    argument: str | None = None


@dataclass
class LetterContext:
    values: dict[str, str] = field(default_factory=dict)
    chefs: list[ChefLine] = field(default_factory=list)

    def value(self, key: str) -> str:
        value = (self.values.get(key) or "").strip()
        return value or f"[à compléter : {FIELD_LABELS.get(key, key)}]"


def _euros(amount: float | None) -> str:
    if amount is None:
        return "[à compléter : montant]"
    return f"{amount:,.2f} €".replace(",", " ").replace(".", ",")


def chef_paragraphs(chefs: Sequence[ChefLine], detail: str) -> list[tuple[str, bool]]:
    """Paragraphes (texte, gras) représentant les chefs de redressement."""
    if not chefs:
        return [("[à compléter : chefs de redressement concernés]", False)]
    out: list[tuple[str, bool]] = []
    for index, chef in enumerate(chefs, start=1):
        bits = [b for b in (chef.fiscal_year and f"exercice {chef.fiscal_year}",
                            chef.legal_basis and f"fondement invoqué : {chef.legal_basis}") if b]
        out.append((f"{index}. {chef.title}" + (f" ({' ; '.join(bits)})" if bits else ""), True))
        amounts = f"Droits : {_euros(chef.duties)}"
        if chef.penalties:
            amounts += f" ; majorations : {_euros(chef.penalties)}"
        out.append((amounts, False))
        if detail == "observations":
            out.append(("Position de l'administration : [à compléter]", False))
            out.append(("Observations : " + (chef.argument.strip() if chef.argument and chef.argument.strip()
                                             else "[à compléter]"), False))
        elif chef.argument and chef.argument.strip():
            out.append((f"Motifs : {chef.argument.strip()}", False))
    return out


# --------------------------------------------------------------------------- Word


def build_template_docx(template: LetterTemplate) -> bytes:
    """Fichier modèle .docx (avertissement, paragraphes avec champs {{…}})."""
    import docx
    from docx.shared import Pt, RGBColor

    document = docx.Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    warning = document.add_paragraph()
    run = warning.add_run(WARNING)
    run.bold = True
    run.font.color.rgb = RGBColor(0xB2, 0x3B, 0x3B)
    for text in template.paragraphs:
        paragraph = document.add_paragraph(text)
        if text.startswith("Objet :") or text in ("Sur les pénalités", "Sur la procédure", "Exposé des moyens",
                                                    "Conclusions", "Demande de sursis de paiement"):
            for r in paragraph.runs:
                r.bold = True
    document.core_properties.title = template.title
    document.core_properties.comments = f"Fiscalis — modèle {template.code} ; sources : {template.legal_refs}"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _replace_in_paragraph(paragraph: Any, context: LetterContext) -> None:
    text = paragraph.text
    if "{{" not in text:
        return
    new_text = PLACEHOLDER.sub(lambda m: context.value(m.group(1)), text)
    runs = paragraph.runs
    if not runs:
        return
    # Le texte est regroupé dans le premier segment (Word peut couper un champ entre plusieurs segments).
    runs[0].text = new_text
    for run in runs[1:]:
        run.text = ""


def render_letter(template: LetterTemplate | Path | bytes, context: LetterContext, *,
                  chef_detail: str | None = None) -> bytes:
    """Fusionne un modèle .docx avec le contexte du dossier."""
    import copy

    import docx

    if isinstance(template, LetterTemplate):
        source = template.path.read_bytes() if template.path.exists() else build_template_docx(template)
        detail = chef_detail or template.chef_detail
    elif isinstance(template, Path):
        source, detail = template.read_bytes(), chef_detail or "summary"
    else:
        source, detail = template, chef_detail or "summary"
    document = docx.Document(io.BytesIO(source))

    for paragraph in list(document.paragraphs):
        if paragraph.text.strip() == "{{CHEFS}}":
            anchor = paragraph
            for text, bold in chef_paragraphs(context.chefs, detail):
                new = copy.deepcopy(anchor._p)
                anchor._p.addprevious(new)
                para = docx.text.paragraph.Paragraph(new, anchor._parent)
                for run in para.runs[1:]:
                    run.text = ""
                if para.runs:
                    para.runs[0].text = text
                    para.runs[0].bold = bold
                else:
                    para.add_run(text).bold = bold
            anchor._p.getparent().remove(anchor._p)
    for paragraph in document.paragraphs:
        _replace_in_paragraph(paragraph, context)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    _replace_in_paragraph(paragraph, context)
    for section in document.sections:
        for part in (section.header, section.footer):
            for paragraph in part.paragraphs:
                _replace_in_paragraph(paragraph, context)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def missing_fields(template: LetterTemplate, values: Mapping[str, str]) -> list[str]:
    """Champs du modèle non renseignés (affichés avant génération)."""
    keys = {m.group(1) for text in template.paragraphs for m in PLACEHOLDER.finditer(text)} - {"CHEFS"}
    return sorted(FIELD_LABELS.get(k, k) for k in keys if not (values.get(k) or "").strip())
