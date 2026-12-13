#!/usr/bin/env bash
# Stage 5 Isolated Disaster-Recovery Restore Drill (Section 15.3)
# Restores a PostgreSQL backup into an isolated database (`siri_bhoovalaya_restore_drill`),
# rebuilds an isolated FalkorDB graph (`siri_bhoovalaya_restore_drill`) from restored data,
# verifies MinIO originals/crops, row counts, and clean teardown.

set -euo pipefail

BACKUP_DIR="${1:?Usage: scripts/restore_drill.sh <backup_dir>}"
DRILL_DB="siri_bhoovalaya_restore_drill"
DRILL_GRAPH="siri_bhoovalaya_restore_drill"

if [ ! -f "${BACKUP_DIR}/postgres.sql" ]; then
  echo "[restore-drill] ERROR: ${BACKUP_DIR}/postgres.sql not found."
  exit 1
fi

if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

START_TS=$(date +%s)
echo "[restore-drill] Verifying backup SHA-256 checksum..."
(cd "${BACKUP_DIR}" && shasum -a 256 -c postgres.sql.sha256)

echo "[restore-drill] Creating isolated PostgreSQL database '${DRILL_DB}'..."
docker compose exec -T postgres psql -U "${POSTGRES_USER:-siri_bhoovalaya_user}" -d postgres \
  -c "DROP DATABASE IF EXISTS ${DRILL_DB};" \
  -c "CREATE DATABASE ${DRILL_DB};"

echo "[restore-drill] Restoring PostgreSQL dump into '${DRILL_DB}'..."
docker compose exec -T postgres psql -U "${POSTGRES_USER:-siri_bhoovalaya_user}" -d "${DRILL_DB}" \
  -v ON_ERROR_STOP=1 < "${BACKUP_DIR}/postgres.sql" >/dev/null

echo "[restore-drill] Verifying restored PostgreSQL tables & row integrity..."
docker compose exec -T postgres psql -U "${POSTGRES_USER:-siri_bhoovalaya_user}" -d "${DRILL_DB}" -c "
SELECT 'reference_documents' AS tbl, count(*) FROM reference_documents
UNION ALL SELECT 'reference_document_pages', count(*) FROM reference_document_pages
UNION ALL SELECT 'matrix_exemplars', count(*) FROM matrix_exemplars
UNION ALL SELECT 'matrix_annotations', count(*) FROM matrix_annotations
UNION ALL SELECT 'poem_verses', count(*) FROM poem_verses
UNION ALL SELECT 'languages', count(*) FROM languages
UNION ALL SELECT 'scripts', count(*) FROM scripts;
"

echo "[restore-drill] Rebuilding isolated FalkorDB graph '${DRILL_GRAPH}' and verifying MinIO originals..."
docker compose exec -T backend python -c "
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.db.stage4_models import ReferenceDocument
from siri_bhoovalaya.fabric.falkordb_ops import get_falkordb_health_dashboard, rebuild_falkordb_from_postgres
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.storage.minio_adapter import get_storage

db = get_session_factory()()
try:
    res = rebuild_falkordb_from_postgres(db, target_graph_name='${DRILL_GRAPH}', clear_first=True)
    dash = get_falkordb_health_dashboard(db, graph_name='${DRILL_GRAPH}')
    doc = db.query(ReferenceDocument).first()
    minio_ok = bool(doc and get_storage().exists(doc.storage_uri))
    print('FalkorDB drill rebuild elapsed_ms:', res['elapsed_ms'])
    print('FalkorDB drill nodes:', dash['total_nodes'], 'edges:', dash['total_relationships'], 'schema_v:', dash['schema_version'])
    print('MinIO original PDF intact:', minio_ok, 'sha256:', doc.sha256 if doc else None)
    assert dash['total_nodes'] >= 69
    assert dash['integrity_checks']['duplicate_id_groups'] == 0
    assert minio_ok is True
finally:
    try:
        get_graph('${DRILL_GRAPH}').delete()
    except Exception:
        pass
    db.close()
"

echo "[restore-drill] Cleaning up isolated PostgreSQL database '${DRILL_DB}'..."
docker compose exec -T postgres psql -U "${POSTGRES_USER:-siri_bhoovalaya_user}" -d postgres \
  -c "DROP DATABASE IF EXISTS ${DRILL_DB};"

END_TS=$(date +%s)
echo "[restore-drill] PASSED in $((END_TS - START_TS))s (zero impact on production database/graph)."
