"""Health check route."""

from __future__ import annotations

from fastapi import APIRouter, Request

from office_mcp.api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(request: Request) -> HealthResponse:
    """Check service health."""
    deps = request.app.state.deps
    services: dict[str, str] = {}

    # Check PostgreSQL
    if deps.postgres:
        try:
            await deps.postgres.pool.fetchval("SELECT 1")
            services["postgres"] = "ok"
        except Exception:
            services["postgres"] = "error"

    # Check Redis
    if deps.redis:
        try:
            await deps.redis.client.ping()
            services["redis"] = "ok"
        except Exception:
            services["redis"] = "error"

    return HealthResponse(services=services)
