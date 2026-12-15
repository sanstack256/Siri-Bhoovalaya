"""API v1 router aggregating all Stage 1 endpoints."""

from fastapi import APIRouter

from siri_bhoovalaya.api.v1 import (
    artifacts,
    collection_analysis_api,
    decode_api,
    graph_api,
    graphrag_api,
    health,
    intelligence_api,
    jobs,
    knowledge,
    matrices,
    overview,
    pages,
    projects,
    stage4_api,
    stage5_api,
    traversal_api,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(overview.router)
api_router.include_router(projects.router)
api_router.include_router(artifacts.router)
api_router.include_router(pages.router)
api_router.include_router(matrices.router)
api_router.include_router(jobs.router)
api_router.include_router(knowledge.router)
api_router.include_router(graph_api.router)
api_router.include_router(graphrag_api.router)
api_router.include_router(intelligence_api.router)
api_router.include_router(collection_analysis_api.router)
api_router.include_router(decode_api.router)
api_router.include_router(stage4_api.router)
api_router.include_router(stage5_api.router)
api_router.include_router(traversal_api.router)
