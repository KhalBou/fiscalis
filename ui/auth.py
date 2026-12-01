"""Authentification (OIDC via st.login) et identité de l'utilisateur courant.

- Fournisseur d'identité configuré dans .streamlit/secrets.toml (section [auth]) : connexion
  obligatoire ; seuls les e-mails autorisés (Paramètres > Utilisateurs, ou FISCALIS_ADMIN_EMAILS pour
  l'amorçage) accèdent à l'application, avec leur rôle.
- Sinon : mode poste local, sans authentification (administrateur unique, nom pris dans les Paramètres).
"""

from __future__ import annotations

import streamlit as st

from core.auth import ROLE_LABELS, Identity, Role
from db import services as svc
from db import users
from ui.state import db


def auth_configured() -> bool:
    try:
        section = st.secrets.get("auth")
    except Exception:
        return False
    return bool(section) and bool(section.get("redirect_uri"))


def _login_screen() -> None:
    st.markdown("# Fiscalis")
    st.caption("Pilotage des contrôles et contentieux fiscaux")
    st.markdown("Connectez-vous avec votre compte professionnel pour accéder aux dossiers.")
    if st.button("Se connecter", type="primary", icon=":material/login:"):
        st.login()
    st.stop()


def authenticate() -> Identity:
    """Détermine l'identité ; arrête la page si l'utilisateur n'est pas connecté ou pas autorisé."""
    if not auth_configured():
        with db() as session:
            name = svc.get_settings(session).user_name
        ident = Identity(email="", name=name, role=Role.ADMIN, authenticated=False)
        st.session_state["identity"] = ident
        return ident
    if not st.user.is_logged_in:
        st.session_state.pop("identity", None)
        _login_screen()
    email = str(st.user.get("email") or "")
    name = str(st.user.get("name") or "")
    st.session_state.pop("identity", None)  # l'identification elle-même doit pouvoir écrire (dernière connexion)
    with db() as session:
        ident = users.identify(session, email, name)
    if ident is None:
        st.error(f"Le compte {email or '(sans e-mail)'} n'est pas autorisé à accéder à Fiscalis. Contactez un "
                 "administrateur.", icon=":material/block:")
        if st.button("Se déconnecter"):
            st.logout()
        st.stop()
    st.session_state["identity"] = ident
    return ident


def sidebar_identity(ident: Identity) -> None:
    with st.sidebar:
        if ident.authenticated:
            st.caption(f"{ident.label} · {ROLE_LABELS[ident.role]}")
            if st.button("Se déconnecter", icon=":material/logout:", type="tertiary"):
                st.logout()
        else:
            st.caption("Mode poste local (sans authentification)")
