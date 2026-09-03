"""ClickHouse has been removed. This module provides no-op stubs for backward compatibility."""
from app.config.logging import get_logger
from app.core.exceptions import SafeCutException

logger = get_logger(__name__)


class ClickHouseConnectionError(SafeCutException):
    """Stub: ClickHouse has been removed. Kept for import compatibility."""
    def __init__(self, message: str = "ClickHouse removed", details: dict = None):
        super().__init__(status_code=503, message=message, details=details or {})


def init_clickhouse_schema() -> None:
    """No-op: ClickHouse has been removed."""
    pass


async def check_clickhouse_health() -> bool:
    """No-op: ClickHouse has been removed. Returns True (not a blocker)."""
    return True


def get_clickhouse_client():
    """No-op: ClickHouse has been removed."""
    raise RuntimeError("ClickHouse has been removed from SafeCut. Use Firestore repositories.")


def reset_clickhouse_client() -> None:
    """No-op: ClickHouse has been removed."""
    pass
