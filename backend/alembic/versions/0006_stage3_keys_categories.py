"""Stage 3 Key Handling (Chapter & Submatrix Keys), Bandha Category & DecodeRun key links.

Revision ID: 0006_stage3_keys_categories
Revises: 0005_stage2_symbol_ref
Create Date: 2026-12-14 01:10:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006_stage3_keys_categories"
down_revision: Union[str, None] = "0005_stage2_symbol_ref"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "decoding_keys",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("key_kind", sa.String(32), nullable=False),
        sa.Column("key_name", sa.String(255), nullable=False),
        sa.Column("key_value", sa.String(255), nullable=False),
        sa.Column("key_value_json", postgresql.JSONB(), nullable=True),
        sa.Column("matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("historical_interpretation", sa.Text(), nullable=True),
        sa.Column("version", sa.String(64), nullable=False, server_default="1.0.0"),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("applicability_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("validation_rules_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("reviewed_by", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_decoding_keys_kind", "decoding_keys", ["key_kind"])
    op.create_index("ix_decoding_keys_name", "decoding_keys", ["key_name"])
    op.create_index("ix_decoding_keys_matrix", "decoding_keys", ["matrix_id"])
    op.create_index("ix_decoding_keys_source", "decoding_keys", ["source_id"])
    op.create_index("ix_decoding_keys_status", "decoding_keys", ["review_status"])

    op.add_column("bandha_versions", sa.Column("category", sa.String(32), nullable=False, server_default="RESEARCH_DRAFT"))
    op.add_column("bandha_versions", sa.Column("chapter_key_requirement", sa.String(32), nullable=False, server_default="NOT_APPLICABLE"))
    op.add_column("bandha_versions", sa.Column("submatrix_key_requirement", sa.String(32), nullable=False, server_default="NOT_APPLICABLE"))
    op.create_index("ix_bandha_versions_category", "bandha_versions", ["category"])

    op.add_column("decode_runs", sa.Column("chapter_key_id", sa.String(64), sa.ForeignKey("decoding_keys.id", ondelete="RESTRICT"), nullable=True))
    op.add_column("decode_runs", sa.Column("submatrix_key_id", sa.String(64), sa.ForeignKey("decoding_keys.id", ondelete="RESTRICT"), nullable=True))
    op.add_column("decode_runs", sa.Column("mapping_source", sa.String(32), nullable=False, server_default="NONE"))
    op.create_index("ix_decode_runs_chapter_key", "decode_runs", ["chapter_key_id"])
    op.create_index("ix_decode_runs_submatrix_key", "decode_runs", ["submatrix_key_id"])


def downgrade() -> None:
    op.drop_index("ix_decode_runs_submatrix_key", table_name="decode_runs")
    op.drop_index("ix_decode_runs_chapter_key", table_name="decode_runs")
    op.drop_column("decode_runs", "mapping_source")
    op.drop_column("decode_runs", "submatrix_key_id")
    op.drop_column("decode_runs", "chapter_key_id")

    op.drop_index("ix_bandha_versions_category", table_name="bandha_versions")
    op.drop_column("bandha_versions", "submatrix_key_requirement")
    op.drop_column("bandha_versions", "chapter_key_requirement")
    op.drop_column("bandha_versions", "category")

    op.drop_index("ix_decoding_keys_status", table_name="decoding_keys")
    op.drop_index("ix_decoding_keys_source", table_name="decoding_keys")
    op.drop_index("ix_decoding_keys_matrix", table_name="decoding_keys")
    op.drop_index("ix_decoding_keys_name", table_name="decoding_keys")
    op.drop_index("ix_decoding_keys_kind", table_name="decoding_keys")
    op.drop_table("decoding_keys")
