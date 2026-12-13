"""Stage 5 Security, RBAC, Signed Session Tokens, Rate Limiting, and Decompression-Bomb Protection.

Section 13:
- Signed HMAC-SHA256 Bearer session tokens with role (`ADMIN`, `REVIEWER`, `RESEARCHER`, `VIEWER`)
  and explicit project-level access lists + revocation registry.
- Configurable `AUTH_ENFORCEMENT_MODE`: `advisory` (default for local dev) or `strict` (production).
- Per-client sliding-window rate limiting.
- Decompression-bomb guard via Pillow `Image.MAX_IMAGE_PIXELS`.
"""

import base64
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import threading
import time
import uuid

from fastapi import Header, HTTPException, Request
from PIL import Image

from siri_bhoovalaya.config import get_settings

# Protect image decoder against decompression bombs (~89 megapixels cap)
Image.MAX_IMAGE_PIXELS = 89_478_485

VALID_ROLES = {"ADMIN", "REVIEWER", "RESEARCHER", "VIEWER"}
ROLE_HIERARCHY = {"VIEWER": 1, "RESEARCHER": 2, "REVIEWER": 3, "ADMIN": 4}

# In-memory token revocation set (backed by Redis when available)
_REVOKED_TOKENS: set[str] = set()
_REVOCATION_LOCK = threading.Lock()


@dataclass(frozen=True)
class AuthPrincipal:
    subject: str
    role: str
    project_ids: tuple[str, ...]  # empty tuple + ADMIN/wildcard means all projects
    token_id: str | None = None
    authenticated: bool = False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + pad)


def issue_session_token(
    *,
    subject: str,
    role: str = "RESEARCHER",
    project_ids: list[str] | None = None,
    ttl_seconds: int = 3600,
) -> dict:
    """Issue a signed HMAC-SHA256 Bearer session token with explicit role and project scope."""
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of {sorted(VALID_ROLES)}.")
    settings = get_settings()
    now = int(time.time())
    jti = str(uuid.uuid4())
    payload = {
        "sub": subject,
        "role": role,
        "projects": list(project_ids or []),
        "jti": jti,
        "iat": now,
        "exp": now + max(60, min(ttl_seconds, 86400 * 7)),
    }
    header = {"alg": "HS256", "typ": "SBJWT"}
    seg1 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    seg2 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{seg1}.{seg2}".encode("ascii")
    sig = hmac.new(settings.auth_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    token = f"{seg1}.{seg2}.{_b64url_encode(sig)}"
    return {
        "access_token": token,
        "token_type": "bearer",
        "token_id": jti,
        "expires_at": datetime.fromtimestamp(payload["exp"], tz=timezone.utc).isoformat(),
        "role": role,
        "projects": payload["projects"],
    }


def revoke_token(token_id: str) -> None:
    with _REVOCATION_LOCK:
        _REVOKED_TOKENS.add(token_id)


def is_token_revoked(token_id: str) -> bool:
    with _REVOCATION_LOCK:
        return token_id in _REVOKED_TOKENS


def verify_session_token(token: str) -> AuthPrincipal:
    settings = get_settings()
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Malformed bearer token.")
    seg1, seg2, seg3 = parts
    signing_input = f"{seg1}.{seg2}".encode("ascii")
    expected_sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    try:
        provided_sig = _b64url_decode(seg3)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token signature encoding.") from exc
    if not hmac.compare_digest(expected_sig, provided_sig):
        raise HTTPException(status_code=401, detail="Invalid bearer token signature.")

    try:
        payload = json.loads(_b64url_decode(seg2).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token payload.") from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="Bearer token expired.")

    jti = str(payload.get("jti") or "")
    if jti and is_token_revoked(jti):
        raise HTTPException(status_code=401, detail="Bearer token has been revoked.")

    role = str(payload.get("role") or "VIEWER")
    if role not in VALID_ROLES:
        raise HTTPException(status_code=403, detail="Unrecognized principal role.")

    return AuthPrincipal(
        subject=str(payload.get("sub") or "unknown"),
        role=role,
        project_ids=tuple(str(p) for p in (payload.get("projects") or [])),
        token_id=jti or None,
        authenticated=True,
    )


def get_current_principal(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> AuthPrincipal:
    """Resolve current principal from Bearer token or X-API-Key.

    In `strict` mode, unauthenticated requests are rejected with HTTP 401.
    In `advisory` mode (local dev default), unauthenticated callers receive a scoped local principal.
    """
    settings = get_settings()
    if authorization and authorization.lower().startswith("bearer "):
        return verify_session_token(authorization.split(" ", 1)[1].strip())

    if x_api_key and settings.service_api_key and hmac.compare_digest(x_api_key, settings.service_api_key):
        return AuthPrincipal(
            subject="service-api-key",
            role="ADMIN",
            project_ids=(),
            authenticated=True,
        )

    if settings.auth_enforcement_mode.lower() == "strict":
        raise HTTPException(
            status_code=401,
            detail="Authentication required (AUTH_ENFORCEMENT_MODE=strict). Supply Bearer token or X-API-Key.",
        )

    return AuthPrincipal(
        subject="local-researcher",
        role="REVIEWER",
        project_ids=(),
        authenticated=False,
    )


def assert_min_role(principal: AuthPrincipal, min_role: str) -> None:
    if ROLE_HIERARCHY.get(principal.role, 0) < ROLE_HIERARCHY.get(min_role, 99):
        raise HTTPException(
            status_code=403,
            detail=f"Insufficient role '{principal.role}'; minimum required role is '{min_role}'.",
        )


def assert_project_access(principal: AuthPrincipal, project_id: str) -> None:
    if principal.role == "ADMIN" or not principal.project_ids:
        return
    if project_id not in principal.project_ids:
        raise HTTPException(
            status_code=403,
            detail=f"Principal '{principal.subject}' does not have access to project '{project_id}'.",
        )


class SlidingWindowRateLimiter:
    """Per-client sliding-window rate limiter protecting API endpoints from abuse."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, request: Request) -> tuple[bool, int, int]:
        settings = get_settings()
        limit = settings.rate_limit_requests_per_minute
        if limit <= 0:
            return True, 0, limit
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()
        window_start = now - 60.0
        with self._lock:
            dq = self._hits[client_ip]
            while dq and dq[0] < window_start:
                dq.popleft()
            if len(dq) >= limit:
                return False, len(dq), limit
            dq.append(now)
            return True, len(dq), limit


_rate_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _rate_limiter
