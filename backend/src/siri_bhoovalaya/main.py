"""FastAPI application entrypoint with lifespan initialization, structured logging, and OpenTelemetry."""

from contextlib import asynccontextmanager
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
import structlog

from siri_bhoovalaya import __version__
from siri_bhoovalaya.api.v1.router import api_router
from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.fabric.observability import get_metrics_collector
from siri_bhoovalaya.fabric.security import get_rate_limiter
from siri_bhoovalaya.logging_config import configure_observability, get_logger
from siri_bhoovalaya.stage4.graph import initialize_stage4_graph_schema
from siri_bhoovalaya.storage.minio_adapter import get_storage

configure_observability()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("backend_starting", version=__version__)
    try:
        get_storage().ensure_buckets()
    except Exception as exc:  # noqa: BLE001
        logger.warning("startup_minio_init_warning", error=str(exc))

    try:
        initialize_stage4_graph_schema()
    except Exception as exc:  # noqa: BLE001
        logger.warning("startup_falkordb_init_warning", error=str(exc))

    yield
    logger.info("backend_shutting_down")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Siri Bhoovalaya Intelligence System API",
        version=__version__,
        description=(
            "Stage 1 Platform Foundation: Document Ingestion, PDF/Image Digitization, "
            "Matrix Detection & Adaptive Segmentation, Human Review, and FalkorDB Graph Projection."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_trace_middleware(request: Request, call_next):
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            trace_id=trace_id,
            method=request.method,
            path=request.url.path,
        )
        start = time.perf_counter()
        allowed, cur_hits, max_hits = get_rate_limiter().check(request)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded ({cur_hits}/{max_hits} req/min).", "trace_id": trace_id},
            )
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled_api_exception")
            get_metrics_collector().record_http(request.method, request.url.path, 500, round((time.perf_counter() - start) * 1000.0, 2))
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error.", "trace_id": trace_id},
            )
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        get_metrics_collector().record_http(request.method, request.url.path, response.status_code, elapsed_ms)
        response.headers["X-Trace-Id"] = trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        logger.info("http_request", status_code=response.status_code, elapsed_ms=elapsed_ms)
        return response

    app.include_router(api_router)
    FastAPIInstrumentor.instrument_app(app)
    return app


app = create_app()
