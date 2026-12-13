"""Stage 4 agentic investigation state, checkpoints, model accounting, and persistent memory.

Revision ID: 0007_stage4_agentic_memory
Revises: 0006_stage3_keys_categories
Create Date: 2026-12-14 01:30:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0007_stage4_agentic_memory"
down_revision: Union[str, None] = "0006_stage3_keys_categories"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("research_workflows", sa.Column("position_id", sa.String(64), nullable=True))
    op.create_foreign_key(
        "fk_rw_position_id",
        "research_workflows",
        "positions",
        ["position_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_research_workflows_position_id", "research_workflows", ["position_id"])
    op.add_column(
        "research_workflows",
        sa.Column("current_step", sa.String(64), nullable=False, server_default="INITIALIZED"),
    )
    op.add_column("research_workflows", sa.Column("outcome", sa.String(32), nullable=True))
    op.create_index("ix_research_workflows_outcome", "research_workflows", ["outcome"])
    op.add_column(
        "research_workflows",
        sa.Column("shared_state_json", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "research_workflows",
        sa.Column("checkpoint_json", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "research_workflows",
        sa.Column("qualitative_confidence_json", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column("research_workflows", sa.Column("celery_task_id", sa.String(128), nullable=True))
    op.add_column("research_workflows", sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("research_workflows", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("agent_tasks", sa.Column("tokens_prompt", sa.Integer, nullable=False, server_default="0"))
    op.add_column("agent_tasks", sa.Column("tokens_completion", sa.Integer, nullable=False, server_default="0"))
    op.add_column("agent_tasks", sa.Column("estimated_cost_usd", sa.Float, nullable=True))
    op.add_column("agent_tasks", sa.Column("model_provider", sa.String(64), nullable=True))
    op.add_column("agent_tasks", sa.Column("model_name", sa.String(128), nullable=True))
    op.add_column(
        "agent_tasks",
        sa.Column("depends_on_json", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )

    op.create_table(
        "knowledge_memory_items",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("memory_type", sa.String(64), nullable=False),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="SET NULL"), nullable=True),
        sa.Column("hypothesis_id", sa.String(64), sa.ForeignKey("hypotheses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decision_id", sa.String(64), sa.ForeignKey("research_decisions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("matrix_version_id", sa.String(36), nullable=True),
        sa.Column("position_id", sa.String(64), nullable=True),
        sa.Column("bandha_version_id", sa.String(64), nullable=True),
        sa.Column("mapping_version_id", sa.String(64), nullable=True),
        sa.Column("verification_status", sa.String(32), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("details_json", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidation_reason", sa.Text, nullable=True),
        sa.Column("created_by", sa.String(128), nullable=False, server_default="intelligence_fabric"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_km_memory_type", "knowledge_memory_items", ["memory_type"])
    op.create_index("ix_km_workflow_id", "knowledge_memory_items", ["workflow_id"])
    op.create_index("ix_km_hypothesis_id", "knowledge_memory_items", ["hypothesis_id"])
    op.create_index("ix_km_matrix_version_id", "knowledge_memory_items", ["matrix_version_id"])
    op.create_index("ix_km_position_id", "knowledge_memory_items", ["position_id"])
    op.create_index("ix_km_bandha_version_id", "knowledge_memory_items", ["bandha_version_id"])
    op.create_index("ix_km_mapping_version_id", "knowledge_memory_items", ["mapping_version_id"])
    op.create_index("ix_km_verification_status", "knowledge_memory_items", ["verification_status"])
    op.create_index("ix_km_evidence_hash", "knowledge_memory_items", ["evidence_hash"])
    op.create_index("ix_km_invalidated_at", "knowledge_memory_items", ["invalidated_at"])


def downgrade() -> None:
    op.drop_table("knowledge_memory_items")
    op.drop_column("agent_tasks", "depends_on_json")
    op.drop_column("agent_tasks", "model_name")
    op.drop_column("agent_tasks", "model_provider")
    op.drop_column("agent_tasks", "estimated_cost_usd")
    op.drop_column("agent_tasks", "tokens_completion")
    op.drop_column("agent_tasks", "tokens_prompt")
    op.drop_column("research_workflows", "cancelled_at")
    op.drop_column("research_workflows", "paused_at")
    op.drop_column("research_workflows", "celery_task_id")
    op.drop_column("research_workflows", "qualitative_confidence_json")
    op.drop_column("research_workflows", "checkpoint_json")
    op.drop_column("research_workflows", "shared_state_json")
    op.drop_index("ix_research_workflows_outcome", table_name="research_workflows")
    op.drop_column("research_workflows", "outcome")
    op.drop_column("research_workflows", "current_step")
    op.drop_constraint("fk_rw_position_id", "research_workflows", type_="foreignkey")
    op.drop_index("ix_research_workflows_position_id", table_name="research_workflows")
    op.drop_column("research_workflows", "position_id")
