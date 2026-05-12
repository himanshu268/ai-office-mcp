"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from office_mcp.api.deps import AppDeps
from office_mcp.api.routes import agents, control, health, hitl, replay, sessions

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan: initialize and shutdown services."""
    deps = AppDeps()

    database_url = os.getenv("DATABASE_URL", "postgresql://mcp:mcp_dev@localhost:5432/ai_office_mcp")
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")

    try:
        await deps.init(database_url=database_url, redis_url=redis_url)
    except Exception:
        logger.warning("Running without persistence (DB/Redis not available)")
        await deps.init()

    app.state.deps = deps
    logger.info("AI Office MCP started")

    yield

    await deps.shutdown()
    logger.info("AI Office MCP stopped")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="AI Office MCP",
        description="Multi-agent Coordination Platform — Observability for AI Agents",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routes
    app.include_router(health.router)
    app.include_router(sessions.router)
    app.include_router(agents.router)
    app.include_router(control.router)
    app.include_router(hitl.router)
    app.include_router(replay.router)

    return app
