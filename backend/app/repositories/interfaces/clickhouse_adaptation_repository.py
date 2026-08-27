from abc import ABC, abstractmethod
from typing import List, Dict, Any
from app.models.adaptation import AdaptationPlan


class IClickHouseAdaptationPlanIndexRepository(ABC):
    """Abstract interface for indexing Adaptation Plans into ClickHouse Cloud memory."""

    @abstractmethod
    async def insert_plans(
        self, video_id: str, plans: List[AdaptationPlan]
    ) -> int:
        """Inserts adaptation plans into ClickHouse Cloud analytical memory."""
        pass

    @abstractmethod
    async def get_plans_by_video(self, video_id: str) -> List[Dict[str, Any]]:
        """Queries indexed adaptation plans from ClickHouse for a video."""
        pass
