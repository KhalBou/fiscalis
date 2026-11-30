"""Édition des référentiels YAML depuis l'application, avec validation et historique.

Un référentiel n'est enregistré que s'il passe la validation complète (pour les délais : règle non
négociable n° 1, aucune règle sans source datée). Chaque enregistrement exige un commentaire et
conserve le contenu avant / après (table rule_revisions) ; tout changement de paramètre est tracé.
"""

from __future__ import annotations

import difflib
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.checklist import LibraryError, parse_library
from core.deadlines.rules import RulesError, parse_rules
from db.models import RuleRevision
from db.services import ServiceError
from db.session import rules_dir


@dataclass(frozen=True)
class Referential:
    file_name: str
    label: str
    validator: Callable[[Any], object]


REFERENTIALS = {
    "delais.yaml": Referential("delais.yaml", "Référentiel des délais", parse_rules),
    "pieces_par_chef.yaml": Referential("pieces_par_chef.yaml", "Bibliothèque des pièces par chef", parse_library),
}


def _ref(file_name: str) -> Referential:
    try:
        return REFERENTIALS[file_name]
    except KeyError as exc:
        raise ServiceError(f"référentiel inconnu : {file_name}") from exc


def read(file_name: str) -> str:
    _ref(file_name)
    return (rules_dir() / file_name).read_text(encoding="utf-8")


def validate(file_name: str, content: str) -> str | None:
    """None si le contenu est valide, sinon le message d'erreur (en français)."""
    ref = _ref(file_name)
    try:
        ref.validator(yaml.safe_load(content))
    except yaml.YAMLError as exc:
        return f"Syntaxe YAML invalide : {exc}"
    except (RulesError, LibraryError) as exc:
        return str(exc)
    return None


def changed_rules(before: str, after: str) -> dict[str, list[str]]:
    """Règles ajoutées, supprimées ou modifiées entre deux versions du référentiel des délais."""
    def index(content: str) -> dict[str, Any]:
        data = yaml.safe_load(content) or {}
        return {r.get("id"): r for r in data.get("regles", []) if isinstance(r, dict)}

    old, new = index(before), index(after)
    return {
        "ajoutees": sorted(set(new) - set(old)),
        "supprimees": sorted(set(old) - set(new)),
        "modifiees": sorted(k for k in set(old) & set(new) if old[k] != new[k]),
    }


def unified_diff(before: str, after: str, file_name: str) -> str:
    return "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                        fromfile=f"{file_name} (avant)", tofile=f"{file_name} (après)"))


def save(session: Session, file_name: str, content: str, *, comment: str, user: str) -> RuleRevision:
    """Valide, enregistre le fichier et historise la modification."""
    if not comment.strip():
        raise ServiceError("Un commentaire est obligatoire (motif de la modification, source vérifiée).")
    error = validate(file_name, content)
    if error:
        raise ServiceError(error)
    path = rules_dir() / file_name
    before = path.read_text(encoding="utf-8")
    if before == content:
        raise ServiceError("Aucune modification à enregistrer.")
    summary = ""
    if file_name == "delais.yaml":
        changes = changed_rules(before, content)
        parts = [f"{k} : {', '.join(v)}" for k, v in changes.items() if v]
        summary = f" [{' ; '.join(parts)}]" if parts else ""
    revision = RuleRevision(
        at=datetime.now(), user=user, file_name=file_name, comment=comment.strip() + summary,
        sha256_before=hashlib.sha256(before.encode()).hexdigest(),
        sha256_after=hashlib.sha256(content.encode()).hexdigest(),
        content_before=before, content_after=content,
    )
    session.add(revision)
    session.flush()
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)
    _clear_caches()
    return revision


def history(session: Session, file_name: str | None = None) -> list[RuleRevision]:
    stmt = select(RuleRevision).order_by(RuleRevision.at.desc(), RuleRevision.id.desc())
    if file_name:
        stmt = stmt.where(RuleRevision.file_name == file_name)
    return list(session.scalars(stmt))


def restore(session: Session, revision: RuleRevision, *, user: str) -> RuleRevision:
    """Rétablit le contenu antérieur à une révision (nouvelle révision tracée)."""
    return save(session, revision.file_name, revision.content_before,
                comment=f"Restauration de l'état antérieur à la révision n° {revision.id}", user=user)


def _clear_caches() -> None:
    from db import checklists, services

    services.rules.cache_clear()
    checklists.library.cache_clear()
