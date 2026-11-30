from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from db.models import Base
from db.session import upgrade_schema


def test_migrations_alembic_a_jour(tmp_path):
    url = f"sqlite:///{tmp_path / 'fiscalis.db'}"
    upgrade_schema(url)
    engine = create_engine(url)
    tables = set(inspect(engine).get_table_names())
    assert {"entities", "cases", "notifications", "deadlines", "audit_log", "settings", "documents",
            "documents_fts", "checklist_items", "exhibit_lists", "rule_revisions"} <= tables
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={
            "include_object": lambda obj, name, type_, *a: not (type_ == "table" and name.startswith("documents_fts"))
        })
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], f"Migration manquante : {diff}"
