"""Stage 5 Unified Entity & Version Resolver and End-to-End Provenance Tracer (Section 6.1 & 6.3).

Never resolves an entity by ambiguous display name alone when an immutable ID exists.
Rejects invalid or incompatible entity/version references.
"""

import subprocess
from sqlalchemy.orm import Session

from siri_bhoovalaya import __version__
from siri_bhoovalaya.db.decode_models import (
    Bandha,
    BandhaVersion,
    DecodeRun,
    MappingVersion,
    Position,
)
from siri_bhoovalaya.db.knowledge_models import HistoricalWitness, Source
from siri_bhoovalaya.db.models import Artifact, Matrix, MatrixVersion, Page
from siri_bhoovalaya.db.stage4_models import (
    EvidencePack,
    Hypothesis,
    MatrixExemplar,
    PoemDocument,
    PoemVerse,
    ReferenceDocument,
    ResearchReport,
    ResearchWorkflow,
    VerificationRun,
)

ENTITY_REGISTRY = {
    "artifact": Artifact,
    "page": Page,
    "matrix": Matrix,
    "matrix_version": MatrixVersion,
    "reference_document": ReferenceDocument,
    "matrix_exemplar": MatrixExemplar,
    "position": Position,
    "bandha": Bandha,
    "bandha_version": BandhaVersion,
    "mapping_version": MappingVersion,
    "poem_document": PoemDocument,
    "poem_verse": PoemVerse,
    "source": Source,
    "witness": HistoricalWitness,
    "evidence_pack": EvidencePack,
    "decode_run": DecodeRun,
    "research_workflow": ResearchWorkflow,
    "hypothesis": Hypothesis,
    "verification_run": VerificationRun,
    "research_report": ResearchReport,
}


def get_git_commit_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL, timeout=2
        )
        return out.decode("utf-8").strip()
    except Exception:  # noqa: BLE001
        return "container-build"


def resolve_entity_by_id(db: Session, entity_type: str, entity_id: str) -> dict:
    """Strictly resolve any Stage 1–5 entity by immutable ID."""
    model = ENTITY_REGISTRY.get(entity_type)
    if model is None:
        raise ValueError(
            f"Unsupported entity_type '{entity_type}'. Valid types: {sorted(ENTITY_REGISTRY.keys())}"
        )
    row = db.query(model).filter(model.id == entity_id).first()
    if row is None:
        raise LookupError(f"{entity_type} with id='{entity_id}' not found.")
    data = {}
    for col in row.__table__.columns:
        v = getattr(row, col.name)
        data[col.name] = v.isoformat() if hasattr(v, "isoformat") else v
    return {"entity_type": entity_type, "id": entity_id, "record": data}


def trace_workflow_provenance_chain(db: Session, workflow_id: str) -> dict:
    """Trace a Stage 4/5 research workflow all the way backwards to original PDF/Artifact bytes,
    MatrixVersion, Position, BandhaVersion, MappingVersion, DecodeRun, EvidencePack,
    Hypotheses, Verifications, and immutable Reports.
    """
    wf = db.query(ResearchWorkflow).filter(ResearchWorkflow.id == workflow_id).first()
    if wf is None:
        raise LookupError(f"ResearchWorkflow '{workflow_id}' not found.")

    ref_doc = (
        db.query(ReferenceDocument).filter(ReferenceDocument.id == wf.reference_document_id).first()
        if wf.reference_document_id
        else None
    )
    artifact = (
        db.query(Artifact).filter(Artifact.id == ref_doc.artifact_id).first()
        if (ref_doc and ref_doc.artifact_id)
        else None
    )
    exemplar = (
        db.query(MatrixExemplar).filter(MatrixExemplar.id == wf.matrix_exemplar_id).first()
        if wf.matrix_exemplar_id
        else None
    )
    decode_run = (
        db.query(DecodeRun).filter(DecodeRun.id == wf.decode_run_id).first()
        if wf.decode_run_id
        else None
    )
    mv = (
        db.query(MatrixVersion).filter(MatrixVersion.id == decode_run.matrix_version_id).first()
        if decode_run
        else None
    )
    pack = (
        db.query(EvidencePack)
        .filter(EvidencePack.workflow_id == wf.id)
        .order_by(EvidencePack.version.desc())
        .first()
    )
    hyps = db.query(Hypothesis).filter(Hypothesis.workflow_id == wf.id).all()
    reports = (
        db.query(ResearchReport)
        .filter(ResearchReport.workflow_id == wf.id)
        .order_by(ResearchReport.version_number.desc())
        .all()
    )

    return {
        "workflow_id": wf.id,
        "state": wf.state,
        "software_version": __version__,
        "code_commit": get_git_commit_sha(),
        "chain": {
            "source_artifact": (
                {"artifact_id": artifact.id, "filename": artifact.filename, "sha256": artifact.sha256}
                if artifact
                else None
            ),
            "reference_pdf": (
                {
                    "reference_document_id": ref_doc.id,
                    "filename": ref_doc.filename,
                    "sha256": ref_doc.sha256,
                    "page_count": ref_doc.page_count,
                }
                if ref_doc
                else None
            ),
            "matrix_exemplar": (
                {
                    "exemplar_id": exemplar.id,
                    "pdf_page_index": exemplar.pdf_page_index,
                    "printed_page_number": exemplar.printed_page_number,
                    "version": exemplar.version,
                    "review_status": exemplar.review_status,
                }
                if exemplar
                else None
            ),
            "matrix_version": (
                {"matrix_version_id": mv.id, "matrix_id": mv.matrix_id, "version_number": mv.version_number}
                if mv
                else None
            ),
            "decode_run": (
                {
                    "decode_run_id": decode_run.id,
                    "bandha_version_id": decode_run.bandha_version_id,
                    "mapping_version_id": decode_run.mapping_version_id,
                    "input_integrity_hash": decode_run.input_integrity_hash,
                    "integrity_hash": decode_run.integrity_hash,
                    "output_status": decode_run.output_status,
                }
                if decode_run
                else None
            ),
            "evidence_pack": (
                {
                    "evidence_pack_id": pack.id,
                    "version": pack.version,
                    "corpus_snapshot_hash": pack.corpus_snapshot_hash,
                }
                if pack
                else None
            ),
            "hypotheses": [
                {"id": h.id, "status": h.status, "hard_constraints_passed": h.hard_constraints_passed}
                for h in hyps
            ],
            "reports": [
                {"id": r.id, "version_number": r.version_number, "report_hash": r.report_hash}
                for r in reports
            ],
        },
        "reproduction_instructions": (
            f"To reproduce: verify source PDF sha256={(ref_doc.sha256 if ref_doc else 'none')}, "
            f"pin decode_run={(decode_run.id if decode_run else 'none')}, and re-verify via POST /api/v1/research/workflows/{wf.id}/verify."
        ),
    }
