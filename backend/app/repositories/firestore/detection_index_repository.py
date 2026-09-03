"""Firestore-backed implementation of IClickHouseContentDetectionIndexRepository."""
from typing import List, Optional
from app.models.detection import ContentDetection, DetectionSummaryResponse
from app.repositories.interfaces.clickhouse_detection_repository import IClickHouseContentDetectionIndexRepository
from app.repositories.firestore.content_detection_repository import FirestoreContentDetectionRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreDetectionIndexRepository(IClickHouseContentDetectionIndexRepository):
    """
    Firestore-backed implementation of content detection analytical index.
    Replaces the ClickHouse detection index repository.
    """

    def __init__(self) -> None:
        self._detection_repo = FirestoreContentDetectionRepository()

    async def insert_detections(self, video_id: str, detections: List[ContentDetection]) -> int:
        """No-op: detections are already saved to Firestore as source of truth."""
        return len(detections)

    async def delete_by_video_id(self, video_id: str) -> None:
        """No-op: do not delete from source-of-truth Firestore."""
        pass

    async def get_detections(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> List[ContentDetection]:
        """Retrieves detections from Firestore with optional filtering."""
        return await self._detection_repo.get_detections(
            video_id=video_id,
            category=category,
            subtype=subtype,
            action=action,
            scene_id=scene_id,
        )

    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
        """Computes a summary of detections from Firestore."""
        return await self._detection_repo.get_summary(video_id)

    async def count_by_video_id(self, video_id: str) -> int:
        """Returns count of detections for a video."""
        detections = await self._detection_repo.get_detections(video_id)
        return len(detections) if detections else 0
