"""Authoritative Siri Bhoovalaya Intelligence Layer Service.

Connects:
  - PostgreSQL Intelligence Memory (`intelligence_discoveries`, `intelligence_verification_history`, `intelligence_sync_runs`)
  - FalkorDB Obsidian Knowledge Graph (all 18 node types, all 19 relationship types, on-demand MatrixCell expansion)
  - Deterministic Cross-Bandha, Cross-Shloka, Phonetic, Pattern Mining & Semantic Discovery engines
  - Version-aware caching & targeted invalidation (never recalculates unchanged corpus; never resurfaces REJECTED discoveries!)
"""

from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.intelligence_models import (
    IntelligenceDiscovery,
    IntelligenceSyncRun,
    IntelligenceVerificationHistory,
)
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.decode.kannada_composer import REFERENCE_1_64_SYMBOL_TABLE, REFERENCE_BY_NUMBER
from siri_bhoovalaya.decode.specification import list_specifications
from siri_bhoovalaya.intelligence import INTELLIGENCE_ALGORITHM_VERSION
from siri_bhoovalaya.intelligence.graph.repository import IntelligenceGraphRepository
from siri_bhoovalaya.intelligence.provenance.tracker import canonical_sha256
from siri_bhoovalaya.intelligence.relationship_discovery.engine import collect_verified_chakras_and_discoveries
from siri_bhoovalaya.intelligence.scoring.metrics import WEIGHTING_PROFILES
from siri_bhoovalaya.services.cakra_digitizer import ensure_verified_chakra1_numerical_version


