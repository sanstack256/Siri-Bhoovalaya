# FalkorDB Knowledge Graph Schema (Version 2)

**Graph Database**: FalkorDB (`falkordb/falkordb:v4.24.0`, Python client `falkordb==1.2.0`). Neo4j is strictly prohibited.

## Active Node Labels (Stages 1 & 2)

- **Stage 1 Digitization**: `Artifact`, `Page`, `Region` (page region), `Matrix`, `Cell`, `GlyphCandidate`
- **Stage 2 Historical Knowledge**: `LanguageFamily`, `Language`, `LanguageVariety`, `ScriptFamily`, `Script`, `ScriptCharacter`, `GlyphVariant`, `Phoneme`, `PhoneticUnit`, `MulaVarna`, `HistoricalPeriod`, `Region` (historical/geographic), `Genre`, `HistoricalWitness`, `Source`, `Passage`, `HistoricalClaim`, `Evidence`
- **Schema Registry**: `SchemaMeta {id: 'siri_bhoovalaya_schema', version: 2, stage: 2}`
- **Reserved Stage 3–5 Labels**: `Bandha`, `Position`, `Mapping`, `Hypothesis`, `Verification`

## Active Relationships

- `(:Language)-[:HAS_VARIETY]->(:LanguageVariety)` & `(:LanguageVariety)-[:BELONGS_TO]->(:Language)`
- `(:Language)-[:PART_OF_FAMILY]->(:LanguageFamily)`
- `(:Script)-[:PART_OF_FAMILY]->(:ScriptFamily)`
- `(:Script)-[:HAS_CHARACTER]->(:ScriptCharacter)-[:HAS_VARIANT]->(:GlyphVariant)`
- `(:Language)-[:WRITTEN_IN {witness_id, source_id, reliability, reviewer_status}]->(:Script)`
- `(:LanguageVariety)-[:ATTESTED_IN]->(:HistoricalPeriod)`
- `(:Script)-[:USED_DURING]->(:HistoricalPeriod)` & `(:Script)-[:ATTESTED_IN_REGION]->(:Region)`
- `(:HistoricalWitness)-[:IN_LANGUAGE]->(:Language)`
- `(:HistoricalWitness)-[:USES_SCRIPT]->(:Script)`
- `(:HistoricalWitness)-[:DATED_TO]->(:HistoricalPeriod)`
- `(:HistoricalWitness)-[:FROM_REGION]->(:Region)`
- `(:HistoricalWitness)-[:HAS_GENRE]->(:Genre)`
- `(:HistoricalWitness)-[:HAS_PASSAGE]->(:Passage)-[:EXTRACTED_FROM]->(:Source)`
- `(:HistoricalClaim)-[:SUPPORTED_BY]->(:Source)` & `(:HistoricalClaim)-[:CONTRADICTED_BY]->(:Source)`
- `(:Source)-[:HAS_EVIDENCE]->(:Evidence)`
- `(:MulaVarna)-[:HAS_PHONETIC_REALIZATION]->(:PhoneticUnit)-[:REALIZED_IN]->(:ScriptCharacter)`

## Synchronization & Bounded Traversal

- PostgreSQL owns transactional state; approved changes enqueue into `graph_projection_outbox`.
- `reconcile_all_graph_outbox()` projects entries idempotently via `MERGE` on stable UUIDs.
- All read queries use parameterized Cypher, explicit `LIMIT` bounds, and `FALKORDB_QUERY_TIMEOUT_MS`.
