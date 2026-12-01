"""État applicatif partagé entre les pages : connexion à la base, utilisateur courant, date du jour."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st
from sqlalchemy.orm import Session, sessionmaker
from streamlit.runtime.scriptrunner_utils.exceptions import ScriptControlException

from db import services as svc
from db.session import current_user, make_engine, make_session_factory, upgrade_schema

PARIS = ZoneInfo("Europe/Paris")


@st.cache_resource(show_spinner=False)
def _factory() -> sessionmaker[Session]:
    upgrade_schema()
    return make_session_factory(make_engine())


@contextmanager
def db() -> Iterator[Session]:
    """Session transactionnelle. st.rerun(), st.switch_page() et st.stop() lèvent des exceptions de
    contrôle (BaseException) : les modifications faites avant elles sont validées, pas annulées."""
    session = _factory()()
    try:
        yield session
        session.commit()
    except ScriptControlException:
        session.commit()
        raise
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def demo_mode() -> bool:
    """Mode démonstration (Streamlit Community Cloud) : FISCALIS_DEMO=1, en variable ou en secret."""
    value = os.environ.get("FISCALIS_DEMO", "")
    if not value:
        try:
            value = str(st.secrets.get("FISCALIS_DEMO", ""))
        except Exception:
            value = ""
    return value.strip().lower() in ("1", "true", "oui", "yes")


@st.cache_resource(show_spinner="Chargement des données de démonstration fictives…")
def _demo_data_loaded() -> bool:
    """Une fois par démarrage du serveur : le disque de Community Cloud est effacé à chaque redémarrage."""
    from scripts.seed_demo import ensure_demo_data

    with db() as session:
        return ensure_demo_data(session, today())


def bootstrap() -> svc.AppSettings:
    """À appeler en tête de chaque exécution : schéma à jour, utilisateur courant pour l'audit."""
    if demo_mode():
        _demo_data_loaded()
    with db() as session:
        settings = svc.get_settings(session)
    current_user.set(settings.user_name)
    return settings


def today() -> date:
    return datetime.now(PARIS).date()


def open_case(case_id: int) -> None:
    st.switch_page("app_pages/case_detail.py", query_params={"id": str(case_id)})
