# Backup, Restore & Disaster Recovery Policy

## 1. Operational Backup Policy & Coverage
Because PostgreSQL is the authoritative transactional store and MinIO stores immutable source binaries:
- **PostgreSQL (`postgres.sql` + `.sha256`):** Full logical dump via `pg_dump --clean --if-exists --no-owner`, including Alembic migration state (`alembic_current.txt`), all Stage 1–5 tables, review audit trails, decode manifests, and immutable reports.
- **FalkorDB:** Persistence snapshot triggered via `redis-cli SAVE` + JSON graph diagnostics (`falkordb_snapshot_meta.json`). Additionally, FalkorDB can be **completely rebuilt from PostgreSQL** via `rebuild_falkordb_from_postgres()`.
- **MinIO (`sb-originals`, `sb-derived`, `sb-exports`):** Complete object inventory manifest (`minio_inventory.json`); in production, replicate `sb-originals` and `sb-exports` to versioned off-host S3/object storage with server-side encryption (SSE-KMS/AES-256).
- **Redis:** Treated as recoverable ephemeral infrastructure (queues/locks/dependency cache reconstructible from PostgreSQL & Celery re-dispatch; AOF enabled for local continuity).

**Recommended Cadence (Operational Baseline):**
- Automated daily PostgreSQL backups + MinIO object replication; retain 14 daily and 4 weekly encrypted snapshots; run isolated restore drill before every major release.

## 2. Creating a Backup
```bash
bash scripts/backup.sh
# or: make backup
```

## 3. Isolated Restore Drill Verification
```bash
bash scripts/restore_drill.sh backups/<TIMESTAMP>
# or: make restore-drill
```
The drill verifies end-to-end without affecting production data:
1. Verifies backup SHA-256 checksum.
2. Creates isolated PostgreSQL DB `siri_bhoovalaya_restore_drill` and restores `postgres.sql` with `ON_ERROR_STOP=1`.
3. Validates table row counts across `reference_documents`, `reference_document_pages`, `matrix_exemplars`, `matrix_annotations`, `poem_verses`, `languages`, and `scripts`.
4. Rebuilds isolated FalkorDB graph `siri_bhoovalaya_restore_drill` cleanly from PostgreSQL and asserts `>= 69` nodes and `0` duplicate ID groups.
5. Verifies original 69-page PDF availability in MinIO `sb-originals`.
6. Drops both isolated drill artifacts and reports exact elapsed recovery duration.
