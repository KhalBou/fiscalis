"""Tests de fumée des pages Streamlit (AppTest) sur une base de démonstration temporaire."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1]
PAGES = ["app_pages/audit.py", "app_pages/dashboard.py",
         "app_pages/cases.py", "app_pages/deadlines.py", "app_pages/new_notification.py",
         "app_pages/settings.py", "app_pages/documents.py", "app_pages/calculators.py", "app_pages/tour.py"]


@pytest.fixture(scope="module", autouse=True)
def demo_db(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("db") / "demo.db"
    mp = pytest.MonkeyPatch()
    mp.setenv("FISCALIS_DATABASE_URL", f"sqlite:///{db_path}")
    mp.setenv("FISCALIS_UPLOADS_DIR", str(db_path.parent / "uploads"))
    from db.session import current_user, make_engine, make_session_factory, session_scope, upgrade_schema
    from scripts.seed_demo import seed

    upgrade_schema()
    current_user.set("Tests")
    with session_scope(make_session_factory(make_engine())) as session:
        seed(session, date.today())
    yield
    mp.undo()


def _run(path, **query):
    at = AppTest.from_file(str(APP_DIR / path), default_timeout=30)
    for k, v in query.items():
        at.query_params[k] = v
    at.run()
    return at


@pytest.mark.parametrize("path", PAGES)
def test_page_sans_exception(path):
    at = _run(path)
    assert not at.exception, at.exception


def test_dossiers_vue_tableau_et_cartes():
    at = _run("app_pages/cases.py")
    assert any(b.label == "Ouvrir la fiche" for b in at.button)  # vue « Cartes » par défaut
    at.segmented_control[0].set_value("Tableau").run()
    assert not at.exception, at.exception
    assert at.dataframe


def test_presentation_couvre_le_cycle():
    at = _run("app_pages/tour.py")
    assert sum(1 for b in at.button if b.label.startswith("Ouvrir ")) >= 5
    assert not any(b.disabled for b in at.button)  # tous les dossiers cités existent dans la démo


def test_fiche_dossier():
    at = _run("app_pages/case_detail.py", id="1")
    assert not at.exception, at.exception
    assert any("Vérification de comptabilité" in m.value for m in at.markdown)


def test_confirmation_exige_la_case_a_cocher():
    at = _run("app_pages/new_notification.py")
    confirm_buttons = [b for b in at.button if b.label == "Confirmer"]
    assert confirm_buttons, "notification en attente attendue dans la démo"
    confirm_buttons[0].click().run()
    assert any("Cochez la case" in e.value for e in at.error)


def test_parcours_nouvelle_notification_apercu():
    at = _run("app_pages/new_notification.py")
    at.segmented_control(key="notif_mode").set_value("Saisie manuelle").run()
    at.selectbox[0].select_index(0)  # premier dossier
    at.selectbox[1].set_value("AVIS_MISE_EN_RECOUVREMENT").run()
    assert not at.exception, at.exception
    mode = next(sb for sb in at.selectbox if sb.label == "Mode de notification")
    mode.set_value("main_propre").run()
    reception = next(d for d in at.date_input if d.label == "Date de réception ou de remise")
    reception.set_value(date.today() - timedelta(days=3)).run()
    assert not at.exception, at.exception
    generate = next(b for b in at.button if b.label == "Générer les échéances")
    assert generate.disabled  # la confirmation n'est pas cochée
    at.checkbox[-1].check().run()
    generate = next(b for b in at.button if b.label == "Générer les échéances")
    assert not generate.disabled


@pytest.mark.parametrize("view", ["Arborescence", "Pièces à fournir", "Bordereaux", "Déposer"])
def test_fiche_dossier_onglet_pieces(view):
    at = _run("app_pages/case_detail.py", id="1")
    at.segmented_control(key="ged_view").set_value(view).run()
    assert not at.exception, at.exception


def test_recherche_plein_texte_page():
    at = _run("app_pages/documents.py")
    at.text_input[0].input("comparables").run()
    assert not at.exception, at.exception
    captions = [c.value for c in at.caption]
    hit = next(c for c in captions if "pièce(s) correspondant" in c)
    assert not hit.startswith("0 "), hit


def test_parametres_edition_referentiels():
    at = _run("app_pages/settings.py")
    validate = next(b for b in at.button if b.label == "Valider sans enregistrer")
    validate.click().run()
    assert not at.exception, at.exception
    assert any("Contenu valide" in m.value for m in at.success)


def _new_analysis(suffix=""):
    from db import analysis
    from db.models import Case
    from db.session import make_engine, make_session_factory, session_scope
    from tests.test_analysis_core import PR_TEXT

    with session_scope(make_session_factory(make_engine())) as session:
        notif = analysis.start_analysis(session, session.get(Case, 2), f"pr{suffix}.txt", (PR_TEXT + suffix).encode(),
                                         user="Tests")
        return notif.id


def test_analyse_courrier_etapes_validation():
    notif_id = _new_analysis()
    at = AppTest.from_file(str(APP_DIR / "app_pages/new_notification.py"), default_timeout=30)
    at.session_state["analysis_id"] = notif_id
    at.run()
    assert not at.exception, at.exception
    type_box = next(sb for sb in at.selectbox if sb.label.startswith("Type de notification"))
    assert type_box.value == "PROPOSITION_RECTIFICATION"  # proposé par les règles
    reception = at.date_input(key=f"an_received_{notif_id}")
    assert reception.value is None  # jamais pré-remplie
    go = next(b for b in at.button if b.label == "Valider et générer les échéances")
    assert go.disabled
    reception.set_value(date.today() - timedelta(days=2)).run()
    assert not at.exception, at.exception
    next(c for c in at.checkbox if c.label.startswith("Je confirme la date")).check().run()
    go = next(b for b in at.button if b.label == "Valider et générer les échéances")
    assert not go.disabled


def test_tableau_de_bord_signale_les_courriers_a_analyser():
    _new_analysis(" (bis)")
    at = _run("app_pages/dashboard.py")
    assert not at.exception, at.exception
    assert any("Courrier non analysé" in m.value for m in at.markdown)


@pytest.mark.parametrize("view", ["Tableau", "Suivi par étape", "Risque"])
def test_fiche_dossier_chefs_de_redressement(view):
    at = _run("app_pages/case_detail.py", id="3")  # contentieux de démonstration : alertes attendues
    assert not at.exception, at.exception
    assert any("Alertes de cohérence" in m.value for m in at.markdown)
    at.segmented_control(key="adj_view").set_value(view).run()
    assert not at.exception, at.exception


def test_calculateurs():
    at = _run("app_pages/calculators.py")
    assert not at.exception, at.exception
    at.selectbox[2].set_value("1729_a").run()  # majoration manquement délibéré
    assert not at.exception, at.exception
    assert any("40 % des droits" in m.value for m in at.markdown)


def test_fiche_dossier_courriers():
    at = _run("app_pages/case_detail.py", id="1")
    assert not at.exception, at.exception
    letter_box = next(sb for sb in at.selectbox if sb.label == "Modèle")
    letter_box.set_value("observations_pr").run()
    next(b for b in at.button if b.label == "Préparer le courrier").click().run()
    assert not at.exception, at.exception
    assert any("Champs à compléter" in w.value for w in at.warning)


def test_profil_lecteur_en_lecture_seule():
    from core.auth import Identity, Role

    at = AppTest.from_file(str(APP_DIR / "app_pages/case_detail.py"), default_timeout=30)
    at.query_params["id"] = "1"
    at.session_state["identity"] = Identity("lecteur@cabinet.fr", "Lecteur", Role.LECTEUR, True)
    at.run()
    assert not at.exception, at.exception
    assert not any(b.label == "Nouvelle notification" for b in at.button)
    next(t for t in at.text_area if t.label == "Notes du dossier").set_value("Tentative de modification")
    next(b for b in at.button if b.label == "Enregistrer les notes").click().run()
    assert any("aucune modification n'a été enregistrée" in e.value for e in at.error)


def test_parametres_reserves_aux_administrateurs():
    from core.auth import Identity, Role

    at = AppTest.from_file(str(APP_DIR / "app_pages/settings.py"), default_timeout=30)
    at.session_state["identity"] = Identity("f@cabinet.fr", "F", Role.FISCALISTE, True)
    at.run()
    assert any("Réservé aux administrateurs" in e.value for e in at.error)
