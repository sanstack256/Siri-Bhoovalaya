"""Health and dependency check endpoints."""

from fastapi import APIRouter, Response, status

from siri_bhoovalaya import __version__
from siri_bhoovalaya.db.session import check_postgres_health
from siri_bhoovalaya.graph.client import check_falkordb_health
from siri_bhoovalaya.schemas.health import DependencyStatus, HealthResponse
from siri_bhoovalaya.services.ocr.tesseract_adapter import get_ocr_adapter
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.celery_app import check_redis_health

router = APIRouter(prefix="/health", tags=["Infrastructure"])


def _collect_dependencies() -> list[DependencyStatus]:
    deps: list[DependencyStatus] = []

    pg_ok, pg_ms, pg_err = check_postgres_health()
    deps.append(
        DependencyStatus(
            name="postgresql",
            status="healthy" if pg_ok else "unhealthy",
            latency_ms=round(pg_ms, 2),
            error=pg_err,
        )
    )

    fk_ok, fk_ms, fk_det, fk_err = check_falkordb_health()
    deps.append(
        DependencyStatus(
            name="falkordb",
            status="healthy" if fk_ok else "unhealthy",
            latency_ms=round(fk_ms, 2),
            details=fk_det,
            error=fk_err,
        )
    )

    rd_ok, rd_ms, rd_det, rd_err = check_redis_health()
    deps.append(
        DependencyStatus(
            name="redis",
            status="healthy" if rd_ok else "unhealthy",
            latency_ms=round(rd_ms, 2),
            details=rd_det,
            error=rd_err,
        )
    )

    mo_ok, mo_ms, mo_det, mo_err = get_storage().health_check()
    deps.append(
        DependencyStatus(
            name="minio",
            status="healthy" if mo_ok else "unhealthy",
            latency_ms=round(mo_ms, 2),
            details=mo_det,
            error=mo_err,
        )
    )

    return deps


@router.get("/live")
def liveness() -> dict:
    return {"status": "alive", "version": __version__}


@router.get("", response_model=HealthResponse)
def health(response: Response) -> HealthResponse:
    deps = _collect_dependencies()
    all_ok = all(d.status == "healthy" for d in deps)
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="healthy" if all_ok else "unhealthy",
        service="siri-bhoovalaya-backend",
        version=__version__,
        dependencies=deps,
    )


@router.get("/dependencies", response_model=HealthResponse)
def dependencies_health(response: Response) -> HealthResponse:
    deps = _collect_dependencies()
    ocr = get_ocr_adapter()
    ocr_langs = ocr.available_languages()
    deps.append(
        DependencyStatus(
            name="tesseract_ocr",
            status="healthy" if bool(ocr_langs) else "unhealthy",
            latency_ms=0.0,
            details={"version": ocr._get_version(), "installed_languages": ocr_langs},
            error=None if ocr_langs else "Tesseract binary or language packs unavailable",
        )
    )
    mandatory_ok = all(
        d.status == "healthy" for d in deps if d.name in ("postgresql", "falkordb", "redis", "minio")
    )
    if not mandatory_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="healthy" if mandatory_ok else "unhealthy",
        service="siri-bhoovalaya-backend",
        version=__version__,
        dependencies=deps,
    )
