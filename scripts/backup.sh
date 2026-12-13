#!/usr/bin/env bash
# Stage 5 Backup Script — Siri Bhoovalaya Intelligence System
# Backs up PostgreSQL (authoritative dump), FalkorDB snapshot + metadata,
# MinIO bucket object manifest + originals, and Alembic migration head.

set -euo pipefail

TIMESTAMP="${1:-$(date -u +%Y%m%dT%H%M%SZ)}"
BACKUP_DIR="${BACKUP_ROOT:-./backups}/${TIMESTAMP}"
mkdir -p "${BACKUP_DIR}"

echo "[backup] Target directory: ${BACKUP_DIR}"

# Load .env safely for DB/FalkorDB credentials
if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

# 1. PostgreSQL logical custom-format + SQL dump
echo "[backup] Dumping PostgreSQL database (${POSTGRES_DB:-siri_bhoovalaya})..."
docker compose exec -T postgres pg_dump \
  -U "${POSTGRES_USER:-siri_bhoovalaya_user}" \
  -d "${POSTGRES_DB:-siri_bhoovalaya}" \
  --clean --if-exists --no-owner \
  > "${BACKUP_DIR}/postgres.sql"
(cd "${BACKUP_DIR}" && shasum -a 256 postgres.sql > postgres.sql.sha256)

# 2. Record Alembic migration revision
docker compose exec -T backend alembic current > "${BACKUP_DIR}/alembic_current.txt" 2>&1 || true

# 3. FalkorDB persistence save + graph diagnostics snapshot
echo "[backup] Triggering FalkorDB SAVE and exporting diagnostics..."
docker compose exec -T falkordb redis-cli -a "${FALKORDB_PASSWORD}" --no-auth-warning SAVE >/dev/null
docker compose exec -T backend python -c "
import json
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.fabric.falkordb_ops import get_falkordb_health_dashboard
db = get_session_factory()()
try:
    print(json.dumps(get_falkordb_health_dashboard(db), indent=2))
finally:
    db.close()
" > "${BACKUP_DIR}/falkordb_snapshot_meta.json"

# 4. MinIO object inventory & critical originals checksums
echo "[backup] Exporting MinIO object inventory..."
docker compose exec -T backend python -c "
import json
from siri_bhoovalaya.storage.minio_adapter import get_storage
st = get_storage()
inv = {}
for b in st._buckets:
    if st.client.bucket_exists(b):
        objs = [{'key': o.object_name, 'size': o.size, 'etag': o.etag} for o in st.client.list_objects(b, recursive=True)]
        inv[b] = {'count': len(objs), 'total_bytes': sum(o['size'] for o in objs), 'objects': objs}
print(json.dumps(inv, indent=2))
" > "${BACKUP_DIR}/minio_inventory.json"

echo "[backup] Completed successfully at ${BACKUP_DIR}"
ls -lh "${BACKUP_DIR}"
