"""drop duplicate unique constraint on embedding_metadata.chunk_id

The embedding_metadata migration created both a UNIQUE constraint and a
unique index on chunk_id. The model only declares the unique index, so the
constraint was redundant and made `alembic check` report drift.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-18 06:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("embedding_metadata_chunk_id_key", "embedding_metadata", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint("embedding_metadata_chunk_id_key", "embedding_metadata", ["chunk_id"])
