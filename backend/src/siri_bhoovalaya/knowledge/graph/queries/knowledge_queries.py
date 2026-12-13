"""Stage 2 FalkorDB query library implementing all 9 required bounded, parameterized queries + Graph Explorer."""

import time
from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

ALLOWED_EXPLORE_LABELS = {
    "Language",
    "LanguageVariety",
    "LanguageFamily",
    "Script",
    "ScriptFamily",
    "ScriptCharacter",
    "GlyphVariant",
    "Grapheme",
    "PhoneticUnit",
    "MulaVarna",
    "NumericValue",
    "SymbolReferenceEntry",
    "NumericPhoneticMapping",
    "GlyphExemplar",
    "ReviewRecord",
    "HistoricalPeriod",
    "Region",
    "Genre",
    "HistoricalWitness",
    "Source",
    "Passage",
    "HistoricalClaim",
    "Evidence",
}


class KnowledgeGraphQueries:
    def __init__(self, graph_name: str | None = None) -> None:
        self.settings = get_settings()
        self.graph_name = graph_name or self.settings.falkordb_graph_name
        self.timeout_ms = self.settings.falkordb_query_timeout_ms

    @property
    def graph(self):
        return get_graph(self.graph_name)

    def _ro(self, cypher: str, params: dict | None = None) -> tuple[list, float]:
        start = time.perf_counter()
        res = self.graph.ro_query(cypher, params=params or {}, timeout=self.timeout_ms)
        ms = round((time.perf_counter() - start) * 1000.0, 2)
        return res.result_set, ms

    # Query 1 — Language profile
    def get_language_profile(self, language_id: str, limit: int = 50) -> dict:
        lim = max(1, min(limit, 200))
        rows, ms = self._ro(
            """
            MATCH (l:Language {id: $id})
            OPTIONAL MATCH (l)-[:PART_OF_FAMILY]->(f:LanguageFamily)
            RETURN l.id, l.canonical_name, l.native_name, l.historical_stage, l.geographic_scope, l.status, l.reviewer_status, f.id, f.canonical_name
            LIMIT 1
            """,
            {"id": language_id},
        )
        if not rows:
            return {"found": False, "latency_ms": ms}
        r = rows[0]
        varieties, _ = self._ro(
            "MATCH (l:Language {id: $id})-[:HAS_VARIETY]->(v:LanguageVariety) RETURN v.id, v.canonical_name, v.variety_type, v.reviewer_status LIMIT $lim",
            {"id": language_id, "lim": lim},
        )
        scripts, _ = self._ro(
            "MATCH (l:Language {id: $id})-[rel:WRITTEN_IN]->(s:Script) RETURN DISTINCT s.id, s.canonical_name, rel.source_id, rel.reviewer_status LIMIT $lim",
            {"id": language_id, "lim": lim},
        )
        witnesses, _ = self._ro(
            "MATCH (w:HistoricalWitness)-[:IN_LANGUAGE]->(l:Language {id: $id}) OPTIONAL MATCH (w)-[:DATED_TO]->(p:HistoricalPeriod) OPTIONAL MATCH (w)-[:FROM_REGION]->(reg:Region) RETURN w.id, w.title, w.witness_type, p.canonical_name, reg.canonical_name LIMIT $lim",
            {"id": language_id, "lim": lim},
        )
        sources, _ = self._ro(
            "MATCH (w:HistoricalWitness)-[:IN_LANGUAGE]->(l:Language {id: $id}) MATCH (w)-[:SUPPORTED_BY]->(src:Source) RETURN DISTINCT src.id, src.title, src.source_quality LIMIT $lim",
            {"id": language_id, "lim": lim},
        )
        return {
            "found": True,
            "latency_ms": ms,
            "language": {
                "id": r[0],
                "canonical_name": r[1],
                "native_name": r[2],
                "historical_stage": r[3],
                "geographic_scope": r[4],
                "status": r[5],
                "reviewer_status": r[6],
                "family": {"id": r[7], "canonical_name": r[8]} if r[7] else None,
            },
            "varieties": [{"id": x[0], "canonical_name": x[1], "variety_type": x[2], "reviewer_status": x[3]} for x in varieties],
            "scripts": [{"id": x[0], "canonical_name": x[1], "source_id": x[2], "reviewer_status": x[3]} for x in scripts],
            "witnesses": [{"id": x[0], "title": x[1], "witness_type": x[2], "period": x[3], "region": x[4]} for x in witnesses],
            "sources": [{"id": x[0], "title": x[1], "source_quality": x[2]} for x in sources],
        }

    # Query 2 — Script profile
    def get_script_profile(self, script_id: str, limit: int = 50) -> dict:
        lim = max(1, min(limit, 200))
        rows, ms = self._ro(
            """
            MATCH (s:Script {id: $id})
            OPTIONAL MATCH (s)-[:PART_OF_FAMILY]->(f:ScriptFamily)
            RETURN s.id, s.canonical_name, s.historical_type, s.writing_direction, s.unicode_status, s.reviewer_status, f.id, f.canonical_name
            LIMIT 1
            """,
            {"id": script_id},
        )
        if not rows:
            return {"found": False, "latency_ms": ms}
        r = rows[0]
        chars, _ = self._ro(
            "MATCH (s:Script {id: $id})-[:HAS_CHARACTER]->(c:ScriptCharacter) RETURN c.id, c.canonical_character, c.unicode_codepoint, c.transliteration, c.glyph_image_uri LIMIT $lim",
            {"id": script_id, "lim": lim},
        )
        langs, _ = self._ro(
            "MATCH (l:Language)-[rel:WRITTEN_IN]->(s:Script {id: $id}) RETURN DISTINCT l.id, l.canonical_name, rel.source_id LIMIT $lim",
            {"id": script_id, "lim": lim},
        )
        periods, _ = self._ro(
            "MATCH (s:Script {id: $id})-[:USED_DURING]->(p:HistoricalPeriod) RETURN DISTINCT p.id, p.canonical_name LIMIT $lim",
            {"id": script_id, "lim": lim},
        )
        regions, _ = self._ro(
            "MATCH (s:Script {id: $id})-[:ATTESTED_IN_REGION]->(reg:Region) RETURN DISTINCT reg.id, reg.canonical_name LIMIT $lim",
            {"id": script_id, "lim": lim},
        )
        return {
            "found": True,
            "latency_ms": ms,
            "script": {
                "id": r[0],
                "canonical_name": r[1],
                "historical_type": r[2],
                "writing_direction": r[3],
                "unicode_status": r[4],
                "reviewer_status": r[5],
                "family": {"id": r[6], "canonical_name": r[7]} if r[6] else None,
            },
            "characters": [
                {"id": x[0], "canonical_character": x[1], "unicode_codepoint": x[2], "transliteration": x[3], "glyph_image_uri": x[4]}
                for x in chars
            ],
            "languages": [{"id": x[0], "canonical_name": x[1], "source_id": x[2]} for x in langs],
            "periods": [{"id": x[0], "canonical_name": x[1]} for x in periods],
            "regions": [{"id": x[0], "canonical_name": x[1]} for x in regions],
        }

    # Query 3 — Period-compatible language discovery
    def discover_period_compatible_languages(
        self, year_min: int, year_max: int, region_id: str | None = None, limit: int = 50
    ) -> dict:
        lim = max(1, min(limit, 200))
        if region_id:
            rows, ms = self._ro(
                """
                MATCH (w:HistoricalWitness)-[:IN_LANGUAGE]->(l:Language)
                MATCH (w)-[:FROM_REGION]->(reg:Region {id: $region_id})
                OPTIONAL MATCH (w)-[:SUPPORTED_BY]->(src:Source)
                WHERE w.composition_date_min <= $ymax AND w.composition_date_max >= $ymin
                RETURN DISTINCT l.id, l.canonical_name, w.id, w.title, w.composition_date_min, w.composition_date_max, src.id, src.title
                LIMIT $lim
                """,
                {"ymin": year_min, "ymax": year_max, "region_id": region_id, "lim": lim},
            )
        else:
            rows, ms = self._ro(
                """
                MATCH (w:HistoricalWitness)-[:IN_LANGUAGE]->(l:Language)
                OPTIONAL MATCH (w)-[:SUPPORTED_BY]->(src:Source)
                WHERE w.composition_date_min <= $ymax AND w.composition_date_max >= $ymin
                RETURN DISTINCT l.id, l.canonical_name, w.id, w.title, w.composition_date_min, w.composition_date_max, src.id, src.title
                LIMIT $lim
                """,
                {"ymin": year_min, "ymax": year_max, "lim": lim},
            )
        return {
            "latency_ms": ms,
            "query_window": {"year_min": year_min, "year_max": year_max, "region_id": region_id},
            "note": "Period compatibility is a discovery filter only and does not imply language usage in any specific Siri Bhoovalaya matrix.",
            "items": [
                {
                    "language_id": r[0],
                    "language_name": r[1],
                    "witness_id": r[2],
                    "witness_title": r[3],
                    "composition_date_min": None if r[4] == -999999 else r[4],
                    "composition_date_max": None if r[5] == 999999 else r[5],
                    "source_id": r[6],
                    "source_title": r[7],
                }
                for r in rows
            ],
        }

    # Query 4 — Script & language relationships
    def get_language_script_relationships(self, language_id: str | None = None, limit: int = 50) -> dict:
        lim = max(1, min(limit, 200))
        if language_id:
            rows, ms = self._ro(
                """
                MATCH (l:Language {id: $lid})-[r:WRITTEN_IN]->(s:Script)
                RETURN l.id, l.canonical_name, s.id, s.canonical_name, r.source_id, r.reliability, r.reviewer_status
                LIMIT $lim
                """,
                {"lid": language_id, "lim": lim},
            )
        else:
            rows, ms = self._ro(
                """
                MATCH (l:Language)-[r:WRITTEN_IN]->(s:Script)
                RETURN l.id, l.canonical_name, s.id, s.canonical_name, r.source_id, r.reliability, r.reviewer_status
                LIMIT $lim
                """,
                {"lim": lim},
            )
        return {
            "latency_ms": ms,
            "items": [
                {
                    "language_id": r[0],
                    "language_name": r[1],
                    "script_id": r[2],
                    "script_name": r[3],
                    "source_id": r[4],
                    "reliability": r[5],
                    "reviewer_status": r[6],
                }
                for r in rows
            ],
        }

    # Query 5 — Witness discovery
    def discover_witnesses(
        self,
        language_id: str | None = None,
        script_id: str | None = None,
        period_id: str | None = None,
        region_id: str | None = None,
        limit: int = 50,
    ) -> dict:
        lim = max(1, min(limit, 200))
        clauses = ["MATCH (w:HistoricalWitness)"]
        params: dict = {"lim": lim}
        if language_id:
            clauses.append("MATCH (w)-[:IN_LANGUAGE]->(:Language {id: $language_id})")
            params["language_id"] = language_id
        if script_id:
            clauses.append("MATCH (w)-[:USES_SCRIPT]->(:Script {id: $script_id})")
            params["script_id"] = script_id
        if period_id:
            clauses.append("MATCH (w)-[:DATED_TO]->(:HistoricalPeriod {id: $period_id})")
            params["period_id"] = period_id
        if region_id:
            clauses.append("MATCH (w)-[:FROM_REGION]->(:Region {id: $region_id})")
            params["region_id"] = region_id
        clauses.append(
            "RETURN w.id, w.title, w.witness_type, w.dating_basis, w.composition_date_min, w.composition_date_max, w.manuscript_date_min, w.manuscript_date_max, w.reviewer_status LIMIT $lim"
        )
        rows, ms = self._ro("\n".join(clauses), params)
        return {
            "latency_ms": ms,
            "items": [
                {
                    "id": r[0],
                    "title": r[1],
                    "witness_type": r[2],
                    "dating_basis": r[3],
                    "composition_date_min": None if r[4] == -999999 else r[4],
                    "composition_date_max": None if r[5] == 999999 else r[5],
                    "manuscript_date_min": None if r[6] == -999999 else r[6],
                    "manuscript_date_max": None if r[7] == 999999 else r[7],
                    "reviewer_status": r[8],
                }
                for r in rows
            ],
        }

    # Query 6 — Evidence provenance (supporting & contradictory)
    def get_claim_evidence_provenance(self, claim_id: str, limit: int = 50) -> dict:
        lim = max(1, min(limit, 200))
        claim_rows, ms = self._ro(
            "MATCH (c:HistoricalClaim {id: $cid}) RETURN c.id, c.subject_type, c.subject_id, c.predicate, c.claim_text, c.epistemic_category, c.reviewer_status LIMIT 1",
            {"cid": claim_id},
        )
        if not claim_rows:
            return {"found": False, "latency_ms": ms}
        c = claim_rows[0]
        supporting, _ = self._ro(
            "MATCH (c:HistoricalClaim {id: $cid})-[r:SUPPORTED_BY]->(s:Source) RETURN s.id, s.title, s.source_quality, r.page_or_folio, r.notes LIMIT $lim",
            {"cid": claim_id, "lim": lim},
        )
        contradicting, _ = self._ro(
            "MATCH (c:HistoricalClaim {id: $cid})-[r:CONTRADICTED_BY]->(s:Source) RETURN s.id, s.title, s.source_quality, r.page_or_folio, r.notes LIMIT $lim",
            {"cid": claim_id, "lim": lim},
        )
        return {
            "found": True,
            "latency_ms": ms,
            "claim": {
                "id": c[0],
                "subject_type": c[1],
                "subject_id": c[2],
                "predicate": c[3],
                "claim_text": c[4],
                "epistemic_category": c[5],
                "reviewer_status": c[6],
            },
            "supporting_evidence": [
                {"source_id": x[0], "source_title": x[1], "source_quality": x[2], "page_or_folio": x[3], "notes": x[4]}
                for x in supporting
            ],
            "contradictory_evidence": [
                {"source_id": x[0], "source_title": x[1], "source_quality": x[2], "page_or_folio": x[3], "notes": x[4]}
                for x in contradicting
            ],
        }

    # Query 7 — Glyph exemplar retrieval
    def get_glyph_exemplars(self, character_id: str, limit: int = 50) -> dict:
        lim = max(1, min(limit, 200))
        rows, ms = self._ro(
            """
            MATCH (c:ScriptCharacter {id: $cid})-[:HAS_VARIANT]->(g:GlyphVariant)
            OPTIONAL MATCH (g)-[:USED_DURING]->(p:HistoricalPeriod)
            OPTIONAL MATCH (g)-[:ATTESTED_IN_REGION]->(r:Region)
            RETURN g.id, g.variant_type, g.glyph_image_uri, g.shape_description, g.dating_basis, p.canonical_name, r.canonical_name, g.review_status
            LIMIT $lim
            """,
            {"cid": character_id, "lim": lim},
        )
        return {
            "latency_ms": ms,
            "character_id": character_id,
            "variants": [
                {
                    "id": x[0],
                    "variant_type": x[1],
                    "glyph_image_uri": x[2],
                    "shape_description": x[3],
                    "dating_basis": x[4],
                    "period": x[5],
                    "region": x[6],
                    "review_status": x[7],
                }
                for x in rows
            ],
        }

    # Query 8 — Phonetic relationship retrieval (source-backed only)
    def get_phonetic_relationships(self, mula_varna_id: str, limit: int = 50) -> dict:
        lim = max(1, min(limit, 200))
        rows, ms = self._ro(
            """
            MATCH (mv:MulaVarna {id: $mid})-[r:HAS_PHONETIC_REALIZATION]->(pu:PhoneticUnit)
            OPTIONAL MATCH (pu)-[r2:REALIZED_IN]->(sc:ScriptCharacter)
            RETURN pu.id, pu.canonical_identifier, pu.ipa_or_description, r.source_id, r.mapping_version, r.confidence, sc.id, sc.canonical_character
            LIMIT $lim
            """,
            {"mid": mula_varna_id, "lim": lim},
        )
        return {
            "latency_ms": ms,
            "mula_varna_id": mula_varna_id,
            "realizations": [
                {
                    "phonetic_unit_id": x[0],
                    "canonical_identifier": x[1],
                    "ipa_or_description": x[2],
                    "source_id": x[3],
                    "mapping_version": x[4],
                    "confidence": x[5],
                    "script_character_id": x[6],
                    "script_character": x[7],
                }
                for x in rows
            ],
        }

    # Query 9 — Numeric value symbolic & phonetic mapping subgraph
    def get_numeric_mapping_subgraph(self, numeric_value: int, limit: int = 60) -> dict:
        lim = max(1, min(limit, 150))
        num_id = f"numeric:{numeric_value}"
        rows, ms = self._ro(
            """
            MATCH (nv:NumericValue {id: $nid})-[r1]-(m)
            OPTIONAL MATCH (m)-[r2]->(t)
            RETURN labels(nv)[0], nv.id, coalesce(nv.canonical_name, nv.id),
                   type(r1),
                   labels(m)[0], m.id, coalesce(m.canonical_name, m.title, m.id),
                   coalesce(r1.source_id, ''), coalesce(r1.reviewer_status, ''),
                   type(r2),
                   labels(t)[0], t.id, coalesce(t.canonical_name, t.title, t.id),
                   coalesce(r2.source_id, ''), coalesce(r2.reviewer_status, '')
            LIMIT $lim
            """,
            {"nid": num_id, "lim": lim},
        )
        nodes_map: dict[str, dict] = {}
        edges: list[dict] = []
        seen_edges: set[tuple[str, str, str]] = set()
        for row in rows:
            s_key = f"{row[0]}:{row[1]}"
            m_key = f"{row[4]}:{row[5]}"
            nodes_map[s_key] = {"key": s_key, "label": row[0], "id": row[1], "title": str(row[2])[:80]}
            nodes_map[m_key] = {"key": m_key, "label": row[4], "id": row[5], "title": str(row[6])[:80]}
            ek1 = (s_key, m_key, row[3])
            if ek1 not in seen_edges:
                seen_edges.add(ek1)
                edges.append(
                    {
                        "id": f"e-{len(edges)}",
                        "source": s_key,
                        "target": m_key,
                        "type": row[3],
                        "source_id": row[7] or None,
                        "reviewer_status": row[8] or None,
                    }
                )
            if row[9] and row[10] and row[11]:
                t_key = f"{row[10]}:{row[11]}"
                nodes_map[t_key] = {"key": t_key, "label": row[10], "id": row[11], "title": str(row[12])[:80]}
                ek2 = (m_key, t_key, row[9])
                if ek2 not in seen_edges:
                    seen_edges.add(ek2)
                    edges.append(
                        {
                            "id": f"e-{len(edges)}",
                            "source": m_key,
                            "target": t_key,
                            "type": row[9],
                            "source_id": row[13] or None,
                            "reviewer_status": row[14] or None,
                        }
                    )
        return {
            "numeric_value": numeric_value,
            "latency_ms": ms,
            "nodes": list(nodes_map.values()),
            "edges": edges,
        }

    # Bounded Graph Explorer for Frontend Visualization (with Period / Language / Script / Label filters)
    def explore_graph(
        self,
        seed_label: str | None = None,
        seed_id: str | None = None,
        depth: int = 1,
        limit: int = 80,
        period_id: str | None = None,
        language_id: str | None = None,
        script_id: str | None = None,
        label_filter: str | None = None,
    ) -> dict:
        bounded_limit = max(1, min(limit, 150))
        bounded_depth = max(1, min(depth, 2))
        if not seed_label and not seed_id:
            if period_id:
                seed_label, seed_id = "HistoricalPeriod", period_id
            elif language_id:
                seed_label, seed_id = "Language", language_id
            elif script_id:
                seed_label, seed_id = "Script", script_id

        if seed_label and seed_label in ALLOWED_EXPLORE_LABELS and seed_id:
            if bounded_depth == 1:
                cypher = f"""
                MATCH (n:{seed_label} {{id: $sid}})-[r]-(m)
                RETURN labels(n)[0], n.id, coalesce(n.canonical_name, n.title, n.claim_text, n.id),
                       type(r),
                       labels(m)[0], m.id, coalesce(m.canonical_name, m.title, m.claim_text, m.id),
                       coalesce(r.source_id, ''), coalesce(r.reviewer_status, '')
                LIMIT $lim
                """
            else:
                cypher = f"""
                MATCH (n:{seed_label} {{id: $sid}})-[r1]-(m1)-[r2]-(m2)
                RETURN labels(m1)[0], m1.id, coalesce(m1.canonical_name, m1.title, m1.claim_text, m1.id),
                       type(r2),
                       labels(m2)[0], m2.id, coalesce(m2.canonical_name, m2.title, m2.claim_text, m2.id),
                       coalesce(r2.source_id, ''), coalesce(r2.reviewer_status, '')
                LIMIT $lim
                """
            rows, ms = self._ro(cypher, {"sid": seed_id, "lim": bounded_limit})
        elif label_filter and label_filter in ALLOWED_EXPLORE_LABELS:
            cypher = f"""
            MATCH (n:{label_filter})-[r]-(m)
            WHERE NOT 'SchemaMeta' IN labels(m) AND NOT 'Cell' IN labels(m)
            RETURN labels(n)[0], n.id, coalesce(n.canonical_name, n.title, n.claim_text, n.id),
                   type(r),
                   labels(m)[0], m.id, coalesce(m.canonical_name, m.title, m.claim_text, m.id),
                   coalesce(r.source_id, ''), coalesce(r.reviewer_status, '')
            LIMIT $lim
            """
            rows, ms = self._ro(cypher, {"lim": bounded_limit})
        else:
            rows, ms = self._ro(
                """
                MATCH (n)-[r]->(m)
                WHERE NOT 'SchemaMeta' IN labels(n) AND NOT 'Cell' IN labels(n) AND NOT 'Cell' IN labels(m)
                RETURN labels(n)[0], n.id, coalesce(n.canonical_name, n.title, n.claim_text, n.id),
                       type(r),
                       labels(m)[0], m.id, coalesce(m.canonical_name, m.title, m.claim_text, m.id),
                       coalesce(r.source_id, ''), coalesce(r.reviewer_status, '')
                LIMIT $lim
                """,
                {"lim": bounded_limit},
            )

        nodes_map: dict[str, dict] = {}
        edges: list[dict] = []
        for idx, row in enumerate(rows):
            src_key = f"{row[0]}:{row[1]}"
            dst_key = f"{row[4]}:{row[5]}"
            nodes_map[src_key] = {"key": src_key, "label": row[0], "id": row[1], "title": str(row[2])[:80]}
            nodes_map[dst_key] = {"key": dst_key, "label": row[4], "id": row[5], "title": str(row[6])[:80]}
            edges.append(
                {
                    "id": f"e-{idx}",
                    "source": src_key,
                    "target": dst_key,
                    "type": row[3],
                    "source_id": row[7] or None,
                    "reviewer_status": row[8] or None,
                }
            )
        return {
            "latency_ms": ms,
            "nodes": list(nodes_map.values()),
            "edges": edges,
        }
