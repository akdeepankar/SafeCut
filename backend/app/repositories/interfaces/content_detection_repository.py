from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.detection import ContentDetection, ContentAnalysisRun, DetectionSummaryResponse


class IContentDetectionRepository(ABC):
    """Abstract interface for Firestore operational persistence of Content Detections."""

    @abstractmethod
    async def save_detections(
        self,
        video_id: str,
        detections: List[ContentDetection],
        run: Optional[ContentAnalysisRun] = None,
    ) -> List[ContentDetection]:
        """Saves content detections and run metadata into Firestore."""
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
        """Retrieves content detections ordered by start_ms with optional filtering."""
        pass

    @abstractmethod
    async def get_latest_run(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[ContentAnalysisRun]:
        """Retrieves the latest analysis run metadata for a video."""
        pass

    @abstractmethod
    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
        """Computes summary metrics across detections for a video."""
        pass
