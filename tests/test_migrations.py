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
    assert {"entities", "cases", "notifications", "deadlines", "audit_log", "settings"} <= tables
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"Migration manquante : {diff}"
