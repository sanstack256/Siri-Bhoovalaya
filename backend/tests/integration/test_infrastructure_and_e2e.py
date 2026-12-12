"""Integration tests against live PostgreSQL, FalkorDB, Redis, and MinIO + full end-to-end digitization workflow."""

import uuid
import pytest
from fastapi.testclient import TestClient

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion, Project, ReviewEvent
from siri_bhoovalaya.db.session import check_postgres_health, get_session_factory
from siri_bhoovalaya.graph.client import check_falkordb_health, get_graph
from siri_bhoovalaya.graph.repository import FalkorGraphRepository
from siri_bhoovalaya.graph.schema import GRAPH_SCHEMA_VERSION, get_schema_version, initialize_graph_schema
from siri_bhoovalaya.main import app
from siri_bhoovalaya.schemas.matrix import BatchCellCorrectionRequest, CellCorrectionItem
from siri_bhoovalaya.services.digitization import run_artifact_digitization_pipeline
from siri_bhoovalaya.services.ingestion import ingest_artifact_bytes
from siri_bhoovalaya.services.review import (
    apply_cell_corrections,
    approve_matrix_create_immutable_version,
)
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.celery_app import check_redis_health
from tests.fixtures.synthetic_generators import generate_grid_image_png, wrap_pngs_into_pdf


@pytest.mark.integration
def test_all_infrastructure_dependencies_healthy():
    pg_ok, _, pg_err = check_postgres_health()
    assert pg_ok, f"PostgreSQL unhealthy: {pg_err}"

    fk_ok, _, _, fk_err = check_falkordb_health()
    assert fk_ok, f"FalkorDB unhealthy: {fk_err}"

    rd_ok, _, _, rd_err = check_redis_health()
    assert rd_ok, f"Redis unhealthy: {rd_err}"

    mo_ok, _, _, mo_err = get_storage().health_check()
    assert mo_ok, f"MinIO unhealthy: {mo_err}"


@pytest.mark.integration
def test_minio_roundtrip_and_immutability():
    settings = get_settings()
    storage = get_storage()
    storage.ensure_buckets()
    key = f"tests/{uuid.uuid4()}/sample.bin"
    payload = b"siri-bhoovalaya-storage-check"
    stored = storage.put_bytes(settings.minio_bucket_originals, key, payload, immutable=True)
    assert storage.exists(stored.uri)
    assert storage.get_bytes(stored.uri) == payload

    with pytest.raises(FileExistsError):
        storage.put_bytes(settings.minio_bucket_originals, key, b"overwrite", immutable=True)

    storage.delete(stored.uri)
    assert not storage.exists(stored.uri)


@pytest.mark.integration
def test_falkordb_schema_and_repository_roundtrip(test_graph_name):
    init_res = initialize_graph_schema(graph_name=test_graph_name)
    assert init_res["schema_version"] == GRAPH_SCHEMA_VERSION
    assert get_schema_version(graph_name=test_graph_name) == GRAPH_SCHEMA_VERSION

    repo = FalkorGraphRepository(graph_name=test_graph_name)
    art_id = str(uuid.uuid4())
    page_id = str(uuid.uuid4())
    mat_id = str(uuid.uuid4())
    cell_id = str(uuid.uuid4())

    repo.upsert_artifact(art_id, "proj-1", "folio_1.pdf", "a" * 64, "application/pdf", "UPLOADED")
    repo.upsert_page(page_id, art_id, 1, 1200, 1200, "CAKRA_MATRIX", "PENDING_REVIEW")
    repo.upsert_matrix(mat_id, page_id, 4, 4, 1, "DETECTED_GRID", "VALID")
    repo.upsert_cell(cell_id, mat_id, 1, 1, 1, "12", "12", "ACCEPTED")

    # Idempotent second write should not duplicate
    repo.upsert_cell(cell_id, mat_id, 1, 1, 1, "12", "12", "ACCEPTED")

    sub = repo.get_artifact_subgraph(art_id)
    assert sub["artifact"]["id"] == art_id
    assert len(sub["pages"]) == 1
    assert len(sub["matrices"]) == 1

    cells = repo.get_matrix_cells(mat_id)
    assert len(cells) == 1
    assert cells[0]["accepted_value"] == "12"

    repo.delete_artifact_projection(art_id)
    sub_after = repo.get_artifact_subgraph(art_id)
    assert sub_after["artifact"] is None
    # Clean up test graph
    try:
        get_graph(test_graph_name).delete()
    except Exception:
        pass


