"""Dedicated FalkorDB repositories for Stage 2 Historical Knowledge entities and relationships.

All Cypher queries are parameterized, idempotent (MERGE on stable IDs),
and strictly compatible with FalkorDB v4.x. No Neo4j driver or DDL is used.
"""

import time
from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)


class KnowledgeGraphRepository:
    def __init__(self, graph_name: str | None = None) -> None:
        self.settings = get_settings()
        self.graph_name = graph_name or self.settings.falkordb_graph_name
        self.timeout_ms = self.settings.falkordb_query_timeout_ms

    @property
    def graph(self):
        return get_graph(self.graph_name)

    def _write(self, cypher: str, params: dict) -> list:
        start = time.perf_counter()
        res = self.graph.query(cypher, params=params, timeout=self.timeout_ms)
        logger.debug("falkordb_knowledge_write", elapsed_ms=round((time.perf_counter() - start) * 1000.0, 2))
        return res.result_set

    def _read(self, cypher: str, params: dict | None = None) -> list:
        start = time.perf_counter()
        res = self.graph.ro_query(cypher, params=params or {}, timeout=self.timeout_ms)
        logger.debug("falkordb_knowledge_read", elapsed_ms=round((time.perf_counter() - start) * 1000.0, 2))
        return res.result_set

    # --- Language & Family ---
    def upsert_language_family(self, id: str, canonical_name: str, reviewer_status: str = "APPROVED") -> None:
        self._write(
            """
            MERGE (f:LanguageFamily {id: $id})
            SET f.canonical_name = $canonical_name,
                f.reviewer_status = $reviewer_status
            RETURN f.id
            """,
            {"id": id, "canonical_name": canonical_name, "reviewer_status": reviewer_status},
        )

    def upsert_language(
        self,
        id: str,
        canonical_name: str,
        native_name: str | None = None,
        historical_stage: str | None = None,
        geographic_scope: str | None = None,
        earliest_attestation_min: int | None = None,
        earliest_attestation_max: int | None = None,
        status: str = "RESEARCH_PENDING",
        reviewer_status: str = "APPROVED",
        language_family_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (l:Language {id: $id})
            SET l.canonical_name = $canonical_name,
                l.native_name = $native_name,
                l.historical_stage = $historical_stage,
                l.geographic_scope = $geographic_scope,
                l.earliest_attestation_min = $earliest_min,
                l.earliest_attestation_max = $earliest_max,
                l.status = $status,
                l.reviewer_status = $reviewer_status
            RETURN l.id
            """,
            {
                "id": id,
                "canonical_name": canonical_name,
                "native_name": native_name or "",
                "historical_stage": historical_stage or "",
                "geographic_scope": geographic_scope or "",
                "earliest_min": earliest_attestation_min if earliest_attestation_min is not None else -999999,
                "earliest_max": earliest_attestation_max if earliest_attestation_max is not None else 999999,
                "status": status,
                "reviewer_status": reviewer_status,
            },
        )
        if language_family_id:
            self._write(
                """
                MERGE (l:Language {id: $lid})
                MERGE (f:LanguageFamily {id: $fid})
                MERGE (l)-[:PART_OF_FAMILY]->(f)
                """,
                {"lid": id, "fid": language_family_id},
            )

    def upsert_language_variety(
        self,
        id: str,
        parent_language_id: str,
        canonical_name: str,
        variety_type: str = "HISTORICAL_STAGE",
        historical_stage: str | None = None,
        geographic_region: str | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (l:Language {id: $parent_language_id})
            MERGE (v:LanguageVariety {id: $id})
            SET v.parent_language_id = $parent_language_id,
                v.canonical_name = $canonical_name,
                v.variety_type = $variety_type,
                v.historical_stage = $historical_stage,
                v.geographic_region = $geographic_region,
                v.reviewer_status = $reviewer_status
            MERGE (l)-[:HAS_VARIETY]->(v)
            MERGE (v)-[:BELONGS_TO]->(l)
            RETURN v.id
            """,
            {
                "id": id,
                "parent_language_id": parent_language_id,
                "canonical_name": canonical_name,
                "variety_type": variety_type,
                "historical_stage": historical_stage or "",
                "geographic_region": geographic_region or "",
                "reviewer_status": reviewer_status,
            },
        )

    # --- Script, Characters & Glyphs ---
    def upsert_script_family(self, id: str, canonical_name: str, reviewer_status: str = "APPROVED") -> None:
        self._write(
            """
            MERGE (f:ScriptFamily {id: $id})
            SET f.canonical_name = $canonical_name,
                f.reviewer_status = $reviewer_status
            RETURN f.id
            """,
            {"id": id, "canonical_name": canonical_name, "reviewer_status": reviewer_status},
        )

    def upsert_script(
        self,
        id: str,
        canonical_name: str,
        historical_type: str = "ABUGIDA",
        geographic_region: str | None = None,
        writing_direction: str = "LTR",
        unicode_status: str = "PARTIAL_OR_UNENCODED",
        reviewer_status: str = "APPROVED",
        script_family_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (s:Script {id: $id})
            SET s.canonical_name = $canonical_name,
                s.historical_type = $historical_type,
                s.geographic_region = $geographic_region,
                s.writing_direction = $writing_direction,
                s.unicode_status = $unicode_status,
                s.reviewer_status = $reviewer_status
            RETURN s.id
            """,
            {
                "id": id,
                "canonical_name": canonical_name,
                "historical_type": historical_type,
                "geographic_region": geographic_region or "",
                "writing_direction": writing_direction,
                "unicode_status": unicode_status,
                "reviewer_status": reviewer_status,
            },
        )
        if script_family_id:
            self._write(
                """
                MERGE (s:Script {id: $sid})
                MERGE (f:ScriptFamily {id: $fid})
                MERGE (s)-[:PART_OF_FAMILY]->(f)
                """,
                {"sid": id, "fid": script_family_id},
            )

    def upsert_script_character(
        self,
        id: str,
        script_id: str,
        canonical_character: str | None = None,
        unicode_codepoint: str | None = None,
        transliteration: str | None = None,
        character_category: str = "UNSPECIFIED",
        glyph_image_uri: str | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (s:Script {id: $script_id})
            MERGE (c:ScriptCharacter {id: $id})
            SET c.script_id = $script_id,
                c.canonical_character = $canonical_character,
                c.unicode_codepoint = $unicode_codepoint,
                c.transliteration = $transliteration,
                c.character_category = $character_category,
                c.glyph_image_uri = $glyph_image_uri,
                c.reviewer_status = $reviewer_status
            MERGE (s)-[:HAS_CHARACTER]->(c)
            RETURN c.id
            """,
            {
                "id": id,
                "script_id": script_id,
                "canonical_character": canonical_character or "",
                "unicode_codepoint": unicode_codepoint or "",
                "transliteration": transliteration or "",
                "character_category": character_category,
                "glyph_image_uri": glyph_image_uri or "",
                "reviewer_status": reviewer_status,
            },
        )

    def upsert_glyph_variant(
        self,
        id: str,
        script_character_id: str,
        variant_type: str = "HISTORICAL",
        glyph_image_uri: str | None = None,
        shape_description: str | None = None,
        dating_basis: str = "UNCERTAIN_ATTRIBUTION",
        historical_period_id: str | None = None,
        region_id: str | None = None,
        source_id: str | None = None,
        review_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (c:ScriptCharacter {id: $script_character_id})
            MERGE (g:GlyphVariant {id: $id})
            SET g.script_character_id = $script_character_id,
                g.variant_type = $variant_type,
                g.glyph_image_uri = $glyph_image_uri,
                g.shape_description = $shape_description,
                g.dating_basis = $dating_basis,
                g.review_status = $review_status
            MERGE (c)-[:HAS_VARIANT]->(g)
            RETURN g.id
            """,
            {
                "id": id,
                "script_character_id": script_character_id,
                "variant_type": variant_type,
                "glyph_image_uri": glyph_image_uri or "",
                "shape_description": shape_description or "",
                "dating_basis": dating_basis,
                "review_status": review_status,
            },
        )
        if historical_period_id:
            self._write(
                """
                MERGE (g:GlyphVariant {id: $gid})
                MERGE (p:HistoricalPeriod {id: $pid})
                MERGE (g)-[:USED_DURING]->(p)
                """,
                {"gid": id, "pid": historical_period_id},
            )
        if region_id:
            self._write(
                """
                MERGE (g:GlyphVariant {id: $gid})
                MERGE (r:Region {id: $rid})
                MERGE (g)-[:ATTESTED_IN_REGION]->(r)
                """,
                {"gid": id, "rid": region_id},
            )
        if source_id:
            self._write(
                """
                MERGE (g:GlyphVariant {id: $gid})
                MERGE (s:Source {id: $sid})
                MERGE (g)-[:SUPPORTED_BY]->(s)
                """,
                {"gid": id, "sid": source_id},
            )

    # --- Phonetics & MulaVarna ---
    def upsert_phonetic_unit(self, id: str, canonical_identifier: str, ipa_or_description: str, review_status: str = "APPROVED") -> None:
        self._write(
            """
            MERGE (pu:PhoneticUnit {id: $id})
            SET pu.canonical_identifier = $canonical_identifier,
                pu.ipa_or_description = $ipa_or_description,
                pu.review_status = $review_status
            RETURN pu.id
            """,
            {
                "id": id,
                "canonical_identifier": canonical_identifier,
                "ipa_or_description": ipa_or_description,
                "review_status": review_status,
            },
        )

    def upsert_mula_varna(
        self,
        id: str,
        canonical_identifier: str,
        source_label: str,
        source_id: str | None = None,
        review_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (mv:MulaVarna {id: $id})
            SET mv.canonical_identifier = $canonical_identifier,
                mv.source_label = $source_label,
                mv.review_status = $review_status
            RETURN mv.id
            """,
            {
                "id": id,
                "canonical_identifier": canonical_identifier,
                "source_label": source_label,
                "review_status": review_status,
            },
        )
        if source_id:
            self._write(
                """
                MERGE (mv:MulaVarna {id: $id})
                MERGE (s:Source {id: $sid})
                MERGE (mv)-[:SUPPORTED_BY]->(s)
                """,
                {"id": id, "sid": source_id},
            )

    def upsert_phonetic_realization(
        self,
        id: str,
        mula_varna_id: str | None,
        phonetic_unit_id: str,
        script_character_id: str | None,
        source_id: str | None,
        language_variety_id: str | None = None,
        mapping_version: str = "v1",
        confidence: float | None = None,
        review_status: str = "APPROVED",
    ) -> None:
        if mula_varna_id:
            self._write(
                """
                MERGE (mv:MulaVarna {id: $mv_id})
                MERGE (pu:PhoneticUnit {id: $pu_id})
                MERGE (mv)-[r:HAS_PHONETIC_REALIZATION {id: $id}]->(pu)
                SET r.source_id = $source_id,
                    r.mapping_version = $mapping_version,
                    r.confidence = $confidence,
                    r.reviewer_status = $review_status
                """,
                {
                    "id": id,
                    "mv_id": mula_varna_id,
                    "pu_id": phonetic_unit_id,
                    "source_id": source_id or "",
                    "mapping_version": mapping_version,
                    "confidence": float(confidence) if confidence is not None else 0.0,
                    "review_status": review_status,
                },
            )
            if language_variety_id:
                self._write(
                    """
                    MERGE (mv:MulaVarna {id: $mv_id})
                    MERGE (lv:LanguageVariety {id: $lv_id})
                    MERGE (mv)-[r:REALIZED_IN_LANGUAGE {id: $id}]->(lv)
                    SET r.source_id = $source_id,
                        r.mapping_version = $mapping_version,
                        r.reviewer_status = $review_status
                    """,
                    {
                        "id": id,
                        "mv_id": mula_varna_id,
                        "lv_id": language_variety_id,
                        "source_id": source_id or "",
                        "mapping_version": mapping_version,
                        "review_status": review_status,
                    },
                )
        if script_character_id:
            self._write(
                """
                MERGE (pu:PhoneticUnit {id: $pu_id})
                MERGE (sc:ScriptCharacter {id: $sc_id})
                MERGE (pu)-[r:REALIZED_IN {id: $id}]->(sc)
                SET r.source_id = $source_id,
                    r.mapping_version = $mapping_version,
                    r.reviewer_status = $review_status
                """,
                {
                    "id": id,
                    "pu_id": phonetic_unit_id,
                    "sc_id": script_character_id,
                    "source_id": source_id or "",
                    "mapping_version": mapping_version,
                    "review_status": review_status,
                },
            )

    # --- Period, Region, Genre, Source ---
    def upsert_period(
        self,
        id: str,
        canonical_name: str,
        start_year_min: int | None = None,
        start_year_max: int | None = None,
        end_year_min: int | None = None,
        end_year_max: int | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (p:HistoricalPeriod {id: $id})
            SET p.canonical_name = $canonical_name,
                p.start_year_min = $smin,
                p.start_year_max = $smax,
                p.end_year_min = $emin,
                p.end_year_max = $emax,
                p.reviewer_status = $reviewer_status
            RETURN p.id
            """,
            {
                "id": id,
                "canonical_name": canonical_name,
                "smin": start_year_min if start_year_min is not None else -999999,
                "smax": start_year_max if start_year_max is not None else 999999,
                "emin": end_year_min if end_year_min is not None else -999999,
                "emax": end_year_max if end_year_max is not None else 999999,
                "reviewer_status": reviewer_status,
            },
        )

    def upsert_region(
        self,
        id: str,
        canonical_name: str,
        geographic_type: str = "HISTORICAL_REGION",
        modern_comparator: str | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (r:Region {id: $id})
            SET r.canonical_name = $canonical_name,
                r.geographic_type = $geographic_type,
                r.modern_comparator = $modern_comparator,
                r.reviewer_status = $reviewer_status
            RETURN r.id
            """,
            {
                "id": id,
                "canonical_name": canonical_name,
                "geographic_type": geographic_type,
                "modern_comparator": modern_comparator or "",
                "reviewer_status": reviewer_status,
            },
        )

    def upsert_genre(self, id: str, canonical_name: str) -> None:
        self._write(
            """
            MERGE (g:Genre {id: $id})
            SET g.canonical_name = $canonical_name
            RETURN g.id
            """,
            {"id": id, "canonical_name": canonical_name},
        )

    def upsert_source(
        self,
        id: str,
        title: str,
        source_type: str,
        author: str | None = None,
        publication_year: int | None = None,
        source_quality: str = "TIER_C",
        source_category: str = "UNVERIFIED_COMMENTARY",
        licence: str = "UNSPECIFIED",
        verification_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (s:Source {id: $id})
            SET s.title = $title,
                s.source_type = $source_type,
                s.author = $author,
                s.publication_year = $pub_year,
                s.source_quality = $source_quality,
                s.source_category = $source_category,
                s.licence = $licence,
                s.verification_status = $verification_status
            RETURN s.id
            """,
            {
                "id": id,
                "title": title,
                "source_type": source_type,
                "author": author or "",
                "pub_year": publication_year if publication_year is not None else 0,
                "source_quality": source_quality,
                "source_category": source_category,
                "licence": licence,
                "verification_status": verification_status,
            },
        )

    # --- Witness, Passage, Claim & Evidence ---
    def upsert_witness(
        self,
        id: str,
        title: str,
        witness_type: str,
        dating_basis: str,
        composition_date_min: int | None = None,
        composition_date_max: int | None = None,
        manuscript_date_min: int | None = None,
        manuscript_date_max: int | None = None,
        edition_date_min: int | None = None,
        edition_date_max: int | None = None,
        language_id: str | None = None,
        language_variety_id: str | None = None,
        script_id: str | None = None,
        period_id: str | None = None,
        region_id: str | None = None,
        genre_id: str | None = None,
        source_id: str | None = None,
        reliability: str = "UNASSESSED",
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (w:HistoricalWitness {id: $id})
            SET w.title = $title,
                w.witness_type = $witness_type,
                w.dating_basis = $dating_basis,
                w.composition_date_min = $cmin,
                w.composition_date_max = $cmax,
                w.manuscript_date_min = $mmin,
                w.manuscript_date_max = $mmax,
                w.edition_date_min = $emin,
                w.edition_date_max = $emax,
                w.reliability = $reliability,
                w.reviewer_status = $reviewer_status
            RETURN w.id
            """,
            {
                "id": id,
                "title": title,
                "witness_type": witness_type,
                "dating_basis": dating_basis,
                "cmin": composition_date_min if composition_date_min is not None else -999999,
                "cmax": composition_date_max if composition_date_max is not None else 999999,
                "mmin": manuscript_date_min if manuscript_date_min is not None else -999999,
                "mmax": manuscript_date_max if manuscript_date_max is not None else 999999,
                "emin": edition_date_min if edition_date_min is not None else -999999,
                "emax": edition_date_max if edition_date_max is not None else 999999,
                "reliability": reliability,
                "reviewer_status": reviewer_status,
            },
        )
        rel_props = {
            "source_id": source_id or "",
            "reviewer_status": reviewer_status,
            "reliability": reliability,
        }
        if language_id:
            self._write(
                """
                MERGE (w:HistoricalWitness {id: $wid})
                MERGE (l:Language {id: $lid})
                MERGE (w)-[r:IN_LANGUAGE]->(l)
                SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                """,
                {"wid": id, "lid": language_id, **rel_props},
            )
        if script_id:
            self._write(
                """
                MERGE (w:HistoricalWitness {id: $wid})
                MERGE (s:Script {id: $sid})
                MERGE (w)-[r:USES_SCRIPT]->(s)
                SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                """,
                {"wid": id, "sid": script_id, **rel_props},
            )
        if language_id and script_id:
            # Provenance-backed WRITTEN_IN edge derived from approved witness
            self._write(
                """
                MERGE (l:Language {id: $lid})
                MERGE (s:Script {id: $sid})
                MERGE (l)-[r:WRITTEN_IN {witness_id: $wid}]->(s)
                SET r.source_id = $source_id,
                    r.reliability = $reliability,
                    r.reviewer_status = $reviewer_status
                """,
                {"wid": id, "lid": language_id, "sid": script_id, **rel_props},
            )
        if period_id:
            self._write(
                """
                MERGE (w:HistoricalWitness {id: $wid})
                MERGE (p:HistoricalPeriod {id: $pid})
                MERGE (w)-[r:DATED_TO]->(p)
                SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                """,
                {"wid": id, "pid": period_id, **rel_props},
            )
            if language_variety_id:
                self._write(
                    """
                    MERGE (v:LanguageVariety {id: $vid})
                    MERGE (p:HistoricalPeriod {id: $pid})
                    MERGE (v)-[r:ATTESTED_IN {witness_id: $wid}]->(p)
                    SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                    """,
                    {"wid": id, "vid": language_variety_id, "pid": period_id, **rel_props},
                )
            if script_id:
                self._write(
                    """
                    MERGE (s:Script {id: $sid})
                    MERGE (p:HistoricalPeriod {id: $pid})
                    MERGE (s)-[r:USED_DURING {witness_id: $wid}]->(p)
                    SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                    """,
                    {"wid": id, "sid": script_id, "pid": period_id, **rel_props},
                )
        if region_id:
            self._write(
                """
                MERGE (w:HistoricalWitness {id: $wid})
                MERGE (reg:Region {id: $rid})
                MERGE (w)-[r:FROM_REGION]->(reg)
                SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                """,
                {"wid": id, "rid": region_id, **rel_props},
            )
            if script_id:
                self._write(
                    """
                    MERGE (s:Script {id: $sid})
                    MERGE (reg:Region {id: $rid})
                    MERGE (s)-[r:ATTESTED_IN_REGION {witness_id: $wid}]->(reg)
                    SET r.source_id = $source_id, r.reviewer_status = $reviewer_status
                    """,
                    {"wid": id, "sid": script_id, "rid": region_id, **rel_props},
                )
        if genre_id:
            self._write(
                """
                MERGE (w:HistoricalWitness {id: $wid})
                MERGE (g:Genre {id: $gid})
                MERGE (w)-[:HAS_GENRE]->(g)
                """,
                {"wid": id, "gid": genre_id},
            )
        if source_id:
            self._write(
                """
                MERGE (w:HistoricalWitness {id: $wid})
                MERGE (src:Source {id: $src_id})
                MERGE (w)-[:SUPPORTED_BY]->(src)
                """,
                {"wid": id, "src_id": source_id},
            )

    def upsert_passage(
        self,
        id: str,
        witness_id: str,
        source_id: str | None = None,
        language_variety_id: str | None = None,
        script_id: str | None = None,
        segment_type: str = "EXCERPT",
        page_or_folio_start: str | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (w:HistoricalWitness {id: $witness_id})
            MERGE (p:Passage {id: $id})
            SET p.witness_id = $witness_id,
                p.segment_type = $segment_type,
                p.page_or_folio_start = $folio,
                p.reviewer_status = $reviewer_status
            MERGE (w)-[:HAS_PASSAGE]->(p)
            RETURN p.id
            """,
            {
                "id": id,
                "witness_id": witness_id,
                "segment_type": segment_type,
                "folio": page_or_folio_start or "",
                "reviewer_status": reviewer_status,
            },
        )
        if source_id:
            self._write(
                """
                MERGE (p:Passage {id: $pid})
                MERGE (s:Source {id: $sid})
                MERGE (p)-[:EXTRACTED_FROM]->(s)
                """,
                {"pid": id, "sid": source_id},
            )
        if language_variety_id:
            self._write(
                """
                MERGE (p:Passage {id: $pid})
                MERGE (v:LanguageVariety {id: $vid})
                MERGE (p)-[:HAS_LANGUAGE]->(v)
                """,
                {"pid": id, "vid": language_variety_id},
            )
        if script_id:
            self._write(
                """
                MERGE (p:Passage {id: $pid})
                MERGE (s:Script {id: $sid})
                MERGE (p)-[:HAS_SCRIPT]->(s)
                """,
                {"pid": id, "sid": script_id},
            )

    def upsert_claim(
        self,
        id: str,
        subject_type: str,
        subject_id: str,
        predicate: str,
        claim_text: str,
        epistemic_category: str = "SCHOLARLY_INTERPRETATION",
        source_id: str | None = None,
        page_or_folio: str | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (c:HistoricalClaim {id: $id})
            SET c.subject_type = $subject_type,
                c.subject_id = $subject_id,
                c.predicate = $predicate,
                c.claim_text = $claim_text,
                c.epistemic_category = $epistemic_category,
                c.page_or_folio = $folio,
                c.reviewer_status = $reviewer_status
            RETURN c.id
            """,
            {
                "id": id,
                "subject_type": subject_type,
                "subject_id": subject_id,
                "predicate": predicate,
                "claim_text": claim_text,
                "epistemic_category": epistemic_category,
                "folio": page_or_folio or "",
                "reviewer_status": reviewer_status,
            },
        )
        if source_id:
            self._write(
                """
                MERGE (c:HistoricalClaim {id: $cid})
                MERGE (s:Source {id: $sid})
                MERGE (c)-[r:SUPPORTED_BY]->(s)
                SET r.page_or_folio = $folio, r.reviewer_status = $reviewer_status
                """,
                {"cid": id, "sid": source_id, "folio": page_or_folio or "", "reviewer_status": reviewer_status},
            )

    def upsert_evidence_relationship(
        self,
        id: str,
        claim_id: str,
        source_id: str,
        relationship_type: str,
        page_or_folio: str | None = None,
        notes: str | None = None,
        confidence: float | None = None,
        reviewer_status: str = "APPROVED",
    ) -> None:
        rel_type = relationship_type.upper()
        # Store Evidence node + link to Source and Claim (preserves SUPPORTS and CONTRADICTS explicitly)
        self._write(
            """
            MERGE (c:HistoricalClaim {id: $claim_id})
            MERGE (s:Source {id: $source_id})
            MERGE (e:Evidence {id: $id})
            SET e.relationship_type = $rel_type,
                e.page_or_folio = $folio,
                e.notes = $notes,
                e.confidence = $confidence,
                e.reviewer_status = $reviewer_status
            MERGE (s)-[:HAS_EVIDENCE]->(e)
            RETURN e.id
            """,
            {
                "id": id,
                "claim_id": claim_id,
                "source_id": source_id,
                "rel_type": rel_type,
                "folio": page_or_folio or "",
                "notes": notes or "",
                "confidence": float(confidence) if confidence is not None else 0.0,
                "reviewer_status": reviewer_status,
            },
        )
        if rel_type == "CONTRADICTS":
            self._write(
                """
                MERGE (c:HistoricalClaim {id: $claim_id})
                MERGE (s:Source {id: $source_id})
                MERGE (c)-[r:CONTRADICTED_BY {evidence_id: $id}]->(s)
                SET r.page_or_folio = $folio, r.notes = $notes, r.reviewer_status = $reviewer_status
                """,
                {"id": id, "claim_id": claim_id, "source_id": source_id, "folio": page_or_folio or "", "notes": notes or "", "reviewer_status": reviewer_status},
            )
        else:
            self._write(
                """
                MERGE (c:HistoricalClaim {id: $claim_id})
                MERGE (s:Source {id: $source_id})
                MERGE (c)-[r:SUPPORTED_BY {evidence_id: $id}]->(s)
                SET r.evidence_type = $rel_type, r.page_or_folio = $folio, r.notes = $notes, r.reviewer_status = $reviewer_status
                """,
                {"id": id, "claim_id": claim_id, "source_id": source_id, "rel_type": rel_type, "folio": page_or_folio or "", "notes": notes or "", "reviewer_status": reviewer_status},
            )

    # --- Grapheme, 1–64 Reference Entry & Numeric-Phonetic Mappings ---
    def upsert_grapheme(
        self,
        id: str,
        canonical_symbol: str,
        script_id: str | None = None,
        unicode_sequence: str | None = None,
        grapheme_category: str = "AKSHARA",
        reviewer_status: str = "APPROVED",
    ) -> None:
        self._write(
            """
            MERGE (g:Grapheme {id: $id})
            SET g.canonical_symbol = $canonical_symbol,
                g.canonical_name = $canonical_symbol,
                g.unicode_sequence = $unicode_sequence,
                g.grapheme_category = $grapheme_category,
                g.reviewer_status = $reviewer_status
            RETURN g.id
            """,
            {
                "id": id,
                "canonical_symbol": canonical_symbol,
                "unicode_sequence": unicode_sequence or "",
                "grapheme_category": grapheme_category,
                "reviewer_status": reviewer_status,
            },
        )
        if script_id:
            self._write(
                """
                MERGE (s:Script {id: $sid})
                MERGE (g:Grapheme {id: $gid})
                MERGE (s)-[r:HAS_GRAPHEME]->(g)
                SET r.reviewer_status = $reviewer_status
                """,
                {"sid": script_id, "gid": id, "reviewer_status": reviewer_status},
            )

    def upsert_reference_entry(
        self,
        id: str,
        table_id: str,
        numeric_value: int,
        human_transcription: str | None = None,
        phonetic_interpretation: str | None = None,
        glyph_crop_uri: str | None = None,
        script_id: str | None = None,
        grapheme_id: str | None = None,
        script_character_id: str | None = None,
        phonetic_unit_id: str | None = None,
        mula_varna_id: str | None = None,
        source_id: str | None = None,
        version: int = 1,
        reviewer_id: str | None = None,
        mapping_status: str = "APPROVED",
    ) -> None:
        num_node_id = f"numeric:{numeric_value}"
        label_title = f"#{numeric_value}: {human_transcription or phonetic_interpretation or 'UNRESOLVED'}"
        self._write(
            """
            MERGE (nv:NumericValue {id: $num_id})
            SET nv.numeric_value = $num_val,
                nv.canonical_name = $num_label
            MERGE (e:SymbolReferenceEntry {id: $id})
            SET e.table_id = $table_id,
                e.numeric_value = $num_val,
                e.canonical_name = $title,
                e.human_transcription = $trans,
                e.phonetic_interpretation = $phon,
                e.glyph_crop_uri = $crop_uri,
                e.version = $version,
                e.reviewer_status = $status
            MERGE (nv)-[r:HAS_REFERENCE_ENTRY {entry_id: $id}]->(e)
            SET r.source_id = $source_id,
                r.reviewer_status = $status
            RETURN e.id
            """,
            {
                "num_id": num_node_id,
                "num_val": int(numeric_value),
                "num_label": f"Number {numeric_value}",
                "id": id,
                "table_id": table_id,
                "title": label_title,
                "trans": human_transcription or "",
                "phon": phonetic_interpretation or "",
                "crop_uri": glyph_crop_uri or "",
                "version": int(version),
                "status": mapping_status,
                "source_id": source_id or "",
            },
        )
        if glyph_crop_uri:
            ex_id = f"exemplar:{id}"
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (ex:GlyphExemplar {id: $ex_id})
                SET ex.canonical_name = $ex_name,
                    ex.glyph_image_uri = $crop_uri,
                    ex.numeric_value = $num_val
                MERGE (e)-[:HAS_EXEMPLAR]->(ex)
                """,
                {
                    "eid": id,
                    "ex_id": ex_id,
                    "ex_name": f"PDF p.1 Glyph #{numeric_value}",
                    "crop_uri": glyph_crop_uri,
                    "num_val": int(numeric_value),
                },
            )
            if source_id:
                self._write(
                    """
                    MERGE (ex:GlyphExemplar {id: $ex_id})
                    MERGE (s:Source {id: $sid})
                    MERGE (ex)-[:FROM_SOURCE_IMAGE]->(s)
                    """,
                    {"ex_id": ex_id, "sid": source_id},
                )
        if phonetic_unit_id:
            self._write(
                """
                MERGE (nv:NumericValue {id: $num_id})
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (pu:PhoneticUnit {id: $puid})
                MERGE (e)-[r1:MAPS_TO_PHONETIC_UNIT]->(pu)
                SET r1.source_id = $source_id, r1.reviewer_status = $status
                MERGE (nv)-[r2:MAPS_TO_PHONETIC_UNIT {entry_id: $eid}]->(pu)
                SET r2.source_id = $source_id, r2.reviewer_status = $status
                """,
                {"num_id": num_node_id, "eid": id, "puid": phonetic_unit_id, "source_id": source_id or "", "status": mapping_status},
            )
        if mula_varna_id:
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (mv:MulaVarna {id: $mvid})
                MERGE (e)-[r:MAPS_TO_MULA_VARNA]->(mv)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"eid": id, "mvid": mula_varna_id, "source_id": source_id or "", "status": mapping_status},
            )
        if grapheme_id:
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (g:Grapheme {id: $gid})
                MERGE (e)-[r:MAPS_TO_GRAPHEME]->(g)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"eid": id, "gid": grapheme_id, "source_id": source_id or "", "status": mapping_status},
            )
        if script_character_id:
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (sc:ScriptCharacter {id: $scid})
                MERGE (e)-[r:MAPS_TO_SCRIPT_CHARACTER]->(sc)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"eid": id, "scid": script_character_id, "source_id": source_id or "", "status": mapping_status},
            )
        if script_id:
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (sc:Script {id: $sid})
                MERGE (e)-[:IN_SCRIPT]->(sc)
                """,
                {"eid": id, "sid": script_id},
            )
        if source_id:
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (s:Source {id: $sid})
                MERGE (e)-[r:SUPPORTED_BY]->(s)
                SET r.reviewer_status = $status
                """,
                {"eid": id, "sid": source_id, "status": mapping_status},
            )
        if reviewer_id:
            rev_id = f"review:{id}:v{version}"
            self._write(
                """
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (rr:ReviewRecord {id: $rid})
                SET rr.canonical_name = $rname,
                    rr.reviewer_id = $reviewer_id,
                    rr.review_status = $status,
                    rr.version = $version
                MERGE (e)-[:HAS_REVIEW]->(rr)
                """,
                {
                    "eid": id,
                    "rid": rev_id,
                    "rname": f"v{version} {mapping_status} by {reviewer_id}",
                    "reviewer_id": reviewer_id,
                    "status": mapping_status,
                    "version": int(version),
                },
            )

    def upsert_numeric_phonetic_mapping(
        self,
        id: str,
        numeric_value: int,
        mapping_type: str = "ONE_TO_ONE",
        reference_entry_id: str | None = None,
        mula_varna_id: str | None = None,
        phonetic_unit_id: str | None = None,
        grapheme_id: str | None = None,
        script_character_id: str | None = None,
        glyph_variant_id: str | None = None,
        language_variety_id: str | None = None,
        transliteration: str | None = None,
        orthographic_representation: str | None = None,
        source_id: str | None = None,
        historical_period_id: str | None = None,
        supersedes_mapping_id: str | None = None,
        version: int = 1,
        reviewer_id: str | None = None,
        review_status: str = "APPROVED",
    ) -> None:
        num_node_id = f"numeric:{numeric_value}"
        title = f"#{numeric_value} → {transliteration or orthographic_representation or mapping_type} (v{version})"
        self._write(
            """
            MERGE (nv:NumericValue {id: $num_id})
            SET nv.numeric_value = $num_val,
                nv.canonical_name = $num_label
            MERGE (m:NumericPhoneticMapping {id: $id})
            SET m.numeric_value = $num_val,
                m.canonical_name = $title,
                m.mapping_type = $mapping_type,
                m.transliteration = $translit,
                m.orthographic_representation = $ortho,
                m.version = $version,
                m.reviewer_status = $status
            MERGE (nv)-[r:HAS_PHONETIC_MAPPING {mapping_id: $id}]->(m)
            SET r.source_id = $source_id,
                r.reviewer_status = $status
            RETURN m.id
            """,
            {
                "num_id": num_node_id,
                "num_val": int(numeric_value),
                "num_label": f"Number {numeric_value}",
                "id": id,
                "title": title,
                "mapping_type": mapping_type,
                "translit": transliteration or "",
                "ortho": orthographic_representation or "",
                "version": int(version),
                "status": review_status,
                "source_id": source_id or "",
            },
        )
        if phonetic_unit_id:
            self._write(
                """
                MERGE (nv:NumericValue {id: $num_id})
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (pu:PhoneticUnit {id: $puid})
                MERGE (m)-[r1:MAPS_TO_PHONETIC_UNIT]->(pu)
                SET r1.source_id = $source_id, r1.reviewer_status = $status
                MERGE (nv)-[r2:MAPS_TO_PHONETIC_UNIT {mapping_id: $mid}]->(pu)
                SET r2.source_id = $source_id, r2.reviewer_status = $status
                """,
                {"num_id": num_node_id, "mid": id, "puid": phonetic_unit_id, "source_id": source_id or "", "status": review_status},
            )
        if mula_varna_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (mv:MulaVarna {id: $mvid})
                MERGE (m)-[r:MAPS_TO_MULA_VARNA]->(mv)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"mid": id, "mvid": mula_varna_id, "source_id": source_id or "", "status": review_status},
            )
            if phonetic_unit_id:
                self._write(
                    """
                    MERGE (pu:PhoneticUnit {id: $puid})
                    MERGE (mv:MulaVarna {id: $mvid})
                    MERGE (pu)-[r:CORRESPONDS_TO_MULA_VARNA {mapping_id: $mid}]->(mv)
                    SET r.source_id = $source_id, r.reviewer_status = $status
                    """,
                    {"mid": id, "puid": phonetic_unit_id, "mvid": mula_varna_id, "source_id": source_id or "", "status": review_status},
                )
            if language_variety_id:
                self._write(
                    """
                    MERGE (mv:MulaVarna {id: $mvid})
                    MERGE (lv:LanguageVariety {id: $lvid})
                    MERGE (mv)-[r:REALIZED_IN_LANGUAGE {mapping_id: $mid}]->(lv)
                    SET r.source_id = $source_id, r.reviewer_status = $status
                    """,
                    {"mid": id, "mvid": mula_varna_id, "lvid": language_variety_id, "source_id": source_id or "", "status": review_status},
                )
        if grapheme_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (g:Grapheme {id: $gid})
                MERGE (m)-[r:MAPS_TO_GRAPHEME]->(g)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"mid": id, "gid": grapheme_id, "source_id": source_id or "", "status": review_status},
            )
        if script_character_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (sc:ScriptCharacter {id: $scid})
                MERGE (m)-[r:MAPS_TO_SCRIPT_CHARACTER]->(sc)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"mid": id, "scid": script_character_id, "source_id": source_id or "", "status": review_status},
            )
        if glyph_variant_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (gv:GlyphVariant {id: $gvid})
                MERGE (m)-[r:REALIZED_AS_GLYPH]->(gv)
                SET r.source_id = $source_id, r.reviewer_status = $status
                """,
                {"mid": id, "gvid": glyph_variant_id, "source_id": source_id or "", "status": review_status},
            )
        if reference_entry_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (e:SymbolReferenceEntry {id: $eid})
                MERGE (m)-[:GROUNDED_IN_REFERENCE]->(e)
                """,
                {"mid": id, "eid": reference_entry_id},
            )
        if source_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (s:Source {id: $sid})
                MERGE (m)-[r:SUPPORTED_BY]->(s)
                SET r.reviewer_status = $status
                """,
                {"mid": id, "sid": source_id, "status": review_status},
            )
        if historical_period_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (p:HistoricalPeriod {id: $pid})
                MERGE (m)-[:APPLICABLE_DURING]->(p)
                """,
                {"mid": id, "pid": historical_period_id},
            )
        if supersedes_mapping_id:
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (old:NumericPhoneticMapping {id: $old_id})
                MERGE (m)-[:SUPERSEDES]->(old)
                """,
                {"mid": id, "old_id": supersedes_mapping_id},
            )
        if reviewer_id:
            rev_id = f"review:{id}:v{version}"
            self._write(
                """
                MERGE (m:NumericPhoneticMapping {id: $mid})
                MERGE (rr:ReviewRecord {id: $rid})
                SET rr.canonical_name = $rname,
                    rr.reviewer_id = $reviewer_id,
                    rr.review_status = $status,
                    rr.version = $version
                MERGE (m)-[:HAS_REVIEW]->(rr)
                """,
                {
                    "mid": id,
                    "rid": rev_id,
                    "rname": f"v{version} {review_status} by {reviewer_id}",
                    "reviewer_id": reviewer_id,
                    "status": review_status,
                    "version": int(version),
                },
            )
