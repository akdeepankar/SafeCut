from typing import Optional
from google.cloud import firestore
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)

_firestore_client: Optional[firestore.Client] = None


def get_firestore_client() -> firestore.Client:
    """
    Returns the singleton Google Cloud Firestore client.
    Authenticates automatically using Application Default Credentials (ADC).
    """
    global _firestore_client
    if _firestore_client is None:
        try:
            project_id = settings.google_cloud_project
            database_id = settings.FIRESTORE_DATABASE or "(default)"
            logger.info(
                f"Initializing Google Cloud Firestore Client (project={project_id}, database={database_id})"
            )
            _firestore_client = firestore.Client(
                project=project_id,
                database=database_id,
            )
        except Exception as e:
            logger.error(f"Failed to initialize Firestore client: {e}")
            raise
    return _firestore_client


def reset_firestore_client() -> None:
    """Closes and resets the singleton Firestore client (used for testing/teardown)."""
    global _firestore_client
    if _firestore_client is not None:
        try:
            _firestore_client.close()
        except Exception:
            pass
        _firestore_client = None


async def check_firestore_health() -> bool:
    """
    Verifies connectivity to Google Cloud Firestore without modifying data.
    """
    import asyncio

    def _ping():
        try:
            client = get_firestore_client()
            # Perform a lightweight metadata/collection check
            _ = next(client.collections(), None)
            return True
        except Exception as e:
            logger.warning(f"Firestore health check failed: {e}")
            return False

    return await asyncio.to_thread(_ping)