@pytest.mark.integration
def test_end_to_end_pdf_to_matrix_correction_versioning_and_graph_sync():
    """Full 15-step Stage 1 integration workflow:
    Upload PDF -> SHA-256 -> MinIO -> Render -> Preprocess -> Detect -> Reconstruct ->
    Segment -> Store Crops -> Validate -> Retrieve API -> Correct Cell -> Approve Immutable Version -> FalkorDB sync.
    """
    db = get_session_factory()()
    project_id = str(uuid.uuid4())
    artifact_id = None
    try:
        project = Project(id=project_id, owner_id="test-suite", name="Integration Test Collection")
        db.add(project)
        db.commit()

        grid_png = generate_grid_image_png(rows=4, cols=4, cell_px=68, margin=70)
        pdf_bytes = wrap_pngs_into_pdf([grid_png])

        artifact, job = ingest_artifact_bytes(
            db=db,
            project_id=project_id,
            original_filename="test_cakra_4x4.pdf",
            file_bytes=pdf_bytes,
            source_edition="Test Fixture",
        )
        artifact_id = artifact.id
        assert len(artifact.sha256) == 64

        result = run_artifact_digitization_pipeline(db, artifact_id=artifact.id, job_id=job.id, dpi=150)
        assert result["status"] in ("PENDING_REVIEW", "COMPLETED")
        assert result["page_count"] == 1
        assert len(result["pages"][0]["matrix_ids"]) >= 1

        matrix_id = result["pages"][0]["matrix_ids"][0]
        matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
        assert matrix is not None
        assert matrix.rows == 4
        assert matrix.columns == 4
        assert matrix.active_version == 1
        assert matrix.status == "PENDING_REVIEW"  # Never auto-approved!

        v1 = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == matrix_id, MatrixVersion.version_number == 1)
            .first()
        )
        cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == v1.id).all()
        assert len(cells) == 16
        target_cell = cells[0]
        original_raw_ocr = target_cell.raw_ocr

        # Apply manual correction without overwriting raw_ocr
        apply_cell_corrections(
            db,
            matrix,
            BatchCellCorrectionRequest(
                reviewer_id="scholar-1",
                reason="Verified against manuscript plate",
                corrections=[
                    CellCorrectionItem(
                        cell_id=target_cell.id,
                        accepted_value="42",
                        review_status="CORRECTED",
                    )
                ],
            ),
        )
        db.refresh(target_cell)
        assert target_cell.accepted_value == "42"
        assert target_cell.raw_ocr == original_raw_ocr
        assert target_cell.review_status == "CORRECTED"

        # Approve matrix -> creates immutable Version 2
        v2 = approve_matrix_create_immutable_version(
            db, matrix, reviewer_id="scholar-1", reason="Approved v2"
        )
        assert v2.version_number == 2
        assert v2.approved_at is not None
        assert matrix.active_version == 2
        assert matrix.status == "APPROVED"

        events = db.query(ReviewEvent).filter(ReviewEvent.entity_id.in_([target_cell.id, matrix.id])).all()
        assert len(events) >= 2

        # Verify FalkorDB graph projection synchronized
        repo = FalkorGraphRepository()
        sub = repo.get_artifact_subgraph(artifact.id)
        assert sub["artifact"] is not None
        assert len(sub["matrices"]) >= 1

        # Verify FastAPI retrieval endpoints
        client = TestClient(app)
        resp = client.get(f"/api/v1/matrices/{matrix.id}/cells?include_spatial=true")
        assert resp.status_code == 200
        body = resp.json()
        assert body["version_number"] == 2
        assert body["total"] == 16
        assert body["cells"][0]["spatial_features"] is not None

        val_resp = client.get(f"/api/v1/matrices/{matrix.id}/validation")
        assert val_resp.status_code == 200
        assert val_resp.json()["status"] in ("VALID", "VALID_WITH_WARNINGS")
    finally:
        if artifact_id:
            try:
                FalkorGraphRepository().delete_artifact_projection(artifact_id)
            except Exception:
                pass
        proj = db.query(Project).filter(Project.id == project_id).first()
        if proj:
            db.delete(proj)
            db.commit()
        db.close()
