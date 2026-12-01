from datetime import date

import pytest

from db import services as svc
from scripts.seed_demo import ensure_demo_data


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("FISCALIS_UPLOADS_DIR", str(tmp_path / "uploads"))


def test_donnees_demo_chargees_seulement_si_base_vide(session):
    assert ensure_demo_data(session, date(2026, 12, 1)) is True
    n = len(svc.list_cases(session))
    assert n >= 4
    assert ensure_demo_data(session, date(2026, 12, 1)) is False
    assert len(svc.list_cases(session)) == n


def test_mode_demo_variable(monkeypatch):
    from ui.state import demo_mode

    monkeypatch.setenv("FISCALIS_DEMO", "1")
    assert demo_mode()
    monkeypatch.setenv("FISCALIS_DEMO", "non")
    assert not demo_mode()


def test_base_de_demo_par_version(monkeypatch):
    from scripts.seed_demo import DEMO_VERSION
    from ui.state import configure_demo_storage

    monkeypatch.delenv("FISCALIS_DATABASE_URL", raising=False)
    monkeypatch.delenv("FISCALIS_UPLOADS_DIR", raising=False)
    monkeypatch.setenv("FISCALIS_DEMO", "1")
    configure_demo_storage()
    import os

    assert os.environ["FISCALIS_DATABASE_URL"].endswith(f"demo_v{DEMO_VERSION}.db")
    assert os.environ["FISCALIS_UPLOADS_DIR"].endswith(f"demo_v{DEMO_VERSION}")
    monkeypatch.setenv("FISCALIS_DATABASE_URL", "sqlite:///autre.db")
    configure_demo_storage()  # une base imposée n'est jamais remplacée
    assert os.environ["FISCALIS_DATABASE_URL"] == "sqlite:///autre.db"


def test_mode_demo_par_defaut_sur_community_cloud(monkeypatch):
    import ui.state as state

    monkeypatch.delenv("FISCALIS_DEMO", raising=False)
    monkeypatch.setattr(state, "on_community_cloud", lambda: True)
    assert state.demo_mode()
    monkeypatch.setenv("FISCALIS_DEMO", "0")
    assert not state.demo_mode()
    monkeypatch.delenv("FISCALIS_DEMO")
    monkeypatch.setattr(state, "on_community_cloud", lambda: False)
    assert not state.demo_mode()
