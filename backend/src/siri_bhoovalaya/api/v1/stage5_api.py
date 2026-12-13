"""Stage 5 REST API Endpoints:
- Security Auth & RBAC (`/api/v1/auth/*`)
- Intelligence Fabric Resolver, Provenance & Dependency Cache (`/api/v1/fabric/*`)
- Operational Dashboard, FalkorDB Hardening/Rebuild, Data Quality & Prometheus Metrics (`/api/v1/ops/*`)
- Research Report Export in HTML, PDF, and Provenance JSON (`/api/v1/research/workflows/{id}/report/export`)
- Gold Dataset Evaluation & Cold-vs-Warm Performance Benchmarks (`/api/v1/evaluation/*`)
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.db.stage4_models import ResearchReport
from siri_bhoovalaya.fabric.cache import get_fabric_cache, route_by_confidence
from siri_bhoovalaya.fabric.data_quality import run_data_quality_audit
from siri_bhoovalaya.fabric.evaluation import (
    run_cold_vs_warm_performance_benchmark,
    run_gold_dataset_evaluation,
)
from siri_bhoovalaya.fabric.falkordb_ops import (
    get_falkordb_health_dashboard,
    rebuild_falkordb_from_postgres,
)
from siri_bhoovalaya.fabric.observability import (
    build_operational_dashboard,
    evaluate_operational_alerts,
    get_metrics_collector,
)
from siri_bhoovalaya.fabric.report_export import (
    build_provenance_bundle,
    render_report_html,
    render_report_pdf,
)
from siri_bhoovalaya.fabric.resolver import (
    resolve_entity_by_id,
    trace_workflow_provenance_chain,
)
from siri_bhoovalaya.fabric.security import (
    AuthPrincipal,
    assert_min_role,
    get_current_principal,
    issue_session_token,
    revoke_token,
)

router = APIRouter(tags=["Stage 5 — Intelligence Fabric, Operations, Security & Evaluation"])


# ---------------------------------------------------------------------------
# 1. Authentication & RBAC
# ---------------------------------------------------------------------------


class IssueTokenRequest(BaseModel):
    subject: str = Field(..., min_length=2, max_length=128)
    role: str = Field(default="RESEARCHER", pattern="^(ADMIN|REVIEWER|RESEARCHER|VIEWER)$")
    project_ids: list[str] = Field(default_factory=list)
    ttl_seconds: int = Field(default=3600, ge=60, le=604800)


class RevokeTokenRequest(BaseModel):
    token_id: str = Field(..., min_length=4)


class CacheInvalidateRequest(BaseModel):
    entity_type: str = Field(..., min_length=2)
    entity_id: str | None = None


class ConfidenceRouteRequest(BaseModel):
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    blur_warning: bool = False
    alternative_disagreement: bool = False


class RebuildGraphRequest(BaseModel):
    clear_first: bool = False
    target_graph_name: str | None = None


@router.post("/auth/token")
def api_issue_token(body: IssueTokenRequest):
    return issue_session_token(
        subject=body.subject,
        role=body.role,
        project_ids=body.project_ids,
        ttl_seconds=body.ttl_seconds,
    )


@router.post("/auth/revoke")
def api_revoke_token(
    body: RevokeTokenRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
):
    assert_min_role(principal, "RESEARCHER")
    revoke_token(body.token_id)
    return {"revoked": True, "token_id": body.token_id}


@router.get("/auth/me")
def api_auth_me(principal: AuthPrincipal = Depends(get_current_principal)):
    return {
        "subject": principal.subject,
        "role": principal.role,
        "project_ids": list(principal.project_ids),
        "token_id": principal.token_id,
        "authenticated": principal.authenticated,
    }


# ---------------------------------------------------------------------------
# 2. Intelligence Fabric: Unified Resolver, Provenance & Dependency Cache
# ---------------------------------------------------------------------------


@router.get("/fabric/resolve/{entity_type}/{entity_id}")
def api_fabric_resolve(entity_type: str, entity_id: str, db: Session = Depends(get_db)):
    try:
        return resolve_entity_by_id(db, entity_type, entity_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/fabric/provenance/{workflow_id}")
def api_fabric_provenance(workflow_id: str, db: Session = Depends(get_db)):
    try:
        return trace_workflow_provenance_chain(db, workflow_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/fabric/cache")
def api_fabric_cache_telemetry():
    return get_fabric_cache().get_telemetry()


@router.post("/fabric/cache/invalidate")
def api_fabric_cache_invalidate(
    body: CacheInvalidateRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
):
    assert_min_role(principal, "RESEARCHER")
    return get_fabric_cache().invalidate_dependency(body.entity_type, body.entity_id)


@router.post("/fabric/confidence-route")
def api_fabric_confidence_route(body: ConfidenceRouteRequest):
    return route_by_confidence(
        ocr_confidence=body.ocr_confidence,
        blur_warning=body.blur_warning,
        alternative_disagreement=body.alternative_disagreement,
    )


@router.get("/fabric/memory")
def api_fabric_memory_list(
    matrix_version_id: str | None = None,
    position_id: str | None = None,
    bandha_version_id: str | None = None,
    include_invalidated: bool = False,
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    from siri_bhoovalaya.fabric.memory import query_verified_memory

    items = query_verified_memory(
        db,
        matrix_version_id=matrix_version_id,
        position_id=position_id,
        bandha_version_id=bandha_version_id,
        include_invalidated=include_invalidated,
        limit=limit,
    )
    return {
        "items": [
            {
                "id": m.id,
                "memory_type": m.memory_type,
                "verification_status": m.verification_status,
                "summary": m.summary,
                "workflow_id": m.workflow_id,
                "hypothesis_id": m.hypothesis_id,
                "matrix_version_id": m.matrix_version_id,
                "position_id": m.position_id,
                "bandha_version_id": m.bandha_version_id,
                "evidence_hash": m.evidence_hash,
                "invalidated_at": m.invalidated_at.isoformat() if m.invalidated_at else None,
                "invalidation_reason": m.invalidation_reason,
                "created_at": m.created_at.isoformat(),
            }
            for m in items
        ],
        "total": len(items),
    }


@router.post("/fabric/memory/invalidate")
def api_fabric_memory_invalidate(
    entity_type: str = Query(...),
    entity_id: str = Query(...),
    reason: str = Query(default="Upstream artifact modified"),
    db: Session = Depends(get_db),
):
    from siri_bhoovalaya.fabric.cache import get_fabric_cache
    from siri_bhoovalaya.fabric.memory import invalidate_memory_for_dependency

    mem_cleared = invalidate_memory_for_dependency(
        db, entity_type=entity_type, entity_id=entity_id, reason=reason
    )
    cache_res = get_fabric_cache().invalidate_dependency(entity_type, entity_id)
    db.commit()
    return {"memory_invalidated": mem_cleared, "cache_invalidation": cache_res}


# ---------------------------------------------------------------------------
# 3. Operational Dashboard, FalkorDB Hardening, Data Quality & Metrics
# ---------------------------------------------------------------------------


@router.get("/ops/dashboard")
def api_ops_dashboard(db: Session = Depends(get_db)):
    return build_operational_dashboard(db)


@router.get("/ops/alerts")
def api_ops_alerts(db: Session = Depends(get_db)):
    return evaluate_operational_alerts(db)


@router.get("/ops/metrics")
def api_ops_metrics(
    format: str = Query(default="json", pattern="^(json|prometheus)$"),
    db: Session = Depends(get_db),
):
    collector = get_metrics_collector()
    if format == "prometheus":
        return PlainTextResponse(collector.to_prometheus_text(db), media_type="text/plain; version=0.0.4")
    return collector.snapshot()


@router.get("/ops/falkordb")
def api_ops_falkordb(
    graph_name: str | None = None,
    db: Session = Depends(get_db),
):
    return get_falkordb_health_dashboard(db, graph_name=graph_name)


@router.post("/ops/falkordb/rebuild")
def api_ops_falkordb_rebuild(
    body: RebuildGraphRequest,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
):
    assert_min_role(principal, "REVIEWER")
    return rebuild_falkordb_from_postgres(
        db, target_graph_name=body.target_graph_name, clear_first=body.clear_first
    )


@router.get("/ops/data-quality")
def api_ops_data_quality(db: Session = Depends(get_db)):
    return run_data_quality_audit(db)


# ---------------------------------------------------------------------------
# 4. Research Report Exports (HTML, PDF, Machine-Readable Provenance JSON)
# ---------------------------------------------------------------------------


@router.get("/research/workflows/{workflow_id}/report/export")
def api_export_research_report(
    workflow_id: str,
    format: str = Query(default="html", pattern="^(html|pdf|json)$"),
    version: int | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(ResearchReport).filter(ResearchReport.workflow_id == workflow_id)
    if version is not None:
        q = q.filter(ResearchReport.version_number == version)
    report = q.order_by(ResearchReport.version_number.desc()).first()
    if report is None:
        raise HTTPException(status_code=404, detail="ResearchReport not found.")

    chain = trace_workflow_provenance_chain(db, workflow_id)
    fname_base = f"siri_bhoovalaya_report_{workflow_id[:8]}_v{report.version_number}"

    if format == "json":
        bundle = build_provenance_bundle(report, chain)
        return JSONResponse(
            content=bundle,
            headers={"Content-Disposition": f'attachment; filename="{fname_base}.json"'},
        )
    if format == "pdf":
        pdf_bytes = render_report_pdf(report, chain)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname_base}.pdf"'},
        )
    html_text = render_report_html(report, chain)
    return HTMLResponse(
        content=html_text,
        headers={"Content-Disposition": f'inline; filename="{fname_base}.html"'},
    )


# ---------------------------------------------------------------------------
# 5. Gold Dataset Evaluation & Cold-vs-Warm Performance Benchmarks
# ---------------------------------------------------------------------------


@router.get("/evaluation/run")
def api_run_evaluation(db: Session = Depends(get_db)):
    return run_gold_dataset_evaluation(db)


@router.get("/evaluation/benchmark")
def api_run_benchmark(
    iterations: int = Query(default=10, ge=3, le=50),
    db: Session = Depends(get_db),
):
    return run_cold_vs_warm_performance_benchmark(db, iterations=iterations)
