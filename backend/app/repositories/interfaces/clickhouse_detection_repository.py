from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.detection import ContentDetection, DetectionSummaryResponse


class IClickHouseContentDetectionIndexRepository(ABC):
    """Abstract interface for ClickHouse analytical indexing of Content Detections."""

    @abstractmethod
    async def insert_detections(self, video_id: str, detections: List[ContentDetection]) -> int:
        """Indexes content detections into ClickHouse table safecut_content_detections."""
        pass

    @abstractmethod
    async def delete_by_video_id(self, video_id: str) -> None:
        """Deletes all indexed detections for a single video_id."""
        pass

    @abstractmethod
    async def get_detections(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        """Retrieves detections ordered by start_ms with optional filtering."""
        pass

    @abstractmethod
    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
        """Computes summary metrics from ClickHouse."""
        pass

    @abstractmethod
    async def count_by_video_id(self, video_id: str) -> int:
        """Returns the total number of indexed detections for a video."""
        pass
