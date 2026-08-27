import asyncio
import time
from typing import Optional, Any
import certifi
import clickhouse_connect
from clickhouse_connect.driver.client import Client as ClickHouseClient

from app.config.settings import settings
from app.config.logging import get_logger
from app.core.exceptions import SafeCutException

logger = get_logger(__name__)

_clickhouse_client: Optional[ClickHouseClient] = None

# DDL definitions for analytical memory tables
TRANSCRIPT_SEGMENTS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS safecut_transcript_segments (
    video_id String,
    segment_id String,
    start_ms UInt64,
    end_ms UInt64,
    text String,
    language LowCardinality(String),
    transcription_method LowCardinality(String),
    speaker Nullable(String),
    created_at DateTime64(3)
) ENGINE = MergeTree
ORDER BY (video_id, start_ms, segment_id)
"""

SCENES_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS safecut_scenes (
    video_id String,
    scene_id String,
    start_ms UInt64,
    end_ms UInt64,
    summary String,
    transcript String,
    location String,
    actions Array(String),
    character_names Array(String),
    character_descriptions Array(String),
    emotional_tone LowCardinality(String),
    narrative_purpose String,
    visual_description String,
    important_objects Array(String),
    continues_previous_scene Bool,
    confidence Float32,
    created_at DateTime64(3)
) ENGINE = MergeTree
ORDER BY (video_id, start_ms, scene_id)
"""

CONTENT_DETECTIONS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS safecut_content_detections (
    video_id String,
    detection_id String,
    scene_id String,
    category LowCardinality(String),
    subtype Nullable(String),
    start_ms UInt64,
    end_ms UInt64,
    severity LowCardinality(String),
    policy_action LowCardinality(String),
    description String,
    reason String,
    confidence Float32,
    audience_profile_id String,
    created_at DateTime64(3)
) ENGINE = MergeTree
ORDER BY (video_id, start_ms, detection_id)
"""

NARRATIVE_ANALYSES_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS safecut_narrative_analyses (
    video_id String,
    analysis_id String,
    scene_id String,
    detection_id String,
    original_event String,
    narrative_purpose String,
    emotional_intent String,
    relationship_before Array(String),
    relationship_after Array(String),
    plot_information_preserved Array(String),
    required_story_state_after_scene Array(String),
    continuity_requirements Array(String),
    dialogue_dependencies Array(String),
    next_scene_dependencies Array(String),
    adaptation_freedom LowCardinality(String),
    confidence Float32,
    created_at DateTime64(3)
) ENGINE = MergeTree
ORDER BY (video_id, scene_id, analysis_id)
"""

