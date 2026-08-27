import os
import time
from typing import List, Optional

from app.agents.base import BaseAgent
from app.agents.interfaces import AgentContext, AgentExecutionResult
from app.models.scene import Scene, CandidateSceneBoundary
from app.models.enums import VideoStatus
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.services.media_download_service import MediaDownloadService
from app.services.scene_detection_service import SceneDetectionService
from app.services.frame_extraction_service import FrameExtractionService
from app.services.transcript_alignment_service import TranscriptAlignmentService
from app.services.scene_merge_service import SceneMergeService
from app.services.gemini_service import GeminiSceneAnalysisService
from app.core.exceptions import (
    VideoNotFoundError,
    TranscriptionRequiredError,
    SceneAnalysisError,
)
from app.config.settings import settings
from app.config.logging import get_logger

logger = get_logger(__name__)

SYSTEM_PROMPT = """You are the SafeCut Scene Understanding Agent.

Your responsibility is to convert the video timeline, representative frames, and timestamped transcript into structured cinematic scenes that downstream SafeCut agents can reason over.

Understand both what is visually happening and what is being said.

Never invent character names or fabricate scene events.

Do not perform content moderation or safety filtering."""


class SceneUnderstandingAgent(BaseAgent):
    """
    Google ADK Agent responsible for multimodal scene understanding:
    1. Validates video and transcript prerequisites
    2. Detects visual shot/candidate scene boundaries using FFmpeg
    3. Extracts representative visual frames for each candidate interval
    4. Aligns and deduplicates spoken dialogue timestamps with candidate scenes
    5. Orchestrates Gemini on Google Cloud Vertex AI to extract characters, actions, tone, and narrative purpose
    6. Merges adjacent continuous camera shots into logical cinematic scenes
    7. Stores structured scenes in repository
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        transcript_repository: ITranscriptRepository,
        scene_repository: ISceneRepository,
        media_service: Optional[MediaDownloadService] = None,
        detection_service: Optional[SceneDetectionService] = None,
        frame_service: Optional[FrameExtractionService] = None,
        alignment_service: Optional[TranscriptAlignmentService] = None,
        merge_service: Optional[SceneMergeService] = None,
        gemini_service: Optional[GeminiSceneAnalysisService] = None,
        name: str = "SceneUnderstandingAgent",
        model: Optional[str] = None,
    ) -> None:
        super().__init__(name=name, model=model)
        self.video_repository = video_repository
        self.transcript_repository = transcript_repository
        self.scene_repository = scene_repository
        self.media_service = media_service or MediaDownloadService()
        self.detection_service = detection_service or SceneDetectionService()
        self.frame_service = frame_service or FrameExtractionService()
        self.alignment_service = alignment_service or TranscriptAlignmentService()
        self.merge_service = merge_service or SceneMergeService()
        self.gemini_service = gemini_service or GeminiSceneAnalysisService()
        self.system_prompt = SYSTEM_PROMPT

    async def run(self, video_id: str) -> List[Scene]:
        """
        Main execution workflow of SceneUnderstandingAgent for a given video_id.
        """
        start_time = time.perf_counter()
        logger.info(f"[{self.name}] Starting scene understanding workflow for video_id={video_id}")

        # 1. Load video metadata
        video_record = await self.video_repository.get_by_id(video_id)
        if not video_record:
            logger.error(f"[{self.name}] Video not found: video_id={video_id}")
            raise VideoNotFoundError(video_id)

        # 2. Load the normalized timestamped transcript
        transcript = await self.transcript_repository.get_by_video_id(video_id)
        if not transcript or not transcript.segments:
            logger.error(f"[{self.name}] Transcript not found or empty for video_id={video_id}")
            raise TranscriptionRequiredError(video_id)

        # Update status to ANALYZING
        await self.video_repository.update_status(video_id, VideoStatus.ANALYZING)

        try:
            candidate_scenes: List[Scene] = []
            total_frames_extracted = 0
            total_segments_aligned = 0

            # 3. Access video media stream
            async with self.media_service.access_video_media(video_record.source_url, video_id) as video_path:
                # 4. Detect candidate scene boundaries
                boundaries: List[CandidateSceneBoundary] = await self.detection_service.detect_scenes_async(
                    video_path=video_path,
                    duration_ms=video_record.duration_ms,
                )

                if not boundaries:
                    logger.warning(f"[{self.name}] No candidate boundaries detected; using full video duration.")
                    boundaries = [CandidateSceneBoundary(start_ms=0, end_ms=max(video_record.duration_ms, 1000))]

                logger.info(
                    f"[{self.name}] video_id={video_id}: Found {len(boundaries)} candidate boundaries"
                )

                # 5. Extract frames and analyze each candidate interval
                frames_dir = os.path.join(settings.MEDIA_TEMP_DIR, video_id, "frames")
                os.makedirs(frames_dir, exist_ok=True)

                previous_summary: Optional[str] = None

                for idx, boundary in enumerate(boundaries):
                    candidate_id = f"cand_{idx + 1:03d}"

                    # Extract representative frames
                    frames = self.frame_service.extract_representative_frames(
                        video_path=video_path,
                        start_ms=boundary.start_ms,
                        end_ms=boundary.end_ms,
                        scene_output_dir=frames_dir,
                        scene_id=candidate_id,
                    )
                    total_frames_extracted += len(frames)

                    # Align transcript segments
                    aligned = self.alignment_service.align_transcript_to_scene(
                        transcript=transcript,
                        scene_start_ms=boundary.start_ms,
                        scene_end_ms=boundary.end_ms,
                    )
                    total_segments_aligned += len(aligned.dialogue_segment_ids)

                    # Call Gemini on Vertex AI
                    analyzed_scene = await self.gemini_service.analyze_scene(
                        video_id=video_id,
                        scene_id=candidate_id,
                        start_ms=boundary.start_ms,
                        end_ms=boundary.end_ms,
                        frame_paths=frames,
                        transcript_text=aligned.text,
                        dialogue_segment_ids=aligned.dialogue_segment_ids,
                        previous_scene_summary=previous_summary,
                    )

                    candidate_scenes.append(analyzed_scene)
                    previous_summary = analyzed_scene.summary

            if not candidate_scenes:
                raise SceneAnalysisError(f"No scenes could be analyzed for video {video_id}")

            # 6. Logical scene merging
            final_scenes = self.merge_service.merge_scenes(candidate_scenes)

            # 7. Store resulting scenes in repository
            saved_scenes = await self.scene_repository.save_scenes(video_id=video_id, scenes=final_scenes)

            # 8. Update video processing state
            await self.video_repository.update_status(video_id, VideoStatus.SCENES_ANALYZED)

            elapsed = time.perf_counter() - start_time
            logger.info(
                f"[{self.name}] Completed scene understanding for video_id={video_id}: "
                f"candidate_boundaries={len(boundaries)}, extracted_frames={total_frames_extracted}, "
                f"aligned_segments={total_segments_aligned}, logical_scenes={len(saved_scenes)}, "
                f"duration={elapsed:.2f}s"
            )

            return saved_scenes

        except Exception as e:
            elapsed = time.perf_counter() - start_time
            # Check if video previously had valid scenes before marking as FAILED
            has_previous_scenes = await self.scene_repository.exists_by_video_id(video_id)
            if not has_previous_scenes:
                await self.video_repository.update_status(
                    video_id=video_id,
                    status=VideoStatus.FAILED,
                    error_message=str(e),
                )
            if isinstance(e, (VideoNotFoundError, TranscriptionRequiredError, SceneAnalysisError)):
                raise
            raise SceneAnalysisError(
                message=f"Scene understanding failed for video '{video_id}': {str(e)}",
                details={"video_id": video_id, "error": str(e)},
            ) from e

    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """Implements BaseAgent interface for Google ADK execution framework."""
        try:
            scenes = await self.run(context.video_id)
            return AgentExecutionResult(
                agent_name=self.name,
                success=True,
                summary=f"Analyzed and produced {len(scenes)} structured cinematic scenes.",
                logs=[f"Scene understanding completed for video {context.video_id}"],
            )
        except Exception as e:
            return AgentExecutionResult(
                agent_name=self.name,
                success=False,
                summary=f"Scene understanding failed: {str(e)}",
                logs=[str(e)],
            )
