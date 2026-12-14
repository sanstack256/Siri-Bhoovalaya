"""Custom Historical Linguistic Ontology built on the official FalkorDB GraphRAG SDK.

Defines Source, Linguistic, Historical, and Siri Bhoovalaya entities and typed directional
relationships using `graphrag_sdk.Ontology`, `Entity`, `Relation`, and `Attribute`.
"""

from __future__ import annotations

from graphrag_sdk import Attribute, Entity, Ontology, Relation

HISTORICAL_ONTOLOGY_VERSION = "historical-ontology-v1.0"


def build_historical_ontology() -> Ontology:
    """Return the versioned Historical Linguistic Ontology for `siri_bhoovalaya_historical_rag`."""
    entities = [
        # ── SOURCE ENTITIES ──────────────────────────────────────
        Entity(
            label="HistoricalSource",
            description="Authoritative historical dictionary, grammar, inscription catalogue, or textual source.",
            properties=[
                Attribute(name="id", type="STRING", description="Stable PostgreSQL source ID"),
                Attribute(name="title", type="STRING", description="Canonical title"),
                Attribute(name="author", type="STRING", description="Author or compiler"),
                Attribute(name="editor", type="STRING", description="Critical editor"),
                Attribute(name="publication_year", type="INTEGER", description="Publication year of edition"),
                Attribute(name="historical_period", type="STRING", description="Historical period covered by source"),
                Attribute(name="source_category", type="STRING", description="Primary/dictionary/grammar/edition tier"),
                Attribute(name="source_quality", type="STRING", description="TIER_A / TIER_B / TIER_C"),
                Attribute(name="licence", type="STRING", description="Copyright / public domain status"),
            ],
        ),
        Entity(
            label="Document",
            description="Ingested document record tracked with SHA-256 checksum and version.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="title", type="STRING"),
                Attribute(name="sha256", type="STRING"),
                Attribute(name="ingestion_version", type="INTEGER"),
                Attribute(name="language", type="STRING"),
            ],
        ),
        Entity(
            label="Edition",
            description="Published or critical edition of a historical text.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="edition_name", type="STRING"),
                Attribute(name="publisher", type="STRING"),
                Attribute(name="publication_year", type="INTEGER"),
            ],
        ),
        Entity(
            label="TextualWitness",
            description="Manuscript, epigraphic witness, or primary textual witness.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="title", type="STRING"),
                Attribute(name="witness_type", type="STRING"),
                Attribute(name="historical_period", type="STRING"),
            ],
        ),
        Entity(
            label="Passage",
            description="Source-aware textual passage or dictionary/grammar chunk with provenance and vector embedding.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="document_id", type="STRING"),
                Attribute(name="source_id", type="STRING"),
                Attribute(name="chunk_type", type="STRING"),
                Attribute(name="language", type="STRING"),
                Attribute(name="headword", type="STRING"),
                Attribute(name="transliteration", type="STRING"),
                Attribute(name="original_text", type="STRING"),
                Attribute(name="normalized_text", type="STRING"),
                Attribute(name="meaning_summary", type="STRING"),
                Attribute(name="page_or_folio", type="STRING"),
                Attribute(name="evidence_category", type="STRING"),
                Attribute(name="checksum", type="STRING"),
            ],
        ),
        Entity(
            label="DictionaryEntry",
            description="Structured historical dictionary entry preserving headword, grammar, and meanings.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="headword", type="STRING"),
                Attribute(name="transliteration", type="STRING"),
                Attribute(name="page_or_folio", type="STRING"),
            ],
        ),
        Entity(
            label="GrammarReference",
            description="Historical grammatical rule or morphological reference (e.g., Sabdamanidarpana, Ashtadhyayi).",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="rule_name", type="STRING"),
                Attribute(name="language", type="STRING"),
                Attribute(name="page_or_folio", type="STRING"),
            ],
        ),
        Entity(
            label="Inscription",
            description="Epigraphic witness with original transcription, dating, and provenance.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="catalogue_id", type="STRING"),
                Attribute(name="region", type="STRING"),
                Attribute(name="historical_period", type="STRING"),
            ],
        ),
        # ── LINGUISTIC ENTITIES ──────────────────────────────────
        Entity(
            label="Language",
            description="Distinct historical language (Old Kannada, Sanskrit, Ardhamagadhi, Shauraseni, Maharashtri, Apabhramsa).",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="name", type="STRING"),
                Attribute(name="historical_stage", type="STRING"),
            ],
        ),
        Entity(
            label="LanguageFamily",
            description="Linguistic family (Dravidian, Indo-Aryan).",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="name", type="STRING")],
        ),
        Entity(
            label="LanguageVariety",
            description="Regional, literary, or chronological variety of a language.",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="name", type="STRING")],
        ),
        Entity(
            label="LexicalEntry",
            description="Attested historical lexical entry linked to lemma, root, language, grammar, and meanings.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="headword", type="STRING"),
                Attribute(name="normalized_headword", type="STRING"),
                Attribute(name="lemma", type="STRING"),
                Attribute(name="transliteration", type="STRING"),
                Attribute(name="phonetic_representation", type="STRING"),
                Attribute(name="language", type="STRING"),
                Attribute(name="historical_stage", type="STRING"),
                Attribute(name="part_of_speech", type="STRING"),
                Attribute(name="morphological_form", type="STRING"),
                Attribute(name="historical_period", type="STRING"),
                Attribute(name="evidence_category", type="STRING"),
                Attribute(name="page_or_folio", type="STRING"),
                Attribute(name="source_id", type="STRING"),
                Attribute(name="document_id", type="STRING"),
                Attribute(name="review_status", type="STRING"),
            ],
        ),
        Entity(
            label="Lemma",
            description="Canonical dictionary citation form of a lexical item.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="name", type="STRING"),
                Attribute(name="transliteration", type="STRING"),
                Attribute(name="language", type="STRING"),
            ],
        ),
        Entity(
            label="WordForm",
            description="Inflected, declined, conjugated, or orthographic surface form.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="surface_form", type="STRING"),
                Attribute(name="transliteration", type="STRING"),
            ],
        ),
        Entity(
            label="RootWord",
            description="Etymological dhatu / root word (Sanskrit, Prakrit, or Proto-Dravidian/Old Kannada).",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="name", type="STRING"),
                Attribute(name="language", type="STRING"),
            ],
        ),
        Entity(
            label="PhoneticUnit",
            description="Phonetic / phonological unit distinct from script glyphs.",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="symbol", type="STRING")],
        ),
        Entity(
            label="Script",
            description="Historical writing script (Kannada, Early Kannada, Grantha, Nagari, Brahmi).",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="name", type="STRING")],
        ),
        Entity(
            label="GrammaticalFeature",
            description="Morphological or syntactic feature (case, tense, sandhi, samasa, suffix).",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="name", type="STRING"),
                Attribute(name="category", type="STRING"),
            ],
        ),
        Entity(
            label="Meaning",
            description="Source-backed historical semantic meaning with explicit evidence category.",
            properties=[
                Attribute(name="id", type="STRING"),
                Attribute(name="gloss", type="STRING"),
                Attribute(name="evidence_type", type="STRING"),
                Attribute(name="historical_period", type="STRING"),
                Attribute(name="source_id", type="STRING"),
                Attribute(name="page_or_folio", type="STRING"),
            ],
        ),
        # ── HISTORICAL ENTITIES ──────────────────────────────────
        Entity(
            label="HistoricalPeriod",
            description="Chronological period or century window (e.g., 9th century CE, Classical Sanskrit).",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="name", type="STRING")],
        ),
        Entity(
            label="Region",
            description="Historical geographic region (e.g., Karnataka / Rashtrakuta Deccan).",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="name", type="STRING")],
        ),
        Entity(
            label="HistoricalClaim",
            description="Explicit scholarly or textual claim with supporting/contradicting provenance.",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="statement", type="STRING")],
        ),
        # ── SIRI BHOOVALAYA ENTITIES ─────────────────────────────
        Entity(
            label="Cakra",
            description="Siri Bhoovalaya 27x27 digital matrix Cakra.",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="matrix_type", type="STRING")],
        ),
        Entity(
            label="DecodedToken",
            description="Decoded surface token extracted from a Siri Bhoovalaya traversal.",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="text", type="STRING")],
        ),
        Entity(
            label="DecodedPassage",
            description="Decoded original-language passage linked to retrieved historical evidence.",
            properties=[Attribute(name="id", type="STRING"), Attribute(name="original_text", type="STRING")],
        ),
    ]

    relations = [
        Relation(label="BELONGS_TO", patterns=[("LexicalEntry", "Language"), ("Language", "LanguageFamily")]),
        Relation(label="HAS_LEMMA", patterns=[("LexicalEntry", "Lemma")]),
        Relation(label="DERIVES_FROM", patterns=[("LexicalEntry", "RootWord"), ("Lemma", "RootWord")]),
        Relation(label="HAS_FORM", patterns=[("LexicalEntry", "WordForm")]),
        Relation(label="HAS_MEANING", patterns=[("LexicalEntry", "Meaning")]),
        Relation(label="HAS_VARIANT", patterns=[("LexicalEntry", "LexicalEntry")]),
        Relation(label="HAS_GRAMMATICAL_FEATURE", patterns=[("LexicalEntry", "GrammaticalFeature")]),
        Relation(label="ATTESTED_IN", patterns=[("LexicalEntry", "TextualWitness"), ("LexicalEntry", "HistoricalSource")]),
        Relation(label="PART_OF", patterns=[("Passage", "Document"), ("Document", "HistoricalSource")]),
        Relation(label="SUPPORTS", patterns=[("Passage", "HistoricalClaim")]),
        Relation(label="CONTAINS", patterns=[("Passage", "LexicalEntry"), ("DecodedPassage", "DecodedToken")]),
        Relation(label="SUPPORTED_BY", patterns=[("Meaning", "Passage"), ("Meaning", "HistoricalSource")]),
        Relation(label="HAS_EDITION", patterns=[("Document", "Edition")]),
        Relation(label="DATED_TO", patterns=[("TextualWitness", "HistoricalPeriod"), ("LexicalEntry", "HistoricalPeriod")]),
        Relation(label="USED_DURING", patterns=[("Language", "HistoricalPeriod")]),
        Relation(label="ASSOCIATED_WITH", patterns=[("Language", "Script")]),
        Relation(label="CANDIDATE_LEMMA", patterns=[("DecodedToken", "Lemma")]),
        Relation(label="INTERPRETED_AS", patterns=[("DecodedToken", "Meaning")]),
        Relation(label="RETRIEVED_EVIDENCE_FROM", patterns=[("DecodedPassage", "Passage")]),
    ]

    return Ontology(entities=entities, relations=relations)


def ontology_summary() -> dict:
    """Return a clean JSON-serializable summary of the Historical GraphRAG ontology."""
    ont = build_historical_ontology()
    return {
        "ontology_version": HISTORICAL_ONTOLOGY_VERSION,
        "entity_count": len(ont.entities),
        "relation_count": len(ont.relations),
        "entity_labels": [e.label for e in ont.entities],
        "relation_labels": [r.label for r in ont.relations],
    }
