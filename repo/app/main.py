import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth, audit, organizations, roles, workflows,
    metrics, exports, validation, versioning, governance,
    search, data_dictionary, import_batches,
)
from app.core.config import settings
from app.core.logging_config import setup_logging
from app.middleware.audit import AuditContextMiddleware
from app.middleware.https import HTTPSEnforcementMiddleware
from app.services.sla_service import sla_background_loop
from app.services.background_jobs import governance_background_loop

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Configure structured logging at startup
    log_level = "DEBUG" if settings.ALLOW_HTTP else "INFO"
    setup_logging(level=log_level)

    # Auto-create schema only in dev/test mode; production uses Alembic migrations
    if settings.ALLOW_HTTP:
        from app.db.base import Base
        from app.db.session import engine
        import app.models  # noqa: F401
        Base.metadata.create_all(bind=engine)

    # Start background loops
    sla_task = asyncio.create_task(sla_background_loop())
    governance_task = asyncio.create_task(governance_background_loop())
    yield
    sla_task.cancel()
    governance_task.cancel()
    for task in [sla_task, governance_task]:
        try:
            await task
        except asyncio.CancelledError:
            pass


# Disable OpenAPI docs in production (when ALLOW_HTTP is false)
_openapi_url = f"{settings.API_V1_PREFIX}/openapi.json" if settings.ALLOW_HTTP else None
_docs_url = f"{settings.API_V1_PREFIX}/docs" if settings.ALLOW_HTTP else None
_redoc_url = f"{settings.API_V1_PREFIX}/redoc" if settings.ALLOW_HTTP else None

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=_openapi_url,
    docs_url=_docs_url,
    redoc_url=_redoc_url,
    lifespan=lifespan,
)

# --- Middleware (order matters — outermost first) ---
app.add_middleware(HTTPSEnforcementMiddleware)

_cors_origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()]
# Disable credentials when a wildcard origin is configured to prevent
# over-permissive cross-origin trust in production.
_cors_allow_creds = "*" not in _cors_origins

# Reject wildcard origins with credentials in production
if not settings.ALLOW_HTTP and "*" in _cors_origins:
    logger.warning(
        "CORS: Wildcard origin '*' detected in production. "
        "Credentials have been disabled automatically. "
        "Configure specific origins in ALLOWED_ORIGINS for credential support."
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_allow_creds,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Organization-Id"],
)
app.add_middleware(AuditContextMiddleware)

# --- Routers ---
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(organizations.router, prefix=settings.API_V1_PREFIX)
app.include_router(roles.router, prefix=settings.API_V1_PREFIX)
app.include_router(audit.router, prefix=settings.API_V1_PREFIX)
app.include_router(workflows.router, prefix=settings.API_V1_PREFIX)
app.include_router(metrics.router, prefix=settings.API_V1_PREFIX)
app.include_router(exports.router, prefix=settings.API_V1_PREFIX)
app.include_router(validation.router, prefix=settings.API_V1_PREFIX)
app.include_router(versioning.router, prefix=settings.API_V1_PREFIX)
app.include_router(governance.router, prefix=settings.API_V1_PREFIX)
app.include_router(search.router, prefix=settings.API_V1_PREFIX)
app.include_router(data_dictionary.router, prefix=settings.API_V1_PREFIX)
app.include_router(import_batches.router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}
