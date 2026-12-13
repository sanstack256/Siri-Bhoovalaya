"""Pydantic v2 contracts for Stage 2 Historical Knowledge Base & FalkorDB Graph APIs."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ReviewStatus = Literal[
    "DRAFT",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "NEEDS_REVISION",
    "SUPERSEDED",
]

SourceQuality = Literal["TIER_A", "TIER_B", "TIER_C", "TIER_D"]

SourceCategory = Literal[
    "PRIMARY_EVIDENCE",
    "SCHOLARLY_SECONDARY_EVIDENCE",
    "COMPARATIVE_LINGUISTIC_EVIDENCE",
    "UNVERIFIED_COMMENTARY",
    "AI_GENERATED_HYPOTHESIS",
]

MappingStatus = Literal[
    "UNRESOLVED",
    "OCR_PROPOSED",
    "HUMAN_REVIEWED",
    "APPROVED",
    "REJECTED",
    "SUPERSEDED",
]

NumericMappingType = Literal[
    "ONE_TO_ONE",
    "ONE_TO_MANY_ALTERNATIVE",
    "CONTEXT_DEPENDENT",
    "HISTORICAL_VARIANT",
    "CONFLICTING_INTERPRETATION",
    "UNRESOLVED",
]

DatingBasis = Literal[
    "COLOPHON",
    "PALAEOGRAPHY",
    "HISTORICAL_REFERENCE",
    "SCHOLARLY_EDITION",
    "MANUSCRIPT_CATALOGUE",
    "EPIGRAPHIC_EVIDENCE",
    "ARCHAEOLOGICAL_CONTEXT",
    "UNCERTAIN_ATTRIBUTION",
    "OTHER",
]

EvidenceRelType = Literal[
    "SUPPORTS",
    "CONTRADICTS",
    "QUALIFIES",
    "UNCERTAIN",
    "DERIVED_FROM",
]


class ReviewDecisionRequest(BaseModel):
    reviewer_status: ReviewStatus
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=1000)


class LanguageCreate(BaseModel):
    id: str | None = None
    canonical_name: str = Field(min_length=1, max_length=255)
    native_name: str | None = None
    alternate_names: list[str] = Field(default_factory=list)
    language_family_id: str | None = None
    language_branch_id: str | None = None
    language_type: str = "HISTORICAL"
    historical_stage: str | None = None
    geographic_scope: str | None = None
    earliest_attestation_min: int | None = None
    earliest_attestation_max: int | None = None
    latest_attestation_min: int | None = None
    latest_attestation_max: int | None = None
    literary_tradition: str | None = None
    phonological_inventory_json: dict | None = None
    morphological_features_json: dict | None = None
    grammatical_features_json: dict | None = None
    vocabulary_notes_json: dict | None = None
    description: str | None = None
    status: str = "RESEARCH_PENDING"
    source_ids: list[str] = Field(default_factory=list)


class LanguageUpdate(BaseModel):
    canonical_name: str | None = None
    native_name: str | None = None
    alternate_names: list[str] | None = None
    historical_stage: str | None = None
    geographic_scope: str | None = None
    earliest_attestation_min: int | None = None
    earliest_attestation_max: int | None = None
    latest_attestation_min: int | None = None
    latest_attestation_max: int | None = None
    literary_tradition: str | None = None
    phonological_inventory_json: dict | None = None
    morphological_features_json: dict | None = None
    grammatical_features_json: dict | None = None
    vocabulary_notes_json: dict | None = None
    description: str | None = None
    status: str | None = None
    source_ids: list[str] | None = None
    change_reason: str | None = None
    editor_id: str = "researcher"


class LanguageVarietyCreate(BaseModel):
    id: str | None = None
    parent_language_id: str
    canonical_name: str = Field(min_length=1, max_length=255)
    variety_type: str = "HISTORICAL_STAGE"
    historical_stage: str | None = None
    geographic_region: str | None = None
    temporal_range: dict | None = None
    linguistic_features: dict | None = None
    literary_tradition: str | None = None
    phonological_inventory_json: dict | None = None
    morphological_features_json: dict | None = None
    grammatical_features_json: dict | None = None
    vocabulary_notes_json: dict | None = None
    alternate_names: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class ScriptCreate(BaseModel):
    id: str | None = None
    canonical_name: str = Field(min_length=1, max_length=255)
    alternate_names: list[str] = Field(default_factory=list)
    script_family_id: str | None = None
    script_branch_id: str | None = None
    historical_type: str = "ABUGIDA"
    geographic_region: str | None = None
    period_start_min: int | None = None
    period_start_max: int | None = None
    period_end_min: int | None = None
    period_end_max: int | None = None
    writing_direction: str = "LTR"
    unicode_status: str = "PARTIAL_OR_UNENCODED"
    transliteration_systems: list[str] = Field(default_factory=list)
    palaeographic_description: str | None = None
    source_ids: list[str] = Field(default_factory=list)
    status: str = "RESEARCH_PENDING"


class ScriptCharacterCreate(BaseModel):
    id: str | None = None
    script_id: str
    canonical_character: str | None = None
    unicode_codepoint: str | None = None
    unicode_name: str | None = None
    transliteration: str | None = None
    phonetic_description: str | None = None
    character_category: str = "UNSPECIFIED"
    vowel_consonant_class: str | None = None
    palaeographic_features: dict | None = None
    historical_variants: list[str] = Field(default_factory=list)
    exemplar_references: list[str] = Field(default_factory=list)
    glyph_image_uri: str | None = None
    source_ids: list[str] = Field(default_factory=list)


class GlyphVariantCreate(BaseModel):
    id: str | None = None
    script_character_id: str
    historical_period_id: str | None = None
    region_id: str | None = None
    exemplar_id: str | None = None
    glyph_image_uri: str | None = None
    visual_features: dict | None = None
    shape_description: str | None = None
    ligature_structure: str | None = None
    variant_type: str = "HISTORICAL"
    dating_basis: DatingBasis = "UNCERTAIN_ATTRIBUTION"
    source_id: str | None = None


class PhoneticUnitCreate(BaseModel):
    id: str | None = None
    canonical_identifier: str = Field(min_length=1, max_length=128)
    ipa_or_description: str = Field(min_length=1, max_length=255)
    articulation_features: dict | None = None
    description: str | None = None
    source_ids: list[str] = Field(default_factory=list)


class MulaVarnaCreate(BaseModel):
    id: str | None = None
    canonical_identifier: str = Field(min_length=1, max_length=128)
    source_label: str = Field(min_length=1, max_length=255)
    description: str | None = None
    phonetic_features: dict | None = None
    alternative_interpretations: list[dict] = Field(default_factory=list)
    source_id: str | None = None


class PhoneticRealizationCreate(BaseModel):
    id: str | None = None
    mula_varna_id: str | None = None
    phonetic_unit_id: str
    language_variety_id: str | None = None
    script_character_id: str | None = None
    realization_type: str = "ATTESTED"
    contextual_conditions: str | None = None
    mapping_version: str = "v1"
    source_id: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class HistoricalPeriodCreate(BaseModel):
    id: str | None = None
    canonical_name: str = Field(min_length=1, max_length=255)
    start_year_min: int | None = None
    start_year_max: int | None = None
    end_year_min: int | None = None
    end_year_max: int | None = None
    chronology_system: str = "CE"
    geographic_scope: str | None = None
    description: str | None = None
    source_ids: list[str] = Field(default_factory=list)


class GeoRegionCreate(BaseModel):
    id: str | None = None
    canonical_name: str = Field(min_length=1, max_length=255)
    alternate_names: list[str] = Field(default_factory=list)
    parent_region_id: str | None = None
    geographic_type: str = "HISTORICAL_REGION"
    modern_comparator: str | None = None
    cultural_region: str | None = None
    linguistic_distribution: str | None = None
    provenance_location: str | None = None
    historical_description: str | None = None
    valid_from_min: int | None = None
    valid_from_max: int | None = None
    valid_to_min: int | None = None
    valid_to_max: int | None = None
    source_ids: list[str] = Field(default_factory=list)


class SourceCreate(BaseModel):
    id: str | None = None
    source_type: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=512)
    author: str | None = None
    editor: str | None = None
    publisher: str | None = None
    publication_year: int | None = None
    edition: str | None = None
    volume: str | None = None
    issue: str | None = None
    page_range: str | None = None
    doi: str | None = None
    isbn: str | None = None
    catalogue_identifier: str | None = None
    canonical_url: str | None = None
    archive_identifier: str | None = None
    licence: str = "UNSPECIFIED"
    copyright_status: str = "UNVERIFIED"
    source_quality: SourceQuality = "TIER_C"
    source_category: SourceCategory = "SCHOLARLY_SECONDARY_EVIDENCE"
    language: str | None = None
    extraction_provenance_json: dict | None = None
    is_derivative: bool = False
    derived_from_source_id: str | None = None


class HistoricalWitnessCreate(BaseModel):
    id: str | None = None
    title: str = Field(min_length=1, max_length=512)
    author_or_attribution: str | None = None
    editor: str | None = None
    edition: str | None = None
    composition_date_min: int | None = None
    composition_date_max: int | None = None
    manuscript_date_min: int | None = None
    manuscript_date_max: int | None = None
    edition_date_min: int | None = None
    edition_date_max: int | None = None
    inscription_date_min: int | None = None
    inscription_date_max: int | None = None
    publication_date_min: int | None = None
    publication_date_max: int | None = None
    digitization_date: str | None = None
    commentary_date_min: int | None = None
    commentary_date_max: int | None = None
    region_id: str | None = None
    period_id: str | None = None
    language_id: str | None = None
    language_variety_id: str | None = None
    script_id: str | None = None
    additional_language_ids: list[str] = Field(default_factory=list)
    additional_script_ids: list[str] = Field(default_factory=list)
    genre_id: str | None = None
    witness_type: str = "MANUSCRIPT"
    dating_basis: DatingBasis = "UNCERTAIN_ATTRIBUTION"
    page_or_folio: str | None = None
    source_id: str | None = None
    source_url: str | None = None
    catalogue_id: str | None = None
    licence: str = "UNSPECIFIED"
    reliability: str = "UNASSESSED"


class PassageCreate(BaseModel):
    id: str | None = None
    witness_id: str
    source_id: str | None = None
    parent_passage_id: str | None = None
    segment_type: str = "EXCERPT"
    page_or_folio_start: str | None = None
    page_or_folio_end: str | None = None
    original_text: str = Field(min_length=1)
    original_script: str | None = None
    script_id: str | None = None
    language_variety_id: str | None = None
    transliteration: str | None = None
    translation: str | None = None
    transcription_method: str = "MANUAL"
    extraction_confidence: float | None = None
    licence: str = "UNSPECIFIED"


class ClaimCreate(BaseModel):
    id: str | None = None
    subject_type: str
    subject_id: str
    predicate: str
    object_type: str | None = None
    object_id: str | None = None
    claim_text: str = Field(min_length=1)
    date_min: int | None = None
    date_max: int | None = None
    region_id: str | None = None
    source_id: str | None = None
    page_or_folio: str | None = None
    epistemic_category: Literal[
        "PRIMARY_SOURCE",
        "SECONDARY_SOURCE",
        "SCHOLARLY_INTERPRETATION",
        "MACHINE_EXTRACTED",
        "MACHINE_HYPOTHESIS",
        "HUMAN_APPROVED",
    ] = "SCHOLARLY_INTERPRETATION"
    reliability_assessment: str = "UNASSESSED"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class EvidenceCreate(BaseModel):
    id: str | None = None
    source_id: str
    passage_id: str | None = None
    relationship_type: EvidenceRelType = "SUPPORTS"
    page_or_folio: str | None = None
    notes: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class SeedImportCreate(BaseModel):
    source_name: str = "stage2_initial_catalogue"
    file_format: str = "json"
    payload: dict | None = None
    use_default_seed: bool = False
    created_by: str = "researcher"


class GraphemeCreate(BaseModel):
    id: str | None = None
    canonical_symbol: str = Field(min_length=1, max_length=64)
    script_id: str | None = None
    unicode_sequence: str | None = None
    grapheme_category: str = "AKSHARA"
    orthographic_notes: str | None = None
    source_ids: list[str] = Field(default_factory=list)


class Reference64DigitizeRequest(BaseModel):
    pdf_path: str | None = None
    pdf_page_index: int = Field(default=1, ge=1)
    render_dpi: int = Field(default=220, ge=120, le=350)
    reference_document_id: str | None = None
    artifact_id: str | None = None
    page_id: str | None = None
    force_reprocess: bool = False


class Reference64EntryReviewRequest(BaseModel):
    mapping_status: Literal["UNRESOLVED", "OCR_PROPOSED", "HUMAN_REVIEWED", "APPROVED", "REJECTED"]
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    human_transcription: str | None = None
    phonetic_interpretation: str | None = None
    alternative_interpretations: list[dict] | None = None
    script_id: str | None = None
    grapheme_id: str | None = None
    script_character_id: str | None = None
    phonetic_unit_id: str | None = None
    mula_varna_id: str | None = None
    source_evidence: dict | None = None
    review_notes: str | None = None


class NumericPhoneticMappingCreate(BaseModel):
    id: str | None = None
    numeric_value: int = Field(ge=1)
    reference_entry_id: str | None = None
    mula_varna_id: str | None = None
    phonetic_unit_id: str | None = None
    grapheme_id: str | None = None
    script_character_id: str | None = None
    glyph_variant_id: str | None = None
    language_variety_id: str | None = None
    transliteration: str | None = None
    orthographic_representation: str | None = None
    mapping_type: NumericMappingType = "ONE_TO_ONE"
    applicable_context: str | None = None
    source_id: str | None = None
    evidence_passage_id: str | None = None
    page_or_folio: str | None = None
    historical_period_id: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_methodology: str | None = None
    notes: str | None = None


class NumericPhoneticMappingSupersedeRequest(BaseModel):
    mula_varna_id: str | None = None
    phonetic_unit_id: str | None = None
    grapheme_id: str | None = None
    script_character_id: str | None = None
    glyph_variant_id: str | None = None
    language_variety_id: str | None = None
    transliteration: str | None = None
    orthographic_representation: str | None = None
    mapping_type: NumericMappingType | None = None
    applicable_context: str | None = None
    source_id: str | None = None
    evidence_passage_id: str | None = None
    page_or_folio: str | None = None
    historical_period_id: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_methodology: str | None = None
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    notes: str | None = None


class NumericPhoneticMappingReviewRequest(BaseModel):
    review_status: Literal["UNRESOLVED", "OCR_PROPOSED", "HUMAN_REVIEWED", "APPROVED", "REJECTED"]
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    reason: str | None = None


class GlyphCompareRequest(BaseModel):
    entity_a_type: Literal["reference_entry", "glyph_variant"]
    entity_a_id: str
    entity_b_type: Literal["reference_entry", "glyph_variant"]
    entity_b_id: str


class ChronologyEvaluateRequest(BaseModel):
    period_a_min: int | None = None
    period_a_max: int | None = None
    period_b_min: int | None = None
    period_b_max: int | None = None
    label_a: str = "Range A"
    label_b: str = "Range B"


class KnowledgeOverviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    languages: int
    language_varieties: int
    scripts: int
    script_characters: int
    glyph_variants: int
    graphemes: int = 0
    phonetic_units: int
    mula_varnas: int
    reference_64_entries: int = 0
    reference_64_approved: int = 0
    numeric_mappings: int = 0
    historical_periods: int
    regions: int
    historical_witnesses: int
    sources: int
    passages: int
    verified_claims: int
    pending_reviews: int
    contradictory_claims: int
    outbox_pending: int
    outbox_failed: int
    qdrant_status: dict
    timestamp: datetime