class IntelligenceLayerService:
    """Facade for Intelligence Memory, FalkorDB Knowledge Graph projection, and Discovery queries."""

    def __init__(self, graph_name: str | None = None) -> None:
        self.repo = IntelligenceGraphRepository(graph_name=graph_name)
        self._snapshot_cache: dict[str, dict[str, Any]] = {}

    def invalidate_cache(self, db: Session | None = None) -> dict[str, Any]:
        """Invalidate in-memory intelligence snapshots and mark sync runs stale when source data changes."""
        cleared = len(self._snapshot_cache)
        self._snapshot_cache.clear()
        invalidated_runs = 0
        if db is not None:
            invalidated_runs = (
                db.query(IntelligenceSyncRun)
                .filter(IntelligenceSyncRun.status == "COMPLETED")
                .update({"status": "INVALIDATED"})
            )
            db.commit()
        return {"memory_snapshots_cleared": cleared, "sync_runs_invalidated": invalidated_runs}

    def _current_corpus_fingerprint(self, db: Session) -> str:
        ensure_verified_chakra1_numerical_version(db)
        verified_matrices = (
            db.query(Matrix).filter(Matrix.status == "VERIFIED").order_by(Matrix.created_at.asc()).all()
        )
        items = []
        for m in verified_matrices:
            ver = (
                db.query(MatrixVersion)
                .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
                .first()
            )
            if ver:
                sha = (ver.transform_json or {}).get("content_sha256") if isinstance(ver.transform_json, dict) else ver.id
                items.append({"matrix_id": m.id, "version_id": ver.id, "version_number": ver.version_number, "content_sha": sha})
        return canonical_sha256({"algo": INTELLIGENCE_ALGORITHM_VERSION, "matrices": items, "shloka_count": 8 * len(items)})

    def ensure_synced(self, db: Session, *, force_rebuild: bool = False) -> dict[str, Any]:
        """Idempotently compute discoveries & project into FalkorDB ONLY if corpus fingerprint changed or force_rebuild."""
        t0 = time.perf_counter()
        self.repo.ensure_schema()

        fp_check = self._current_corpus_fingerprint(db)
        last_run = (
            db.query(IntelligenceSyncRun)
            .filter(
                IntelligenceSyncRun.corpus_fingerprint_sha256 == fp_check,
                IntelligenceSyncRun.algorithm_version == INTELLIGENCE_ALGORITHM_VERSION,
                IntelligenceSyncRun.status == "COMPLETED",
            )
            .order_by(IntelligenceSyncRun.created_at.desc())
            .first()
        )
        if last_run is not None and not force_rebuild:
            # Verify FalkorDB actually holds the projected nodes (guards against fresh FalkorDB restart)
            g_check = self.repo.get_global_graph(limit_nodes=5, limit_edges=5)
            if g_check["graph_totals"]["total_nodes"] >= 20:
                return {
                    "status": "CACHE_HIT_UNCHANGED",
                    "corpus_fingerprint": fp_check,
                    "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
                    "nodes_synced": last_run.nodes_synced,
                    "relationships_synced": last_run.relationships_synced,
                    "bandha_comparisons": last_run.bandha_comparisons_count,
                    "shloka_comparisons": last_run.shloka_comparisons_count,
                    "patterns_discovered": last_run.patterns_discovered_count,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }

        # Recompute deterministically from verified PostgreSQL + GraphRAG data
        dataset = collect_verified_chakras_and_discoveries(db)
        fp = dataset["corpus_fingerprint"]

        # Load existing researcher verification memory so ACCEPTED / REJECTED decisions are NEVER lost!
        existing_by_id: dict[str, IntelligenceDiscovery] = {
            row.id: row for row in db.query(IntelligenceDiscovery).all()
        }

        # Mark discoveries from obsolete source hashes as SUPERSEDED (targeted cache invalidation)
        active_disc_ids: set[str] = set()

        def _upsert_discovery(
            *,
            disc_id: str,
            discovery_type: str,
            relationship_type: str,
            source_node_id: str,
            source_node_type: str,
            target_node_id: str,
            target_node_type: str,
            puta_ids: list[str],
            chakra_ids: list[str],
            bandha_ids: list[str],
            languages: list[str],
            dimensions: dict[str, Any],
            composite_rank_score: float,
            weighting_profile: str,
            matched_elements: dict[str, Any],
            evidence_ids: list[str],
            explanation: str,
            discovery_method: str,
        ) -> IntelligenceDiscovery:
            active_disc_ids.add(disc_id)
            row = existing_by_id.get(disc_id)
            if row is not None:
                # Preserve researcher ACCEPTED / REJECTED decisions if source_content_hash is unchanged,
                # or preserve REJECTED status so rejected candidates never resurface silently!
                row.dimensions_json = dimensions
                row.composite_rank_score = composite_rank_score
                row.weighting_profile = weighting_profile
                row.matched_elements_json = matched_elements
                row.evidence_ids_json = evidence_ids
                row.explanation = explanation
                row.algorithm_version = INTELLIGENCE_ALGORITHM_VERSION
                row.source_content_hash = fp
                row.puta_ids_json = puta_ids
                row.chakra_ids_json = chakra_ids
                row.bandha_ids_json = bandha_ids
                row.languages_json = languages
                if row.verification_status == "SUPERSEDED":
                    row.verification_status = "CANDIDATE"
                return row

            new_row = IntelligenceDiscovery(
                id=disc_id,
                discovery_type=discovery_type,
                relationship_type=relationship_type,
                source_node_id=source_node_id,
                source_node_type=source_node_type,
                target_node_id=target_node_id,
                target_node_type=target_node_type,
                puta_ids_json=puta_ids,
                chakra_ids_json=chakra_ids,
                bandha_ids_json=bandha_ids,
                languages_json=languages,
                dimensions_json=dimensions,
                composite_rank_score=composite_rank_score,
                weighting_profile=weighting_profile,
                matched_elements_json=matched_elements,
                evidence_ids_json=evidence_ids,
                explanation=explanation,
                discovery_method=discovery_method,
                algorithm_version=INTELLIGENCE_ALGORITHM_VERSION,
                source_content_hash=fp,
                verification_status="CANDIDATE",
            )
            db.add(new_row)
            existing_by_id[disc_id] = new_row
            return new_row

        # Persist Cross-Bandha discoveries
        persisted_bandha_rows: list[tuple[dict[str, Any], IntelligenceDiscovery]] = []
        for bc in dataset["bandha_comparisons"]:
            row = _upsert_discovery(
                disc_id=bc["discovery_id"],
                discovery_type="BANDHA_SIMILARITY",
                relationship_type=bc["relationship_type"],
                source_node_id=bc["bandha_a"]["profile_id"],
                source_node_type="TraversalPath",
                target_node_id=bc["bandha_b"]["profile_id"],
                target_node_type="TraversalPath",
                puta_ids=bc["puta_ids"],
                chakra_ids=bc["chakra_ids"],
                bandha_ids=bc["bandha_ids"],
                languages=[],
                dimensions=bc["similarity"],
                composite_rank_score=bc["composite_rank_score"],
                weighting_profile=bc["weighting_profile"],
                matched_elements={
                    "algorithmic_relationship": bc["algorithmic_relationship"],
                    "bandha_a": bc["bandha_a"],
                    "bandha_b": bc["bandha_b"],
                    "matching_coordinate_subpaths": bc["matching_coordinate_subpaths"],
                    "matching_numerical_subsequences": bc["matching_numerical_subsequences"],
                    "shared_submatrix_regions": bc["shared_submatrix_regions"],
                },
                evidence_ids=bc["source_provenance"],
                explanation=bc["explanation"],
                discovery_method=bc["discovery_method"],
            )
            persisted_bandha_rows.append((bc, row))

        # Persist Cross-Shloka discoveries
        persisted_shloka_rows: list[tuple[dict[str, Any], IntelligenceDiscovery]] = []
        for sc in dataset["shloka_comparisons"]:
            row = _upsert_discovery(
                disc_id=sc["discovery_id"],
                discovery_type="SHLOKA_SIMILARITY",
                relationship_type=sc["relationship_type"],
                source_node_id=sc["shloka_a"],
                source_node_type="Shloka",
                target_node_id=sc["shloka_b"],
                target_node_type="Shloka",
                puta_ids=sc["puta_ids"],
                chakra_ids=sc["chakra_ids"],
                bandha_ids=sc["bandha_ids"],
                languages=sc["languages"],
                dimensions=sc["similarity"],
                composite_rank_score=sc["composite_rank_score"],
                weighting_profile=sc["weighting_profile"],
                matched_elements={
                    "match_category": sc["match_category"],
                    "is_cross_puta": sc["is_cross_puta"],
                    "shloka_a_label": sc["shloka_a_label"],
                    "shloka_a_title": sc["shloka_a_title"],
                    "shloka_b_label": sc["shloka_b_label"],
                    "shloka_b_title": sc["shloka_b_title"],
                    "shared_words": sc["shared_words"],
                    "shared_lemmas": sc["shared_lemmas"],
                    "shared_concepts": sc["shared_concepts"],
                    "shared_grammatical_markers": sc["shared_grammatical_markers"],
                    "matching_numerical_subsequences": sc["matching_numerical_subsequences"],
                    "matching_phonetic_subsequences": sc["matching_phonetic_subsequences"],
                },
                evidence_ids=sc["evidence_ids"],
                explanation=sc["explanation"],
                discovery_method=sc["discovery_method"],
            )
            persisted_shloka_rows.append((sc, row))

        # Persist top repeated numerical & phonetic pattern findings
        for npat in dataset["numerical_patterns"][:12]:
            _upsert_discovery(
                disc_id=npat["pattern_id"],
                discovery_type="REPEATED_NUMERICAL_PATTERN",
                relationship_type="SHARES_PATTERN_WITH",
                source_node_id=npat["shloka_ids"][0],
                source_node_type="Shloka",
                target_node_id=npat["shloka_ids"][-1],
                target_node_type="Shloka",
                puta_ids=npat["puta_ids"],
                chakra_ids=npat["chakra_ids"],
                bandha_ids=["CHAKRA_BANDHA"],
                languages=["Old Kannada"],
                dimensions={"numerical": round(min(1.0, npat["length"] / 8.0), 4), "shloka_coverage": round(npat["shloka_count"] / max(1, len(dataset["shlokas"])), 4)},
                composite_rank_score=round(min(1.0, npat["length"] * 0.12 + npat["shloka_count"] * 0.1), 4),
                weighting_profile="pattern_frequency_v1",
                matched_elements=npat,
                evidence_ids=npat["shloka_ids"],
                explanation=npat["explanation"],
                discovery_method="DETERMINISTIC_NUMERICAL_SUBSEQUENCE_MINING",
            )

        for ppat in dataset["phonetic_patterns"][:12]:
            _upsert_discovery(
                disc_id=ppat["pattern_id"],
                discovery_type="REPEATED_PHONETIC_PATTERN",
                relationship_type="PHONETICALLY_SIMILAR_TO",
                source_node_id=ppat["shloka_ids"][0],
                source_node_type="Shloka",
                target_node_id=ppat["shloka_ids"][-1],
                target_node_type="Shloka",
                puta_ids=ppat["puta_ids"],
                chakra_ids=[],
                bandha_ids=["CHAKRA_BANDHA"],
                languages=["Old Kannada"],
                dimensions={"phonetic": round(min(1.0, ppat["length"] / 8.0), 4), "shloka_coverage": round(ppat["shloka_count"] / max(1, len(dataset["shlokas"])), 4)},
                composite_rank_score=round(min(1.0, ppat["length"] * 0.11 + ppat["shloka_count"] * 0.1), 4),
                weighting_profile="pattern_frequency_v1",
                matched_elements=ppat,
                evidence_ids=ppat["shloka_ids"],
                explanation=ppat["explanation"],
                discovery_method="DETERMINISTIC_64_SYMBOL_PHONETIC_MINING",
            )

        # Invalidate stale CANDIDATE discoveries whose source hashes disappeared
        for did, old_row in existing_by_id.items():
            if did not in active_disc_ids and old_row.verification_status == "CANDIDATE":
                old_row.verification_status = "SUPERSEDED"

        db.flush()

        # Project complete typed Intelligence Knowledge Graph into FalkorDB
        nodes_n, rels_n = self._project_dataset_to_falkordb(
            dataset=dataset,
            persisted_bandha_rows=persisted_bandha_rows,
            persisted_shloka_rows=persisted_shloka_rows,
        )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        snapshot_summary = {
            "putas": len(dataset["putas"]),
            "chakras": len(dataset["chakras"]),
            "shlokas": len(dataset["shlokas"]),
            "vocabulary_hubs": len(dataset["vocabulary_hubs"]),
            "concept_hubs": len(dataset["concept_hubs"]),
            "bandha_geometries": dataset["bandha_summaries"],
            "repeated_numerical_patterns": dataset["numerical_patterns"],
            "repeated_phonetic_patterns": dataset["phonetic_patterns"],
            "shared_vocabulary": dataset["vocabulary_hubs"],
            "shared_concepts": dataset["concept_hubs"],
            "recommendations": dataset["recommendations"],
        }
        self._snapshot_cache[fp] = snapshot_summary
        db.add(
            IntelligenceSyncRun(
                corpus_fingerprint_sha256=fp,
                algorithm_version=INTELLIGENCE_ALGORITHM_VERSION,
                status="COMPLETED",
                nodes_synced=nodes_n,
                relationships_synced=rels_n,
                bandha_comparisons_count=len(dataset["bandha_comparisons"]),
                shloka_comparisons_count=len(dataset["shloka_comparisons"]),
                patterns_discovered_count=len(dataset["numerical_patterns"]) + len(dataset["phonetic_patterns"]),
                elapsed_ms=elapsed_ms,
                details_json=snapshot_summary,
            )
        )
        db.commit()
        return {
            "status": "SYNCED",
            "corpus_fingerprint": fp,
            "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
            "nodes_synced": nodes_n,
            "relationships_synced": rels_n,
            "bandha_comparisons": len(dataset["bandha_comparisons"]),
            "shloka_comparisons": len(dataset["shloka_comparisons"]),
            "patterns_discovered": len(dataset["numerical_patterns"]) + len(dataset["phonetic_patterns"]),
            "elapsed_ms": elapsed_ms,
        }

    def _project_dataset_to_falkordb(
        self,
        *,
        dataset: dict[str, Any],
        persisted_bandha_rows: list[tuple[dict[str, Any], IntelligenceDiscovery]],
        persisted_shloka_rows: list[tuple[dict[str, Any], IntelligenceDiscovery]],
    ) -> tuple[int, int]:
        """Project all 18 node types and verified + discovered relationships cleanly into FalkorDB."""
        self.repo.clear_intelligence_projection()
        nodes_written = 0
        rels_written = 0

        # 1. Script & Languages
        self.repo.upsert_node(
            label="Script",
            node_id="script:kannada",
            name="Kannada Script (Halagannada / Classical)",
            cluster="linguistic",
            metadata={"iso_15924": "Knda", "unicode_block": "U+0C80–U+0CFF"},
        )
        nodes_written += 1

        # 2. 64 Verified Mūla Varṇas & NumericalValues (1–64, hidden in global default unless symbol layer toggled)
        for entry in REFERENCE_1_64_SYMBOL_TABLE:
            n_id = f"numval:{entry.numeric_value}"
            m_id = f"mvar:{entry.numeric_value}"
            self.repo.upsert_node(
                label="NumericalValue",
                node_id=n_id,
                name=f"#{entry.numeric_value}",
                cluster="symbol_table_64",
                metadata={"numeric_id": entry.numeric_value, "source_page": "p.38"},
            )
            self.repo.upsert_node(
                label="MulaVarna",
                node_id=m_id,
                name=f"{entry.kannada} ({entry.transliteration})",
                cluster="symbol_table_64",
                verification_status=entry.verification_status,
                metadata={
                    "numeric_id": entry.numeric_value,
                    "kannada": entry.kannada,
                    "transliteration": entry.transliteration,
                    "category": entry.category,
                    "source_page": "p.38",
                },
            )
            self.repo.upsert_relationship(
                edge_id=f"e:map:{entry.numeric_value}",
                source_id=n_id,
                target_id=m_id,
                rel_type="MAPS_TO_MULA_VARNA",
                edge_category="VERIFIED",
                explanation=f"Verified printed p.38 64-symbol mapping: #{entry.numeric_value} -> {entry.kannada} (/{entry.transliteration}/).",
                source_ids=["SRC_REF_64_SYMBOLS_P38"],
            )
            nodes_written += 2
            rels_written += 1

        # 3. Documented Bandhas
        for bspec in list_specifications():
            if bspec.get("rule_status") != "ESTABLISHED":
                continue
            mid = bspec["method_id"]
            self.repo.upsert_node(
                label="Bandha",
                node_id=f"bandha:{mid}",
                name=bspec["name"],
                cluster="bandha",
                bandha_id=mid,
                metadata={
                    "method_id": mid,
                    "rule_status": bspec["rule_status"],
                    "historical_source": bspec.get("historical_source"),
                    "source_page_reference": bspec.get("source_page_reference"),
                    "traversal_definition": bspec.get("traversal_definition"),
                },
            )
            nodes_written += 1

        # 4. Putas & Chakras
        for p in dataset["putas"]:
            self.repo.upsert_node(
                label="Puta",
                node_id=p["id"],
                name=p["name"],
                cluster=p["id"],
                puta_id=p["id"],
                metadata={
                    "adhyaya": p["adhyaya"],
                    "puta_number": p["puta_number"],
                    "printed_page": p["printed_page"],
                    "chakra_ids": p["chakra_ids"],
                },
            )
            nodes_written += 1

        for ch in dataset["chakras"]:
            self.repo.upsert_node(
                label="Chakra",
                node_id=ch["id"],
                name=ch["name"],
                cluster=ch["puta_id"],
                puta_id=ch["puta_id"],
                chakra_id=ch["id"],
                metadata={
                    "matrix_id": ch["matrix_id"],
                    "matrix_version_id": ch["matrix_version_id"],
                    "active_version": ch["active_version"],
                    "rows": ch["rows"],
                    "columns": ch["columns"],
                    "cell_count": ch["cell_count"],
                    "content_sha256": ch["content_sha256"],
                    "immutable": True,
                },
            )
            nodes_written += 1
            self.repo.upsert_relationship(
                edge_id=f"e:puta_chakra:{ch['puta_id']}:{ch['id']}",
                source_id=ch["puta_id"],
                target_id=ch["id"],
                rel_type="CONTAINS_CHAKRA",
                edge_category="VERIFIED",
                explanation=f"{ch['puta_id']} contains verified {ch['rows']}×{ch['columns']} immutable numerical {ch['name']}.",
                source_ids=[ch["matrix_version_id"]],
            )
            rels_written += 1

            for b_id in ("CHAKRA_BANDHA", "SHRENI_BANDHA", "NAVAMANKA_BANDHA"):
                self.repo.upsert_relationship(
                    edge_id=f"e:chakra_bandha:{ch['id']}:{b_id}",
                    source_id=ch["id"],
                    target_id=f"bandha:{b_id}",
                    rel_type="USES_BANDHA",
                    edge_category="VERIFIED",
                    explanation=f"Verified Bandha {b_id} is executable on {ch['name']}.",
                    source_ids=[ch["matrix_version_id"]],
                )
                rels_written += 1

        # 5. Bandha TraversalPaths
        for prof, summ in zip(dataset["bandha_profiles"], dataset["bandha_summaries"]):
            self.repo.upsert_node(
                label="TraversalPath",
                node_id=prof.profile_id,
                name=f"{prof.bandha_name} ({prof.direction} · R{prof.start_coord[0]},C{prof.start_coord[1]} · {len(prof.coords)} cells)",
                cluster=prof.puta_id,
                puta_id=prof.puta_id,
                chakra_id=prof.chakra_id,
                bandha_id=prof.bandha_id,
                metadata=summ,
            )
            nodes_written += 1
            self.repo.upsert_relationship(
                edge_id=f"e:ch_tp:{prof.profile_id}",
                source_id=prof.chakra_id,
                target_id=prof.profile_id,
                rel_type="HAS_TRAVERSAL_PATH",
                edge_category="VERIFIED",
                explanation=f"Deterministic traversal path on {prof.chakra_id} using {prof.bandha_name}.",
                source_ids=[prof.matrix_version_id],
            )
            self.repo.upsert_relationship(
                edge_id=f"e:b_tp:{prof.profile_id}",
                source_id=f"bandha:{prof.bandha_id}",
                target_id=prof.profile_id,
                rel_type="HAS_TRAVERSAL_PATH",
                edge_category="VERIFIED",
                explanation=f"Bandha {prof.bandha_name} generates traversal path {prof.profile_id}.",
                source_ids=[prof.matrix_version_id],
            )
            rels_written += 2

        # 6. Verified Shlokas, PhoneticSequences, Words, Lemmas, Languages, Concepts, Sources, Passages & Interpretations
        seen_nodes: set[str] = set()
        seen_edges: set[str] = set()

        for sh in dataset["shlokas"]:
            # Dedicated Shloka TraversalPath
            self.repo.upsert_node(
                label="TraversalPath",
                node_id=sh.traversal_path_id,
                name=f"Path: {sh.label} (#{sh.step_start}–#{sh.step_end})",
                cluster=sh.puta_id,
                puta_id=sh.puta_id,
                chakra_id=sh.chakra_id,
                bandha_id=sh.bandha_id,
                metadata={
                    "step_start": sh.step_start,
                    "step_end": sh.step_end,
                    "cell_count": len(sh.coords),
                    "start_coord": {"row": sh.coords[0][0], "col": sh.coords[0][1]} if sh.coords else None,
                    "end_coord": {"row": sh.coords[-1][0], "col": sh.coords[-1][1]} if sh.coords else None,
                    "color_hex": sh.color_hex,
                },
            )
            nodes_written += 1
            self.repo.upsert_relationship(
                edge_id=f"e:ch_stp:{sh.traversal_path_id}",
                source_id=sh.chakra_id,
                target_id=sh.traversal_path_id,
                rel_type="HAS_TRAVERSAL_PATH",
                edge_category="VERIFIED",
                explanation=f"Source colour-coded traversal segment {sh.label} on {sh.chakra_id}.",
                source_ids=[sh.matrix_version_id],
            )
            rels_written += 1

            # PhoneticSequence node
            pseq_id = f"pseq:{sh.shloka_id}"
            self.repo.upsert_node(
                label="PhoneticSequence",
                node_id=pseq_id,
                name=f"Phonetics: {sh.label} ({len(sh.syllables)} syl)",
                cluster=sh.puta_id,
                puta_id=sh.puta_id,
                chakra_id=sh.chakra_id,
                bandha_id=sh.bandha_id,
                metadata={
                    "numeric_sequence_sample": sh.numeric_sequence[:30],
                    "numeric_length": len(sh.numeric_sequence),
                    "mula_varna_preview": "".join(sh.mula_varna_sequence[:32]),
                    "phonetic_tokens_preview": "-".join(sh.normalized_phonetic_tokens[:32]),
                    "syllable_count": len(sh.syllables),
                    "cv_pattern": sh.cv_pattern[:64],
                },
            )
            nodes_written += 1
            self.repo.upsert_relationship(
                edge_id=f"e:tp_pseq:{pseq_id}",
                source_id=sh.traversal_path_id,
                target_id=pseq_id,
                rel_type="PRODUCES_SEQUENCE",
                edge_category="VERIFIED",
                explanation=f"Deterministic 64 Mūla Varṇa phonetic sequence extracted along {sh.label}.",
                source_ids=[sh.matrix_version_id, "SRC_REF_64_SYMBOLS_P38"],
            )
            rels_written += 1

            # Shloka node (rich metadata for Obsidian Side Panel!)
            self.repo.upsert_node(
                label="Shloka",
                node_id=sh.shloka_id,
                name=sh.title,
                cluster=sh.puta_id,
                puta_id=sh.puta_id,
                chakra_id=sh.chakra_id,
                bandha_id=sh.bandha_id,
                language=", ".join(sh.languages),
                verification_status=sh.verification_status,
                metadata={
                    "label": sh.label,
                    "title": sh.title,
                    "decoded_kannada": sh.decoded_kannada,
                    "published_witness_kannada": sh.published_witness_kannada,
                    "transliteration": sh.transliteration,
                    "english_meaning": sh.english_meaning,
                    "historical_context": sh.historical_context,
                    "puta_id": sh.puta_id,
                    "chakra_id": sh.chakra_id,
                    "bandha_id": sh.bandha_id,
                    "step_start": sh.step_start,
                    "step_end": sh.step_end,
                    "start_coord": {"row": sh.coords[0][0], "col": sh.coords[0][1]} if sh.coords else None,
                    "end_coord": {"row": sh.coords[-1][0], "col": sh.coords[-1][1]} if sh.coords else None,
                    "color_hex": sh.color_hex,
                    "numeric_sequence": sh.numeric_sequence,
                    "phonetic_sequence": "-".join(sh.normalized_phonetic_tokens),
                    "languages": sh.languages,
                    "alternative_interpretations": sh.alternative_interpretations,
                },
            )
            nodes_written += 1
            self.repo.upsert_relationship(
                edge_id=f"e:tp_sh:{sh.shloka_id}",
                source_id=sh.traversal_path_id,
                target_id=sh.shloka_id,
                rel_type="FORMS_SHLOKA",
                edge_category="VERIFIED",
                explanation=f"Traversal {sh.label} (#{sh.step_start}–#{sh.step_end}) composes {sh.title}.",
                source_ids=[sh.matrix_version_id],
            )
            self.repo.upsert_relationship(
                edge_id=f"e:pseq_sh:{sh.shloka_id}",
                source_id=pseq_id,
                target_id=sh.shloka_id,
                rel_type="FORMS_SHLOKA",
                edge_category="VERIFIED",
                explanation=f"Kannada Unicode NFC orthographic composition of {pseq_id} forms {sh.title}.",
                source_ids=["SRC_REF_64_SYMBOLS_P38"],
            )
            self.repo.upsert_relationship(
                edge_id=f"e:sh_ch:{sh.shloka_id}",
                source_id=sh.shloka_id,
                target_id=sh.chakra_id,
                rel_type="DERIVED_FROM",
                edge_category="VERIFIED",
                explanation=f"{sh.title} is deterministically decoded from verified immutable {sh.chakra_id}.",
                source_ids=[sh.matrix_version_id],
            )
            rels_written += 3

            # SemanticInterpretation node
            if sh.english_meaning:
                si_id = f"sinterp:{sh.shloka_id}"
                self.repo.upsert_node(
                    label="SemanticInterpretation",
                    node_id=si_id,
                    name=f"Meaning: {sh.label}",
                    cluster=sh.puta_id,
                    puta_id=sh.puta_id,
                    chakra_id=sh.chakra_id,
                    bandha_id=sh.bandha_id,
                    language=", ".join(sh.languages),
                    metadata={
                        "shloka_id": sh.shloka_id,
                        "english_meaning": sh.english_meaning,
                        "historical_context": sh.historical_context,
                        "transliteration": sh.transliteration,
                    },
                )
                nodes_written += 1
                self.repo.upsert_relationship(
                    edge_id=f"e:si_sh:{si_id}",
                    source_id=si_id,
                    target_id=sh.shloka_id,
                    rel_type="DERIVED_FROM",
                    edge_category="HISTORICAL_EVIDENCE",
                    explanation=f"FalkorDB GraphRAG historical semantic interpretation of {sh.title}.",
                    source_ids=[str(e.get("citation_id")) for e in sh.sources_and_evidence[:5] if e.get("citation_id")],
                )
                rels_written += 1
            else:
                si_id = None

            # Language links
            for lang_name in sh.languages:
                lid = f"lang:{lang_name.lower().replace(' ', '_')}"
                if lid not in seen_nodes:
                    seen_nodes.add(lid)
                    self.repo.upsert_node(
                        label="Language",
                        node_id=lid,
                        name=lang_name,
                        cluster="linguistic",
                        language=lang_name,
                        metadata={"language": lang_name},
                    )
                    nodes_written += 1
                eid_l = f"e:sh_lang:{sh.shloka_id}:{lid}"
                self.repo.upsert_relationship(
                    edge_id=eid_l,
                    source_id=sh.shloka_id,
                    target_id=lid,
                    rel_type="BELONGS_TO_LANGUAGE",
                    edge_category="HISTORICAL_EVIDENCE",
                    explanation=f"Attested historical lexical evidence links {sh.title} to {lang_name}.",
                )
                rels_written += 1

            # Attested Words & Lemmas
            for w in sh.word_meanings:
                if w.get("evidence_status") == "UNRESOLVED_NO_HISTORICAL_ATTESTATION":
                    continue
                norm_w = str(w.get("normalized_form") or w.get("original_word") or "").strip()
                lemma = str(w.get("candidate_lemma") or w.get("lemma") or norm_w).strip()
                w_lang = str(w.get("language") or "Old Kannada")
                if not norm_w:
                    continue
                wid = f"word:{norm_w}"
                if wid not in seen_nodes:
                    seen_nodes.add(wid)
                    self.repo.upsert_node(
                        label="Word",
                        node_id=wid,
                        name=f"{norm_w} ({w.get('transliteration') or lemma})",
                        cluster="lexical",
                        language=w_lang,
                        metadata={
                            "word": norm_w,
                            "transliteration": w.get("transliteration"),
                            "part_of_speech": w.get("part_of_speech"),
                            "historical_meaning": w.get("historical_meaning"),
                            "supporting_source": w.get("supporting_source"),
                        },
                    )
                    nodes_written += 1
                e_cw = f"e:sh_w:{sh.shloka_id}:{wid}"
                if e_cw not in seen_edges:
                    seen_edges.add(e_cw)
                    self.repo.upsert_relationship(
                        edge_id=e_cw,
                        source_id=sh.shloka_id,
                        target_id=wid,
                        rel_type="CONTAINS_WORD",
                        edge_category="VERIFIED",
                        explanation=f"{sh.title} contains attested word '{norm_w}' (surface: '{w.get('original_word')}').",
                        source_ids=[str(w.get("source_id"))] if w.get("source_id") else [],
                    )
                    rels_written += 1

                if lemma:
                    lmid = f"lemma:{lemma}"
                    if lmid not in seen_nodes:
                        seen_nodes.add(lmid)
                        self.repo.upsert_node(
                            label="Lemma",
                            node_id=lmid,
                            name=f"{lemma} [{w_lang}]",
                            cluster="lexical",
                            language=w_lang,
                            metadata={
                                "lemma": lemma,
                                "root_word": w.get("root_word"),
                                "language": w_lang,
                                "historical_meaning": w.get("historical_meaning"),
                            },
                        )
                        nodes_written += 1
                    e_wl = f"e:w_lm:{wid}:{lmid}"
                    if e_wl not in seen_edges:
                        seen_edges.add(e_wl)
                        self.repo.upsert_relationship(
                            edge_id=e_wl,
                            source_id=wid,
                            target_id=lmid,
                            rel_type="HAS_LEMMA",
                            edge_category="HISTORICAL_EVIDENCE",
                            explanation=f"Dictionary attestation maps '{norm_w}' to lemma '{lemma}' ({w.get('supporting_source') or w_lang}).",
                            source_ids=[str(w.get("source_id"))] if w.get("source_id") else [],
                        )
                        rels_written += 1

                # Word -> HistoricalSource
                src_id = w.get("source_id")
                if src_id:
                    hsrc_id = f"hsrc:{src_id}"
                    if hsrc_id not in seen_nodes:
                        seen_nodes.add(hsrc_id)
                        self.repo.upsert_node(
                            label="HistoricalSource",
                            node_id=hsrc_id,
                            name=str(w.get("source_title") or src_id),
                            cluster="evidence",
                            language=w_lang,
                            metadata={
                                "source_id": src_id,
                                "title": w.get("source_title"),
                                "author": w.get("source_author"),
                            },
                        )
                        nodes_written += 1
                    e_ws = f"e:w_src:{wid}:{hsrc_id}"
                    if e_ws not in seen_edges:
                        seen_edges.add(e_ws)
                        self.repo.upsert_relationship(
                            edge_id=e_ws,
                            source_id=wid,
                            target_id=hsrc_id,
                            rel_type="SUPPORTED_BY",
                            edge_category="HISTORICAL_EVIDENCE",
                            explanation=f"Attested in {w.get('supporting_source') or src_id}.",
                            source_ids=[str(src_id)],
                        )
                        rels_written += 1

            # Concepts
            for c in sh.concepts:
                cid = c["concept_id"]
                if cid not in seen_nodes:
                    seen_nodes.add(cid)
                    self.repo.upsert_node(
                        label="Concept",
                        node_id=cid,
                        name=c["name"],
                        cluster="semantic",
                        metadata=c,
                    )
                    nodes_written += 1
                e_sc = f"e:sh_c:{sh.shloka_id}:{cid}"
                if e_sc not in seen_edges:
                    seen_edges.add(e_sc)
                    self.repo.upsert_relationship(
                        edge_id=e_sc,
                        source_id=sh.shloka_id,
                        target_id=cid,
                        rel_type="EXPRESSES_CONCEPT",
                        edge_category="HISTORICAL_EVIDENCE",
                        explanation=f"{sh.title} expresses '{c['name']}' via {', '.join(c.get('trigger_words') or [])}.",
                        source_ids=[c.get("source_reference")] if c.get("source_reference") else [],
                    )
                    rels_written += 1

            # HistoricalPassages & HistoricalSources from FalkorDB GraphRAG evidence
            for ev in sh.sources_and_evidence[:6]:
                cit_id = str(ev.get("citation_id") or "")
                src_id = str(ev.get("source_id") or "")
                if src_id:
                    hsrc_id = f"hsrc:{src_id}"
                    if hsrc_id not in seen_nodes:
                        seen_nodes.add(hsrc_id)
                        self.repo.upsert_node(
                            label="HistoricalSource",
                            node_id=hsrc_id,
                            name=str(ev.get("source_title") or src_id),
                            cluster="evidence",
                            metadata={
                                "source_id": src_id,
                                "title": ev.get("source_title"),
                                "author": ev.get("author_or_editor"),
                                "historical_period": ev.get("historical_period"),
                            },
                        )
                        nodes_written += 1
                if cit_id and ev.get("retrieval_channel") in ("FALKORDB_PRIMARY_SHLOKA_WITNESS", "FALKORDB_PHILOSOPHICAL_COMMENTARY"):
                    hpass_id = f"hpass:{cit_id}"
                    if hpass_id not in seen_nodes:
                        seen_nodes.add(hpass_id)
                        self.repo.upsert_node(
                            label="HistoricalPassage",
                            node_id=hpass_id,
                            name=f"{ev.get('page_or_folio') or cit_id}",
                            cluster="evidence",
                            metadata={
                                "citation_id": cit_id,
                                "source_id": src_id,
                                "source_title": ev.get("source_title"),
                                "page_or_folio": ev.get("page_or_folio"),
                                "retrieved_passage": ev.get("retrieved_passage"),
                                "evidence_category": ev.get("evidence_category"),
                            },
                        )
                        nodes_written += 1
                    if si_id:
                        e_sip = f"e:si_hp:{si_id}:{hpass_id}"
                        if e_sip not in seen_edges:
                            seen_edges.add(e_sip)
                            self.repo.upsert_relationship(
                                edge_id=e_sip,
                                source_id=si_id,
                                target_id=hpass_id,
                                rel_type="SUPPORTED_BY",
                                edge_category="HISTORICAL_EVIDENCE",
                                explanation=f"Semantic interpretation supported by {ev.get('source_title')} ({ev.get('page_or_folio')}).",
                                source_ids=[cit_id, src_id],
                            )
                            rels_written += 1
                    e_shp = f"e:sh_hp:{sh.shloka_id}:{hpass_id}"
                    if e_shp not in seen_edges:
                        seen_edges.add(e_shp)
                        self.repo.upsert_relationship(
                            edge_id=e_shp,
                            source_id=sh.shloka_id,
                            target_id=hpass_id,
                            rel_type="SUPPORTED_BY",
                            edge_category="HISTORICAL_EVIDENCE",
                            explanation=f"Textual/philosophical witness for {sh.title}: {ev.get('page_or_folio')}.",
                            source_ids=[cit_id, src_id],
                        )
                        rels_written += 1

        # 7. Cross-Bandha Discovered Relationships (preserve researcher ACCEPTED / REJECTED status!)
        for bc, row in persisted_bandha_rows:
            if bc["composite_rank_score"] < 0.15:
                continue
            ecat = (
                "COMPUTED_SIMILARITY"
                if row.verification_status == "ACCEPTED"
                else ("CONTRADICTED" if row.verification_status == "REJECTED" else "CANDIDATE")
            )
            self.repo.upsert_relationship(
                edge_id=f"e:{row.id}",
                source_id=bc["bandha_a"]["profile_id"],
                target_id=bc["bandha_b"]["profile_id"],
                rel_type="SHARES_PATTERN_WITH",
                edge_category=ecat,
                verification_status=row.verification_status,
                score=bc["composite_rank_score"],
                dimensions=bc["similarity"],
                explanation=bc["explanation"],
                discovery_id=row.id,
                discovery_method=bc["discovery_method"],
                source_ids=bc["source_provenance"],
                algorithm_version=INTELLIGENCE_ALGORITHM_VERSION,
            )
            rels_written += 1

        # 8. Cross-Shloka Discovered Relationships (multi-edge by strongest genuine evidence type)
        for sc, row in persisted_shloka_rows:
            sim = sc["similarity"]
            has_signal = (
                sc["composite_rank_score"] >= 0.15
                or len(sc["shared_words"]) >= 1
                or len(sc["shared_concepts"]) >= 1
                or sim["numerical"] >= 0.25
                or sim["phonetic"] >= 0.25
            )
            if not has_signal:
                continue
            ecat = (
                "COMPUTED_SIMILARITY"
                if row.verification_status == "ACCEPTED"
                else ("CONTRADICTED" if row.verification_status == "REJECTED" else "CANDIDATE")
            )
            self.repo.upsert_relationship(
                edge_id=f"e:{row.id}",
                source_id=sc["shloka_a"],
                target_id=sc["shloka_b"],
                rel_type=sc["relationship_type"],
                edge_category=ecat,
                verification_status=row.verification_status,
                score=sc["composite_rank_score"],
                dimensions=sim,
                explanation=sc["explanation"],
                discovery_id=row.id,
                discovery_method=sc["discovery_method"],
                source_ids=sc["evidence_ids"],
                algorithm_version=INTELLIGENCE_ALGORITHM_VERSION,
            )
            rels_written += 1

            # Also emit dedicated PHONETICALLY_SIMILAR_TO or NUMERICALLY_SIMILAR_TO edges when high
            if sim["phonetic"] >= 0.30 and sc["relationship_type"] != "PHONETICALLY_SIMILAR_TO":
                self.repo.upsert_relationship(
                    edge_id=f"e:phon:{row.id}",
                    source_id=sc["shloka_a"],
                    target_id=sc["shloka_b"],
                    rel_type="PHONETICALLY_SIMILAR_TO",
                    edge_category=ecat,
                    verification_status=row.verification_status,
                    score=sim["phonetic"],
                    dimensions={"phonetic": sim["phonetic"]},
                    explanation=f"64 Mūla Varṇa phonetic similarity ({sim['phonetic']:.2f}) between {sc['shloka_a_title']} and {sc['shloka_b_title']}.",
                    discovery_id=row.id,
                    discovery_method="DETERMINISTIC_64_SYMBOL_PHONETIC_COMPARISON",
                    source_ids=sc["evidence_ids"],
                    algorithm_version=INTELLIGENCE_ALGORITHM_VERSION,
                )
                rels_written += 1

            if sim["semantic"] >= 0.35 and len(sc["shared_concepts"]) >= 1 and sc["relationship_type"] != "SEMANTICALLY_RELATED_TO":
                self.repo.upsert_relationship(
                    edge_id=f"e:sem:{row.id}",
                    source_id=sc["shloka_a"],
                    target_id=sc["shloka_b"],
                    rel_type="SEMANTICALLY_RELATED_TO",
                    edge_category=ecat,
                    verification_status=row.verification_status,
                    score=sim["semantic"],
                    dimensions={"semantic": sim["semantic"], "historical": sim["historical"]},
                    explanation=(
                        f"Semantic concept link ({sim['semantic']:.2f}) via shared concepts: "
                        + ", ".join(c["name"] for c in sc["shared_concepts"][:4])
                    ),
                    discovery_id=row.id,
                    discovery_method="FALKORDB_GRAPHRAG_CONCEPT_AND_VECTOR_SIMILARITY",
                    source_ids=sc["evidence_ids"],
                    algorithm_version=INTELLIGENCE_ALGORITHM_VERSION,
                )
                rels_written += 1

        # 9. Top Repeated Numerical Patterns as ResearchFinding nodes
        for npat in dataset["numerical_patterns"][:8]:
            fid = f"finding:{npat['pattern_id']}"
            self.repo.upsert_node(
                label="ResearchFinding",
                node_id=fid,
                name=f"Pattern {npat['numeric_subsequence']} ({npat['shloka_count']} ślokas)",
                cluster="discovery",
                verification_status="CANDIDATE",
                metadata=npat,
            )
            nodes_written += 1
            for sid in npat["shloka_ids"]:
                self.repo.upsert_relationship(
                    edge_id=f"e:find_sh:{fid}:{sid}",
                    source_id=fid,
                    target_id=sid,
                    rel_type="DERIVED_FROM",
                    edge_category="CANDIDATE",
                    verification_status="CANDIDATE",
                    score=round(min(1.0, npat["length"] / 8.0), 4),
                    explanation=npat["explanation"],
                    discovery_id=npat["pattern_id"],
                    discovery_method="DETERMINISTIC_NUMERICAL_SUBSEQUENCE_MINING",
                    source_ids=[sid],
                )
                rels_written += 1

        return nodes_written, rels_written

    def expand_matrix_cells_for_node(
        self,
        db: Session,
        *,
        node_id: str,
        limit: int = 40,
    ) -> dict[str, Any]:
        """On-demand Local Graph expansion adding MatrixCell nodes + TRAVERSES_CELL edges for a TraversalPath/Shloka."""
        self.ensure_synced(db)
        details = self.repo.get_node_details(node_id)
        node = details["node"]
        meta = node.get("metadata") or {}
        chakra_id = node.get("chakra_id") or meta.get("chakra_id")
        if not chakra_id or not str(chakra_id).startswith("chakra:"):
            raise LookupError("MatrixCell expansion requires a Shloka, TraversalPath, or Chakra node.")

        matrix_id = str(chakra_id).split("chakra:", 1)[1]
        m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
        if m is None:
            raise LookupError(f"Underlying Chakra matrix '{matrix_id}' not found.")
        ver = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
            .first()
        )
        if ver is None:
            raise LookupError("Active matrix version not found.")

        cell_rows = (
            db.query(MatrixCell)
            .filter(MatrixCell.matrix_version_id == ver.id)
            .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
            .limit(min(max(limit, 1), 108))
            .all()
        )
        created_cells = 0
        for c in cell_rows:
            val = c.accepted_value if c.accepted_value is not None else c.raw_ocr
            cid = f"mcell:{m.id}:{c.row_number}_{c.column_number}"
            num_int = int(val) if (val and str(val).isdigit()) else None
            akshara = REFERENCE_BY_NUMBER[num_int].kannada if (num_int in REFERENCE_BY_NUMBER) else None
            self.repo.upsert_node(
                label="MatrixCell",
                node_id=cid,
                name=f"(R{c.row_number},C{c.column_number}) = {val}" + (f" [{akshara}]" if akshara else ""),
                cluster=node.get("puta_id") or chakra_id,
                puta_id=node.get("puta_id"),
                chakra_id=chakra_id,
                metadata={
                    "row": c.row_number,
                    "col": c.column_number,
                    "value": val,
                    "akshara": akshara,
                    "review_status": c.review_status,
                },
            )
            self.repo.upsert_relationship(
                edge_id=f"e:trav:{node_id}:{cid}",
                source_id=node_id,
                target_id=cid,
                rel_type="TRAVERSES_CELL",
                edge_category="VERIFIED",
                explanation=f"Verified cell (R{c.row_number}, C{c.column_number}) = {val} in {chakra_id}.",
                source_ids=[ver.id],
            )
            created_cells += 1

        local = self.repo.get_local_graph(center_node_id=node_id, depth=1, include_cells=True, limit_nodes=limit + 60)
        return {
            "expanded_cells_count": created_cells,
            "local_graph": local,
        }

    def verify_discovery(
        self,
        db: Session,
        *,
        discovery_id: str,
        decision: str,
        reviewer_id: str,
        note: str | None = None,
        evidence_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Persist researcher ACCEPT / REJECT decision with immutable audit trail & sync to FalkorDB."""
        self.ensure_synced(db)
        norm_dec = decision.upper().strip()
        if norm_dec not in ("ACCEPTED", "REJECTED", "CANDIDATE"):
            raise ValueError("Decision must be ACCEPTED, REJECTED, or CANDIDATE.")

        row = db.query(IntelligenceDiscovery).filter(IntelligenceDiscovery.id == discovery_id).first()
        if row is None:
            raise LookupError(f"Discovery '{discovery_id}' not found.")

        prev_status = row.verification_status
        row.verification_status = norm_dec
        row.verified_by = reviewer_id
        row.verification_note = note
        row.verified_at = datetime.now(timezone.utc)
        if evidence_ids:
            merged = sorted(set((row.evidence_ids_json or []) + list(evidence_ids)))
            row.evidence_ids_json = merged

        db.add(
            IntelligenceVerificationHistory(
                discovery_id=row.id,
                previous_status=prev_status,
                new_status=norm_dec,
                reviewer_id=reviewer_id,
                note=note,
                evidence_ids_json=evidence_ids or row.evidence_ids_json,
                algorithm_version=row.algorithm_version,
                source_content_hash=row.source_content_hash,
            )
        )
        db.commit()

        edges_updated = self.repo.update_discovery_edge_status(
            discovery_id=row.id,
            verification_status=norm_dec,
            reviewer_note=note,
        )
        return {
            "discovery_id": row.id,
            "previous_status": prev_status,
            "verification_status": row.verification_status,
            "verified_by": row.verified_by,
            "verification_note": row.verification_note,
            "verified_at": row.verified_at.isoformat() if row.verified_at else None,
            "falkordb_edges_updated": edges_updated,
        }

    def list_discoveries(
        self,
        db: Session,
        *,
        discovery_type: str | None = None,
        puta_id: str | None = None,
        chakra_id: str | None = None,
        bandha_id: str | None = None,
        language: str | None = None,
        similarity_type: str | None = None,
        min_confidence: float = 0.0,
        verification_status: str | None = None,
        include_rejected: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Query persisted Intelligence Memory with full multi-facet researcher filtering."""
        self.ensure_synced(db)
        q = db.query(IntelligenceDiscovery)
        if discovery_type:
            q = q.filter(IntelligenceDiscovery.discovery_type == discovery_type.upper())
        if verification_status:
            q = q.filter(IntelligenceDiscovery.verification_status == verification_status.upper())
        elif not include_rejected:
            q = q.filter(IntelligenceDiscovery.verification_status.notin_(["REJECTED", "SUPERSEDED"]))
        else:
            q = q.filter(IntelligenceDiscovery.verification_status != "SUPERSEDED")

        rows = q.order_by(IntelligenceDiscovery.composite_rank_score.desc(), IntelligenceDiscovery.id.asc()).all()
        filtered: list[dict[str, Any]] = []
        for r in rows:
            if puta_id and puta_id not in (r.puta_ids_json or []):
                continue
            if chakra_id and chakra_id not in (r.chakra_ids_json or []):
                continue
            if bandha_id and bandha_id not in (r.bandha_ids_json or []):
                continue
            if language and not any(language.lower() in str(lg).lower() for lg in (r.languages_json or [])):
                continue
            dims = r.dimensions_json or {}
            score_check = float(dims.get(similarity_type, r.composite_rank_score)) if similarity_type else float(r.composite_rank_score)
            if score_check < min_confidence:
                continue
            filtered.append(
                {
                    "discovery_id": r.id,
                    "discovery_type": r.discovery_type,
                    "relationship_type": r.relationship_type,
                    "source_node_id": r.source_node_id,
                    "source_node_type": r.source_node_type,
                    "target_node_id": r.target_node_id,
                    "target_node_type": r.target_node_type,
                    "puta_ids": r.puta_ids_json or [],
                    "chakra_ids": r.chakra_ids_json or [],
                    "bandha_ids": r.bandha_ids_json or [],
                    "languages": r.languages_json or [],
                    "similarity": dims,
                    "composite_rank_score": r.composite_rank_score,
                    "weighting_profile": r.weighting_profile,
                    "matched_elements": r.matched_elements_json or {},
                    "evidence_ids": r.evidence_ids_json or [],
                    "explanation": r.explanation,
                    "discovery_method": r.discovery_method,
                    "algorithm_version": r.algorithm_version,
                    "source_content_hash": r.source_content_hash,
                    "verification_status": r.verification_status,
                    "verified_by": r.verified_by,
                    "verification_note": r.verification_note,
                    "verified_at": r.verified_at.isoformat() if r.verified_at else None,
                }
            )

        if similarity_type:
            filtered.sort(key=lambda item: -float(item["similarity"].get(similarity_type, 0.0)))

        total = len(filtered)
        page_items = filtered[offset : offset + min(max(limit, 1), 200)]
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "weighting_profiles": WEIGHTING_PROFILES,
            "items": page_items,
        }

    def _get_cached_snapshot(self, db: Session, fp: str) -> dict[str, Any]:
        if fp in self._snapshot_cache:
            return self._snapshot_cache[fp]
        run = (
            db.query(IntelligenceSyncRun)
            .filter(
                IntelligenceSyncRun.corpus_fingerprint_sha256 == fp,
                IntelligenceSyncRun.status == "COMPLETED",
            )
            .order_by(IntelligenceSyncRun.created_at.desc())
            .first()
        )
        if run is not None and isinstance(run.details_json, dict) and "shared_vocabulary" in run.details_json:
            self._snapshot_cache[fp] = run.details_json
            return run.details_json
        # Fallback if an old run record lacks embedded snapshot
        dataset = collect_verified_chakras_and_discoveries(db)
        snap = {
            "putas": len(dataset["putas"]),
            "chakras": len(dataset["chakras"]),
            "shlokas": len(dataset["shlokas"]),
            "bandha_geometries": dataset["bandha_summaries"],
            "repeated_numerical_patterns": dataset["numerical_patterns"],
            "repeated_phonetic_patterns": dataset["phonetic_patterns"],
            "shared_vocabulary": dataset["vocabulary_hubs"],
            "shared_concepts": dataset["concept_hubs"],
            "recommendations": dataset["recommendations"],
        }
        self._snapshot_cache[fp] = snap
        return snap

    def get_shared_words(self, db: Session, *, language: str | None = None, min_shlokas: int = 2) -> dict[str, Any]:
        sync_info = self.ensure_synced(db)
        snap = self._get_cached_snapshot(db, sync_info["corpus_fingerprint"])
        items = list(snap.get("shared_vocabulary") or [])
        if language:
            items = [x for x in items if language.lower() in str(x.get("language") or "").lower()]
        items = [x for x in items if int(x.get("shloka_count", 0)) >= min_shlokas]
        return {"total": len(items), "items": items}

    def get_shared_concepts(self, db: Session, *, min_shlokas: int = 2) -> dict[str, Any]:
        sync_info = self.ensure_synced(db)
        snap = self._get_cached_snapshot(db, sync_info["corpus_fingerprint"])
        items = [x for x in (snap.get("shared_concepts") or []) if int(x.get("shloka_count", 0)) >= min_shlokas]
        return {"total": len(items), "items": items}

    def get_discovery_workspace_overview(self, db: Session) -> dict[str, Any]:
        """Aggregate complete Discovery Workspace payload directly from version-aware Intelligence Memory."""
        sync_info = self.ensure_synced(db)
        snap = self._get_cached_snapshot(db, sync_info["corpus_fingerprint"])

        bandha_disc = self.list_discoveries(db, discovery_type="BANDHA_SIMILARITY", limit=25)["items"]
        shloka_disc = self.list_discoveries(db, discovery_type="SHLOKA_SIMILARITY", limit=40)["items"]
        candidates = self.list_discoveries(db, verification_status="CANDIDATE", limit=40)["items"]
        accepted = self.list_discoveries(db, verification_status="ACCEPTED", limit=40)["items"]
        rejected = self.list_discoveries(db, verification_status="REJECTED", include_rejected=True, limit=40)["items"]

        cross_puta = [s for s in shloka_disc if (s.get("matched_elements") or {}).get("is_cross_puta")]
        bandha_geoms = snap.get("bandha_geometries") or []

        return {
            "sync_status": sync_info,
            "corpus_summary": {
                "verified_putas": snap.get("putas", 0),
                "verified_chakras": snap.get("chakras", 0),
                "verified_bandhas": len({b["bandha_id"] for b in bandha_geoms}),
                "verified_shlokas": snap.get("shlokas", 0),
                "total_bandha_comparisons": len(bandha_disc),
                "total_shloka_comparisons": len(shloka_disc),
                "accepted_discoveries": len(accepted),
                "rejected_discoveries": len(rejected),
                "candidate_discoveries": len(candidates),
            },
            "data_limitations": [
                "Currently 1 verified numerical Chakra (Adhyaya 1, Puta 1 — printed p.39, 729 cells, 8 decoded ślokas/colophon) is digitized and verified in PostgreSQL; Putas 3–9 have reference diagram metadata registered but await 729-cell numerical verification before cross-Puta decoding discoveries can be generated.",
                "Cross-Puta discovery pipelines are active and will automatically populate Cross-Puta relationships as additional Putas are verified.",
            ],
            "bandha_geometries": bandha_geoms,
            "similar_bandhas": bandha_disc,
            "similar_shlokas": shloka_disc,
            "repeated_numerical_patterns": snap.get("repeated_numerical_patterns") or [],
            "repeated_phonetic_patterns": snap.get("repeated_phonetic_patterns") or [],
            "shared_vocabulary": snap.get("shared_vocabulary") or [],
            "shared_concepts": snap.get("shared_concepts") or [],
            "cross_puta_relationships": cross_puta,
            "candidate_relationships": candidates,
            "accepted_relationships": accepted,
            "recommendations": snap.get("recommendations") or [],
            "weighting_profiles": WEIGHTING_PROFILES,
        }


_intel_service: IntelligenceLayerService | None = None


def get_intelligence_service() -> IntelligenceLayerService:
    global _intel_service
    if _intel_service is None:
        _intel_service = IntelligenceLayerService()
    return _intel_service
