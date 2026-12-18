from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.db.base import Base


def test_models_match_migrations(database):
    """Fails if a model changed without a matching Alembic migration."""
    with database.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"Run `alembic revision --autogenerate`: {diff}"
