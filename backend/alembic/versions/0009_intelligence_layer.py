"""Intelligence Layer persistence schema: discoveries, verification history, and sync runs.

Revision ID: 0009_intelligence_layer
Revises: 0008_historical_graphrag
Create Date: 2026-12-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009_intelligence_layer"
down_revision = "0008_historical_graphrag"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intelligence_discoveries",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("discovery_type", sa.String(64), nullable=False),
        sa.Column("relationship_type", sa.String(64), nullable=False),
        sa.Column("source_node_id", sa.String(192), nullable=False),
        sa.Column("source_node_type", sa.String(64), nullable=False),
        sa.Column("target_node_id", sa.String(192), nullable=False),
        sa.Column("target_node_type", sa.String(64), nullable=False),
        sa.Column("puta_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("chakra_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("bandha_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("languages_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("dimensions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("composite_rank_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("weighting_profile", sa.String(64), nullable=False, server_default="default_balanced_v1"),
        sa.Column("matched_elements_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("evidence_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("discovery_method", sa.String(96), nullable=False),
        sa.Column("algorithm_version", sa.String(64), nullable=False),
        sa.Column("source_content_hash", sa.String(64), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="CANDIDATE"),
        sa.Column("verified_by", sa.String(128), nullable=True),
        sa.Column("verification_note", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_intel_disc_discovery_type", "intelligence_discoveries", ["discovery_type"])
    op.create_index("ix_intel_disc_relationship_type", "intelligence_discoveries", ["relationship_type"])
    op.create_index("ix_intel_disc_source_node", "intelligence_discoveries", ["source_node_id"])
    op.create_index("ix_intel_disc_target_node", "intelligence_discoveries", ["target_node_id"])
    op.create_index("ix_intel_disc_rank", "intelligence_discoveries", ["composite_rank_score"])
    op.create_index("ix_intel_disc_algo_ver", "intelligence_discoveries", ["algorithm_version"])
    op.create_index("ix_intel_disc_src_hash", "intelligence_discoveries", ["source_content_hash"])
    op.create_index("ix_intel_disc_ver_status", "intelligence_discoveries", ["verification_status"])
    op.create_index("ix_intel_disc_type_status", "intelligence_discoveries", ["discovery_type", "verification_status"])
    op.create_index(
        "ix_intel_disc_pair",
        "intelligence_discoveries",
        ["source_node_id", "target_node_id", "relationship_type"],
    )

    op.create_table(
        "intelligence_verification_history",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "discovery_id",
            sa.String(128),
            sa.ForeignKey("intelligence_discoveries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_status", sa.String(32), nullable=False),
        sa.Column("new_status", sa.String(32), nullable=False),
        sa.Column("reviewer_id", sa.String(128), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("evidence_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("algorithm_version", sa.String(64), nullable=False),
        sa.Column("source_content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_intel_ver_hist_disc", "intelligence_verification_history", ["discovery_id"])

    op.create_table(
        "intelligence_sync_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("corpus_fingerprint_sha256", sa.String(64), nullable=False),
        sa.Column("algorithm_version", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="COMPLETED"),
        sa.Column("nodes_synced", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("relationships_synced", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bandha_comparisons_count", sa.Integer(), nullable=False, default=0, server_default="0"),
        sa.Column("shloka_comparisons_count", sa.Integer(), nullable=False, default=0, server_default="0"),
        sa.Column("patterns_discovered_count", sa.Integer(), nullable=False, default=0, server_default="0"),
        sa.Column("elapsed_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_intel_sync_fp", "intelligence_sync_runs", ["corpus_fingerprint_sha256"])


def downgrade() -> None:
    op.drop_table("intelligence_sync_runs")
    op.drop_table("intelligence_verification_history")
    op.drop_table("intelligence_discoveries")
