"""État applicatif partagé entre les pages : connexion à la base, utilisateur courant, date du jour."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st
from sqlalchemy.orm import Session, sessionmaker
from streamlit.runtime.scriptrunner_utils.exceptions import ScriptControlException

from core.auth import Identity, Role, can_edit
from db import services as svc
from db.session import ReadOnlyError, current_user, make_engine, make_session_factory, upgrade_schema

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
    identity = st.session_state.get("identity")
    session.info["read_only"] = bool(identity is not None and not can_edit(identity.role))
    try:
        yield session
        session.commit()
    except ScriptControlException:
        session.commit()
        raise
    except ReadOnlyError:
        session.rollback()
        st.error("Profil lecteur : consultation seule, aucune modification n'a été enregistrée.",
                 icon=":material/lock:")
        st.stop()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def identity() -> Identity:
    """Utilisateur courant (défini par ui.auth.authenticate en tête de chaque exécution)."""
    return st.session_state.get("identity") or Identity("", "Utilisateur", Role.ADMIN, False)


def editable() -> bool:
    return can_edit(identity().role)


COMMUNITY_CLOUD_ROOT = "/mount/src/"  # emplacement des dépôts sur Streamlit Community Cloud


def on_community_cloud() -> bool:
    return str(Path(__file__).resolve()).startswith(COMMUNITY_CLOUD_ROOT)


def demo_mode() -> bool:
    """Mode démonstration : FISCALIS_DEMO=1, en variable ou en secret. Sur Streamlit Community Cloud, actif par
    défaut (aucune donnée réelle ne doit y être déposée) ; FISCALIS_DEMO=0 le désactive explicitement."""
    value = os.environ.get("FISCALIS_DEMO", "")
    if not value:
        try:
            value = str(st.secrets.get("FISCALIS_DEMO", ""))
        except Exception:
            value = ""
    value = value.strip().lower()
    if not value:
        return on_community_cloud()
    return value in ("1", "true", "oui", "yes")


def configure_demo_storage() -> None:
    """Mode démonstration sans base imposée : une base et un dossier de pièces par version du jeu fictif,
    pour que chaque mise à jour de l'exemple soit visible même si le disque n'a pas été effacé.
    À appeler avant tout accès à la base."""
    if not demo_mode() or os.environ.get("FISCALIS_DATABASE_URL"):
        return
    from db.session import DEFAULT_DB_PATH
    from scripts.seed_demo import DEMO_VERSION

    os.environ["FISCALIS_DATABASE_URL"] = f"sqlite:///{DEFAULT_DB_PATH.with_name(f'demo_v{DEMO_VERSION}.db')}"
    os.environ.setdefault("FISCALIS_UPLOADS_DIR", str(DEFAULT_DB_PATH.parents[1] / "uploads" / f"demo_v{DEMO_VERSION}"))


@st.cache_resource(show_spinner="Chargement des données de démonstration fictives…")
def _demo_data_loaded() -> bool:
    """Une fois par démarrage du serveur : le disque de Community Cloud est effacé à chaque redémarrage."""
    from scripts.seed_demo import ensure_demo_data

    with db() as session:
        return ensure_demo_data(session, today())


def bootstrap() -> svc.AppSettings:
    """À appeler en tête de chaque exécution, après l'authentification : utilisateur courant pour l'audit."""
    if demo_mode():
        _demo_data_loaded()
    with db() as session:
        settings = svc.get_settings(session)
    ident = st.session_state.get("identity")
    current_user.set(ident.email if ident and ident.authenticated else settings.user_name)
    return settings


def today() -> date:
    return datetime.now(PARIS).date()


def open_case(case_id: int) -> None:
    st.switch_page("app_pages/case_detail.py", query_params={"id": str(case_id)})
