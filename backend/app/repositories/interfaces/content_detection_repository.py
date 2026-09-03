from abc import ABC, abstractmethod
from typing import List, Optional, Union
from app.models.detection import (
    ContentDetection,
    SensitiveMoment,
    ContentAnalysisRun,
    VideoUnderstandingAnalysis,
    DetectionSummaryResponse,
)


class IContentDetectionRepository(ABC):
    """Abstract interface for Firestore operational persistence of Content Detections and Video Analyses."""

    @abstractmethod
    async def save_detections(
        self,
        video_id: str,
        detections: List[Union[ContentDetection, SensitiveMoment]],
        run: Optional[Union[ContentAnalysisRun, VideoUnderstandingAnalysis]] = None,
    ) -> List[Union[ContentDetection, SensitiveMoment]]:
        """Saves content detections / sensitive moments and run metadata into Firestore."""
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
    async def save_analysis(
        self,
        video_id: str,
        analysis: VideoUnderstandingAnalysis,
    ) -> VideoUnderstandingAnalysis:
        """Saves a structured Agentic Video Understanding analysis record."""
        pass

    @abstractmethod
    async def get_latest_analysis(
        self, video_id: str, audience_profile_id: Optional[str] = None
    ) -> Optional[VideoUnderstandingAnalysis]:
        """Retrieves the latest Agentic Video Understanding analysis record for a video."""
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

