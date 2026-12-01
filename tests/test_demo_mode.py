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
