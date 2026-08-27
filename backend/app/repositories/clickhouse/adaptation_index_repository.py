import asyncio
import time
from typing import List, Optional, Dict, Any
from clickhouse_connect.driver.client import Client as ClickHouseClient

from app.models.adaptation import AdaptationPlan
from app.repositories.interfaces.clickhouse_adaptation_repository import (
    IClickHouseAdaptationPlanIndexRepository,
)
from app.db.clickhouse import get_clickhouse_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class ClickHouseAdaptationPlanIndexRepository(IClickHouseAdaptationPlanIndexRepository):
    """
    ClickHouse analytical index repository for Adaptation Plans.
    Table: safecut_adaptation_plans
    """

    def __init__(self, client: Optional[ClickHouseClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> ClickHouseClient:
        if self._client is None:
            self._client = get_clickhouse_client()
        return self._client

    def _insert_sync(self, video_id: str, plans: List[AdaptationPlan]) -> int:
        if not plans:
            return 0

        start_time = time.perf_counter()
        rows = []
        for p in plans:
            rows.append(
                [
                    p.video_id,
                    p.plan_id,
                    p.scene_id,
                    p.detection_id,
                    p.audience_profile_id or "FAMILY",
                    p.status.value if hasattr(p.status, "value") else str(p.status),
                    int(p.version or 1),
                    p.supersedes_plan_id,
                    p.superseded_by_plan_id,
                    p.narrative_analysis_id,
                    p.category.value if hasattr(p.category, "value") else str(p.category),
                    p.subtype,
                    p.strategy.value if hasattr(p.strategy, "value") else str(p.strategy),
                    int(p.original_start_ms),
                    int(p.original_end_ms),
                    str(p.original_content),
                    p.replacement_content,
                    p.replacement_description,
                    p.adaptation_risk.value if hasattr(p.adaptation_risk, "value") else str(p.adaptation_risk),
                    float(p.confidence),
                    bool(p.requires_human_review),
                    p.created_at,
                ]
            )

        columns = [
            "video_id",
            "plan_id",
            "scene_id",
            "detection_id",
            "audience_profile_id",
            "status",
            "version",
            "supersedes_plan_id",
            "superseded_by_plan_id",
            "narrative_analysis_id",
            "category",
            "subtype",
            "strategy",
            "original_start_ms",
            "original_end_ms",
            "original_content",
            "replacement_content",
            "replacement_description",
            "adaptation_risk",
            "confidence",
            "requires_human_review",
            "created_at",
        ]

        self.client.insert("safecut_adaptation_plans", rows, column_names=columns)
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        logger.info(
            f"[ClickHouse] Indexed {len(plans)} adaptation plans for video_id={video_id} in {elapsed_ms:.2f}ms"
        )
        return len(plans)

    async def insert_plans(
        self, video_id: str, plans: List[AdaptationPlan]
    ) -> int:
        return await asyncio.to_thread(self._insert_sync, video_id, plans)

    def _get_plans_by_video_sync(self, video_id: str) -> List[Dict[str, Any]]:
        query = """
        SELECT
            video_id,
            plan_id,
            scene_id,
            detection_id,
            audience_profile_id,
            status,
            version,
            supersedes_plan_id,
            superseded_by_plan_id,
            narrative_analysis_id,
            category,
            subtype,
            strategy,
            original_start_ms,
            original_end_ms,
            original_content,
            replacement_content,
            replacement_description,
            adaptation_risk,
            confidence,
            requires_human_review,
            created_at
        FROM safecut_adaptation_plans
        WHERE video_id = %(video_id)s
        ORDER BY original_start_ms ASC, version DESC, plan_id ASC
        """
        result = self.client.query(query, parameters={"video_id": video_id})
        col_names = result.column_names
        return [dict(zip(col_names, row)) for row in result.result_set]

    async def get_plans_by_video(self, video_id: str) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self._get_plans_by_video_sync, video_id)
