"""Stage 4 FalkorDB Knowledge Graph Schema v4, Idempotent Outbox Projections, and Bounded Queries.

FalkorDB is the mandatory graph database for the entire project. Neo4j is strictly prohibited.
PostgreSQL remains the authoritative transactional source of truth.
"""

from datetime import datetime, timezone
import time

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.decode.graph import STAGE3_INDEX_SPECS
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.graph.schema import STAGE1_INDEX_SPECS, _existing_indexes
from siri_bhoovalaya.knowledge.graph.graph_schema import STAGE2_INDEX_SPECS
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

STAGE4_GRAPH_SCHEMA_VERSION = 4

STAGE4_INDEX_SPECS: list[tuple[str, str]] = [
    ("ReferenceDocument", "id"),
    ("ReferenceDocument", "sha256"),
    ("ReferencePage", "id"),
    ("ReferencePage", "pdf_page_index"),
    ("MatrixExemplar", "id"),
    ("MatrixExemplar", "layout_classification"),
    ("PoemDocument", "id"),
    ("PoemVerse", "id"),
    ("PoemVerse", "verse_number"),
    ("TextRegion", "id"),
    ("Hypothesis", "id"),
    ("ResearchWorkflow", "id"),
    ("Evidence", "id"),
]


def initialize_stage4_graph_schema(graph_name: str | None = None) -> dict:
    """Idempotently initialize Stages 1–4 FalkorDB indexes and SchemaMeta v4."""
    settings = get_settings()
    graph = get_graph(graph_name)
    timeout = settings.falkordb_query_timeout_ms

    existing = _existing_indexes(graph)
    created: list[str] = []
    all_specs = list(
        dict.fromkeys(STAGE1_INDEX_SPECS + STAGE2_INDEX_SPECS + STAGE3_INDEX_SPECS + STAGE4_INDEX_SPECS)
    )
    for label, prop in all_specs:
        if (label, prop) in existing:
            continue
        try:
            graph.query(f"CREATE INDEX FOR (n:{label}) ON (n.{prop})", timeout=timeout)
            created.append(f"{label}.{prop}")
        except Exception as exc:  # noqa: BLE001
            if "already indexed" in str(exc).lower():
                continue
            raise

    graph.query(
        """
        MERGE (m:SchemaMeta {id: 'siri_bhoovalaya_schema'})
        SET m.version = $version,
            m.stage = 4,
            m.updated_at = $updated_at
        RETURN m.version
        """,
        params={
            "version": STAGE4_GRAPH_SCHEMA_VERSION,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        timeout=timeout,
    )
    logger.info(
        "falkordb_stage4_schema_initialized",
        graph=graph_name or settings.falkordb_graph_name,
        version=STAGE4_GRAPH_SCHEMA_VERSION,
        created_indexes=created,
    )
    return {"schema_version": STAGE4_GRAPH_SCHEMA_VERSION, "created_indexes": created}


class Stage4GraphRepository:
    """Dedicated FalkorDB repository for Stage 4 PDF, MatrixExemplar, Poem, Evidence, and Hypothesis nodes."""

    def __init__(self, graph_name: str | None = None) -> None:
        self.settings = get_settings()
        self.graph_name = graph_name or self.settings.falkordb_graph_name
        self.timeout_ms = self.settings.falkordb_query_timeout_ms

    @property
    def graph(self):
        return get_graph(self.graph_name)

    def _write(self, cypher: str, params: dict) -> list:
        res = self.graph.query(cypher, params=params, timeout=self.timeout_ms)
        return res.result_set

    def _read(self, cypher: str, params: dict | None = None) -> tuple[list, float]:
        t0 = time.perf_counter()
        res = self.graph.ro_query(cypher, params=params or {}, timeout=self.timeout_ms)
        return res.result_set, round((time.perf_counter() - t0) * 1000.0, 2)

    def upsert_reference_document(
        self,
        id: str,
        filename: str,
        sha256: str,
        page_count: int,
        storage_uri: str,
        artifact_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (d:ReferenceDocument {id: $id})
            SET d.filename = $filename,
                d.sha256 = $sha256,
                d.page_count = $page_count,
                d.storage_uri = $storage_uri
            """,
            {
                "id": id,
                "filename": filename,
                "sha256": sha256,
                "page_count": int(page_count),
                "storage_uri": storage_uri,
            },
        )
        if artifact_id:
            self._write(
                """
                MERGE (d:ReferenceDocument {id: $id})
                MERGE (a:Artifact {id: $aid})
                MERGE (d)-[:DERIVED_FROM]->(a)
                """,
                {"id": id, "aid": artifact_id},
            )

    def upsert_reference_page(
        self,
        id: str,
        reference_document_id: str,
        pdf_page_index: int,
        printed_page_number: str | None,
        page_classification: str,
        orientation_degrees: int,
        review_status: str,
    ) -> None:
        self._write(
            """
            MERGE (d:ReferenceDocument {id: $doc_id})
            MERGE (p:ReferencePage {id: $id})
            SET p.pdf_page_index = $idx,
                p.printed_page_number = $printed,
                p.page_classification = $cls,
                p.orientation_degrees = $orient,
                p.review_status = $review
            MERGE (d)-[:HAS_PAGE {pdf_page_index: $idx}]->(p)
            """,
            {
                "doc_id": reference_document_id,
                "id": id,
                "idx": int(pdf_page_index),
                "printed": printed_page_number or "",
                "cls": page_classification,
                "orient": int(orientation_degrees),
                "review": review_status,
            },
        )

    def upsert_matrix_exemplar(
        self,
        id: str,
        reference_page_id: str,
        pdf_page_index: int,
        layout_classification: str,
        review_status: str,
        detected_rows: int | None = None,
        detected_cols: int | None = None,
        verified_rows: int | None = None,
        verified_cols: int | None = None,
        linked_matrix_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (p:ReferencePage {id: $page_id})
            MERGE (e:MatrixExemplar {id: $id})
            SET e.pdf_page_index = $idx,
                e.layout_classification = $layout,
                e.review_status = $review,
                e.detected_rows = $drows,
                e.detected_cols = $dcols,
                e.verified_rows = $vrows,
                e.verified_cols = $vcols
            MERGE (p)-[:CONTAINS_MATRIX]->(e)
            """,
            {
                "page_id": reference_page_id,
                "id": id,
                "idx": int(pdf_page_index),
                "layout": layout_classification,
                "review": review_status,
                "drows": int(detected_rows) if detected_rows is not None else -1,
                "dcols": int(detected_cols) if detected_cols is not None else -1,
                "vrows": int(verified_rows) if verified_rows is not None else -1,
                "vcols": int(verified_cols) if verified_cols is not None else -1,
            },
        )
        if linked_matrix_id:
            self._write(
                """
                MERGE (e:MatrixExemplar {id: $eid})
                MERGE (m:Matrix {id: $mid})
                MERGE (e)-[:REPRESENTS_MATRIX]->(m)
                """,
                {"eid": id, "mid": linked_matrix_id},
            )

    def upsert_poem_document(
        self,
        id: str,
        reference_document_id: str,
        title: str,
        language_hint: str,
        script_hint: str,
        review_status: str,
    ) -> None:
        self._write(
            """
            MERGE (d:ReferenceDocument {id: $doc_id})
            MERGE (pd:PoemDocument {id: $id})
            SET pd.title = $title,
                pd.language_hint = $lang,
                pd.script_hint = $script,
                pd.review_status = $review
            MERGE (d)-[:CONTAINS_POEM_DOCUMENT]->(pd)
            """,
            {
                "doc_id": reference_document_id,
                "id": id,
                "title": title,
                "lang": language_hint,
                "script": script_hint,
                "review": review_status,
            },
        )

    def upsert_poem_verse(
        self,
        id: str,
        poem_document_id: str,
        reference_page_id: str,
        pdf_page_index: int,
        printed_page_number: str | None,
        verse_number: str | None,
        reviewer_status: str,
        text_region_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (pd:PoemDocument {id: $pd_id})
            MERGE (rp:ReferencePage {id: $rp_id})
            MERGE (v:PoemVerse {id: $id})
            SET v.pdf_page_index = $idx,
                v.printed_page_number = $printed,
                v.verse_number = $vno,
                v.reviewer_status = $review
            MERGE (pd)-[:HAS_VERSE]->(v)
            MERGE (rp)-[:CONTAINS_POEM]->(v)
            """,
            {
                "pd_id": poem_document_id,
                "rp_id": reference_page_id,
                "id": id,
                "idx": int(pdf_page_index),
                "printed": printed_page_number or "",
                "vno": verse_number or "",
                "review": reviewer_status,
            },
        )
        if text_region_id:
            self._write(
                """
                MERGE (tr:TextRegion {id: $trid})
                MERGE (v:PoemVerse {id: $vid})
                MERGE (v)-[:DERIVED_FROM]->(tr)
                """,
                {"trid": text_region_id, "vid": id},
            )

    def upsert_matrix_poem_link(
        self,
        exemplar_id: str,
        poem_verse_id: str,
        confirmation_status: str,
        link_type: str,
        source_evidence: str | None = None,
    ) -> None:
        """Create RELATED_TO_MATRIX only when confirmed or explicitly marked with provenance."""
        if confirmation_status != "SOURCE_CONFIRMED":
            return
        self._write(
            """
            MERGE (v:PoemVerse {id: $vid})
            MERGE (e:MatrixExemplar {id: $eid})
            MERGE (v)-[r:RELATED_TO_MATRIX]->(e)
            SET r.confirmation_status = $status,
                r.link_type = $ltype,
                r.source_evidence = $evidence
            """,
            {
                "vid": poem_verse_id,
                "eid": exemplar_id,
                "status": confirmation_status,
                "ltype": link_type,
                "evidence": source_evidence or "",
            },
        )

    def upsert_hypothesis_graph(
        self,
        hypothesis_id: str,
        workflow_id: str,
        decode_run_id: str | None,
        matrix_version_id: str | None,
        matrix_exemplar_id: str | None,
        status: str,
        poem_match_type: str,
        hard_constraints_passed: bool,
        matched_verse_ids: list[str] | None = None,
        supporting_evidence: list[dict] | None = None,
        contradicting_evidence: list[dict] | None = None,
    ) -> None:
        self._write(
            """
            MERGE (w:ResearchWorkflow {id: $wf_id})
            MERGE (h:Hypothesis {id: $hid})
            SET h.status = $status,
                h.poem_match_type = $pmt,
                h.hard_constraints_passed = $hcp
            MERGE (w)-[:HAS_HYPOTHESIS]->(h)
            """,
            {
                "wf_id": workflow_id,
                "hid": hypothesis_id,
                "status": status,
                "pmt": poem_match_type,
                "hcp": bool(hard_constraints_passed),
            },
        )
        if decode_run_id and matrix_version_id:
            self._write(
                """
                MERGE (dr:DecodeRun {id: $drid})
                MERGE (mv:MatrixVersion {id: $mvid})
                MERGE (h:Hypothesis {id: $hid})
                MERGE (dr)-[:DECODES_MATRIX]->(mv)
                MERGE (h)-[:DERIVED_FROM]->(dr)
                """,
                {"drid": decode_run_id, "mvid": matrix_version_id, "hid": hypothesis_id},
            )
        if matrix_exemplar_id:
            self._write(
                """
                MERGE (h:Hypothesis {id: $hid})
                MERGE (e:MatrixExemplar {id: $eid})
                MERGE (h)-[:REFERENCES_EXEMPLAR]->(e)
                """,
                {"hid": hypothesis_id, "eid": matrix_exemplar_id},
            )
        for vid in (matched_verse_ids or [])[:25]:
            self._write(
                """
                MERGE (h:Hypothesis {id: $hid})
                MERGE (v:PoemVerse {id: $vid})
                MERGE (h)-[r:MATCHES_POEM_VERSE]->(v)
                SET r.match_type = $pmt
                """,
                {"hid": hypothesis_id, "vid": vid, "pmt": poem_match_type},
            )
        for ev in (supporting_evidence or [])[:25]:
            ev_id = ev.get("id")
            if not ev_id:
                continue
            self._write(
                """
                MERGE (ev:Evidence {id: $evid})
                SET ev.category = $cat, ev.retrieval_method = $method
                MERGE (h:Hypothesis {id: $hid})
                MERGE (ev)-[:SUPPORTS]->(h)
                """,
                {
                    "evid": ev_id,
                    "cat": ev.get("evidence_category", "CONTEXTUAL_SUPPORT"),
                    "method": ev.get("retrieval_method", "stage4_retrieval"),
                    "hid": hypothesis_id,
                },
            )
            if ev.get("passage_id"):
                self._write(
                    """
                    MERGE (p:Passage {id: $pid})
                    MERGE (ev:Evidence {id: $evid})
                    MERGE (h:Hypothesis {id: $hid})
                    MERGE (ev)-[:DERIVED_FROM]->(p)
                    MERGE (p)-[:SUPPORTS]->(h)
                    """,
                    {"pid": ev["passage_id"], "evid": ev_id, "hid": hypothesis_id},
                )
            if ev.get("source_id"):
                self._write(
                    """
                    MERGE (ev:Evidence {id: $evid})
                    MERGE (s:Source {id: $sid})
                    MERGE (ev)-[:REFERENCES]->(s)
                    """,
                    {"evid": ev_id, "sid": ev["source_id"]},
                )
        for ev in (contradicting_evidence or [])[:25]:
            ev_id = ev.get("id")
            if not ev_id:
                continue
            self._write(
                """
                MERGE (ev:Evidence {id: $evid})
                SET ev.category = $cat, ev.retrieval_method = $method
                MERGE (h:Hypothesis {id: $hid})
                MERGE (ev)-[:CONTRADICTS]->(h)
                """,
                {
                    "evid": ev_id,
                    "cat": ev.get("evidence_category", "DIRECT_CONTRADICTION"),
                    "method": ev.get("retrieval_method", "counter_evidence"),
                    "hid": hypothesis_id,
                },
            )
            if ev.get("passage_id"):
                self._write(
                    """
                    MERGE (p:Passage {id: $pid})
                    MERGE (ev:Evidence {id: $evid})
                    MERGE (h:Hypothesis {id: $hid})
                    MERGE (ev)-[:DERIVED_FROM]->(p)
                    MERGE (p)-[:CONTRADICTS]->(h)
                    """,
                    {"pid": ev["passage_id"], "evid": ev_id, "hid": hypothesis_id},
                )

    def get_reference_document_graph_summary(self, reference_document_id: str, limit: int = 100) -> dict:
        rows, ms = self._read(
            """
            MATCH (d:ReferenceDocument {id: $doc_id})-[:HAS_PAGE]->(p:ReferencePage)
            OPTIONAL MATCH (p)-[:CONTAINS_MATRIX]->(e:MatrixExemplar)
            OPTIONAL MATCH (p)-[:CONTAINS_POEM]->(v:PoemVerse)
            RETURN p.pdf_page_index, p.page_classification, count(DISTINCT e), count(DISTINCT v)
            ORDER BY p.pdf_page_index ASC
            LIMIT $lim
            """,
            {"doc_id": reference_document_id, "lim": max(1, min(limit, 200))},
        )
        return {
            "reference_document_id": reference_document_id,
            "latency_ms": ms,
            "pages_in_graph": len(rows),
            "pages": [
                {
                    "pdf_page_index": r[0],
                    "page_classification": r[1],
                    "exemplar_count": r[2],
                    "poem_verse_count": r[3],
                }
                for r in rows
            ],
        }

    def get_workflow_evidence_graph(self, workflow_id: str, limit: int = 100) -> dict:
        rows, ms = self._read(
            """
            MATCH (w:ResearchWorkflow {id: $wf_id})-[:HAS_HYPOTHESIS]->(h:Hypothesis)
            OPTIONAL MATCH (ev:Evidence)-[rel:SUPPORTS|CONTRADICTS]->(h)
            OPTIONAL MATCH (h)-[:MATCHES_POEM_VERSE]->(v:PoemVerse)
            RETURN h.id, h.status, h.poem_match_type, type(rel), ev.id, v.id, v.verse_number
            LIMIT $lim
            """,
            {"wf_id": workflow_id, "lim": max(1, min(limit, 200))},
        )
        return {
            "workflow_id": workflow_id,
            "latency_ms": ms,
            "edges": [
                {
                    "hypothesis_id": r[0],
                    "status": r[1],
                    "poem_match_type": r[2],
                    "evidence_relation": r[3],
                    "evidence_id": r[4],
                    "poem_verse_id": r[5],
                    "verse_number": r[6],
                }
                for r in rows
            ],
        }
