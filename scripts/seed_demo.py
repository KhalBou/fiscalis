"""Données de démonstration ENTIÈREMENT FICTIVES (sociétés, montants, services).

Usage :
    python scripts/seed_demo.py            # refuse si la base contient déjà des dossiers
    python scripts/seed_demo.py --reset    # supprime la base de démonstration et la recrée

Les dates sont calculées par rapport à aujourd'hui pour que le tableau de bord soit parlant.
Ne jamais lancer --reset sur une base contenant des données réelles.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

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
    svc.record_notification(session, vc, "PROPOSITION_RECTIFICATION", received_on=d(20), confirmed=True, user="Démo",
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
    svc.add_adjustment(session, ct, "Autoliquidation — opérations intracommunautaires", tax="TVA",
                       fiscal_year="2021", legal_basis="CGI art. 283", duties=640_000, interest=70_000,
                       penalty_rate=10, penalties=64_000, success_probability="moyenne", status="Réclamation")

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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="supprime la base de démonstration avant de la recréer")
    args = parser.parse_args()

    url = database_url()
    if args.reset and url == f"sqlite:///{DEFAULT_DB_PATH}" and DEFAULT_DB_PATH.exists():
        DEFAULT_DB_PATH.unlink()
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
