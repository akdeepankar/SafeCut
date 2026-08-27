from datetime import datetime, timezone
from typing import Dict, Any
from fastapi import APIRouter, status
from app.config.settings import settings
from app.db.firestore import check_firestore_health
from app.db.clickhouse import check_clickhouse_health

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    summary="Health Check",
    description="Returns backend operational status and service metadata including Firestore, ClickHouse, and Vertex AI.",
)
async def health_check() -> Dict[str, Any]:
    """Health check endpoint for Cloud Run, Kubernetes, and container liveness probes."""
    firestore_healthy = await check_firestore_health()
    clickhouse_healthy = await check_clickhouse_health()

    firestore_status = "connected" if firestore_healthy else "unavailable"
    clickhouse_status = "connected" if clickhouse_healthy else "unavailable"
    vertex_status = "configured" if settings.google_cloud_project else "unconfigured"

    overall_status = "ok" if (firestore_healthy and clickhouse_healthy) else "degraded"

    return {
        "status": overall_status,
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "services": {
            "firestore": firestore_status,
            "clickhouse": clickhouse_status,
            "vertex_ai": vertex_status,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
