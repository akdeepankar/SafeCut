from typing import List, Optional

from app.agents.content_detection_agent import ContentDetectionAgent
from app.agents.interfaces import AgentContext
from app.models.detection import (
    ContentDetection,
    DetectContentResponse,
    DetectionsListResponse,
    DetectionSummaryResponse,
)
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.video_repository import IVideoRepository
from app.core.exceptions import VideoNotFoundError, DetectionsNotFoundError
from app.config.logging import get_logger

logger = get_logger(__name__)


class ContentDetectionService:
    """Service coordinating content sensitivity detection and retrieval."""

    def __init__(
        self,
        video_repository: IVideoRepository,
        content_detection_repository: IContentDetectionRepository,
        content_detection_agent: ContentDetectionAgent,
    ) -> None:
        self.video_repo = video_repository
        self.detection_repo = content_detection_repository
        self.agent = content_detection_agent

    async def detect_content(
        self,
        video_id: str,
        audience_profile_id: str = "FAMILY",
        force: bool = False,
        discovery_frame_interval_ms: Optional[int] = None,
        boundary_refinement_interval_ms: Optional[int] = None,
    ) -> DetectContentResponse:
        """Executes content detection across all scenes using ContentDetectionAgent."""
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        context = AgentContext(
            video_id=video_id,
            metadata={
                "audience_profile_id": audience_profile_id,
                "force": force,
                "discovery_frame_interval_ms": discovery_frame_interval_ms,
                "boundary_refinement_interval_ms": boundary_refinement_interval_ms,
            },
        )

        result = await self.agent.run(context)
        return DetectContentResponse.model_validate(result.data)

    async def get_detections(
        self,
        video_id: str,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        action: Optional[str] = None,
        scene_id: Optional[str] = None,
    ) -> DetectionsListResponse:
        """Retrieves detections ordered by start_ms with optional filters."""
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        detections = await self.detection_repo.get_detections(
            video_id=video_id,
            category=category,
            subtype=subtype,
            action=action,
            scene_id=scene_id,
        )

        latest_run = await self.detection_repo.get_latest_run(video_id)
        if not detections and not latest_run:
            raise DetectionsNotFoundError(video_id)

        return DetectionsListResponse(
            video_id=video_id,
            audience_profile_id=latest_run.audience_profile_id if latest_run else None,
            count=len(detections),
            detections=detections,
        )

    async def get_summary(self, video_id: str) -> DetectionSummaryResponse:
        """Retrieves summary metrics across all detections for a video."""
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        latest_run = await self.detection_repo.get_latest_run(video_id)
        detections = await self.detection_repo.get_detections(video_id)
        if not detections and not latest_run:
            raise DetectionsNotFoundError(video_id)

        return await self.detection_repo.get_summary(video_id)
