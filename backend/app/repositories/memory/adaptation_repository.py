from typing import List, Optional, Dict
from app.models.adaptation import AdaptationPlan
from app.models.enums import AdaptationPlanStatus
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository


def resolve_legacy_active_plans(plans: List[AdaptationPlan]) -> List[AdaptationPlan]:
    """
    Normalizes a list of plans ensuring that for each (detection_id, audience_profile_id),
    only the newest plan is ACTIVE if multiple were previously marked ACTIVE (legacy data).
    """
    groups: dict = {}
    for p in plans:
        key = (p.detection_id, p.audience_profile_id or "FAMILY")
        groups.setdefault(key, []).append(p)

    normalized: List[AdaptationPlan] = []
    for key, group in groups.items():
        if len(group) == 1:
            normalized.append(group[0])
            continue

        group_sorted = sorted(
            group,
            key=lambda x: (x.version or 1, x.created_at.timestamp() if x.created_at else 0),
            reverse=True,
        )

        newest = group_sorted[0]
        for i, item in enumerate(group_sorted):
            if i == 0:
                normalized.append(item)
            else:
                if item.status == AdaptationPlanStatus.ACTIVE:
                    item_copy = item.model_copy(update={
                        "status": AdaptationPlanStatus.SUPERSEDED,
                        "superseded_by_plan_id": item.superseded_by_plan_id or newest.plan_id
                    })
                    normalized.append(item_copy)
                else:
                    normalized.append(item)

    return normalized


class InMemoryAdaptationPlanRepository(IAdaptationPlanRepository):
    """In-memory implementation of IAdaptationPlanRepository for testing."""

    def __init__(self) -> None:
        # Maps video_id -> {plan_id: AdaptationPlan}
        self._plans: Dict[str, Dict[str, AdaptationPlan]] = {}

    async def save_plans(
        self, video_id: str, plans: List[AdaptationPlan]
    ) -> List[AdaptationPlan]:
        if video_id not in self._plans:
            self._plans[video_id] = {}
        for p in plans:
            self._plans[video_id][p.plan_id] = p.model_copy(deep=True)
        return plans

    async def get_plans(
        self,
        video_id: str,
        strategy: Optional[str] = None,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
        audience_profile_id: Optional[str] = None,
        status: Optional[AdaptationPlanStatus] = None,
        include_history: bool = False,
    ) -> List[AdaptationPlan]:
        raw_plans = list(self._plans.get(video_id, {}).values())
        results = resolve_legacy_active_plans(raw_plans)

        if strategy:
            results = [p for p in results if p.strategy.value == strategy or p.strategy == strategy]
        if category:
            results = [p for p in results if p.category.value == category or p.category == category]
        if subtype:
            results = [p for p in results if p.subtype and p.subtype.lower() == subtype.lower()]
        if scene_id:
            results = [p for p in results if p.scene_id == scene_id]
        if detection_id:
            results = [p for p in results if p.detection_id == detection_id]
        if audience_profile_id:
            results = [p for p in results if p.audience_profile_id == audience_profile_id]

        if status:
            status_val = status.value if hasattr(status, "value") else str(status)
            results = [
                p for p in results
                if (p.status.value if hasattr(p.status, "value") else str(p.status)) == status_val
            ]
        elif not include_history:
            # Default: only ACTIVE plans
            results = [
                p for p in results
                if (p.status.value if hasattr(p.status, "value") else str(p.status)) == AdaptationPlanStatus.ACTIVE.value
            ]

        # Sort chronologically by original_start_ms, then version
        results.sort(key=lambda p: (p.original_start_ms, p.version if p.version else 1))
        return [p.model_copy(deep=True) for p in results]

    async def get_plan(
        self, video_id: str, plan_id: str
    ) -> Optional[AdaptationPlan]:
        p = self._plans.get(video_id, {}).get(plan_id)
        if p:
            return p.model_copy(deep=True)
        return None

    async def find_plan_by_id(
        self, plan_id: str
    ) -> Optional[tuple[str, AdaptationPlan]]:
        for vid, plans in self._plans.items():
            if plan_id in plans:
                return vid, plans[plan_id].model_copy(deep=True)
        return None

    async def delete_plans(self, video_id: str) -> int:
        if video_id in self._plans:
            count = len(self._plans[video_id])
            del self._plans[video_id]
            return count
        return 0
