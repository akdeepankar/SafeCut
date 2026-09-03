"""Firestore-backed implementation of IClickHouseAdaptationPlanIndexRepository."""
from typing import List, Dict, Any
from app.models.adaptation import AdaptationPlan
from app.repositories.interfaces.clickhouse_adaptation_repository import IClickHouseAdaptationPlanIndexRepository
from app.repositories.firestore.adaptation_repository import FirestoreAdaptationPlanRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreAdaptationIndexRepository(IClickHouseAdaptationPlanIndexRepository):
    """
    Firestore-backed implementation of the adaptation plan analytical index.
    Replaces the ClickHouse adaptation plan index repository.
    """

    def __init__(self) -> None:
        self._plan_repo = FirestoreAdaptationPlanRepository()

    async def insert_plans(self, video_id: str, plans: List[AdaptationPlan]) -> int:
        """No-op: plans are already saved to Firestore as source of truth."""
        return len(plans)

    async def get_plans_by_video(self, video_id: str) -> List[Dict[str, Any]]:
        """Retrieves adaptation plans for a video from Firestore."""
        plans = await self._plan_repo.get_plans(video_id, include_history=True)
        if not plans:
            return []
        result = []
        for p in plans:
            result.append({
                "video_id": p.video_id,
                "plan_id": p.plan_id,
                "scene_id": p.scene_id,
                "detection_id": p.detection_id,
                "audience_profile_id": p.audience_profile_id,
                "status": p.status.value if hasattr(p.status, "value") else str(p.status),
                "version": p.version,
                "supersedes_plan_id": p.supersedes_plan_id,
                "superseded_by_plan_id": p.superseded_by_plan_id,
                "narrative_analysis_id": p.narrative_analysis_id,
                "category": p.category.value if hasattr(p.category, "value") else str(p.category),
                "subtype": p.subtype,
                "strategy": p.strategy.value if hasattr(p.strategy, "value") else str(p.strategy),
                "original_start_ms": p.original_start_ms,
                "original_end_ms": p.original_end_ms,
                "original_content": str(p.original_content),
                "replacement_content": p.replacement_content,
                "replacement_description": p.replacement_description,
                "adaptation_risk": p.adaptation_risk.value if hasattr(p.adaptation_risk, "value") else str(p.adaptation_risk),
                "confidence": float(p.confidence),
                "requires_human_review": bool(p.requires_human_review),
                "created_at": p.created_at,
            })
        return result
