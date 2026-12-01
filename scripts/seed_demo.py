"""Données de démonstration ENTIÈREMENT FICTIVES (sociétés, montants, services).

Usage :
    python scripts/seed_demo.py            # refuse si la base contient déjà des dossiers
    python scripts/seed_demo.py --reset    # supprime la base de démonstration et la recrée

Les dates sont calculées par rapport à aujourd'hui pour que le tableau de bord soit parlant.
Ne jamais lancer --reset sur une base contenant des données réelles.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from db import checklists as chk
from db import ged
from db import services as svc
from db.models import Actor, Case
from db.session import (
    DEFAULT_DB_PATH,
    current_user,
    database_url,
    make_engine,
    make_session_factory,
    session_scope,
    upgrade_schema,
)


def _pdf(title: str, body: str) -> bytes:
    from fpdf import FPDF

    from core.exports.bordereau import _find_font, _latin1

    pdf = FPDF()
    fonts = _find_font()
    if fonts:
        pdf.add_font("Body", "", fonts[0])
        pdf.add_font("Body", "B", fonts[1])
        family, clean = "Body", (lambda t: t)
    else:
        family, clean = "helvetica", _latin1
    pdf.add_page()
    pdf.set_font(family, "B", 14)
    pdf.multi_cell(0, 9, clean(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(family, "", 11)
    pdf.multi_cell(0, 6, clean("DOCUMENT FICTIF — DÉMONSTRATION\n\n" + body))
    return bytes(pdf.output())


def _docx(title: str, body: str) -> bytes:
    import io

    import docx

    d = docx.Document()
    d.add_heading(title, level=1)
    d.add_paragraph("DOCUMENT FICTIF — DÉMONSTRATION")
    d.add_paragraph(body)
    buffer = io.BytesIO()
    d.save(buffer)
    return buffer.getvalue()


def seed_documents(session, vc: Case, pr_notification, today: date) -> None:
    d = lambda n: today - timedelta(days=n)  # noqa: E731
    adj = {a.title: a for a in vc.adjustments}
    tp, dep, tva = (adj["Prix de transfert — redevance de marque"], adj["Dépréciation de titres de participation"],
                    adj["TVA déductible sur frais de siège"])
    ged.add_document(session, vc, "proposition_rectification.pdf",
                     _pdf("Proposition de rectification n° 3924 (fictive)",
                          "Rehaussement au titre de l'article 57 du CGI : redevance de marque versée à une société "
                          "liée. Dépréciation de titres de participation non justifiée (art. 39, 1-5°). TVA "
                          "déductible sur frais de siège (art. 271)."),
                     title="Proposition de rectification (3924)", category="notification_admin", user="Démo",
                     phase="3_PR_RECUE", document_date=d(24), adjustment_ids=[tp.id, dep.id, tva.id],
                     notification=pr_notification)
    convention = ged.add_document(session, vc, "convention_licence.docx",
                                  _docx("Convention de licence de marque intragroupe",
                                        "Redevance de 3 % du chiffre d'affaires net, prix de pleine concurrence "
                                        "établi par une étude de comparables."),
                                  title="Convention de licence de marque 2019", category="justificatif",
                                  user="Démo", phase="3_PR_RECUE", document_date=date(2019, 1, 2),
                                  adjustment_ids=[tp.id])
    etude = ged.add_document(session, vc, "etude_comparables.pdf",
                             _pdf("Étude de comparables — redevances de marque",
                                  "Échantillon de 14 contrats de licence ; intervalle interquartile 2,1 % – 4,0 %."),
                             title="Étude de comparables (redevances)", category="justificatif", user="Démo",
                             phase="3_PR_RECUE", document_date=date(2022, 6, 30), adjustment_ids=[tp.id])
    ged.add_document(session, vc, "note_risque.docx",
                     _docx("Note interne — analyse du risque", "Probabilité de succès moyenne sur la redevance."),
                     title="Analyse interne du risque prix de transfert", category="analyse_interne", user="Démo",
                     phase="3_PR_RECUE", document_date=d(10), adjustment_ids=[tp.id])
    for a in (tp, dep, tva):
        chk.generate_for_adjustment(session, a, owner="Juriste fiscal", today=today)
    for item in tp.checklist_items:
        if item.label.startswith("Conventions intragroupe"):
            chk.link_document(item, convention)
        if item.label.startswith("Études de comparables"):
            chk.link_document(item, etude)
            chk.set_status(item, "validee")
    ged.create_exhibit_list(session, vc, title="Pièces communiquées au soutien des observations",
                            recipient="Administration (service vérificateur)", produced_on=d(2),
                            document_ids=[convention.id, etude.id], user="Démo")


def seed(session, today: date) -> None:
    d = lambda n: today - timedelta(days=n)  # noqa: E731

    industrie = svc.create_entity(session, "Exemple Industrie SAS", siren="000000001", tax_group_head=True,
                                  revenue_under_l57a=False, revenue_under_l52=False, securities_over_7_6m=True)
    services_co = svc.create_entity(session, "Exemple Services SARL", siren="000000002", tax_group_member=True,
                                    revenue_under_l57a=True, revenue_under_l52=True, securities_over_7_6m=False)
    distribution = svc.create_entity(session, "Exemple Distribution SA", siren="000000003",
                                     revenue_under_l57a=False, revenue_under_l52=False, securities_over_7_6m=True)

    # 1. Vérification de comptabilité : proposition de rectification reçue il y a 20 jours
    vc = svc.create_case(session, entity=industrie, reference="VC-2026-01",
                         title="Vérification de comptabilité IS et TVA 2022-2023",
                         procedure_type="verification_comptabilite", opened_on=d(160), taxes="IS, TVA",
                         periods="2022, 2023", tax_office="DVNI — 3e brigade (fictif)", owner="Directeur fiscal",
                         external_counsel="Cabinet fictif", serious_irregularities=False, abuse_of_law=False)
    svc.record_notification(session, vc, "AVIS_VERIFICATION", received_on=d(160), confirmed=True, user="Démo")
    svc.record_notification(session, vc, "PREMIERE_INTERVENTION", received_on=d(140), confirmed=True, user="Démo")
    pr_notification, _ = svc.record_notification(
        session, vc, "PROPOSITION_RECTIFICATION", received_on=d(20), confirmed=True, user="Démo",
        delivery_mode="lrar", first_presentation_on=d(21), issued_on=d(24))
    svc.add_adjustment(session, vc, "Prix de transfert — redevance de marque", tax="IS", fiscal_year="2022",
                       legal_basis="CGI art. 57", duties=1_250_000, interest=120_000, penalty_rate=40,
                       penalties=500_000, success_probability="moyenne", status="Maintenu (PR)")
    svc.add_adjustment(session, vc, "Dépréciation de titres de participation", tax="IS", fiscal_year="2023",
                       legal_basis="CGI art. 39, 1-5°", duties=430_000, interest=25_000,
                       success_probability="forte", status="Maintenu (PR)")
    svc.add_adjustment(session, vc, "TVA déductible sur frais de siège", tax="TVA", fiscal_year="2022",
                       legal_basis="CGI art. 271", duties=210_000, interest=20_000, position="partiel",
                       success_probability="faible", status="Maintenu (PR)")
    session.add(Actor(case=vc, role="Vérificateur", name="Vérificateur fictif", organisation="DVNI"))
    session.add(Actor(case=vc, role="Inspecteur principal", name="Inspecteur fictif", organisation="DVNI"))
    seed_documents(session, vc, pr_notification, today)

    # 2. Examen de comptabilité : avis reçu il y a 5 jours
    ec = svc.create_case(session, entity=services_co, reference="EC-2026-02",
                         title="Examen de comptabilité IS 2023", procedure_type="examen_comptabilite",
                         opened_on=d(5), taxes="IS", periods="2023", tax_office="SIE fictif", owner="Juriste fiscal")
    svc.record_notification(session, ec, "AVIS_EXAMEN_COMPTABILITE", received_on=d(5), confirmed=True, user="Démo")

    # 3. Contentieux d'assiette : réclamation déposée il y a 150 jours, sans réponse
    ct = svc.create_case(session, entity=distribution, reference="CT-2025-07",
                         title="Réclamation — rappels de TVA 2021", procedure_type="contentieux_assiette",
                         opened_on=d(260), taxes="TVA", periods="2021", tax_office="DIRCOFI fictive",
                         owner="Directeur fiscal")
    svc.record_notification(session, ct, "AVIS_MISE_EN_RECOUVREMENT", received_on=d(250), confirmed=True,
                            user="Démo")
    svc.record_notification(session, ct, "RECLAMATION_DEPOSEE", received_on=d(150), confirmed=True, user="Démo")
    auto = svc.add_adjustment(session, ct, "Autoliquidation — opérations intracommunautaires", tax="TVA",
                              fiscal_year="2021", legal_basis="CGI art. 283", duties=640_000, interest=70_000,
                              penalty_rate=10, penalties=64_000, success_probability="moyenne", status="Réclamation",
                              argument="Preuve du transport et qualité d'assujetti du preneur établies (pièces 1 à 6).",
                              provision=300_000)
    siege = svc.add_adjustment(session, ct, "TVA sur frais de siège refacturés", tax="TVA", fiscal_year="2021",
                               legal_basis="CGI art. 271", duties=85_000, interest=9_000, success_probability="forte",
                               status="Abandonné en commission")
    # Suivi par étape (fictif) : le second chef, abandonné en commission, figure encore dans l'AMR et
    # n'a pas été repris dans la réclamation — deux alertes de cohérence attendues.
    from db import adjustments as adj_svc

    for stage, status, duties, motivated in (("pr", "maintenu", 640_000, None), ("roc", "maintenu", 640_000, True),
                                             ("commission", "maintenu", 640_000, None),
                                             ("amr", "maintenu", 640_000, None),
                                             ("reclamation", "maintenu", 640_000, None)):
        adj_svc.set_stage(session, auto, stage, status=status, duties=duties, motivated=motivated)
    for stage, status, duties, motivated in (("pr", "maintenu", 85_000, None), ("roc", "maintenu", 85_000, None),
                                             ("commission", "abandonne", 0, None), ("amr", "maintenu", 85_000, None)):
        adj_svc.set_stage(session, siege, stage, status=status, duties=duties, motivated=motivated)

    # 4. Recouvrement : acte de poursuite reçu il y a 40 jours
    svc.record_notification(session, ct, "ACTE_DE_POURSUITE", received_on=d(40), confirmed=True, user="Démo",
                            title="Saisie administrative à tiers détenteur (fictive)")

    # 5. Notification enregistrée mais date non confirmée (aucune échéance)
    pending_case = svc.create_case(session, entity=services_co, reference="VC-2025-04",
                                   title="Vérification de comptabilité TVA 2021-2022",
                                   procedure_type="verification_comptabilite", opened_on=d(300), taxes="TVA",
                                   owner="Juriste fiscal", serious_irregularities=False)
    svc.record_notification(session, pending_case, "OBSERVATIONS_RECUES_PAR_ADMINISTRATION", received_on=d(45),
                            confirmed=True, user="Démo")
    svc.record_notification(session, pending_case, "REPONSE_AUX_OBSERVATIONS", received_on=d(2), confirmed=False,
                            user="Démo")

    # 6. Courrier déposé, en attente d'analyse et de validation (réponse aux observations fictive)
    from db import analysis

    letter = _pdf("Réponse aux observations du contribuable — n° 3926-SD (fictive)",
                  f"Paris, le {d(6):%d/%m/%Y}\n\nObjet : réponse aux observations du contribuable.\n"
                  "Exercices clos en 2022 et 2023. Impôt sur les sociétés.\n"
                  "Après examen de vos observations, l'administration maintient le rehaussement relatif à la "
                  "redevance de marque (article 57 du CGI). Si vous entendez soumettre le désaccord à la commission "
                  "départementale des impôts directs et des taxes sur le chiffre d'affaires, vous disposez d'un délai "
                  "de trente jours à compter de la réception de la présente.")
    analysis.start_analysis(session, vc, "reponse_observations.pdf", letter, user="Démo")


def ensure_demo_data(session, today: date) -> bool:
    """Charge les données fictives si la base ne contient aucun dossier (mode démonstration)."""
    if session.scalar(select(func.count(Case.id))):
        return False
    current_user.set("Démonstration")
    seed(session, today)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="supprime la base de démonstration avant de la recréer")
    args = parser.parse_args()

    url = database_url()
    if args.reset and url == f"sqlite:///{DEFAULT_DB_PATH}":
        DEFAULT_DB_PATH.unlink(missing_ok=True)
        if ged.uploads_dir() == DEFAULT_DB_PATH.parents[1] / "uploads":
            shutil.rmtree(ged.uploads_dir(), ignore_errors=True)
    upgrade_schema(url)
    factory = make_session_factory(make_engine(url))
    current_user.set("Démonstration")
    with session_scope(factory) as session:
        if session.scalar(select(func.count(Case.id))):
            print("La base contient déjà des dossiers : rien n'a été fait (utiliser --reset sur une base de démo).")
            return 1
        seed(session, date.today())
    print(f"Données de démonstration fictives créées dans {url}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
