"""Stage 3 deterministic decoding schema: positions, bandhas, mappings, composition rules, decode jobs and runs.

Revision ID: 0003_stage3_decoding
Revises: 0002_stage2_knowledge
Create Date: 2026-12-13 02:20:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_stage3_decoding"
down_revision: Union[str, None] = "0002_stage2_knowledge"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "positions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("artifact_id", sa.String(36), sa.ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_id", sa.String(36), sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chapter_id", sa.String(128), nullable=True),
        sa.Column("matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matrix_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_no", sa.Integer(), nullable=False),
        sa.Column("col_no", sa.Integer(), nullable=False),
        sa.Column("coordinate_system", sa.String(32), nullable=False, server_default="ONE_BASED"),
        sa.Column("selection_kind", sa.String(32), nullable=False, server_default="SINGLE_CELL"),
        sa.Column("selection_definition_json", postgresql.JSONB(), nullable=True),
        sa.Column("optional_bandha_id", sa.String(64), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("source_status", sa.String(32), nullable=False, server_default="UNVERIFIED"),
        sa.Column("created_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_positions_matrix_id", "positions", ["matrix_id"])
    op.create_index("ix_positions_matrix_version_id", "positions", ["matrix_version_id"])

    op.create_table(
        "bandhas",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("aliases", postgresql.JSONB(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("current_version_id", sa.String(64), nullable=True),
        sa.Column("is_synthetic_test_only", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_bandhas_canonical_name", "bandhas", ["canonical_name"])

    op.create_table(
        "bandha_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("bandha_id", sa.String(64), sa.ForeignKey("bandhas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("plugin_name", sa.String(128), nullable=False),
        sa.Column("plugin_version", sa.String(64), nullable=False),
        sa.Column("parameter_schema_json", postgresql.JSONB(), nullable=False),
        sa.Column("supported_dimensions_json", postgresql.JSONB(), nullable=False),
        sa.Column("revisit_policy", sa.String(32), nullable=False, server_default="PROHIBITED"),
        sa.Column("coverage_policy", sa.String(32), nullable=False, server_default="FULL_MATRIX"),
        sa.Column("definition_json", postgresql.JSONB(), nullable=False),
        sa.Column("source_reference_ids", postgresql.JSONB(), nullable=False),
        sa.Column("historical_basis", sa.Text(), nullable=True),
        sa.Column("known_ambiguities", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("reviewed_by", sa.String(128), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("bandha_id", "version", name="uq_bandha_versions_bandha_ver"),
    )
    op.create_index("ix_bandha_versions_plugin", "bandha_versions", ["plugin_name"])

    op.create_table(
        "mapping_sets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("current_version_id", sa.String(64), nullable=True),
        sa.Column("is_synthetic_test_only", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "mapping_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("mapping_set_id", sa.String(64), sa.ForeignKey("mapping_sets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("input_domain", sa.String(64), nullable=False, server_default="NUMERIC_STRING"),
        sa.Column("output_domain", sa.String(64), nullable=False, server_default="MULA_VARNA"),
        sa.Column("scope_json", postgresql.JSONB(), nullable=False),
        sa.Column("source_manifest_json", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("created_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("reviewed_by", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("mapping_set_id", "version", name="uq_mapping_versions_set_ver"),
    )

    op.create_table(
        "mapping_entries",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("mapping_version_id", sa.String(64), sa.ForeignKey("mapping_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("input_value", sa.String(128), nullable=False),
        sa.Column("output_symbol", sa.String(128), nullable=False),
        sa.Column("mula_varna_id", sa.String(64), sa.ForeignKey("mula_varnas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phonetic_value", sa.String(128), nullable=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("ambiguity_group_id", sa.String(64), nullable=True),
    )
    op.create_index("ix_mapping_entries_ver_input", "mapping_entries", ["mapping_version_id", "input_value"])

    op.create_table(
        "composition_rule_sets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "composition_rule_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("rule_set_id", sa.String(64), sa.ForeignKey("composition_rule_sets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("source_basis", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("created_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "composition_rules",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("rule_version_id", sa.String(64), sa.ForeignKey("composition_rule_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("input_pattern", sa.String(255), nullable=False),
        sa.Column("output_replacement", sa.String(255), nullable=False),
        sa.Column("applicability", sa.String(255), nullable=True),
        sa.Column("source_basis", sa.Text(), nullable=True),
        sa.Column("known_limitations", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
    )

    op.create_table(
        "decode_jobs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("position_id", sa.String(64), sa.ForeignKey("positions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
    )

    op.create_table(
        "decode_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("job_id", sa.String(64), sa.ForeignKey("decode_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matrix_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position_id", sa.String(64), sa.ForeignKey("positions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("bandha_version_id", sa.String(64), sa.ForeignKey("bandha_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("mapping_version_id", sa.String(64), sa.ForeignKey("mapping_versions.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("composition_rule_version_id", sa.String(64), sa.ForeignKey("composition_rule_versions.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("input_manifest_json", postgresql.JSONB(), nullable=False),
        sa.Column("traversal_json", postgresql.JSONB(), nullable=False),
        sa.Column("validation_json", postgresql.JSONB(), nullable=False),
        sa.Column("extraction_json", postgresql.JSONB(), nullable=False),
        sa.Column("substitution_json", postgresql.JSONB(), nullable=False),
        sa.Column("composition_json", postgresql.JSONB(), nullable=False),
        sa.Column("output_text", sa.Text(), nullable=True),
        sa.Column("output_status", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(64), nullable=False),
        sa.Column("input_integrity_hash", sa.String(64), nullable=False),
        sa.Column("integrity_hash", sa.String(64), nullable=False),
        sa.Column("metrics_json", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_decode_runs_matrix_bandha", "decode_runs", ["matrix_version_id", "bandha_version_id"])
    op.create_index("ix_decode_runs_integrity_hash", "decode_runs", ["integrity_hash"])


def downgrade() -> None:
    op.drop_table("decode_runs")
    op.drop_table("decode_jobs")
    op.drop_table("composition_rules")
    op.drop_table("composition_rule_versions")
    op.drop_table("composition_rule_sets")
    op.drop_table("mapping_entries")
    op.drop_table("mapping_versions")
    op.drop_table("mapping_sets")
    op.drop_table("bandha_versions")
    op.drop_table("bandhas")
    op.drop_table("positions")
