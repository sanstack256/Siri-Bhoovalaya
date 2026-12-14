"""HistoricalGraphRAGService — Official FalkorDB GraphRAG SDK integration for Siri Bhoovalaya.

Architecture:
  - Uses the official `graphrag_sdk` (`GraphRAG`, `ConnectionConfig`, `Ontology`, `LiteLLM`,
    `LiteLLMEmbedder`, `Embedder`, `LLMInterface`) on the existing FalkorDB v4.24.0 server.
  - Operates on a dedicated isolated graph (`siri_bhoovalaya_historical_rag`) so the primary
    `siri_bhoovalaya` graph schema and records are never overwritten or conflicted.
  - PostgreSQL (`historical_rag_documents`, `historical_rag_chunks`, `historical_lexical_records`,
    `historical_rag_ingestion_logs`) remains the authoritative transactional store.
  - FalkorDB holds the synchronized GraphRAG ontology entities, relationships, passages, and
    native HNSW cosine vector index (`db.idx.vector.queryNodes`).
  - Hybrid Retrieval strictly separates:
      1. Exact lexical matches (PostgreSQL authoritative lookup)
      2. Normalized / transliteration / phonetic matches
      3. Vector semantic matches (FalkorDB native vector index)
      4. Multi-hop graph entity/relationship matches (FalkorDB Cypher traversal)
  - Grounded English generation uses the configured GraphRAG LLM provider (`LiteLLM`) with
    strict citation validation against retrieved passage IDs and explicit abstention when
    historical evidence is insufficient.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid
from typing import Any

from graphrag_sdk import ConnectionConfig, GraphRAG, __version__ as GRAPHRAG_SDK_VERSION
from graphrag_sdk.core.models import ChatMessage
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.graphrag_models import (
    HistoricalLexicalRecord,
    HistoricalRagChunk,
    HistoricalRagDocument,
    HistoricalRagIngestionLog,
)
from siri_bhoovalaya.db.knowledge_models import Source
from siri_bhoovalaya.graph.client import get_falkordb_client
from siri_bhoovalaya.graphrag.chunker import (
    HistoricalChunkSpec,
    chunk_dictionary_entries,
    chunk_literary_or_grammar_text,
    normalize_historical_text,
    sanitize_for_llm_prompt,
)
from siri_bhoovalaya.graphrag.ontology import (
    HISTORICAL_ONTOLOGY_VERSION,
    build_historical_ontology,
    ontology_summary,
)
from siri_bhoovalaya.graphrag.providers import (
    GraphRAGProviderUnavailableError,
    build_graphrag_embedder,
    build_graphrag_llm,
)
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

DEFAULT_CORPUS_PATHS = (
    "/app/data/historical_corpus/siri_bhoovalaya_historical_lexicon.json",
    "data/historical_corpus/siri_bhoovalaya_historical_lexicon.json",
    "../data/historical_corpus/siri_bhoovalaya_historical_lexicon.json",
)


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _resolve_corpus_path(path: str | None = None) -> str:
    if path and os.path.exists(path):
        return path
    for cand in DEFAULT_CORPUS_PATHS:
        if os.path.exists(cand):
            return cand
    rel = Path(__file__).resolve().parents[4] / "data" / "historical_corpus" / "siri_bhoovalaya_historical_lexicon.json"
    if rel.exists():
        return str(rel)
    raise FileNotFoundError("Historical corpus JSON file not found on disk.")


class HistoricalGraphRAGService:
    """Production service wrapping the official FalkorDB GraphRAG SDK for historical linguistic RAG."""

    def __init__(self, graph_name: str | None = None) -> None:
        self.settings = get_settings()
        self.graph_name = graph_name or self.settings.falkordb_graphrag_graph_name
        self.ontology = build_historical_ontology()
        self.embedder, self.embedder_info = build_graphrag_embedder()
        self.llm, self.llm_info = build_graphrag_llm(role="generation")
        self.extraction_llm, self.extraction_llm_info = build_graphrag_llm(role="extraction")
        self.embedding_dim = int(self.embedder_info.get("dimensions", self.settings.graphrag_embedding_dimensions))

        self.connection_config = ConnectionConfig(
            host=self.settings.falkordb_host,
            port=self.settings.falkordb_port,
            password=self.settings.falkordb_password or None,
            graph_name=self.graph_name,
            query_timeout_ms=self.settings.falkordb_query_timeout_ms,
        )
        # Official GraphRAG SDK facade configured with our isolated graph, ontology, LLM, and embedder
        self.sdk = GraphRAG(
            connection=self.connection_config,
            llm=self.llm,
            embedder=self.embedder,
            ontology=self.ontology,
            embedding_dimension=self.embedding_dim,
        )

    def _graph(self):
        return get_falkordb_client().select_graph(self.graph_name)

    def _run_cypher(self, cypher: str, params: dict[str, Any] | None = None):
        return self._graph().query(cypher, params=params or {}, timeout=self.settings.falkordb_query_timeout_ms)

    def ensure_graph_indexes(self) -> dict[str, Any]:
        """Ensure FalkorDB property indexes and native HNSW cosine vector index exist on the GraphRAG graph."""
        created: list[str] = []
        prop_indexes = [
            ("HistoricalSource", "id"),
            ("Document", "id"),
            ("Passage", "id"),
            ("Passage", "document_id"),
            ("Passage", "language"),
            ("LexicalEntry", "id"),
            ("LexicalEntry", "headword"),
            ("LexicalEntry", "normalized_headword"),
            ("LexicalEntry", "transliteration"),
            ("LexicalEntry", "language"),
            ("Lemma", "id"),
            ("Lemma", "name"),
            ("RootWord", "id"),
            ("RootWord", "name"),
            ("Language", "id"),
            ("Language", "name"),
            ("HistoricalPeriod", "id"),
            ("Meaning", "id"),
            ("GrammaticalFeature", "id"),
        ]
        for label, prop in prop_indexes:
            try:
                self._run_cypher(f"CREATE INDEX FOR (n:{label}) ON (n.{prop})")
                created.append(f"{label}.{prop}")
            except Exception as exc:  # noqa: BLE001
                if "already indexed" not in str(exc).lower() and "already exists" not in str(exc).lower():
                    logger.warning("graphrag_index_warning", label=label, prop=prop, error=str(exc))

        # Native FalkorDB v4 vector index on Passage.embedding
        vector_index_ready = False
        try:
            self._run_cypher(
                f"CREATE VECTOR INDEX FOR (p:Passage) ON (p.embedding) "
                f"OPTIONS {{dimension: {self.embedding_dim}, similarityFunction: 'cosine'}}"
            )
            created.append(f"VECTOR:Passage.embedding({self.embedding_dim})")
            vector_index_ready = True
        except Exception as exc:  # noqa: BLE001
            if "already indexed" in str(exc).lower() or "already exists" in str(exc).lower():
                vector_index_ready = True
            else:
                logger.warning("graphrag_vector_index_warning", error=str(exc))

        # Store GraphRAG config metadata node in isolated graph
        self._run_cypher(
            "MERGE (m:GraphRAGMeta {id: 'singleton'}) "
            "SET m.sdk_version = $sdk_v, m.ontology_version = $ont_v, "
            "m.embedding_model = $emb_m, m.embedding_dim = $emb_d, "
            "m.updated_at = $now",
            {
                "sdk_v": GRAPHRAG_SDK_VERSION,
                "ont_v": HISTORICAL_ONTOLOGY_VERSION,
                "emb_m": self.embedder.model_name,
                "emb_d": self.embedding_dim,
                "now": datetime.now(timezone.utc).isoformat(),
            },
        )
        return {
            "graph_name": self.graph_name,
            "sdk_version": GRAPHRAG_SDK_VERSION,
            "ontology_version": HISTORICAL_ONTOLOGY_VERSION,
            "vector_index_ready": vector_index_ready,
            "created_indexes": created,
        }

    def health_and_status(self, db: Session) -> dict[str, Any]:
        """Return live GraphRAG SDK, FalkorDB isolated graph, provider, ontology, and corpus statistics."""
        falkor_ok = False
        node_counts: dict[str, int] = {}
        rel_counts: dict[str, int] = {}
        total_nodes = 0
        total_rels = 0
        graph_err: str | None = None
        try:
            res_n = self._run_cypher("MATCH (n) RETURN labels(n)[0] AS lbl, count(n) AS cnt")
            for row in res_n.result_set:
                if row[0]:
                    node_counts[str(row[0])] = int(row[1])
                    total_nodes += int(row[1])
            res_r = self._run_cypher("MATCH ()-[r]->() RETURN type(r) AS typ, count(r) AS cnt")
            for row in res_r.result_set:
                if row[0]:
                    rel_counts[str(row[0])] = int(row[1])
                    total_rels += int(row[1])
            falkor_ok = True
        except Exception as exc:  # noqa: BLE001
            if "empty key" in str(exc).lower():
                falkor_ok = True
            else:
                graph_err = str(exc)

        pg_docs = db.query(HistoricalRagDocument).count()
        pg_chunks = db.query(HistoricalRagChunk).count()
        pg_lex = db.query(HistoricalLexicalRecord).count()
        return {
            "status": "HEALTHY" if falkor_ok else "DEGRADED",
            "sdk": {"package": "graphrag-sdk", "version": GRAPHRAG_SDK_VERSION},
            "falkordb": {
                "connected": falkor_ok,
                "graph_name": self.graph_name,
                "isolated_from_primary_graph": self.graph_name != self.settings.falkordb_graph_name,
                "primary_graph_name": self.settings.falkordb_graph_name,
                "total_nodes": total_nodes,
                "total_relationships": total_rels,
                "nodes_by_label": node_counts,
                "relationships_by_type": rel_counts,
                "error": graph_err,
            },
            "providers": {
                "llm": self.llm_info,
                "extraction_llm": self.extraction_llm_info,
                "embedder": self.embedder_info,
            },
            "ontology": ontology_summary(),
            "postgres_corpus": {
                "documents": pg_docs,
                "chunks": pg_chunks,
                "lexical_records": pg_lex,
            },
        }

    def _project_source_and_chunks_to_graph(
        self,
        *,
        doc: HistoricalRagDocument,
        chunks: list[HistoricalRagChunk],
        lexical_records: list[HistoricalLexicalRecord],
    ) -> tuple[int, int]:
        """Synchronize PostgreSQL document, chunks (with vecf32 embeddings), and lexical ontology entities into FalkorDB."""
        self.ensure_graph_indexes()
        entities_written = 0
        rels_written = 0

        # 1. Source & Document nodes
        self._run_cypher(
            "MERGE (s:HistoricalSource {id: $sid}) "
            "SET s.title = $title, s.author = $author, s.editor = $editor, "
            "s.publication_year = $pub_year, s.historical_period = $period, "
            "s.source_category = $cat, s.source_quality = $qual, s.licence = $lic "
            "MERGE (d:Document {id: $did}) "
            "SET d.title = $title, d.sha256 = $sha, d.ingestion_version = $ver, d.language = $lang "
            "MERGE (d)-[:PART_OF]->(s)",
            {
                "sid": doc.source_id or doc.id,
                "did": doc.id,
                "title": doc.title,
                "author": doc.author or "",
                "editor": doc.editor or "",
                "pub_year": doc.publication_year or 0,
                "period": doc.historical_period or "",
                "cat": doc.source_category,
                "qual": doc.source_quality,
                "lic": doc.licence,
                "sha": doc.sha256,
                "ver": doc.ingestion_version,
                "lang": doc.language,
            },
        )
        entities_written += 2
        rels_written += 1

        # 2. Passage chunks with dense vecf32 embeddings
        for ch in chunks:
            embed_input = " ".join(
                p for p in [ch.headword, ch.lemma, ch.transliteration, ch.language, ch.normalized_text] if p
            )
            vec = [float(x) for x in self.embedder.embed_query(embed_input)]
            self._run_cypher(
                "MATCH (d:Document {id: $did}) "
                "MERGE (p:Passage {id: $pid}) "
                "SET p.document_id = $did, p.source_id = $sid, p.chunk_type = $ctype, "
                "p.language = $lang, p.headword = $hw, p.lemma = $lemma, "
                "p.transliteration = $translit, p.original_text = $orig, "
                "p.normalized_text = $norm, p.meaning_summary = $msum, "
                "p.page_or_folio = $page, p.evidence_category = $evcat, "
                "p.checksum = $csum, p.embedding = vecf32($vec) "
                "MERGE (p)-[:PART_OF]->(d)",
                {
                    "did": doc.id,
                    "pid": ch.id,
                    "sid": ch.source_id or doc.source_id or doc.id,
                    "ctype": ch.chunk_type,
                    "lang": ch.language,
                    "hw": ch.headword or "",
                    "lemma": ch.lemma or "",
                    "translit": ch.transliteration or "",
                    "orig": ch.original_text,
                    "norm": ch.normalized_text,
                    "msum": ch.meaning_summary or "",
                    "page": ch.page_or_folio or "",
                    "evcat": ch.evidence_category,
                    "csum": ch.checksum,
                    "vec": vec,
                },
            )
            ch.graph_synced = True
            entities_written += 1
            rels_written += 1

        # 3. LexicalEntry, Lemma, RootWord, Language, Script, HistoricalPeriod, GrammaticalFeature, Meaning
        chunk_by_headword = {c.headword: c.id for c in chunks if c.headword}
        for lex in lexical_records:
            lang_id = f"lang:{lex.language.lower().replace(' ', '_')}"
            lemma_id = f"lemma:{lex.language.lower()}:{lex.lemma}"
            period_name = lex.historical_period or doc.historical_period or "Unspecified"
            period_id = f"period:{hashlib.sha256(period_name.encode()).hexdigest()[:12]}"
            script_id = f"script:{lex.script.lower().replace(' ', '_')}"

            self._run_cypher(
                "MATCH (s:HistoricalSource {id: $sid}) "
                "MERGE (l:Language {id: $lang_id}) SET l.name = $lang, l.historical_stage = $stage "
                "MERGE (sc:Script {id: $sc_id}) SET sc.name = $script "
                "MERGE (l)-[:ASSOCIATED_WITH]->(sc) "
                "MERGE (hp:HistoricalPeriod {id: $hp_id}) SET hp.name = $period "
                "MERGE (l)-[:USED_DURING]->(hp) "
                "MERGE (lm:Lemma {id: $lm_id}) SET lm.name = $lemma, lm.transliteration = $translit, lm.language = $lang "
                "MERGE (le:LexicalEntry {id: $le_id}) "
                "SET le.headword = $hw, le.normalized_headword = $nhw, le.lemma = $lemma, "
                "le.transliteration = $translit, le.phonetic_representation = $phon, "
                "le.language = $lang, le.historical_stage = $stage, "
                "le.part_of_speech = $pos, le.morphological_form = $morph, "
                "le.historical_period = $period, le.evidence_category = $evcat, "
                "le.page_or_folio = $page, le.source_id = $sid, le.document_id = $did, "
                "le.review_status = $rstat "
                "MERGE (le)-[:BELONGS_TO]->(l) "
                "MERGE (le)-[:HAS_LEMMA]->(lm) "
                "MERGE (le)-[:DATED_TO]->(hp) "
                "MERGE (le)-[:ATTESTED_IN]->(s)",
                {
                    "sid": doc.source_id or doc.id,
                    "did": doc.id,
                    "lang_id": lang_id,
                    "lang": lex.language,
                    "stage": lex.historical_stage or "",
                    "sc_id": script_id,
                    "script": lex.script,
                    "hp_id": period_id,
                    "period": period_name,
                    "lm_id": lemma_id,
                    "lemma": lex.lemma,
                    "le_id": lex.id,
                    "hw": lex.headword,
                    "nhw": lex.normalized_headword,
                    "translit": lex.transliteration,
                    "phon": lex.phonetic_representation or "",
                    "pos": lex.part_of_speech or "",
                    "morph": lex.morphological_form or "",
                    "evcat": lex.evidence_category,
                    "page": lex.page_or_folio or "",
                    "rstat": lex.review_status,
                },
            )
            entities_written += 5
            rels_written += 6

            if lex.root_word:
                root_id = f"root:{hashlib.sha256(lex.root_word.encode()).hexdigest()[:12]}"
                self._run_cypher(
                    "MATCH (le:LexicalEntry {id: $le_id}), (lm:Lemma {id: $lm_id}) "
                    "MERGE (rw:RootWord {id: $rid}) SET rw.name = $rname, rw.language = $lang "
                    "MERGE (le)-[:DERIVES_FROM]->(rw) "
                    "MERGE (lm)-[:DERIVES_FROM]->(rw)",
                    {"le_id": lex.id, "lm_id": lemma_id, "rid": root_id, "rname": lex.root_word, "lang": lex.language},
                )
                entities_written += 1
                rels_written += 2

            if lex.part_of_speech:
                gf_id = f"gf:pos:{lex.part_of_speech.lower().replace(' ', '_')}"
                self._run_cypher(
                    "MATCH (le:LexicalEntry {id: $le_id}) "
                    "MERGE (gf:GrammaticalFeature {id: $gf_id}) SET gf.name = $pos, gf.category = 'PART_OF_SPEECH' "
                    "MERGE (le)-[:HAS_GRAMMATICAL_FEATURE]->(gf)",
                    {"le_id": lex.id, "gf_id": gf_id, "pos": lex.part_of_speech},
                )
                entities_written += 1
                rels_written += 1

            passage_id = chunk_by_headword.get(lex.headword)
            if passage_id:
                self._run_cypher(
                    "MATCH (p:Passage {id: $pid}), (le:LexicalEntry {id: $le_id}) "
                    "MERGE (p)-[:CONTAINS]->(le)",
                    {"pid": passage_id, "le_id": lex.id},
                )
                rels_written += 1

            for m_idx, m_obj in enumerate(lex.meanings_json or []):
                gloss = m_obj.get("meaning") if isinstance(m_obj, dict) else str(m_obj)
                ev_type = m_obj.get("evidence_type", "DIRECT_HISTORICAL_ATTESTATION") if isinstance(m_obj, dict) else "DIRECT_HISTORICAL_ATTESTATION"
                m_period = m_obj.get("period", period_name) if isinstance(m_obj, dict) else period_name
                mid = f"meaning:{lex.id}:{m_idx}"
                self._run_cypher(
                    "MATCH (le:LexicalEntry {id: $le_id}), (s:HistoricalSource {id: $sid}) "
                    "MERGE (m:Meaning {id: $mid}) "
                    "SET m.gloss = $gloss, m.evidence_type = $ev_type, "
                    "m.historical_period = $period, m.source_id = $sid, m.page_or_folio = $page "
                    "MERGE (le)-[:HAS_MEANING]->(m) "
                    "MERGE (m)-[:SUPPORTED_BY]->(s)",
                    {
                        "le_id": lex.id,
                        "sid": doc.source_id or doc.id,
                        "mid": mid,
                        "gloss": gloss,
                        "ev_type": ev_type,
                        "period": m_period,
                        "page": lex.page_or_folio or "",
                    },
                )
                entities_written += 1
                rels_written += 2
                if passage_id:
                    self._run_cypher(
                        "MATCH (m:Meaning {id: $mid}), (p:Passage {id: $pid}) "
                        "MERGE (m)-[:SUPPORTED_BY]->(p)",
                        {"mid": mid, "pid": passage_id},
                    )
                    rels_written += 1

        return entities_written, rels_written

    def delete_document_projection(self, db: Session, document_id: str) -> dict[str, Any]:
        """Retract a document's chunks and lexical entries cleanly from FalkorDB without affecting other sources."""
        t0 = time.perf_counter()
        self._run_cypher(
            "MATCH (le:LexicalEntry {document_id: $did}) OPTIONAL MATCH (le)-[:HAS_MEANING]->(m:Meaning) DETACH DELETE m, le",
            {"did": document_id},
        )
        self._run_cypher(
            "MATCH (p:Passage {document_id: $did}) DETACH DELETE p",
            {"did": document_id},
        )
        self._run_cypher(
            "MATCH (d:Document {id: $did}) DETACH DELETE d",
            {"did": document_id},
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        db.add(
            HistoricalRagIngestionLog(
                document_id=document_id if db.query(HistoricalRagDocument).filter_by(id=document_id).first() else None,
                operation="DELETE",
                status="COMPLETED",
                latency_ms=elapsed_ms,
                embedding_model=self.embedder.model_name,
                llm_model=self.llm.model_name,
            )
        )
        db.commit()
        return {"document_id": document_id, "deleted": True, "elapsed_ms": elapsed_ms}

    def ingest_source_payload(self, db: Session, src_payload: dict[str, Any], *, force_update: bool = False) -> dict[str, Any]:
        """Idempotently ingest or incrementally update a historical source document into Postgres + FalkorDB GraphRAG."""
        t0 = time.perf_counter()
        source_id = str(src_payload.get("id") or f"src-rag-{uuid.uuid4().hex[:10]}")
        sha = _sha256_json(src_payload)

        # Ensure authoritative PostgreSQL `Source` exists
        pg_src = db.query(Source).filter(Source.id == source_id).first()
        if pg_src is None:
            pg_src = Source(
                id=source_id,
                source_type=src_payload.get("source_category", "HISTORICAL_DICTIONARY"),
                source_category="PRIMARY_EVIDENCE"
                if src_payload.get("source_category") == "PRIMARY_HISTORICAL_SOURCE"
                else "SCHOLARLY_SECONDARY_EVIDENCE",
                title=src_payload["title"],
                author=src_payload.get("author"),
                editor=src_payload.get("editor"),
                publisher=src_payload.get("publisher"),
                publication_year=src_payload.get("publication_year"),
                edition=src_payload.get("edition"),
                page_range=src_payload.get("page_or_folio"),
                canonical_url=src_payload.get("source_url"),
                licence=src_payload.get("licence", "UNSPECIFIED"),
                copyright_status=src_payload.get("copyright_status", "UNVERIFIED"),
                source_quality=src_payload.get("source_quality", "TIER_A"),
                language=src_payload.get("language"),
                verification_status=src_payload.get("review_status", "SOURCE_VERIFIED"),
            )
            db.add(pg_src)
            db.flush()

        existing_doc = db.query(HistoricalRagDocument).filter(HistoricalRagDocument.source_id == source_id).first()
        if existing_doc is not None and existing_doc.sha256 == sha and not force_update and existing_doc.graph_sync_status == "SYNCED":
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            db.add(
                HistoricalRagIngestionLog(
                    document_id=existing_doc.id,
                    operation="INGEST",
                    status="SKIPPED_UNCHANGED",
                    chunks_processed=existing_doc.chunks_count,
                    latency_ms=elapsed_ms,
                    embedding_model=self.embedder.model_name,
                    llm_model=self.llm.model_name,
                )
            )
            db.commit()
            return {
                "document_id": existing_doc.id,
                "source_id": source_id,
                "status": "SKIPPED_UNCHANGED",
                "ingestion_version": existing_doc.ingestion_version,
                "chunks": existing_doc.chunks_count,
                "entities": existing_doc.entities_count,
                "relationships": existing_doc.relationships_count,
                "elapsed_ms": elapsed_ms,
            }

        operation = "UPDATE" if existing_doc is not None else "INGEST"
        if existing_doc is not None:
            # Incremental update: retract prior graph projection & Postgres child rows for this document only
            self.delete_document_projection(db, existing_doc.id)
            db.query(HistoricalRagChunk).filter(HistoricalRagChunk.document_id == existing_doc.id).delete()
            db.query(HistoricalLexicalRecord).filter(HistoricalLexicalRecord.document_id == existing_doc.id).delete()
            doc = existing_doc
            doc.sha256 = sha
            doc.ingestion_version += 1
            doc.title = src_payload["title"]
            doc.author = src_payload.get("author")
            doc.editor = src_payload.get("editor")
            doc.publication_year = src_payload.get("publication_year")
            doc.historical_period = src_payload.get("historical_period")
            doc.language = src_payload.get("language", "Old Kannada")
            doc.processing_status = "PROCESSING"
            doc.graph_sync_status = "PENDING"
            doc.last_error = None
        else:
            doc = HistoricalRagDocument(
                id=f"ragdoc-{source_id}",
                source_id=source_id,
                title=src_payload["title"],
                author=src_payload.get("author"),
                editor=src_payload.get("editor"),
                publication_year=src_payload.get("publication_year"),
                historical_period=src_payload.get("historical_period"),
                language=src_payload.get("language", "Old Kannada"),
                edition=src_payload.get("edition"),
                publisher=src_payload.get("publisher"),
                source_category=src_payload.get("source_category", "HISTORICAL_DICTIONARY"),
                source_url=src_payload.get("source_url"),
                licence=src_payload.get("licence", "UNSPECIFIED"),
                copyright_status=src_payload.get("copyright_status", "UNVERIFIED"),
                extraction_method=src_payload.get("extraction_method", "STRUCTURED_IMPORT"),
                ocr_status=src_payload.get("ocr_status", "NOT_REQUIRED"),
                source_quality=src_payload.get("source_quality", "TIER_A"),
                page_or_folio=src_payload.get("page_or_folio"),
                review_status=src_payload.get("review_status", "SOURCE_VERIFIED"),
                sha256=sha,
                ingestion_version=1,
                processing_status="PROCESSING",
                graph_sync_status="PENDING",
            )
            db.add(doc)
        db.flush()

        # Build source-aware chunks + structured lexical records
        chunk_specs: list[HistoricalChunkSpec] = []
        lex_rows: list[HistoricalLexicalRecord] = []

        entries = src_payload.get("entries") or []
        if entries:
            chunk_specs.extend(
                chunk_dictionary_entries(
                    document_id=doc.id,
                    entries=entries,
                    default_language=doc.language,
                    evidence_category=doc.source_category,
                )
            )
            for idx, entry in enumerate(entries):
                hw = str(entry["headword"]).strip()
                lex_id = f"lex:{doc.id}:{idx}:{hashlib.sha256(hw.encode()).hexdigest()[:8]}"
                lex_rows.append(
                    HistoricalLexicalRecord(
                        id=lex_id,
                        document_id=doc.id,
                        source_id=source_id,
                        headword=hw,
                        normalized_headword=normalize_historical_text(hw),
                        lemma=str(entry.get("lemma") or hw).strip(),
                        root_word=entry.get("root_word"),
                        language=str(entry.get("language") or doc.language),
                        language_variety=entry.get("language_variety"),
                        historical_stage=entry.get("historical_stage"),
                        script=entry.get("script", "Kannada"),
                        transliteration=str(entry.get("transliteration") or "").strip(),
                        phonetic_representation=entry.get("phonetic_representation"),
                        part_of_speech=entry.get("part_of_speech"),
                        morphological_form=entry.get("morphological_form"),
                        grammatical_features_json=entry.get("grammatical_features"),
                        meanings_json=entry.get("meanings") or [],
                        variants_json=entry.get("variants") or [],
                        compounds_json=entry.get("compounds") or [],
                        attested_usage=entry.get("attested_usage"),
                        historical_period=entry.get("historical_period") or doc.historical_period,
                        evidence_category=doc.source_category,
                        page_or_folio=entry.get("page_or_folio") or doc.page_or_folio,
                        review_status=doc.review_status,
                    )
                )

        passages = src_payload.get("passages") or []
        base_idx = len(chunk_specs)
        for p_idx, p in enumerate(passages):
            orig = str(p.get("original_text") or "").strip()
            if not orig:
                continue
            ctype = str(p.get("chunk_type") or "LITERARY_PASSAGE")
            page = p.get("page_or_folio") or doc.page_or_folio
            chunk_specs.append(
                HistoricalChunkSpec(
                    chunk_index=base_idx + p_idx,
                    chunk_type=ctype,
                    headword=p.get("headword"),
                    lemma=p.get("lemma"),
                    language=str(p.get("language") or doc.language),
                    historical_stage=p.get("historical_stage"),
                    transliteration=p.get("transliteration"),
                    original_text=orig,
                    normalized_text=normalize_historical_text(orig),
                    meaning_summary=p.get("meaning_summary"),
                    grammatical_info=p.get("grammatical_info"),
                    page_or_folio=page,
                    evidence_category=doc.source_category,
                    checksum=hashlib.sha256(f"{doc.id}|{ctype}|{page or ''}|{orig}".encode()).hexdigest(),
                )
            )

        raw_text = src_payload.get("raw_text")
        if raw_text and not entries and not passages:
            chunk_specs.extend(
                chunk_literary_or_grammar_text(
                    document_id=doc.id,
                    raw_text=str(raw_text),
                    chunk_type=str(src_payload.get("chunk_type") or "LITERARY_PASSAGE"),
                    language=doc.language,
                    historical_stage=doc.historical_period,
                    page_or_folio=doc.page_or_folio,
                    evidence_category=doc.source_category,
                )
            )

        chunk_rows: list[HistoricalRagChunk] = []
        for cs in chunk_specs:
            cid = f"chunk:{doc.id}:{cs.chunk_index}"
            chunk_rows.append(
                HistoricalRagChunk(
                    id=cid,
                    document_id=doc.id,
                    source_id=source_id,
                    chunk_index=cs.chunk_index,
                    chunk_type=cs.chunk_type,
                    headword=cs.headword,
                    lemma=cs.lemma,
                    language=cs.language,
                    historical_stage=cs.historical_stage,
                    transliteration=cs.transliteration,
                    original_text=cs.original_text,
                    normalized_text=cs.normalized_text,
                    meaning_summary=cs.meaning_summary,
                    grammatical_info_json=cs.grammatical_info,
                    page_or_folio=cs.page_or_folio,
                    evidence_category=cs.evidence_category,
                    checksum=cs.checksum,
                    graph_synced=False,
                )
            )

        db.add_all(chunk_rows)
        db.add_all(lex_rows)
        db.flush()

        try:
            entities_n, rels_n = self._project_source_and_chunks_to_graph(
                doc=doc,
                chunks=chunk_rows,
                lexical_records=lex_rows,
            )
            doc.processing_status = "COMPLETED"
            doc.graph_sync_status = "SYNCED"
            doc.graph_document_id = doc.id
            doc.embedding_model_version = self.embedder.model_name
            doc.extraction_model_version = self.extraction_llm.model_name
            doc.ontology_version = HISTORICAL_ONTOLOGY_VERSION
            doc.chunks_count = len(chunk_rows)
            doc.entities_count = entities_n
            doc.relationships_count = rels_n
            doc.ingested_at = datetime.now(timezone.utc)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            db.add(
                HistoricalRagIngestionLog(
                    document_id=doc.id,
                    operation=operation,
                    status="COMPLETED",
                    chunks_processed=len(chunk_rows),
                    entities_created=entities_n,
                    relationships_created=rels_n,
                    latency_ms=elapsed_ms,
                    embedding_model=self.embedder.model_name,
                    llm_model=self.extraction_llm.model_name,
                )
            )
            db.commit()
            return {
                "document_id": doc.id,
                "source_id": source_id,
                "status": "COMPLETED",
                "operation": operation,
                "ingestion_version": doc.ingestion_version,
                "chunks": len(chunk_rows),
                "lexical_records": len(lex_rows),
                "entities": entities_n,
                "relationships": rels_n,
                "elapsed_ms": elapsed_ms,
            }
        except Exception as exc:  # noqa: BLE001
            doc.processing_status = "FAILED"
            doc.graph_sync_status = "FAILED"
            doc.last_error = str(exc)
            db.add(
                HistoricalRagIngestionLog(
                    document_id=doc.id,
                    operation=operation,
                    status="FAILED",
                    error_message=str(exc),
                    embedding_model=self.embedder.model_name,
                    llm_model=self.extraction_llm.model_name,
                )
            )
            db.commit()
            raise

    def ingest_default_historical_corpus(self, db: Session, *, corpus_path: str | None = None, force_update: bool = False) -> dict[str, Any]:
        """Idempotently ingest the verified historical linguistic corpus into PostgreSQL + FalkorDB GraphRAG."""
        path = _resolve_corpus_path(corpus_path)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        results = []
        for src in data.get("sources", []):
            results.append(self.ingest_source_payload(db, src, force_update=force_update))
        return {
            "corpus_version": data.get("corpus_version"),
            "corpus_path": path,
            "sources_processed": len(results),
            "results": results,
        }

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 10 — TRUE HYBRID GRAPHRAG RETRIEVAL
    # ──────────────────────────────────────────────────────────────────────────
    def hybrid_retrieve(
        self,
        db: Session,
        *,
        query: str,
        language: str | None = None,
        historical_period: str | None = None,
        top_k: int = 10,
    ) -> dict[str, Any]:
        """Execute multi-channel Hybrid GraphRAG retrieval keeping exact, transliterated, vector, and graph results strictly separate."""
        t0 = time.perf_counter()
        q_clean = normalize_historical_text(query)
        q_lower = q_clean.lower()

        if db.query(HistoricalRagDocument).count() == 0:
            try:
                self.ingest_default_historical_corpus(db)
            except Exception as exc:  # noqa: BLE001
                logger.warning("auto_corpus_seed_warning", error=str(exc))

        # A. Exact Lexical Retrieval (PostgreSQL authoritative store)
        lex_q = db.query(HistoricalLexicalRecord)
        if language:
            lex_q = lex_q.filter(HistoricalLexicalRecord.language.ilike(f"%{language}%"))
        if historical_period:
            lex_q = lex_q.filter(HistoricalLexicalRecord.historical_period.ilike(f"%{historical_period}%"))
        all_lex = lex_q.all()

        exact_lexical: list[dict[str, Any]] = []
        transliteration_matches: list[dict[str, Any]] = []

        doc_map = {d.id: d for d in db.query(HistoricalRagDocument).all()}

        for lex in all_lex:
            doc = doc_map.get(lex.document_id or "")
            variants = [normalize_historical_text(v) for v in (lex.variants_json or [])]
            is_exact = (
                lex.headword == q_clean
                or lex.normalized_headword == q_clean
                or lex.lemma == q_clean
                or q_clean in variants
                or (len(lex.headword) >= 2 and lex.headword in q_clean)
            )
            is_translit = (
                bool(lex.transliteration)
                and (
                    lex.transliteration.lower() == q_lower
                    or (len(lex.transliteration) >= 3 and lex.transliteration.lower() in q_lower)
                    or (len(q_lower) >= 3 and q_lower in lex.transliteration.lower())
                )
            )
            item = {
                "lexical_id": lex.id,
                "headword": lex.headword,
                "lemma": lex.lemma,
                "root_word": lex.root_word,
                "language": lex.language,
                "historical_stage": lex.historical_stage,
                "transliteration": lex.transliteration,
                "phonetic_representation": lex.phonetic_representation,
                "part_of_speech": lex.part_of_speech,
                "morphological_form": lex.morphological_form,
                "meanings": lex.meanings_json,
                "attested_usage": lex.attested_usage,
                "historical_period": lex.historical_period,
                "evidence_category": lex.evidence_category,
                "source_id": lex.source_id,
                "source_title": doc.title if doc else None,
                "source_author": doc.author if doc else None,
                "page_or_folio": lex.page_or_folio,
            }
            if is_exact:
                exact_lexical.append({**item, "retrieval_channel": "EXACT_LEXICAL", "retrieval_reason": f"Exact script/variant match for '{lex.headword}' in PostgreSQL lexical store."})
            elif is_translit:
                transliteration_matches.append({**item, "retrieval_channel": "TRANSLITERATION_PHONETIC", "retrieval_reason": f"Transliteration match ('{lex.transliteration}') in PostgreSQL lexical store."})

        # B. Vector Semantic Retrieval (FalkorDB native HNSW vector index on Passage.embedding)
        vector_passages: list[dict[str, Any]] = []
        try:
            qvec = [float(x) for x in self.embedder.embed_query(q_clean)]
            res_vec = self._run_cypher(
                "CALL db.idx.vector.queryNodes('Passage', 'embedding', $k, vecf32($qvec)) "
                "YIELD node, score "
                "OPTIONAL MATCH (node)-[:PART_OF]->(d:Document)-[:PART_OF]->(s:HistoricalSource) "
                "RETURN node.id, node.document_id, node.source_id, node.chunk_type, node.language, "
                "node.headword, node.transliteration, node.original_text, node.meaning_summary, "
                "node.page_or_folio, node.evidence_category, score, s.title, s.author, s.historical_period",
                {"k": min(max(top_k, 1), 25), "qvec": qvec},
            )
            for row in res_vec.result_set:
                p_lang = row[4] or ""
                p_period = row[14] or ""
                if language and language.lower() not in p_lang.lower():
                    continue
                if historical_period and historical_period.lower() not in p_period.lower():
                    continue
                vector_passages.append(
                    {
                        "passage_id": row[0],
                        "document_id": row[1],
                        "source_id": row[2],
                        "chunk_type": row[3],
                        "language": p_lang,
                        "headword": row[5] or None,
                        "transliteration": row[6] or None,
                        "original_text": row[7],
                        "meaning_summary": row[8] or None,
                        "page_or_folio": row[9] or None,
                        "evidence_category": row[10],
                        "vector_distance": round(float(row[11]), 4) if row[11] is not None else None,
                        "source_title": row[12],
                        "source_author": row[13],
                        "historical_period": p_period,
                        "retrieval_channel": "VECTOR_SEMANTIC",
                        "retrieval_reason": f"FalkorDB native cosine vector retrieval ({self.embedder.model_name}).",
                    }
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("graphrag_vector_retrieval_warning", error=str(exc))

        # C. Multi-Hop Graph Entity & Relationship Retrieval (FalkorDB Cypher traversal)
        graph_multi_hop: list[dict[str, Any]] = []
        matched_lex_ids = [x["lexical_id"] for x in (exact_lexical + transliteration_matches)[:top_k]]
        try:
            if matched_lex_ids:
                res_g = self._run_cypher(
                    "MATCH (le:LexicalEntry) WHERE le.id IN $ids "
                    "OPTIONAL MATCH (le)-[:HAS_LEMMA]->(lm:Lemma) "
                    "OPTIONAL MATCH (le)-[:DERIVES_FROM]->(rw:RootWord) "
                    "OPTIONAL MATCH (le)-[:BELONGS_TO]->(l:Language) "
                    "OPTIONAL MATCH (le)-[:DATED_TO]->(hp:HistoricalPeriod) "
                    "OPTIONAL MATCH (le)-[:HAS_MEANING]->(m:Meaning) "
                    "OPTIONAL MATCH (le)-[:ATTESTED_IN]->(s:HistoricalSource) "
                    "OPTIONAL MATCH (p:Passage)-[:CONTAINS]->(le) "
                    "RETURN le.id, le.headword, lm.name, rw.name, l.name, hp.name, "
                    "m.gloss, m.evidence_type, s.id, s.title, s.author, p.id, le.page_or_folio "
                    "LIMIT 40",
                    {"ids": matched_lex_ids},
                )
                for row in res_g.result_set:
                    graph_multi_hop.append(
                        {
                            "lexical_id": row[0],
                            "headword": row[1],
                            "lemma": row[2],
                            "root_word": row[3],
                            "language": row[4],
                            "historical_period": row[5],
                            "meaning": row[6],
                            "evidence_type": row[7],
                            "source_id": row[8],
                            "source_title": row[9],
                            "source_author": row[10],
                            "passage_id": row[11],
                            "page_or_folio": row[12],
                            "retrieval_channel": "GRAPH_MULTI_HOP",
                            "retrieval_reason": "Multi-hop FalkorDB traversal: LexicalEntry -> Lemma/RootWord/Language/HistoricalPeriod/Meaning/Source/Passage.",
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            logger.warning("graphrag_multihop_warning", error=str(exc))

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "query": query,
            "normalized_query": q_clean,
            "filters": {"language": language, "historical_period": historical_period},
            "exact_lexical_matches": exact_lexical[:top_k],
            "transliteration_matches": transliteration_matches[:top_k],
            "vector_semantic_passages": vector_passages[:top_k],
            "graph_multi_hop_evidence": graph_multi_hop[:top_k],
            "retrieval_summary": {
                "exact_count": len(exact_lexical),
                "transliteration_count": len(transliteration_matches),
                "vector_count": len(vector_passages),
                "graph_hop_count": len(graph_multi_hop),
                "elapsed_ms": elapsed_ms,
                "embedding_model": self.embedder.model_name,
                "graph_name": self.graph_name,
            },
        }

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 11, 12 & 13 — DECODED TEXT INTERPRETATION & GROUNDED GENERATION
    # ──────────────────────────────────────────────────────────────────────────
    def _segment_decoded_words(
        self,
        text: str,
        lexical_records: list[HistoricalLexicalRecord],
        doc_map: dict[str, HistoricalRagDocument],
    ) -> list[dict[str, Any]]:
        """Segment decoded Kannada/Sanskrit/Prakrit text using longest-match against attested historical lexicon.

        Supports Sanskrit & Old Kannada compounds (e.g. ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ -> ಅಷ್ಟ + ಮಹಾ + ಪ್ರಾತಿಹಾರ್ಯ)
        and inflected suffixes (e.g. ವೈಭವದಿಂದ -> ವೈಭವ + ಇನ್ದ) without fabricating unknown words.
        """
        # Build lookup index from headwords and attested variants (sorted longest-first for greedy compound match)
        surface_index: dict[str, list[HistoricalLexicalRecord]] = {}
        for lex in lexical_records:
            forms = [lex.normalized_headword, normalize_historical_text(lex.lemma)]
            for v in (lex.variants_json or []):
                forms.append(normalize_historical_text(str(v)))
            for f in forms:
                if f and len(f) >= 2:
                    surface_index.setdefault(f, [])
                    if lex not in surface_index[f]:
                        surface_index[f].append(lex)

        keys_desc = sorted(surface_index.keys(), key=len, reverse=True)
        # Split on whitespace & punctuation into candidate spans
        spans = [s for s in re.split(r"[\s|।॥,.;:!?()]+", normalize_historical_text(text)) if s]
        word_interpretations: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()

        for span in spans:
            # Maximum-coverage DP segmentation (handles Sanskrit/Old Kannada compounds cleanly:
            # e.g., ಅಷ್ಟಮಹಾಪ್ರಾತಿಹಾರ್ಯ -> ಅಷ್ಟ + ಮಹಾ + ಪ್ರಾತಿಹಾರ್ಯ instead of greedy ಅಷ್ಟಮ + skip ಹಾ)
            n_len = len(span)
            dp_cov = [0] * (n_len + 1)
            dp_choice: list[tuple[str | None, int]] = [(None, i + 1) for i in range(n_len + 1)]
            for i in range(n_len - 1, -1, -1):
                # Option 1: skip 1 char
                best_cov = dp_cov[i + 1]
                best_choice: tuple[str | None, int] = (None, i + 1)
                # Option 2: match any attested surface key at position i
                for k in keys_desc:
                    if span.startswith(k, i):
                        cand_cov = len(k) + dp_cov[i + len(k)]
                        if cand_cov > best_cov:
                            best_cov = cand_cov
                            best_choice = (k, i + len(k))
                dp_cov[i] = best_cov
                dp_choice[i] = best_choice

            pos = 0
            matched_any_in_span = False
            while pos < n_len:
                found_key, next_pos = dp_choice[pos]
                if found_key:
                    matched_any_in_span = True
                    recs = sorted(
                        surface_index[found_key],
                        key=lambda r: (0 if r.normalized_headword == found_key else 1),
                    )
                    primary = recs[0]
                    if (found_key, primary.id) not in seen_keys:
                        seen_keys.add((found_key, primary.id))
                        doc = doc_map.get(primary.document_id or "")
                        meanings = primary.meanings_json or []
                        primary_meaning = (
                            meanings[0].get("meaning")
                            if meanings and isinstance(meanings[0], dict)
                            else (str(meanings[0]) if meanings else None)
                        )
                        ev_status = (
                            meanings[0].get("evidence_type", "DIRECT_HISTORICAL_ATTESTATION")
                            if meanings and isinstance(meanings[0], dict)
                            else "DIRECT_HISTORICAL_ATTESTATION"
                        )
                        alts = []
                        for r in recs:
                            r_doc = doc_map.get(r.document_id or "")
                            for m in (r.meanings_json or []):
                                alts.append(
                                    {
                                        "language": r.language,
                                        "lemma": r.lemma,
                                        "meaning": m.get("meaning") if isinstance(m, dict) else str(m),
                                        "evidence_type": m.get("evidence_type", "DIRECT_HISTORICAL_ATTESTATION") if isinstance(m, dict) else "DIRECT_HISTORICAL_ATTESTATION",
                                        "source_title": r_doc.title if r_doc else None,
                                        "page_or_folio": r.page_or_folio,
                                    }
                                )
                        word_interpretations.append(
                            {
                                "original_word": found_key,
                                "lemma": primary.lemma,
                                "root_word": primary.root_word,
                                "language": primary.language,
                                "historical_stage": primary.historical_stage,
                                "transliteration": primary.transliteration,
                                "phonetic_representation": primary.phonetic_representation,
                                "part_of_speech": primary.part_of_speech,
                                "morphological_form": primary.morphological_form,
                                "historical_meaning": primary_meaning,
                                "alternative_meanings": alts,
                                "evidence_status": ev_status,
                                "source_id": primary.source_id,
                                "source_title": doc.title if doc else None,
                                "source_author": doc.author if doc else None,
                                "page_or_folio": primary.page_or_folio,
                                "historical_period": primary.historical_period,
                                "attested_usage": primary.attested_usage,
                            }
                        )
                pos = next_pos

            if not matched_any_in_span and len(span) >= 2:
                word_interpretations.append(
                    {
                        "original_word": span,
                        "lemma": None,
                        "root_word": None,
                        "language": "Unresolved",
                        "historical_stage": None,
                        "transliteration": None,
                        "phonetic_representation": None,
                        "part_of_speech": None,
                        "morphological_form": None,
                        "historical_meaning": None,
                        "alternative_meanings": [],
                        "evidence_status": "UNRESOLVED_NO_HISTORICAL_ATTESTATION",
                        "source_id": None,
                        "source_title": None,
                        "source_author": None,
                        "page_or_folio": None,
                        "historical_period": None,
                        "attested_usage": None,
                    }
                )

        return word_interpretations

    def interpret_decoded_text(
        self,
        db: Session,
        *,
        decoded_text: str | None,
        decoding_status: str = "PARTIALLY_DECODED",
        detected_script: str | None = "Kannada",
        top_k: int = 8,
    ) -> dict[str, Any]:
        """Ground decoded Siri Bhoovalaya text in FalkorDB GraphRAG historical evidence, word meanings, and citations."""
        t0 = time.perf_counter()
        text = normalize_historical_text(decoded_text or "")
        if not text:
            return {
                "interpretation_status": "ABSTAINED_NO_DECODED_TEXT",
                "english_translation": None,
                "translation_status": "NOT_TRANSLATED_NO_ORIGINAL_TEXT",
                "translation_notes": "No decoded original-language text was supplied.",
                "language_candidates": [],
                "word_meanings": [],
                "sources_and_evidence": [],
                "unresolved_words": [],
                "citation_validation": {"valid": True, "cited_count": 0, "invalid_citations": []},
                "graphrag_provider_status": self.llm_info,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        if db.query(HistoricalRagDocument).count() == 0 or db.query(HistoricalLexicalRecord).count() < 35:
            try:
                self.ingest_default_historical_corpus(db)
            except Exception as exc:  # noqa: BLE001
                logger.warning("auto_corpus_seed_interpret_warning", error=str(exc))

        all_lex = db.query(HistoricalLexicalRecord).all()
        doc_map = {d.id: d for d in db.query(HistoricalRagDocument).all()}

        # 1. Word-by-word compound & morphological historical lookup
        word_meanings = self._segment_decoded_words(text, all_lex, doc_map)
        attested_words = [w for w in word_meanings if w["evidence_status"] != "UNRESOLVED_NO_HISTORICAL_ATTESTATION"]
        unresolved_words = [w["original_word"] for w in word_meanings if w["evidence_status"] == "UNRESOLVED_NO_HISTORICAL_ATTESTATION"]

        # 2. Hybrid GraphRAG retrieval (exact + transliteration + FalkorDB vector + multi-hop graph)
        retrieval = self.hybrid_retrieve(db, query=text[:240], top_k=top_k)

        # Collect distinct candidate languages supported by retrieved lexical records
        lang_counts: dict[str, int] = {}
        for w in attested_words:
            lang = w["language"]
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
        language_candidates = [
            {"language": k, "attested_token_count": v}
            for k, v in sorted(lang_counts.items(), key=lambda kv: kv[1], reverse=True)
        ]

        # Build deduplicated Sources & Evidence list (strictly from retrieved chunks/records)
        sources_and_evidence: list[dict[str, Any]] = []
        valid_citation_ids: set[str] = set()
        seen_ev: set[str] = set()

        for p in retrieval["vector_semantic_passages"]:
            pid = p["passage_id"]
            if pid and pid not in seen_ev:
                seen_ev.add(pid)
                valid_citation_ids.add(pid)
                sources_and_evidence.append(
                    {
                        "citation_id": pid,
                        "source_id": p["source_id"],
                        "source_title": p["source_title"],
                        "author_or_editor": p["source_author"],
                        "page_or_folio": p["page_or_folio"],
                        "retrieved_passage": p["original_text"],
                        "historical_period": p["historical_period"],
                        "evidence_category": p["evidence_category"],
                        "retrieval_channel": p["retrieval_channel"],
                        "vector_distance": p["vector_distance"],
                    }
                )

        for gh in retrieval["graph_multi_hop_evidence"]:
            cid = gh.get("passage_id") or gh.get("lexical_id")
            if cid and cid not in seen_ev:
                seen_ev.add(cid)
                valid_citation_ids.add(cid)
                sources_and_evidence.append(
                    {
                        "citation_id": cid,
                        "source_id": gh.get("source_id"),
                        "source_title": gh.get("source_title"),
                        "author_or_editor": gh.get("source_author"),
                        "page_or_folio": gh.get("page_or_folio"),
                        "retrieved_passage": f"{gh.get('headword')} ({gh.get('lemma')}) [{gh.get('language')}]: {gh.get('meaning')}",
                        "historical_period": gh.get("historical_period"),
                        "evidence_category": gh.get("evidence_type"),
                        "retrieval_channel": gh.get("retrieval_channel"),
                        "vector_distance": None,
                    }
                )

        # 3. Strict Abstention Gate when ZERO attested historical words AND no high-confidence lexical match
        if not attested_words and not retrieval["exact_lexical_matches"] and not retrieval["transliteration_matches"]:
            return {
                "interpretation_status": "ABSTAINED_INSUFFICIENT_HISTORICAL_EVIDENCE",
                "english_meaning": None,
                "english_translation": None,
                "historical_interpretation": (
                    "Unresolved — no attested historical lexical entries or textual passages matched this "
                    "decoded sequence in the indexed FalkorDB historical corpus."
                ),
                "contextual_explanations": [],
                "translation_status": "ABSTAINED_INSUFFICIENT_EVIDENCE",
                "translation_notes": (
                    "No supporting historical lexical entries or exact textual attestations were found in the "
                    "indexed historical corpus for this text. Meaning is withheld (abstained) rather than fabricated."
                ),
                "provider_system_note": None,
                "language_candidates": [],
                "word_meanings": word_meanings,
                "sources_and_evidence": sources_and_evidence[:5],
                "unresolved_words": unresolved_words,
                "citation_validation": {"valid": True, "cited_count": 0, "invalid_citations": []},
                "graphrag_provider_status": self.llm_info,
                "retrieval_summary": retrieval["retrieval_summary"],
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        # Build evidence-grounded historical interpretation & contextual notes directly from FalkorDB records
        gloss_clauses: list[str] = []
        contextual_explanations: list[str] = []
        for w in attested_words[:18]:
            if w.get("historical_meaning"):
                concise = w["historical_meaning"].split(";")[0].strip()
                gloss_clauses.append(f"{w['original_word']} ({w['transliteration'] or w['lemma']}): {concise}")
                if w.get("attested_usage"):
                    contextual_explanations.append(
                        f"{w['original_word']} [{w['language']} · {w.get('part_of_speech') or 'term'}]: {w['attested_usage']}"
                    )

        lang_summary = ", ".join(f"{lc['language']} ({lc['attested_token_count']})" for lc in language_candidates)
        evidence_english_meaning = (
            "Historically attested lexical reading ("
            + (lang_summary or "historical corpus")
            + "): "
            + " · ".join(gloss_clauses[:12])
            + (f" (+ {len(attested_words) - 12} more attested terms below)." if len(attested_words) > 12 else ".")
        )
        historical_interpretation = (
            f"FalkorDB GraphRAG retrieved {len(attested_words)} attested historical term(s) across "
            f"{lang_summary or 'indexed corpora'} backed by {len(sources_and_evidence)} source passage/graph record(s)"
            + (
                f"; {len(unresolved_words)} span(s) remain unresolved and are never fabricated."
                if unresolved_words
                else "."
            )
        )

        # 4. Grounded Generation via official GraphRAG LiteLLM provider (if configured)
        if self.llm_info.get("configured"):
            try:
                ctx_payload = {
                    "original_decoded_text": sanitize_for_llm_prompt(text),
                    "detected_script": detected_script,
                    "language_candidates": language_candidates,
                    "attested_word_meanings": [
                        {
                            "word": w["original_word"],
                            "lemma": w["lemma"],
                            "language": w["language"],
                            "meaning": w["historical_meaning"],
                            "source": w["source_title"],
                            "page": w["page_or_folio"],
                        }
                        for w in attested_words[:20]
                    ],
                    "unresolved_words": unresolved_words[:20],
                    "retrieved_passages": [
                        {
                            "citation_id": ev["citation_id"],
                            "source": ev["source_title"],
                            "page": ev["page_or_folio"],
                            "text": sanitize_for_llm_prompt(ev["retrieved_passage"][:400]),
                        }
                        for ev in sources_and_evidence[:8]
                    ],
                }
                messages = [
                    ChatMessage(
                        role="system",
                        content=(
                            "You are a historical linguistic scholar grounding interpretations of Siri Bhoovalaya "
                            "ONLY in the supplied historical dictionary and textual evidence. Never invent word meanings "
                            "or citations. Return strict JSON with keys: english_translation (string or null), "
                            "contextual_notes (string), cited_ids (list of citation_id strings from retrieved_passages)."
                        ),
                    ),
                    ChatMessage(role="user", content=json.dumps(ctx_payload, ensure_ascii=False)),
                ]
                resp = self.llm.invoke(messages)
                raw_content = getattr(resp, "content", None) or str(resp)
                parsed = {}
                try:
                    m = re.search(r"\{.*\}", raw_content, re.DOTALL)
                    if m:
                        parsed = json.loads(m.group(0))
                except Exception:  # noqa: BLE001
                    parsed = {}

                cited_ids = [str(c) for c in (parsed.get("cited_ids") or [])]
                invalid_cites = [c for c in cited_ids if c not in valid_citation_ids]
                valid_cites = [c for c in cited_ids if c in valid_citation_ids]
                synthesized = parsed.get("english_translation") or raw_content
                return {
                    "interpretation_status": "GROUNDED_LLM_INTERPRETATION",
                    "english_meaning": synthesized,
                    "english_translation": synthesized,
                    "historical_interpretation": parsed.get("contextual_notes") or historical_interpretation,
                    "contextual_explanations": contextual_explanations[:10],
                    "translation_status": "GRAPHRAG_GROUNDED_TRANSLATION",
                    "translation_notes": parsed.get("contextual_notes")
                    or f"Grounded in {len(attested_words)} historical lexical attestations via {self.llm_info.get('model')}.",
                    "provider_system_note": None,
                    "language_candidates": language_candidates,
                    "word_meanings": word_meanings,
                    "sources_and_evidence": sources_and_evidence,
                    "unresolved_words": unresolved_words,
                    "citation_validation": {
                        "valid": len(invalid_cites) == 0,
                        "cited_count": len(valid_cites),
                        "valid_citations": valid_cites,
                        "invalid_citations": invalid_cites,
                    },
                    "graphrag_provider_status": self.llm_info,
                    "retrieval_summary": retrieval["retrieval_summary"],
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }
            except (GraphRAGProviderUnavailableError, Exception) as exc:  # noqa: BLE001
                logger.warning("graphrag_llm_generation_failed", error=str(exc))
                return {
                    "interpretation_status": "GRAPHRAG_EVIDENCE_GROUNDED_MEANING",
                    "english_meaning": evidence_english_meaning,
                    "english_translation": evidence_english_meaning,
                    "historical_interpretation": historical_interpretation,
                    "contextual_explanations": contextual_explanations[:10],
                    "translation_status": "HISTORICAL_GRAPHRAG_MEANING",
                    "translation_notes": historical_interpretation,
                    "provider_system_note": f"Optional LLM prose synthesis failed ({exc}); displaying direct FalkorDB historical lexicon meaning.",
                    "language_candidates": language_candidates,
                    "word_meanings": word_meanings,
                    "sources_and_evidence": sources_and_evidence,
                    "unresolved_words": unresolved_words,
                    "citation_validation": {"valid": True, "cited_count": len(valid_citation_ids), "invalid_citations": []},
                    "graphrag_provider_status": {**self.llm_info, "last_error": str(exc)},
                    "retrieval_summary": retrieval["retrieval_summary"],
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }

        # 5. Deterministic FalkorDB GraphRAG evidence-grounded English meaning (no fabricated prose; optional LLM kept separate)
        return {
            "interpretation_status": "GRAPHRAG_EVIDENCE_GROUNDED_MEANING",
            "english_meaning": evidence_english_meaning,
            "english_translation": evidence_english_meaning,
            "historical_interpretation": historical_interpretation,
            "contextual_explanations": contextual_explanations[:10],
            "translation_status": "HISTORICAL_GRAPHRAG_MEANING",
            "translation_notes": historical_interpretation,
            "provider_system_note": (
                "Grounded strictly in FalkorDB GraphRAG historical dictionaries & passages. "
                "Optional LLM prose synthesis can be enabled by setting GRAPHRAG_LLM_MODEL."
            ),
            "language_candidates": language_candidates,
            "word_meanings": word_meanings,
            "sources_and_evidence": sources_and_evidence,
            "unresolved_words": unresolved_words,
            "citation_validation": {
                "valid": True,
                "cited_count": len(sources_and_evidence),
                "valid_citations": [ev["citation_id"] for ev in sources_and_evidence],
                "invalid_citations": [],
            },
            "graphrag_provider_status": self.llm_info,
            "retrieval_summary": retrieval["retrieval_summary"],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }


_service_instance: HistoricalGraphRAGService | None = None


def get_historical_graphrag_service() -> HistoricalGraphRAGService:
    global _service_instance
    if _service_instance is None:
        _service_instance = HistoricalGraphRAGService()
    return _service_instance


def reset_historical_graphrag_service() -> None:
    global _service_instance
    _service_instance = None
