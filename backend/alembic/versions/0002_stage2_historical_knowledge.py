"""Stage 2 Historical Knowledge Base schema migration.

Revision ID: 0002_stage2_knowledge
Revises: 0001_stage1_initial
Create Date: 2026-12-13 02:05:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_stage2_knowledge"
down_revision: Union[str, None] = "0001_stage1_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "language_families",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("alternate_names", postgresql.JSONB(), nullable=False),
        sa.Column("parent_family_id", sa.String(64), sa.ForeignKey("language_families.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_language_families_canonical_name", "language_families", ["canonical_name"])

    op.create_table(
        "languages",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("native_name", sa.String(255), nullable=True),
        sa.Column("alternate_names", postgresql.JSONB(), nullable=False),
        sa.Column("language_family_id", sa.String(64), sa.ForeignKey("language_families.id", ondelete="SET NULL"), nullable=True),
        sa.Column("language_branch_id", sa.String(64), nullable=True),
        sa.Column("language_type", sa.String(64), nullable=False, server_default="HISTORICAL"),
        sa.Column("historical_stage", sa.String(128), nullable=True),
        sa.Column("geographic_scope", sa.String(255), nullable=True),
        sa.Column("earliest_attestation_min", sa.Integer(), nullable=True),
        sa.Column("earliest_attestation_max", sa.Integer(), nullable=True),
        sa.Column("latest_attestation_min", sa.Integer(), nullable=True),
        sa.Column("latest_attestation_max", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="RESEARCH_PENDING"),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_languages_canonical_name", "languages", ["canonical_name"])
    op.create_index("ix_languages_family_id", "languages", ["language_family_id"])
    op.create_index("ix_languages_reviewer_status", "languages", ["reviewer_status"])

    op.create_table(
        "language_varieties",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("parent_language_id", sa.String(64), sa.ForeignKey("languages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("variety_type", sa.String(64), nullable=False, server_default="HISTORICAL_STAGE"),
        sa.Column("historical_stage", sa.String(128), nullable=True),
        sa.Column("geographic_region", sa.String(255), nullable=True),
        sa.Column("temporal_range", postgresql.JSONB(), nullable=True),
        sa.Column("linguistic_features", postgresql.JSONB(), nullable=True),
        sa.Column("alternate_names", postgresql.JSONB(), nullable=False),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_language_varieties_parent", "language_varieties", ["parent_language_id"])

    op.create_table(
        "script_families",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("alternate_names", postgresql.JSONB(), nullable=False),
        sa.Column("parent_family_id", sa.String(64), sa.ForeignKey("script_families.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "scripts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("alternate_names", postgresql.JSONB(), nullable=False),
        sa.Column("script_family_id", sa.String(64), sa.ForeignKey("script_families.id", ondelete="SET NULL"), nullable=True),
        sa.Column("script_branch_id", sa.String(64), nullable=True),
        sa.Column("historical_type", sa.String(64), nullable=False, server_default="ABUGIDA"),
        sa.Column("geographic_region", sa.String(255), nullable=True),
        sa.Column("period_start_min", sa.Integer(), nullable=True),
        sa.Column("period_start_max", sa.Integer(), nullable=True),
        sa.Column("period_end_min", sa.Integer(), nullable=True),
        sa.Column("period_end_max", sa.Integer(), nullable=True),
        sa.Column("writing_direction", sa.String(32), nullable=False, server_default="LTR"),
        sa.Column("unicode_status", sa.String(64), nullable=False, server_default="PARTIAL_OR_UNENCODED"),
        sa.Column("transliteration_systems", postgresql.JSONB(), nullable=False),
        sa.Column("palaeographic_description", sa.Text(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="RESEARCH_PENDING"),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_scripts_canonical_name", "scripts", ["canonical_name"])
    op.create_index("ix_scripts_reviewer_status", "scripts", ["reviewer_status"])

    op.create_table(
        "script_characters",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("script_id", sa.String(64), sa.ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_character", sa.String(64), nullable=True),
        sa.Column("unicode_codepoint", sa.String(32), nullable=True),
        sa.Column("unicode_name", sa.String(255), nullable=True),
        sa.Column("transliteration", sa.String(128), nullable=True),
        sa.Column("phonetic_description", sa.Text(), nullable=True),
        sa.Column("character_category", sa.String(64), nullable=False, server_default="UNSPECIFIED"),
        sa.Column("vowel_consonant_class", sa.String(64), nullable=True),
        sa.Column("palaeographic_features", postgresql.JSONB(), nullable=True),
        sa.Column("historical_variants", postgresql.JSONB(), nullable=False),
        sa.Column("exemplar_references", postgresql.JSONB(), nullable=False),
        sa.Column("glyph_image_uri", sa.String(1024), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_script_characters_script_id", "script_characters", ["script_id"])

    op.create_table(
        "historical_periods",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("start_year_min", sa.Integer(), nullable=True),
        sa.Column("start_year_max", sa.Integer(), nullable=True),
        sa.Column("end_year_min", sa.Integer(), nullable=True),
        sa.Column("end_year_max", sa.Integer(), nullable=True),
        sa.Column("chronology_system", sa.String(64), nullable=False, server_default="CE"),
        sa.Column("geographic_scope", sa.String(255), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "historical_regions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(255), nullable=False),
        sa.Column("alternate_names", postgresql.JSONB(), nullable=False),
        sa.Column("parent_region_id", sa.String(64), sa.ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("geographic_type", sa.String(64), nullable=False, server_default="HISTORICAL_REGION"),
        sa.Column("modern_comparator", sa.String(255), nullable=True),
        sa.Column("historical_description", sa.Text(), nullable=True),
        sa.Column("valid_from_min", sa.Integer(), nullable=True),
        sa.Column("valid_from_max", sa.Integer(), nullable=True),
        sa.Column("valid_to_min", sa.Integer(), nullable=True),
        sa.Column("valid_to_max", sa.Integer(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "genres",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_name", sa.String(128), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "historical_sources",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("source_type", sa.String(64), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("author", sa.String(255), nullable=True),
        sa.Column("editor", sa.String(255), nullable=True),
        sa.Column("publisher", sa.String(255), nullable=True),
        sa.Column("publication_year", sa.Integer(), nullable=True),
        sa.Column("edition", sa.String(128), nullable=True),
        sa.Column("volume", sa.String(64), nullable=True),
        sa.Column("issue", sa.String(64), nullable=True),
        sa.Column("page_range", sa.String(64), nullable=True),
        sa.Column("doi", sa.String(128), nullable=True),
        sa.Column("isbn", sa.String(64), nullable=True),
        sa.Column("catalogue_identifier", sa.String(255), nullable=True),
        sa.Column("canonical_url", sa.String(1024), nullable=True),
        sa.Column("archive_identifier", sa.String(255), nullable=True),
        sa.Column("licence", sa.String(128), nullable=False, server_default="UNSPECIFIED"),
        sa.Column("copyright_status", sa.String(64), nullable=False, server_default="UNVERIFIED"),
        sa.Column("source_quality", sa.String(32), nullable=False, server_default="TIER_C"),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("is_derivative", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("derived_from_source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_historical_sources_title", "historical_sources", ["title"])
    op.create_index("ix_historical_sources_doi", "historical_sources", ["doi"])

    op.create_table(
        "glyph_variants",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("script_character_id", sa.String(64), sa.ForeignKey("script_characters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("historical_period_id", sa.String(64), sa.ForeignKey("historical_periods.id", ondelete="SET NULL"), nullable=True),
        sa.Column("region_id", sa.String(64), sa.ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("exemplar_id", sa.String(128), nullable=True),
        sa.Column("glyph_image_uri", sa.String(1024), nullable=True),
        sa.Column("visual_features", postgresql.JSONB(), nullable=True),
        sa.Column("shape_description", sa.Text(), nullable=True),
        sa.Column("ligature_structure", sa.String(255), nullable=True),
        sa.Column("variant_type", sa.String(64), nullable=False, server_default="HISTORICAL"),
        sa.Column("dating_basis", sa.String(64), nullable=False, server_default="UNCERTAIN_ATTRIBUTION"),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_glyph_variants_char", "glyph_variants", ["script_character_id"])

    op.create_table(
        "phonemes",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("language_variety_id", sa.String(64), sa.ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ipa_symbol", sa.String(64), nullable=False),
        sa.Column("canonical_label", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("features_json", postgresql.JSONB(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "phonetic_units",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_identifier", sa.String(128), nullable=False, unique=True),
        sa.Column("ipa_or_description", sa.String(255), nullable=False),
        sa.Column("articulation_features", postgresql.JSONB(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "mula_varnas",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_identifier", sa.String(128), nullable=False, unique=True),
        sa.Column("source_label", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("phonetic_features", postgresql.JSONB(), nullable=True),
        sa.Column("alternative_interpretations", postgresql.JSONB(), nullable=False),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "phonetic_realizations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("mula_varna_id", sa.String(64), sa.ForeignKey("mula_varnas.id", ondelete="CASCADE"), nullable=True),
        sa.Column("phonetic_unit_id", sa.String(64), sa.ForeignKey("phonetic_units.id", ondelete="CASCADE"), nullable=False),
        sa.Column("language_variety_id", sa.String(64), sa.ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("script_character_id", sa.String(64), sa.ForeignKey("script_characters.id", ondelete="SET NULL"), nullable=True),
        sa.Column("realization_type", sa.String(64), nullable=False, server_default="ATTESTED"),
        sa.Column("contextual_conditions", sa.Text(), nullable=True),
        sa.Column("mapping_version", sa.String(64), nullable=False, server_default="v1"),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "historical_witnesses",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("author_or_attribution", sa.String(255), nullable=True),
        sa.Column("editor", sa.String(255), nullable=True),
        sa.Column("edition", sa.String(255), nullable=True),
        sa.Column("composition_date_min", sa.Integer(), nullable=True),
        sa.Column("composition_date_max", sa.Integer(), nullable=True),
        sa.Column("manuscript_date_min", sa.Integer(), nullable=True),
        sa.Column("manuscript_date_max", sa.Integer(), nullable=True),
        sa.Column("edition_date_min", sa.Integer(), nullable=True),
        sa.Column("edition_date_max", sa.Integer(), nullable=True),
        sa.Column("region_id", sa.String(64), sa.ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("period_id", sa.String(64), sa.ForeignKey("historical_periods.id", ondelete="SET NULL"), nullable=True),
        sa.Column("language_id", sa.String(64), sa.ForeignKey("languages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("language_variety_id", sa.String(64), sa.ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("script_id", sa.String(64), sa.ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("additional_language_ids", postgresql.JSONB(), nullable=False),
        sa.Column("additional_script_ids", postgresql.JSONB(), nullable=False),
        sa.Column("genre_id", sa.String(64), sa.ForeignKey("genres.id", ondelete="SET NULL"), nullable=True),
        sa.Column("witness_type", sa.String(64), nullable=False, server_default="MANUSCRIPT"),
        sa.Column("dating_basis", sa.String(64), nullable=False, server_default="UNCERTAIN_ATTRIBUTION"),
        sa.Column("page_or_folio", sa.String(128), nullable=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_url", sa.String(1024), nullable=True),
        sa.Column("catalogue_id", sa.String(255), nullable=True),
        sa.Column("licence", sa.String(128), nullable=False, server_default="UNSPECIFIED"),
        sa.Column("reliability", sa.String(32), nullable=False, server_default="UNASSESSED"),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_historical_witnesses_title", "historical_witnesses", ["title"])
    op.create_index("ix_historical_witnesses_lang", "historical_witnesses", ["language_id"])
    op.create_index("ix_historical_witnesses_script", "historical_witnesses", ["script_id"])

    op.create_table(
        "passages",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("witness_id", sa.String(64), sa.ForeignKey("historical_witnesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("parent_passage_id", sa.String(64), sa.ForeignKey("passages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("segment_type", sa.String(64), nullable=False, server_default="EXCERPT"),
        sa.Column("page_or_folio_start", sa.String(64), nullable=True),
        sa.Column("page_or_folio_end", sa.String(64), nullable=True),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("original_script", sa.String(128), nullable=True),
        sa.Column("script_id", sa.String(64), sa.ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("language_variety_id", sa.String(64), sa.ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("transliteration", sa.Text(), nullable=True),
        sa.Column("translation", sa.Text(), nullable=True),
        sa.Column("transcription_method", sa.String(64), nullable=False, server_default="MANUAL"),
        sa.Column("normalization_version", sa.String(64), nullable=True),
        sa.Column("normalized_text", sa.Text(), nullable=True),
        sa.Column("normalization_rules_json", postgresql.JSONB(), nullable=True),
        sa.Column("extraction_confidence", sa.Float(), nullable=True),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("licence", sa.String(128), nullable=False, server_default="UNSPECIFIED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_passages_witness_id", "passages", ["witness_id"])

    op.create_table(
        "historical_claims",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("subject_type", sa.String(64), nullable=False),
        sa.Column("subject_id", sa.String(64), nullable=False),
        sa.Column("predicate", sa.String(128), nullable=False),
        sa.Column("object_type", sa.String(64), nullable=True),
        sa.Column("object_id", sa.String(64), nullable=True),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("date_min", sa.Integer(), nullable=True),
        sa.Column("date_max", sa.Integer(), nullable=True),
        sa.Column("region_id", sa.String(64), sa.ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("page_or_folio", sa.String(128), nullable=True),
        sa.Column("epistemic_category", sa.String(64), nullable=False, server_default="SCHOLARLY_INTERPRETATION"),
        sa.Column("reliability_assessment", sa.String(64), nullable=False, server_default="UNASSESSED"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_claims_subject_predicate", "historical_claims", ["subject_type", "subject_id", "predicate"])

    op.create_table(
        "evidence_relationships",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("claim_id", sa.String(64), sa.ForeignKey("historical_claims.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("passage_id", sa.String(64), sa.ForeignKey("passages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("relationship_type", sa.String(32), nullable=False),
        sa.Column("page_or_folio", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evidence_relationships_claim", "evidence_relationships", ["claim_id"])
    op.create_index("ix_evidence_relationships_type", "evidence_relationships", ["relationship_type"])

    op.create_table(
        "knowledge_record_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("previous_snapshot_json", postgresql.JSONB(), nullable=True),
        sa.Column("new_snapshot_json", postgresql.JSONB(), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("editor_id", sa.String(128), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_krv_entity", "knowledge_record_versions", ["entity_type", "entity_id"])

    op.create_table(
        "seed_import_batches",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("source_name", sa.String(255), nullable=False),
        sa.Column("file_format", sa.String(32), nullable=False, server_default="json"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False),
        sa.Column("validation_report_json", postgresql.JSONB(), nullable=True),
        sa.Column("import_report_json", postgresql.JSONB(), nullable=True),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("approved_by", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("seed_import_batches")
    op.drop_table("knowledge_record_versions")
    op.drop_table("evidence_relationships")
    op.drop_table("historical_claims")
    op.drop_table("passages")
    op.drop_table("historical_witnesses")
    op.drop_table("phonetic_realizations")
    op.drop_table("mula_varnas")
    op.drop_table("phonetic_units")
    op.drop_table("phonemes")
    op.drop_table("glyph_variants")
    op.drop_table("historical_sources")
    op.drop_table("genres")
    op.drop_table("historical_regions")
    op.drop_table("historical_periods")
    op.drop_table("script_characters")
    op.drop_table("scripts")
    op.drop_table("script_families")
    op.drop_table("language_varieties")
    op.drop_table("languages")
    op.drop_table("language_families")
