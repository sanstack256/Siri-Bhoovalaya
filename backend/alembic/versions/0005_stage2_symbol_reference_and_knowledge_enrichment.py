"""Stage 2 Knowledge Enrichment: 1–64 Symbol Reference Table & Entries, Graphemes,
Versioned Numeric-Phonetic Mappings, Rich Language/Chronology/Geography Fields, and 5-Tier Source Categories.

Revision ID: 0005_stage2_symbol_ref
Revises: 0004_stage4_pdf_poem_agents
Create Date: 2026-12-14 00:25:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_stage2_symbol_ref"
down_revision: Union[str, None] = "0004_stage4_pdf_poem_agents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Non-destructive enrichments on existing Stage 2 tables
    op.add_column("languages", sa.Column("literary_tradition", sa.String(255), nullable=True))
    op.add_column("languages", sa.Column("phonological_inventory_json", postgresql.JSONB(), nullable=True))
    op.add_column("languages", sa.Column("morphological_features_json", postgresql.JSONB(), nullable=True))
    op.add_column("languages", sa.Column("grammatical_features_json", postgresql.JSONB(), nullable=True))
    op.add_column("languages", sa.Column("vocabulary_notes_json", postgresql.JSONB(), nullable=True))

    op.add_column("language_varieties", sa.Column("literary_tradition", sa.String(255), nullable=True))
    op.add_column("language_varieties", sa.Column("phonological_inventory_json", postgresql.JSONB(), nullable=True))
    op.add_column("language_varieties", sa.Column("morphological_features_json", postgresql.JSONB(), nullable=True))
    op.add_column("language_varieties", sa.Column("grammatical_features_json", postgresql.JSONB(), nullable=True))
    op.add_column("language_varieties", sa.Column("vocabulary_notes_json", postgresql.JSONB(), nullable=True))

    op.add_column("historical_regions", sa.Column("cultural_region", sa.String(255), nullable=True))
    op.add_column("historical_regions", sa.Column("linguistic_distribution", sa.String(255), nullable=True))
    op.add_column("historical_regions", sa.Column("provenance_location", sa.String(255), nullable=True))

    op.add_column(
        "historical_sources",
        sa.Column(
            "source_category",
            sa.String(64),
            nullable=False,
            server_default="SCHOLARLY_SECONDARY_EVIDENCE",
        ),
    )
    op.add_column("historical_sources", sa.Column("language", sa.String(128), nullable=True))
    op.add_column("historical_sources", sa.Column("extraction_provenance_json", postgresql.JSONB(), nullable=True))
    op.create_index("ix_historical_sources_source_category", "historical_sources", ["source_category"])

    op.add_column("historical_witnesses", sa.Column("inscription_date_min", sa.Integer(), nullable=True))
    op.add_column("historical_witnesses", sa.Column("inscription_date_max", sa.Integer(), nullable=True))
    op.add_column("historical_witnesses", sa.Column("publication_date_min", sa.Integer(), nullable=True))
    op.add_column("historical_witnesses", sa.Column("publication_date_max", sa.Integer(), nullable=True))
    op.add_column("historical_witnesses", sa.Column("digitization_date", sa.String(32), nullable=True))
    op.add_column("historical_witnesses", sa.Column("commentary_date_min", sa.Integer(), nullable=True))
    op.add_column("historical_witnesses", sa.Column("commentary_date_max", sa.Integer(), nullable=True))

    # 2. Graphemes table (Concept D in 9-concept phonetic/symbolic model)
    op.create_table(
        "graphemes",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_symbol", sa.String(64), nullable=False),
        sa.Column("script_id", sa.String(64), sa.ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("unicode_sequence", sa.String(128), nullable=True),
        sa.Column("grapheme_category", sa.String(64), nullable=False, server_default="AKSHARA"),
        sa.Column("orthographic_notes", sa.Text(), nullable=True),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_graphemes_canonical_symbol", "graphemes", ["canonical_symbol"])
    op.create_index("ix_graphemes_script_id", "graphemes", ["script_id"])
    op.create_index("ix_graphemes_reviewer_status", "graphemes", ["reviewer_status"])

    # 3. SymbolReferenceTables (1–64 numbered reference artifact metadata)
    op.create_table(
        "symbol_reference_tables",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("reference_document_id", sa.String(64), nullable=True),
        sa.Column("artifact_id", sa.String(64), nullable=True),
        sa.Column("page_id", sa.String(64), nullable=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("printed_page_number", sa.String(32), nullable=True),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("expected_entries", sa.Integer(), nullable=False, server_default="64"),
        sa.Column("extracted_entries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extraction_method", sa.String(128), nullable=False, server_default="stage1_spatial_1_64"),
        sa.Column("transform_matrix_3x3_json", postgresql.JSONB(), nullable=True),
        sa.Column("page_image_uri", sa.String(1024), nullable=True),
        sa.Column("overlay_image_uri", sa.String(1024), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="EXTRACTED_PENDING_REVIEW"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_symref_tables_sha256", "symbol_reference_tables", ["source_sha256"])
    op.create_index("ix_symref_tables_status", "symbol_reference_tables", ["status"])

    # 4. SymbolReferenceEntries (64 positions with crops, OCR candidates, versioned review & supersession)
    op.create_table(
        "symbol_reference_entries",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("table_id", sa.String(64), sa.ForeignKey("symbol_reference_tables.id", ondelete="CASCADE"), nullable=False),
        sa.Column("numeric_value", sa.Integer(), nullable=False),
        sa.Column("source_document_id", sa.String(64), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("printed_page_number", sa.String(32), nullable=True),
        sa.Column("number_bbox_json", postgresql.JSONB(), nullable=True),
        sa.Column("glyph_bbox_json", postgresql.JSONB(), nullable=True),
        sa.Column("pair_bbox_json", postgresql.JSONB(), nullable=True),
        sa.Column("original_coords_json", postgresql.JSONB(), nullable=True),
        sa.Column("glyph_crop_uri", sa.String(1024), nullable=True),
        sa.Column("enhanced_crop_uri", sa.String(1024), nullable=True),
        sa.Column("pair_crop_uri", sa.String(1024), nullable=True),
        sa.Column("ocr_candidates_json", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("raw_ocr", sa.String(128), nullable=True),
        sa.Column("ocr_number_reading", sa.String(32), nullable=True),
        sa.Column("ocr_confidence", sa.Float(), nullable=True),
        sa.Column("ocr_engine", sa.String(128), nullable=True),
        sa.Column("ocr_model_version", sa.String(64), nullable=True),
        sa.Column("uncertainty_explanation", sa.Text(), nullable=True),
        sa.Column("human_transcription", sa.String(128), nullable=True),
        sa.Column("phonetic_interpretation", sa.String(255), nullable=True),
        sa.Column("alternative_interpretations_json", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("script_id", sa.String(64), sa.ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("grapheme_id", sa.String(64), sa.ForeignKey("graphemes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("script_character_id", sa.String(64), sa.ForeignKey("script_characters.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phonetic_unit_id", sa.String(64), sa.ForeignKey("phonetic_units.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mula_varna_id", sa.String(64), sa.ForeignKey("mula_varnas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mapping_status", sa.String(32), nullable=False, server_default="UNRESOLVED"),
        sa.Column("source_evidence_json", postgresql.JSONB(), nullable=True),
        sa.Column("visual_descriptor_json", postgresql.JSONB(), nullable=True),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("superseded_by_id", sa.String(64), sa.ForeignKey("symbol_reference_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_symref_entries_table_id", "symbol_reference_entries", ["table_id"])
    op.create_index("ix_symref_entries_numeric_value", "symbol_reference_entries", ["numeric_value"])
    op.create_index("ix_symref_entries_mapping_status", "symbol_reference_entries", ["mapping_status"])
    op.create_index("ix_symref_table_num_current", "symbol_reference_entries", ["table_id", "numeric_value", "is_current"])

    # 5. NumericPhoneticMappings (9-layer versioned mapping with alternatives, conflicts & supersession)
    op.create_table(
        "numeric_phonetic_mappings",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("numeric_value", sa.Integer(), nullable=False),
        sa.Column("reference_entry_id", sa.String(64), sa.ForeignKey("symbol_reference_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mula_varna_id", sa.String(64), sa.ForeignKey("mula_varnas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phonetic_unit_id", sa.String(64), sa.ForeignKey("phonetic_units.id", ondelete="SET NULL"), nullable=True),
        sa.Column("grapheme_id", sa.String(64), sa.ForeignKey("graphemes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("script_character_id", sa.String(64), sa.ForeignKey("script_characters.id", ondelete="SET NULL"), nullable=True),
        sa.Column("glyph_variant_id", sa.String(64), sa.ForeignKey("glyph_variants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("language_variety_id", sa.String(64), sa.ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True),
        sa.Column("transliteration", sa.String(128), nullable=True),
        sa.Column("orthographic_representation", sa.String(128), nullable=True),
        sa.Column("mapping_type", sa.String(48), nullable=False, server_default="ONE_TO_ONE"),
        sa.Column("applicable_context", sa.Text(), nullable=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("evidence_passage_id", sa.String(64), sa.ForeignKey("passages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("page_or_folio", sa.String(128), nullable=True),
        sa.Column("historical_period_id", sa.String(64), sa.ForeignKey("historical_periods.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("confidence_methodology", sa.String(255), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="UNRESOLVED"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_mapping_id", sa.String(64), sa.ForeignKey("numeric_phonetic_mappings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_num_phon_map_numeric_value", "numeric_phonetic_mappings", ["numeric_value"])
    op.create_index("ix_num_phon_map_review_status", "numeric_phonetic_mappings", ["review_status"])
    op.create_index("ix_num_phon_map_mapping_type", "numeric_phonetic_mappings", ["mapping_type"])
    op.create_index("ix_num_phon_map_source_id", "numeric_phonetic_mappings", ["source_id"])


def downgrade() -> None:
    op.drop_table("numeric_phonetic_mappings")
    op.drop_table("symbol_reference_entries")
    op.drop_table("symbol_reference_tables")
    op.drop_table("graphemes")

    op.drop_column("historical_witnesses", "commentary_date_max")
    op.drop_column("historical_witnesses", "commentary_date_min")
    op.drop_column("historical_witnesses", "digitization_date")
    op.drop_column("historical_witnesses", "publication_date_max")
    op.drop_column("historical_witnesses", "publication_date_min")
    op.drop_column("historical_witnesses", "inscription_date_max")
    op.drop_column("historical_witnesses", "inscription_date_min")

    op.drop_index("ix_historical_sources_source_category", table_name="historical_sources")
    op.drop_column("historical_sources", "extraction_provenance_json")
    op.drop_column("historical_sources", "language")
    op.drop_column("historical_sources", "source_category")

    op.drop_column("historical_regions", "provenance_location")
    op.drop_column("historical_regions", "linguistic_distribution")
    op.drop_column("historical_regions", "cultural_region")

    op.drop_column("language_varieties", "vocabulary_notes_json")
    op.drop_column("language_varieties", "grammatical_features_json")
    op.drop_column("language_varieties", "morphological_features_json")
    op.drop_column("language_varieties", "phonological_inventory_json")
    op.drop_column("language_varieties", "literary_tradition")

    op.drop_column("languages", "vocabulary_notes_json")
    op.drop_column("languages", "grammatical_features_json")
    op.drop_column("languages", "morphological_features_json")
    op.drop_column("languages", "phonological_inventory_json")
    op.drop_column("languages", "literary_tradition")
