from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from app.config.settings import settings
from app.config.logging import setup_logging, get_logger
from app.core.exceptions import SafeCutException
from app.api.v1.router import api_v1_router
from app.api.v1.health import router as health_router
from app.api.deps import get_audience_profile_repository
from app.services.audience_profile_service import AudienceProfileService

# Initialize structured logging
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application startup and shutdown lifecycle management."""
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION} in {settings.ENVIRONMENT} mode")
    try:
        # Idempotently seed built-in audience profiles into persistent storage
        profile_repo = get_audience_profile_repository()
        profile_service = AudienceProfileService(profile_repository=profile_repo)
        await profile_service.seed_builtin_profiles()
    except Exception as e:
        logger.warning(f"Could not seed built-in audience profiles on startup: {e}")

    logger.info(
        f"[VertexAIVeoProvider]\nproject={settings.google_cloud_project}\nlocation={settings.veo_location}\nmodel={settings.VISUAL_GENERATION_MODEL}"
    )

    yield
    logger.info(f"Shutting down {settings.APP_NAME}")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Agentic video adaptation platform that creates audience-appropriate versions of videos while preserving narrative intent.",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# Configure CORS with dynamic origin matching for credential support
from fastapi.middleware.cors import CORSMiddleware

# Parse allowed origins from settings
origins = [o for o in settings.CORS_ORIGINS if o != "*"] if hasattr(settings.CORS_ORIGINS, "__iter__") else []
if "http://localhost:3000" not in origins:
    origins.extend(["http://localhost:3000", "http://127.0.0.1:3000"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"https://.*\.run\.app|http://localhost:\d+|http://127\.0\.0\.1:\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception Handlers
@app.exception_handler(SafeCutException)
async def safecut_exception_handler(request: Request, exc: SafeCutException) -> JSONResponse:
    """Handles domain-specific application exceptions."""
    logger.warning(
        f"Domain error processing {request.method} {request.url.path}: {exc.message} "
        f"(status: {exc.status_code}, details: {exc.details})"
    )
    error_name = (exc.details.get("error") if isinstance(exc.details, dict) and "error" in exc.details else exc.__class__.__name__)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": error_name,
            "message": exc.message,
            "details": exc.details,
            "path": request.url.path,
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handles request payload validation errors with clear messages."""
    logger.warning(f"Validation error on {request.method} {request.url.path}: {exc.errors()}")
    return JSONResponse(
        status_code=422,
        content={
            "error": "ValidationError",
            "message": "Invalid request payload format.",
            "details": exc.errors(),
            "path": request.url.path,
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catches and sanitizes unexpected server exceptions."""
    logger.error(f"Unhandled exception on {request.method} {request.url.path}: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "InternalServerError",
            "message": "An unexpected server error occurred while processing the request.",
            "details": {"error": str(exc)} if settings.DEBUG else {},
            "path": request.url.path,
        },
    )


# Root Health Check (for Cloud Run / Load Balancer probes)
app.include_router(health_router)

# Mount API Routers
# Mount directly at /api for POST /api/videos/import and /api/health
app.include_router(api_v1_router, prefix="/api")
# Also mount at /api/v1 for versioned routing
app.include_router(api_v1_router, prefix="/api/v1")
