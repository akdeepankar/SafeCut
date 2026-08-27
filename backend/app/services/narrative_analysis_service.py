from typing import Optional, List
from app.agents.narrative_understanding_agent import NarrativeUnderstandingAgent
from app.agents.interfaces import AgentContext
from app.models.narrative import (
    NarrativeAnalysis,
    AnalyzeNarrativeResponse,
    NarrativeAnalysesListResponse,
)
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.repositories.interfaces.video_repository import IVideoRepository
from app.core.exceptions import VideoNotFoundError, NarrativeAnalysesNotFoundError
from app.config.logging import get_logger

logger = get_logger(__name__)


class NarrativeAnalysisService:
    """Service orchestrating NarrativeUnderstandingAgent workflows and queries."""

    def __init__(
        self,
        agent: NarrativeUnderstandingAgent,
        narrative_repository: INarrativeAnalysisRepository,
        video_repository: IVideoRepository,
    ) -> None:
        self.agent = agent
        self.narrative_repo = narrative_repository
        self.video_repo = video_repository

    async def analyze_narrative(
        self,
        video_id: str,
        audience_profile_id: str = "FAMILY",
        force: bool = False,
    ) -> AnalyzeNarrativeResponse:
        """Triggers the NarrativeUnderstandingAgent on a video's flagged detections."""
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        context = AgentContext(
            video_id=video_id,
            metadata={
                "audience_profile_id": audience_profile_id,
                "force": force,
            },
        )

        result = await self.agent.run(context)
        if not result.success or not result.data:
            raise RuntimeError(f"Narrative analysis failed: {result.summary}")

        return AnalyzeNarrativeResponse(**result.data)

    async def get_analyses(
        self,
        video_id: str,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
    ) -> NarrativeAnalysesListResponse:
        """Retrieves narrative analyses for a video with optional scene/detection filtering."""
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        analyses = await self.narrative_repo.get_analyses(
            video_id=video_id,
            scene_id=scene_id,
            detection_id=detection_id,
        )

        return NarrativeAnalysesListResponse(
            video_id=video_id,
            count=len(analyses),
            analyses=analyses,
        )

    async def get_analysis_by_id(
        self, video_id: str, analysis_id: str
    ) -> Optional[NarrativeAnalysis]:
        """Retrieves a single narrative analysis."""
        return await self.narrative_repo.get_analysis(video_id, analysis_id)
