from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.adaptation import AdaptationPlan
from app.models.enums import AdaptationPlanStatus


class IAdaptationPlanRepository(ABC):
    """Abstract interface for Firestore operational persistence of Adaptation Plans."""

    @abstractmethod
    async def save_plans(
        self,
        video_id: str,
        plans: List[AdaptationPlan],
    ) -> List[AdaptationPlan]:
        """Saves a batch of adaptation plans into persistent storage."""
        pass

    @abstractmethod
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
        """Retrieves adaptation plans for a video with optional strategy/category/subtype/scene/status filtering."""
        pass

    @abstractmethod
    async def get_plan(
        self, video_id: str, plan_id: str
    ) -> Optional[AdaptationPlan]:
        """Retrieves a single adaptation plan by its ID."""
        pass

    @abstractmethod
    async def find_plan_by_id(
        self, plan_id: str
    ) -> Optional[tuple[str, AdaptationPlan]]:
        """Searches for an adaptation plan across all videos and returns (video_id, plan)."""
        pass

    @abstractmethod
    async def delete_plans(self, video_id: str) -> int:
        """Deletes all adaptation plans for a video."""
        pass