ADAPTATION_PLANS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS safecut_adaptation_plans (
    video_id String,
    plan_id String,
    scene_id String,
    detection_id String,
    audience_profile_id LowCardinality(String) DEFAULT 'FAMILY',
    status LowCardinality(String) DEFAULT 'ACTIVE',
    version UInt32 DEFAULT 1,
    supersedes_plan_id Nullable(String),
    superseded_by_plan_id Nullable(String),
    narrative_analysis_id Nullable(String),
    category LowCardinality(String),
    subtype Nullable(String),
    strategy LowCardinality(String),
    original_start_ms UInt64,
    original_end_ms UInt64,
    original_content String,
    replacement_content Nullable(String),
    replacement_description Nullable(String),
    adaptation_risk LowCardinality(String),
    confidence Float32,
    requires_human_review Bool,
    created_at DateTime64(3)
) ENGINE = MergeTree
ORDER BY (video_id, original_start_ms, plan_id)
"""


class ClickHouseConnectionError(SafeCutException):
    """Raised when ClickHouse Cloud connection or query execution fails."""
    def __init__(self, message: str, details: Optional[dict] = None):
        super().__init__(
            status_code=503,
            message=message,
            details=details or {},
        )


def get_clickhouse_client() -> ClickHouseClient:
    """
    Returns the singleton ClickHouse Cloud client.
    Initializes connection using settings without logging or exposing credentials.
    Uses certifi CA bundle for secure TLS verification across platforms.
    """
    global _clickhouse_client
    if _clickhouse_client is None:
        try:
            logger.info(
                f"Connecting to ClickHouse Cloud (host={settings.clickhouse_host}, "
                f"port={settings.CLICKHOUSE_PORT}, database={settings.clickhouse_database}, "
                f"user={settings.clickhouse_user}, secure={settings.clickhouse_secure})"
            )
            ca_cert_path = certifi.where() if settings.clickhouse_secure else None
            _clickhouse_client = clickhouse_connect.get_client(
                host=settings.clickhouse_host,
                port=settings.CLICKHOUSE_PORT,
                user=settings.clickhouse_user,
                password=settings.clickhouse_password,
                database=settings.clickhouse_database,
                secure=settings.clickhouse_secure,
                ca_cert=ca_cert_path,
                connect_timeout=10,
                send_receive_timeout=30,
            )
        except Exception as e:
            logger.error(f"ClickHouse Cloud connection failed to host '{settings.clickhouse_host}': {e}")
            raise ClickHouseConnectionError(
                message="Failed to connect to ClickHouse Cloud memory layer.",
                details={"host": settings.clickhouse_host, "error": str(e)},
            ) from e
    return _clickhouse_client


def reset_clickhouse_client() -> None:
    """Closes and resets the singleton ClickHouse client (used for testing/teardown)."""
    global _clickhouse_client
    if _clickhouse_client is not None:
        try:
            _clickhouse_client.close()
        except Exception:
            pass
        _clickhouse_client = None


def init_clickhouse_schema(client: Optional[ClickHouseClient] = None) -> None:
    """
    Idempotently initializes required tables in ClickHouse Cloud.
    Does not drop or delete existing data.
    """
    if client is None:
        client = get_clickhouse_client()

    logger.info("Ensuring ClickHouse Cloud analytical tables exist...")
    client.command(TRANSCRIPT_SEGMENTS_TABLE_DDL)
    client.command(SCENES_TABLE_DDL)
    client.command(CONTENT_DETECTIONS_TABLE_DDL)
    client.command(NARRATIVE_ANALYSES_TABLE_DDL)
    client.command(ADAPTATION_PLANS_TABLE_DDL)

    # Idempotent column migrations for existing tables
    try:
        client.command("ALTER TABLE safecut_adaptation_plans MODIFY COLUMN IF EXISTS subtype Nullable(String)")
        client.command("ALTER TABLE safecut_adaptation_plans ADD COLUMN IF NOT EXISTS audience_profile_id LowCardinality(String) DEFAULT 'FAMILY'")
        client.command("ALTER TABLE safecut_adaptation_plans ADD COLUMN IF NOT EXISTS status LowCardinality(String) DEFAULT 'ACTIVE'")
        client.command("ALTER TABLE safecut_adaptation_plans ADD COLUMN IF NOT EXISTS version UInt32 DEFAULT 1")
        client.command("ALTER TABLE safecut_adaptation_plans ADD COLUMN IF NOT EXISTS supersedes_plan_id Nullable(String)")
        client.command("ALTER TABLE safecut_adaptation_plans ADD COLUMN IF NOT EXISTS superseded_by_plan_id Nullable(String)")
    except Exception as alt_err:
        logger.warning(f"ClickHouse column migration notice: {alt_err}")

    logger.info("ClickHouse Cloud analytical schema verified.")


async def check_clickhouse_health(client: Optional[ClickHouseClient] = None) -> bool:
    """
    Executes SELECT 1 on ClickHouse Cloud without exposing credentials.
    Returns True if responsive, False otherwise.
    """
    def _ping():
        nonlocal client
        start = time.perf_counter()
        try:
            if client is None:
                client = get_clickhouse_client()
            res = client.query("SELECT 1")
            val = res.result_set[0][0]
            elapsed_ms = (time.perf_counter() - start) * 1000
            if val == 1:
                logger.debug(f"ClickHouse health check passed in {elapsed_ms:.2f}ms")
                return True
            return False
        except Exception as e:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.warning(f"ClickHouse health check failed after {elapsed_ms:.2f}ms: {e}")
            return False

    return await asyncio.to_thread(_ping)
