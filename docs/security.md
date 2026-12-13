# Security & Governance Specification

## 1. Authentication, Session Management & RBAC (`backend/src/siri_bhoovalaya/fabric/security.py`)
- **Signed Bearer Tokens:** Stateless HMAC-SHA256 tokens (`POST /api/v1/auth/token`, `GET /api/v1/auth/me`) carrying `sub`, `role` (`VIEWER < RESEARCHER < REVIEWER < ADMIN`), explicit `projects` allowlist, `jti`, and bounded expiration (`exp`).
- **Token Revocation:** `POST /api/v1/auth/revoke` revokes tokens immediately by `jti`.
- **Service-to-Service Auth:** Constant-time `X-API-Key` verification against `SERVICE_API_KEY`.
- **Enforcement Modes:** `AUTH_ENFORCEMENT_MODE=advisory` (local development default) or `AUTH_ENFORCEMENT_MODE=strict` (mandatory in staging/production; rejects unauthenticated callers with HTTP 401).

## 2. File & Image Processing Hardening
- Actual magic-byte file signature validation (never trusting filenames or declared MIME types).
- Configurable upload size cap (`MAX_UPLOAD_SIZE_BYTES=104857600`) and PDF page cap (`MAX_PDF_PAGES=500`).
- Pillow decompression-bomb guard (`Image.MAX_IMAGE_PIXELS = 89_478_485`).
- Immutable original storage in MinIO `sb-originals` (write-once SHA-256 verification).

## 3. Agent & Prompt-Injection Security
- `sanitize_untrusted_text()` treats all PDF text, OCR, and retrieved passages strictly as untrusted data, neutralizing instruction-like strings before agent consumption.
- Least-privilege `AGENT_TOOL_PERMISSIONS` allowlist enforced on every tool call (`AgentToolCall.allowed`); disallowed calls raise `PermissionDeniedToolError` (HTTP 403).
- Hard constraint failures cannot be bypassed via API (`POST /decision` with `ACCEPTED` returns HTTP 409).

## 4. Network, Container & Secret Controls
- Security response headers enforced on every HTTP response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.
- Sliding-window per-client rate limiter (`RATE_LIMIT_REQUESTS_PER_MINUTE`).
- Backend, Worker, and Frontend Docker images run as **non-root least-privilege users** (`sbuser` UID 10001 and `nextjs`).
- `.env` and `backups/` are gitignored; zero credentials are committed.
- Source copyright & licence fields (`licence`, `copyright_status`) are retained on Stage 2 `Source`, `HistoricalWitness`, and `Passage` records; full copyrighted works are never scraped or redistributed.
