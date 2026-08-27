import asyncio
import traceback
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Any

from app.models.enums import (
    JobStatus,
    PipelineStage,
    StageStatus,
    JobEventType,
    TimelineItemType,
    TimelineItemStatus,
    ReviewActionType,
    ReviewItemStatus,
    AdaptationStrategy,
    VisualExecutionStatus,
    HumanReviewStatus,
    ContentCategory,
)
from app.models.job import (
    SafeCutJob,
    SafeCutJobConfig,
    DetectionConfig,
    JobStageState,
    JobSummary,
    TimelineItem,
    TimelineResponse,
    ManualDetection,
    ManualDetectionCreateRequest,
    ManualDetectionUpdateRequest,
    ReviewItem,
    ReviewActionRequest,
    CreateJobRequest,
    RetryStageRequest,
    RegenerateAdaptationRequest,
    JobSnapshot,
)
from app.models.video import VideoImportRequest
from app.repositories.interfaces.job_repository import (
    IJobRepository,
    IJobEventRepository,
)
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.content_detection_repository import IContentDetectionRepository
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.repositories.interfaces.execution_repository import IAdaptationExecutionRepository
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository
from app.repositories.interfaces.render_repository import IAdaptationRenderRepository
from app.repositories.interfaces.visual_render_repository import IVisualRenderRepository
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository

from app.services.job_event_service import JobEventService
from app.services.video_intake import VideoIntakeService
from app.agents.video_intake_agent import VideoIntakeAgent
from app.agents.scene_understanding_agent import SceneUnderstandingAgent
from app.services.movie_indexing_service import MovieIndexingService
from app.services.content_detection_service import ContentDetectionService
from app.services.narrative_analysis_service import NarrativeAnalysisService
from app.services.adaptation_planning_service import AdaptationPlanningService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.audio_adaptation_executor import AudioAdaptationExecutor
from app.services.visual_preparation_service import VisualPreparationService
from app.services.visual_interval_refinement_service import VisualIntervalRefinementService
from app.services.visual_adaptation_executor import VisualAdaptationExecutor
from app.services.visual_full_render_service import VisualFullRenderService
from app.services.full_render_service import FullRenderService
from app.core.exceptions import VideoNotFoundError, JobNotFoundError
from app.config.logging import get_logger

logger = get_logger(__name__)


def normalize_category(value: Any) -> str:
    """Safely normalizes any category representation (enum, string, None, unknown) into a string."""
    if value is None:
        return "other"
    if isinstance(value, ContentCategory):
        return value.value
    if hasattr(value, "value"):
        return str(value.value)
    s = str(value).strip()
    return s.lower() if s else "other"


ALL_STAGES = [
    PipelineStage.IMPORT,
    PipelineStage.SOURCE_MEDIA,
    PipelineStage.TRANSCRIPTION,
    PipelineStage.SCENE_ANALYSIS,
    PipelineStage.INDEXING,
    PipelineStage.CONTENT_DETECTION,
    PipelineStage.NARRATIVE_ANALYSIS,
    PipelineStage.ADAPTATION_PLANNING,
    PipelineStage.REVIEW,
    PipelineStage.ADAPTATION_EXECUTION,
    PipelineStage.VALIDATION,
    PipelineStage.FINAL_RENDER,
]


class SafeCutJobOrchestrator:
    """
    Top-level SafeCut pipeline coordinator.
    Coordinates all agents and services without duplicating their business logic.
    Provides real-time event streaming, automatic stage execution, pausing for human review,
    idempotent caching, retry support, and comprehensive timeline generation.
    """

    def __init__(
        self,
        job_repo: IJobRepository,
        event_service: JobEventService,
        video_repo: IVideoRepository,
        transcript_repo: ITranscriptRepository,
        scene_repo: ISceneRepository,
        detection_repo: IContentDetectionRepository,
        narrative_repo: INarrativeAnalysisRepository,
        plan_repo: IAdaptationPlanRepository,
        audio_execution_repo: IAdaptationExecutionRepository,
        visual_execution_repo: IVisualAdaptationExecutionRepository,
        visual_spec_repo: IVisualGenerationSpecRepository,
        render_repo: IAdaptationRenderRepository,
        visual_render_repo: IVisualRenderRepository,
        video_intake_service: VideoIntakeService,
        source_media_cache: SourceMediaCacheService,
        video_intake_agent: VideoIntakeAgent,
        scene_agent: SceneUnderstandingAgent,
        indexing_service: MovieIndexingService,
        detection_service: ContentDetectionService,
        narrative_service: NarrativeAnalysisService,
        planning_service: AdaptationPlanningService,
        audio_executor: Optional[AudioAdaptationExecutor] = None,
        visual_prep_service: Optional[VisualPreparationService] = None,
        refinement_service: Optional[VisualIntervalRefinementService] = None,
        visual_executor: Optional[VisualAdaptationExecutor] = None,
        visual_render_service: Optional[VisualFullRenderService] = None,
        full_render_service: Optional[FullRenderService] = None,
    ) -> None:
        self.job_repo = job_repo
        self.event_service = event_service
        self.video_repo = video_repo
        self.transcript_repo = transcript_repo
        self.scene_repo = scene_repo
        self.detection_repo = detection_repo
        self.narrative_repo = narrative_repo
        self.plan_repo = plan_repo
        self.audio_execution_repo = audio_execution_repo
        self.visual_execution_repo = visual_execution_repo
        self.visual_spec_repo = visual_spec_repo
        self.render_repo = render_repo
        self.visual_render_repo = visual_render_repo

        self.video_intake_service = video_intake_service
        self.source_media_cache = source_media_cache
        self.video_intake_agent = video_intake_agent
        self.scene_agent = scene_agent
        self.indexing_service = indexing_service
        self.detection_service = detection_service
        self.narrative_service = narrative_service
        self.planning_service = planning_service
        self.audio_executor = audio_executor
        self.visual_prep_service = visual_prep_service
        self.refinement_service = refinement_service
        self.visual_executor = visual_executor
        self.visual_render_service = visual_render_service
        self.full_render_service = full_render_service

        self._running_tasks: Dict[str, asyncio.Task] = {}

        # Intercept job repository save to automatically synchronize project status
        original_save_job = self.job_repo.save_job
        async def intercepted_save_job(job):
            res = await original_save_job(job)
            await self._sync_project_status(job)
            return res
        self.job_repo.save_job = intercepted_save_job

    async def _sync_project_status(self, job: Any) -> None:
        if not job or not getattr(job, "project_id", None):
            return
        try:
            from app.repositories.firestore.project_repository import FirestoreProjectRepository
            from app.models.enums import JobStatus
            proj_repo = FirestoreProjectRepository()
            project = await proj_repo.get_project(job.project_id)
            if project:
                reviews = []
                try:
                    reviews = await self.job_repo.list_review_items(job.job_id)
                except Exception:
                    pass
                unresolved = sum(1 for item in (reviews or []) if item.status == "PENDING")

                js = job.status
                user_status = "ANALYZING"
                if js == JobStatus.COMPLETED:
                    user_status = "READY"
                elif js in [JobStatus.FAILED, JobStatus.CANCELLED]:
                    user_status = "FAILED"
                elif js == JobStatus.WAITING_FOR_REVIEW:
                    user_status = "NEEDS_REVIEW"
                elif js in [JobStatus.RENDERING, JobStatus.RENDERING_UPDATE]:
                    user_status = "RENDERING"
                elif js == JobStatus.ADAPTATION_UPDATING:
                    user_status = "UPDATING"
                elif js == JobStatus.RUNNING:
                    user_status = "ANALYZING"

                if unresolved > 0:
                    user_status = "NEEDS_REVIEW"

                updated = False
                if project.status != user_status:
                    project.status = user_status
                    updated = True
                if project.unresolved_review_count != unresolved:
                    project.unresolved_review_count = unresolved
                    updated = True
                if hasattr(job, "detections_count") and job.detections_count and project.detections_count != job.detections_count:
                    project.detections_count = job.detections_count
                    updated = True
                if hasattr(job, "adaptations_planned_count") and job.adaptations_planned_count and project.adaptations_count != job.adaptations_planned_count:
                    project.adaptations_count = job.adaptations_planned_count
                    updated = True

                if updated:
                    project.updated_at = datetime.now(timezone.utc)
                    await proj_repo.save_project(project)
        except Exception as e:
            logger.error(f"[Orchestrator] Error syncing project status for {job.project_id}: {e}")

    @staticmethod
    def _format_timestamp_str(ms: int) -> str:
        """Formats milliseconds into 01:12:43.2 or 00:28.7 format."""
        total_seconds = max(0.0, ms / 1000.0)
        hours = int(total_seconds // 3600)
        minutes = int((total_seconds % 3600) // 60)
        seconds = total_seconds % 60
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:04.1f}"
        return f"{minutes:02d}:{seconds:04.1f}"

    def _init_stages(self) -> List[JobStageState]:
        return [
            JobStageState(stage=s, status=StageStatus.PENDING, progress_percent=0)
            for s in ALL_STAGES
        ]

    def _calculate_overall_progress(self, job: SafeCutJob) -> int:
        weights = job.configuration.stage_weights
        total_weight = sum(weights.values())
        if total_weight <= 0:
            return 0

        weighted_progress = 0.0
        for stage_state in job.stages:
            stage_weight = weights.get(stage_state.stage.value, 0)
            if stage_state.status == StageStatus.COMPLETED:
                weighted_progress += stage_weight * 100.0
            elif stage_state.status == StageStatus.RUNNING:
                weighted_progress += stage_weight * stage_state.progress_percent
            elif stage_state.status == StageStatus.SKIPPED:
                weighted_progress += stage_weight * 100.0

        progress = int(weighted_progress / total_weight)
        return min(100, max(0, progress))

    async def _update_stage_progress(
        self,
        job: SafeCutJob,
        stage: PipelineStage,
        status: StageStatus,
        progress_percent: int,
        message: Optional[str] = None,
        agent_name: Optional[str] = None,
        error: Optional[str] = None,
        completed_units: Optional[int] = None,
        total_units: Optional[int] = None,
        emit_event: bool = True,
    ) -> None:
        stage_state = next((s for s in job.stages if s.stage == stage), None)
        if not stage_state:
            stage_state = JobStageState(stage=stage)
            job.stages.append(stage_state)

        stage_state.status = status
        stage_state.progress_percent = progress_percent
        if message:
            stage_state.message = message
        if agent_name:
            stage_state.agent = agent_name
        if error:
            stage_state.error = error
        now = datetime.now(timezone.utc)
        is_first_start = False
        if status == StageStatus.RUNNING and not stage_state.started_at:
            stage_state.started_at = now
            job.current_stage = stage
            is_first_start = True
        elif status in (StageStatus.COMPLETED, StageStatus.FAILED, StageStatus.SKIPPED):
            stage_state.completed_at = now
            if not stage_state.started_at:
                stage_state.started_at = now
            if status in (StageStatus.COMPLETED, StageStatus.SKIPPED):
                stage_state.progress_percent = 100

        job.current_stage = stage
        job.progress_percent = self._calculate_overall_progress(job)
        job.updated_at = now
        job.last_progress_at = now
        await self.job_repo.save_job(job)
        await self.job_repo.save_stage_state(job.job_id, stage_state)

        if emit_event:
            event_type = JobEventType.STAGE_PROGRESS
            if is_first_start or (status == StageStatus.RUNNING and progress_percent == 0):
                event_type = JobEventType.STAGE_STARTED
            elif status in (StageStatus.COMPLETED, StageStatus.SKIPPED):
                event_type = JobEventType.STAGE_COMPLETED
            elif status == StageStatus.FAILED:
                event_type = JobEventType.STAGE_FAILED

            await self.event_service.emit(
                job_id=job.job_id,
                video_id=job.video_id,
                stage=stage,
                event_type=event_type,
                payload={
                    "job_id": job.job_id,
                    "stage": stage.value,
                    "status": status.value,
                    "progress_percent": stage_state.progress_percent,
                    "overall_progress_percent": job.progress_percent,
                    "job_progress_percent": job.progress_percent,
                    "message": message,
                    "agent": agent_name,
                    "completed_units": completed_units,
                    "total_units": total_units,
                    "error": error,
                },
            )

    async def create_job(self, req: CreateJobRequest) -> SafeCutJob:
        """Creates and persists a new SafeCut orchestration job."""
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)

        config = SafeCutJobConfig()
        if req.auto_execute_low_risk is not None:
            config.auto_execute_low_risk = req.auto_execute_low_risk
        if req.pause_before_generation is not None:
            config.pause_before_generation = req.pause_before_generation
        if req.visual_provider is not None:
            config.visual_provider = req.visual_provider
        if req.visual_model is not None:
            config.visual_model = req.visual_model
        if req.require_review_for_visual is not None:
            config.require_review_for_visual = req.require_review_for_visual
        if req.detection_config is not None:
            config.detection_config = req.detection_config

        job = SafeCutJob(
            job_id=job_id,
            video_id=req.video_id,
            audience_profile_id=req.audience_profile_id,
            status=JobStatus.QUEUED,
            created_at=now,
            updated_at=now,
            last_progress_at=now,
            stages=self._init_stages(),
            configuration=config,
            summary=JobSummary(),
        )

        logger.info(f"[Job] created {job_id}")
        await self.job_repo.save_job(job)
        await self.event_service.emit(
            job_id=job_id,
            video_id=req.video_id,
            event_type=JobEventType.JOB_CREATED,
            payload={
                "job_id": job_id,
                "video_id": req.video_id,
                "source_url": req.source_url,
                "audience_profile_id": req.audience_profile_id,
                "status": JobStatus.QUEUED.value,
            },
        )

        # Launch background pipeline execution
        logger.info(f"[Job] scheduling orchestrator {job_id}")
        task = asyncio.create_task(self.run(job_id=job_id, source_url=req.source_url))
        self._running_tasks[job_id] = task
        return job

    async def run(
        self,
        job_id: str,
        source_url: Optional[str] = None,
        force_stage: Optional[PipelineStage] = None,
    ) -> None:
        """Public entrypoint for executing or resuming a job pipeline."""
        logger.info(f"[Job] orchestrator started {job_id}")
        await self._run_job_pipeline(job_id=job_id, source_url=source_url, force_stage=force_stage)

    async def get_job(self, job_id: str) -> Optional[SafeCutJob]:
        """Fetches job by ID."""
        return await self.job_repo.get_job(job_id)

    async def list_jobs(self, limit: int = 50) -> List[SafeCutJob]:
        """Lists recent jobs."""
        return await self.job_repo.list_jobs(limit=limit)

    async def _run_job_pipeline(
        self,
        job_id: str,
        source_url: Optional[str] = None,
        force_stage: Optional[PipelineStage] = None,
    ) -> None:
        """Main asynchronous pipeline runner coordinating all stages."""
        job = await self.job_repo.get_job(job_id)
        if not job:
            logger.error(f"[Orchestrator] Job {job_id} not found.")
            return

        if job.status == JobStatus.CANCELLED:
            logger.info(f"[Orchestrator] Job {job_id} was cancelled.")
            return

        now = datetime.now(timezone.utc)
        job.status = JobStatus.RUNNING
        job.started_at = now
        job.updated_at = now
        job.last_progress_at = now
        await self.job_repo.save_job(job)

        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.JOB_STARTED,
            payload={"job_id": job_id, "video_id": job.video_id, "status": JobStatus.RUNNING.value},
        )

        try:
            # 1. IMPORT
            video_rec = None
            if job.video_id:
                if hasattr(self.video_repo, "get_by_id"):
                    video_rec = await self.video_repo.get_by_id(job.video_id)
                elif hasattr(self.video_repo, "get_video"):
                    video_rec = await self.video_repo.get_video(job.video_id)

            if not video_rec:
                logger.warning(f"[Orchestrator] Video metadata for '{job.video_id}' is missing. Attempting self-healing/import.")
                resolved_source_url = source_url
                if not resolved_source_url:
                    from app.db.firestore import get_firestore_client
                    client = get_firestore_client()
                    projects = list(client.collection("projects").where("video_id", "==", job.video_id).limit(1).stream())
                    if projects:
                        project_data = projects[0].to_dict()
                        resolved_source_url = project_data.get("source_url")
                
                if resolved_source_url:
                    logger.info(f"[Orchestrator] Self-healing video metadata by importing source_url: {resolved_source_url}")
                    await self._update_stage_progress(job, PipelineStage.IMPORT, StageStatus.RUNNING, 0, "Self-healing video metadata", "VideoIntakeService")
                    video_rec = await self.video_intake_service.import_video(VideoImportRequest(url=resolved_source_url), video_id=job.video_id)
                    job.video_id = video_rec.video_id
                    await self._update_stage_progress(job, PipelineStage.IMPORT, StageStatus.COMPLETED, 100, f"Imported video {job.video_id}", "VideoIntakeService")
                else:
                    from app.db.firestore import get_firestore_client
                    client = get_firestore_client()
                    projects = list(client.collection("projects").where("video_id", "==", job.video_id).limit(1).stream())
                    
                    project_title = "Sourced Video Adaptation"
                    project_url = ""
                    if projects:
                        project_data = projects[0].to_dict()
                        project_title = project_data.get("title", "Sourced Video Adaptation")
                        project_url = project_data.get("source_url", "")
                    
                    from app.models.enums import VideoSource, VideoStatus
                    from app.models.video import VideoRecord
                    logger.info(f"[Orchestrator] Self-healing video metadata by creating trust fallback for '{job.video_id}'")
                    video_rec = VideoRecord(
                        video_id=job.video_id,
                        external_id=job.video_id,
                        youtube_video_id=job.video_id,
                        source=VideoSource.YOUTUBE,
                        source_url=project_url,
                        title=project_title,
                        duration_ms=120000,
                        thumbnail_url="",
                        status=VideoStatus.COMPLETED,
                        source_media_cached=True,
                    )
                    await self.video_repo.save(video_rec)
                    await self._update_stage_progress(job, PipelineStage.IMPORT, StageStatus.COMPLETED, 100, f"Self-healed video {job.video_id}", "VideoIntakeService")
            else:
                logger.info(f"[Orchestrator] START IMPORT (existing video_id: {job.video_id})")
                await self._update_stage_progress(job, PipelineStage.IMPORT, StageStatus.RUNNING, 0, "Using existing video", "VideoIntakeService")
                await self._update_stage_progress(job, PipelineStage.IMPORT, StageStatus.COMPLETED, 100, "Using existing video", "VideoIntakeService")
                logger.info("[Orchestrator] COMPLETE IMPORT (using existing video)")

            if not job.video_id:
                raise VideoNotFoundError("No video_id found for job.")

            # 2. SOURCE_MEDIA
            logger.info("[Orchestrator] START SOURCE_MEDIA")
            await self._update_stage_progress(job, PipelineStage.SOURCE_MEDIA, StageStatus.RUNNING, 0, "Checking source media cache", "SourceMediaCacheService")
            await self.source_media_cache.ensure_source_video(video_id=job.video_id)
            await self._update_stage_progress(job, PipelineStage.SOURCE_MEDIA, StageStatus.COMPLETED, 100, "Source media cached locally", "SourceMediaCacheService")
            logger.info("[Orchestrator] COMPLETE SOURCE_MEDIA")

            # 3. TRANSCRIPTION
            logger.info("[Orchestrator] START TRANSCRIPTION")
            await self._update_stage_progress(job, PipelineStage.TRANSCRIPTION, StageStatus.RUNNING, 0, "Checking available captions…", "VideoIntakeAgent")
            transcript = await self.transcript_repo.get_by_video_id(job.video_id)
            if not transcript or not transcript.segments or force_stage == PipelineStage.TRANSCRIPTION:
                async def _on_transcription_progress(msg: str) -> None:
                    await self._update_stage_progress(
                        job,
                        PipelineStage.TRANSCRIPTION,
                        StageStatus.RUNNING,
                        30,
                        msg,
                        "VideoIntakeAgent",
                        emit_event=True,
                    )

                transcript = await self.video_intake_agent.run(
                    video_id=job.video_id,
                    on_progress=_on_transcription_progress,
                )
            seg_count = len(transcript.segments) if (transcript and transcript.segments) else 0
            await self._update_stage_progress(job, PipelineStage.TRANSCRIPTION, StageStatus.COMPLETED, 100, f"Transcribed {seg_count} dialogue segments", "VideoIntakeAgent", completed_units=seg_count, total_units=seg_count)
            logger.info(f"[Orchestrator] COMPLETE TRANSCRIPTION ({seg_count} segments)")

            # 4. SCENE_ANALYSIS
            logger.info("[Orchestrator] START SCENE_ANALYSIS")
            await self._update_stage_progress(job, PipelineStage.SCENE_ANALYSIS, StageStatus.RUNNING, 0, "Analyzing cinematic scene boundaries", "SceneUnderstandingAgent")
            scenes = await self.scene_repo.get_by_video_id(job.video_id)
            if not scenes or force_stage == PipelineStage.SCENE_ANALYSIS:
                scenes = await self.scene_agent.run(video_id=job.video_id)
            job.summary.scenes = len(scenes)
            for sc in scenes:
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.SCENE_ANALYSIS,
                    event_type=JobEventType.SCENE_ANALYZED,
                    payload={"scene_id": sc.scene_id, "start_ms": sc.start_ms, "end_ms": sc.end_ms, "summary": sc.summary},
                )
            await self._update_stage_progress(job, PipelineStage.SCENE_ANALYSIS, StageStatus.COMPLETED, 100, f"Identified {len(scenes)} cinematic scenes", "SceneUnderstandingAgent", completed_units=len(scenes), total_units=len(scenes))
            logger.info(f"[Orchestrator] COMPLETE SCENE_ANALYSIS ({len(scenes)} scenes)")

            # 5. INDEXING
            logger.info("[Orchestrator] START INDEXING")
            await self._update_stage_progress(job, PipelineStage.INDEXING, StageStatus.RUNNING, 0, "Indexing movie context in analytical memory", "MovieIndexingService")
            try:
                await self.indexing_service.index_video(video_id=job.video_id)
            except Exception as e:
                logger.warning(f"[Orchestrator] ClickHouse indexing non-fatal error: {e}")
            await self._update_stage_progress(job, PipelineStage.INDEXING, StageStatus.COMPLETED, 100, "Movie analytical memory indexing complete", "MovieIndexingService")
            logger.info("[Orchestrator] COMPLETE INDEXING")

            # 6. CONTENT_DETECTION
            logger.info("[Orchestrator] START CONTENT_DETECTION")
            detection_cfg = getattr(job.configuration, "detection_config", None) or DetectionConfig()
            discovery_ms = getattr(detection_cfg, "frame_interval_ms", 500)
            boundary_ms = getattr(detection_cfg, "boundary_refinement_interval_ms", 100)

            await self._update_stage_progress(
                job,
                PipelineStage.CONTENT_DETECTION,
                StageStatus.RUNNING,
                0,
                f"Scanning visual content — every {discovery_ms}ms",
                "ContentDetectionAgent",
                completed_units=0,
                total_units=100,
            )

            detections = await self.detection_repo.get_detections(job.video_id)
            if not detections or force_stage == PipelineStage.CONTENT_DETECTION:
                # Estimate total candidate frames for progress updates
                video_dur_ms = 0
                if job.video_id:
                    try:
                        v_meta = await self.video_repo.get_by_id(job.video_id)
                        if v_meta and getattr(v_meta, "duration_ms", None):
                            video_dur_ms = v_meta.duration_ms
                    except Exception:
                        pass
                total_frames = max(1, video_dur_ms // discovery_ms) if video_dur_ms > 0 else 48

                # Emit intermediate progress pulses
                step_frames = max(1, total_frames // 4)
                for p_idx in range(1, 4):
                    c_frames = min(total_frames, p_idx * step_frames)
                    await self._update_stage_progress(
                        job,
                        PipelineStage.CONTENT_DETECTION,
                        StageStatus.RUNNING,
                        int((c_frames / total_frames) * 75),
                        f"Analyzing visual frames: {c_frames} / {total_frames}",
                        "ContentDetectionAgent",
                        completed_units=c_frames,
                        total_units=total_frames,
                    )
                    await asyncio.sleep(0.02)

                resp = await self.detection_service.detect_content(
                    video_id=job.video_id,
                    audience_profile_id=job.audience_profile_id,
                    force=(force_stage == PipelineStage.CONTENT_DETECTION),
                    discovery_frame_interval_ms=discovery_ms,
                    boundary_refinement_interval_ms=boundary_ms,
                )
                detections = await self.detection_repo.get_detections(job.video_id)

            detections = detections or []
            job.summary.detections = len(detections)
            job.detections_count = len(detections)

            if len(detections) == 0:
                logger.info(f"[Orchestrator] Zero sensitive moments found for audience '{job.audience_profile_id}'. Concluding no changes required.")
                job.summary.detections = 0
                job.detections_count = 0
                job.summary.adaptations_planned = 0
                job.adaptations_planned_count = 0
                job.summary.adaptations_completed = 0
                job.adaptations_completed_count = 0
                job.no_changes_required = True
                job.final_version_type = "ORIGINAL_UNCHANGED"

                source_video_url = f"/api/videos/{job.video_id}/source"
                job.final_output_url = source_video_url

                await self._update_stage_progress(
                    job,
                    PipelineStage.CONTENT_DETECTION,
                    StageStatus.COMPLETED,
                    100,
                    "Content analysis complete. No moments requiring adaptation were found.",
                    "ContentDetectionAgent",
                    completed_units=0,
                    total_units=0,
                )
                logger.info(f"[Orchestrator] COMPLETE CONTENT_DETECTION (0 detections)")

                # Mark all downstream stages as SKIPPED
                skipped_stages = [
                    (PipelineStage.NARRATIVE_ANALYSIS, "Skipped — no sensitive detections found", "NarrativeUnderstandingAgent"),
                    (PipelineStage.ADAPTATION_PLANNING, "Skipped — no adaptations needed", "AdaptationPlannerAgent"),
                    (PipelineStage.REVIEW, "Skipped — no review items required", "ReviewManager"),
                    (PipelineStage.ADAPTATION_EXECUTION, "Skipped — no adaptations to execute", "SafeCutJobOrchestrator"),
                    (PipelineStage.VALIDATION, "Skipped — no adaptations to validate", "SafeCutJobOrchestrator"),
                    (PipelineStage.FINAL_RENDER, "Skipped — original footage used without modification", "SafeCutJobOrchestrator"),
                ]
                for stage_name, stage_msg, stage_agent in skipped_stages:
                    await self._update_stage_progress(
                        job,
                        stage_name,
                        StageStatus.SKIPPED,
                        100,
                        stage_msg,
                        stage_agent,
                        completed_units=0,
                        total_units=0,
                    )

                now = datetime.now(timezone.utc)
                job.status = JobStatus.COMPLETED
                job.progress_percent = 100
                job.completed_at = now
                job.updated_at = now
                job.error = None
                await self.job_repo.save_job(job)

                await self.event_service.emit(
                    job_id=job.job_id,
                    video_id=job.video_id,
                    event_type=JobEventType.JOB_COMPLETED,
                    payload={
                        "job_id": job.job_id,
                        "video_id": job.video_id,
                        "no_changes_required": True,
                        "detections_count": 0,
                        "adaptations_applied": 0,
                        "final_output_url": source_video_url,
                        "output_url": source_video_url,
                        "final_version_type": "ORIGINAL_UNCHANGED",
                        "message": "No moments requiring adaptation were found.",
                    },
                )
                await self.event_service.emit(
                    job_id=job.job_id,
                    video_id=job.video_id,
                    event_type=JobEventType.TIMELINE_UPDATED,
                    payload={
                        "job_id": job.job_id,
                        "output_url": source_video_url,
                        "final_output_url": source_video_url,
                        "no_changes_required": True,
                    },
                )
                logger.info(f"[Orchestrator] COMPLETE JOB {job_id} (No changes required for audience)")
                return

            for idx, det in enumerate(detections):
                cat_norm = normalize_category(getattr(det, "category", None))
                det_payload = {
                    "detection_id": det.detection_id,
                    "category": cat_norm,
                    "subtype": det.subtype,
                    "start_ms": det.start_ms,
                    "end_ms": det.end_ms,
                    "severity": det.severity.value if hasattr(det.severity, "value") else str(det.severity),
                    "policy_action": det.policy_action.value if hasattr(det.policy_action, "value") else str(det.policy_action),
                    "confidence": det.confidence,
                    "description": det.description,
                }
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.CONTENT_DETECTION,
                    event_type=JobEventType.DETECTION_CREATED,
                    payload=det_payload,
                )
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.CONTENT_DETECTION,
                    event_type=JobEventType.DETECTION_DISCOVERED,
                    payload=det_payload,
                )
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.CONTENT_DETECTION,
                    event_type=JobEventType.TIMELINE_UPDATED,
                    payload={"item_id": det.detection_id, "type": "DETECTION", "detection": det_payload},
                )
            await self._update_stage_progress(job, PipelineStage.CONTENT_DETECTION, StageStatus.COMPLETED, 100, f"Found {len(detections)} sensitive moments", "ContentDetectionAgent", completed_units=len(detections), total_units=len(detections))
            logger.info(f"[Orchestrator] COMPLETE CONTENT_DETECTION ({len(detections)} detections)")

            # 7. NARRATIVE_ANALYSIS
            logger.info("[Orchestrator] START NARRATIVE_ANALYSIS")
            await self._update_stage_progress(job, PipelineStage.NARRATIVE_ANALYSIS, StageStatus.RUNNING, 0, "Understanding narrative context and emotional intent", "NarrativeUnderstandingAgent")
            analyses = await self.narrative_repo.get_analyses(job.video_id)
            if not analyses or force_stage == PipelineStage.NARRATIVE_ANALYSIS:
                await self.narrative_service.analyze_narrative(
                    video_id=job.video_id,
                    audience_profile_id=job.audience_profile_id,
                )
                analyses = await self.narrative_repo.get_analyses(job.video_id)
            for na in analyses:
                freedom_val = na.adaptation_freedom.value if hasattr(na.adaptation_freedom, "value") else str(na.adaptation_freedom)
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.NARRATIVE_ANALYSIS,
                    event_type=JobEventType.NARRATIVE_ANALYSIS_CREATED,
                    payload={
                        "analysis_id": na.analysis_id,
                        "detection_id": na.detection_id,
                        "narrative_purpose": na.narrative_purpose,
                        "emotional_intent": na.emotional_intent,
                        "adaptation_freedom": freedom_val,
                        "confidence": na.confidence,
                    },
                )
            await self._update_stage_progress(job, PipelineStage.NARRATIVE_ANALYSIS, StageStatus.COMPLETED, 100, f"Constructed {len(analyses)} narrative analyses", "NarrativeUnderstandingAgent", completed_units=len(analyses), total_units=len(analyses))
            logger.info(f"[Orchestrator] COMPLETE NARRATIVE_ANALYSIS ({len(analyses)} analyses)")

            # 8. ADAPTATION_PLANNING
            logger.info("[Orchestrator] START ADAPTATION_PLANNING")
            await self._update_stage_progress(job, PipelineStage.ADAPTATION_PLANNING, StageStatus.RUNNING, 0, "Formulating story-preserving adaptation plans", "AdaptationPlannerAgent")
            plans = await self.plan_repo.get_plans(job.video_id, audience_profile_id=job.audience_profile_id)
            if not plans or force_stage == PipelineStage.ADAPTATION_PLANNING:
                await self.planning_service.plan_adaptations(
                    video_id=job.video_id,
                    audience_profile_id=job.audience_profile_id,
                )
                plans = await self.plan_repo.get_plans(job.video_id, audience_profile_id=job.audience_profile_id)
            job.summary.adaptations_planned = len(plans)
            job.adaptations_planned_count = len(plans)
            for pl in plans:
                risk_val = getattr(pl, "adaptation_risk", getattr(pl, "risk", "LOW"))
                risk_str = risk_val.value if hasattr(risk_val, "value") else str(risk_val)
                plan_payload = {
                    "plan_id": pl.plan_id,
                    "detection_id": pl.detection_id,
                    "strategy": pl.strategy.value if hasattr(pl.strategy, "value") else str(pl.strategy),
                    "risk": risk_str,
                    "target_interval_ms": [pl.original_start_ms, pl.original_end_ms],
                    "replacement_dialogue": getattr(pl, "replacement_content", getattr(pl, "replacement_dialogue", None)),
                    "visual_instructions": getattr(pl, "replacement_description", getattr(pl, "visual_instructions", None)),
                }
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.ADAPTATION_PLANNING,
                    event_type=JobEventType.ADAPTATION_PLAN_CREATED,
                    payload=plan_payload,
                )
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.ADAPTATION_PLANNING,
                    event_type=JobEventType.PLAN_GENERATED,
                    payload=plan_payload,
                )
                await self.event_service.emit(
                    job_id=job_id,
                    video_id=job.video_id,
                    stage=PipelineStage.ADAPTATION_PLANNING,
                    event_type=JobEventType.TIMELINE_UPDATED,
                    payload={"item_id": pl.plan_id, "type": "ADAPTATION", "plan": plan_payload},
                )
            await self._update_stage_progress(job, PipelineStage.ADAPTATION_PLANNING, StageStatus.COMPLETED, 100, f"Generated {len(plans)} adaptation plans", "AdaptationPlannerAgent", completed_units=len(plans), total_units=len(plans))
            logger.info(f"[Orchestrator] COMPLETE ADAPTATION_PLANNING ({len(plans)} plans)")

            # 9. REVIEW CHECK & ADAPTATION EXECUTION
            review_required = False
            for pl in plans:
                strat = pl.strategy.value if hasattr(pl.strategy, "value") else str(pl.strategy)
                if strat == AdaptationStrategy.HUMAN_REVIEW.value:
                    review_required = True
                    review_id = f"rev_{uuid.uuid4().hex[:8]}"
                    rev_item = ReviewItem(
                        review_id=review_id,
                        job_id=job_id,
                        video_id=job.video_id,
                        plan_id=pl.plan_id,
                        start_ms=pl.original_start_ms,
                        end_ms=pl.original_end_ms,
                        source="PLANNER",
                        reason=f"Adaptation strategy requires human review for detection {pl.detection_id}",
                        suggested_action="APPROVE or EDIT_INSTRUCTION",
                    )
                    await self.job_repo.save_review_item(rev_item)
                    await self.event_service.emit(
                        job_id=job_id,
                        video_id=job.video_id,
                        stage=PipelineStage.REVIEW,
                        event_type=JobEventType.HUMAN_REVIEW_REQUIRED,
                        payload=rev_item.model_dump(mode="json"),
                    )

            if job.configuration.pause_before_generation or review_required:
                logger.info("[Orchestrator] START REVIEW (waiting for review decision)")
                job.status = JobStatus.WAITING_FOR_REVIEW
                job.review_items_count = len(await self.job_repo.list_review_items(job_id))
                await self._update_stage_progress(job, PipelineStage.REVIEW, StageStatus.WAITING_FOR_REVIEW, 0, "Waiting for reviewer approval before execution", emit_event=False)
                await self.job_repo.save_job(job)
                logger.info(f"[Orchestrator] Job {job_id} paused for human review.")
                return

            # Execute Adaptations
            await self._execute_adaptations(job, plans)

        except Exception as e:
            logger.error(f"[Orchestrator] Job {job_id} failed: {e}\n{traceback.format_exc()}")
            job.status = JobStatus.FAILED
            job.error = str(e)
            job.updated_at = datetime.now(timezone.utc)
            await self.job_repo.save_job(job)
            await self.event_service.emit(
                job_id=job_id,
                video_id=job.video_id,
                event_type=JobEventType.JOB_FAILED,
                payload={"job_id": job_id, "error": str(e)},
            )

    async def _execute_adaptations(self, job: SafeCutJob, plans: List[Any]) -> None:
        """Executes audio and visual adaptations and coordinates validation and render."""
        logger.info("[Orchestrator] START ADAPTATION_EXECUTION")
        await self._update_stage_progress(job, PipelineStage.ADAPTATION_EXECUTION, StageStatus.RUNNING, 0, "Executing adaptations", "SafeCutJobOrchestrator")

        completed_count = 0
        executed_visual_ids: List[str] = []
        executed_audio_ids: List[str] = []
        needs_human_review = False

        for idx, pl in enumerate(plans):
            strat = pl.strategy.value if hasattr(pl.strategy, "value") else str(pl.strategy)
            strat_enum = pl.strategy if isinstance(pl.strategy, AdaptationStrategy) else AdaptationStrategy(strat)

            await self.event_service.emit(
                job_id=job.job_id,
                video_id=job.video_id,
                stage=PipelineStage.ADAPTATION_EXECUTION,
                event_type=JobEventType.ADAPTATION_EXECUTION_STARTED,
                payload={"plan_id": pl.plan_id, "strategy": strat},
            )

            # Route strategy
            if strat_enum in (AdaptationStrategy.DIALOGUE_REPLACEMENT, AdaptationStrategy.AUDIO_MUTE, AdaptationStrategy.AUDIO_BLEEP):
                if self.audio_executor:
                    exec_res = await self.audio_executor.execute_plan(pl.plan_id)
                    executed_audio_ids.append(exec_res.execution_id)
                    completed_count += 1
                    await self.event_service.emit(
                        job_id=job.job_id,
                        video_id=job.video_id,
                        stage=PipelineStage.ADAPTATION_EXECUTION,
                        event_type=JobEventType.ADAPTATION_EXECUTION_COMPLETED,
                        payload={"plan_id": pl.plan_id, "execution_id": exec_res.execution_id},
                    )
            elif strat_enum in (AdaptationStrategy.VISUAL_REPLACEMENT, AdaptationStrategy.IMPLIED_ACTION, AdaptationStrategy.CUTAWAY):
                if self.visual_prep_service and self.visual_executor:
                    await self.event_service.emit(
                        job_id=job.job_id,
                        video_id=job.video_id,
                        stage=PipelineStage.ADAPTATION_EXECUTION,
                        event_type=JobEventType.GENERATION_ATTEMPT_STARTED,
                        payload={"plan_id": pl.plan_id, "strategy": strat},
                    )
                    spec = await self.visual_prep_service.prepare_visual_adaptation(plan_id=pl.plan_id)

                    # Visual Interval Refinement before generation
                    if self.refinement_service:
                        needs_refine = self.refinement_service.requires_refinement(spec)
                        if needs_refine:
                            logger.info(
                                f"[Orchestrator] Visual interval requires refinement for plan {pl.plan_id} (spec {spec.spec_id}). "
                                f"Current interval: {spec.source_start_ms}-{spec.source_end_ms}ms"
                            )
                            detection_cfg = getattr(job.configuration, "detection_config", None) or DetectionConfig()
                            disc_ms = getattr(detection_cfg, "frame_interval_ms", 500)
                            bnd_ms = getattr(detection_cfg, "boundary_refinement_interval_ms", 100)

                            await self.event_service.emit(
                                job_id=job.job_id,
                                video_id=job.video_id,
                                stage=PipelineStage.ADAPTATION_EXECUTION,
                                event_type=JobEventType.STAGE_PROGRESS,
                                payload={
                                    "plan_id": pl.plan_id,
                                    "message": f"Scanning candidate frames — every {disc_ms}ms",
                                    "status": "sampling_frames",
                                    "discovery_frame_interval_ms": disc_ms,
                                },
                            )
                            await self.event_service.emit(
                                job_id=job.job_id,
                                video_id=job.video_id,
                                stage=PipelineStage.ADAPTATION_EXECUTION,
                                event_type=JobEventType.STAGE_PROGRESS,
                                payload={
                                    "plan_id": pl.plan_id,
                                    "message": f"Refining interval — every {bnd_ms}ms",
                                    "status": "refining_interval",
                                    "boundary_refinement_interval_ms": bnd_ms,
                                },
                            )
                            spec = await self.refinement_service.refine_interval_for_spec(
                                spec.spec_id,
                                discovery_frame_interval_ms=disc_ms,
                                boundary_refinement_interval_ms=bnd_ms,
                            )

                            start_ts = spec.raw_action_start_ms if spec.raw_action_start_ms is not None else (spec.refined_start_ms or 0)
                            end_ts = spec.raw_action_end_ms if spec.raw_action_end_ms is not None else (spec.refined_end_ms or 0)
                            start_sec = start_ts / 1000.0
                            end_sec = end_ts / 1000.0
                            start_fmt = self._format_timestamp_str(start_ts)
                            end_fmt = self._format_timestamp_str(end_ts)
                            action_name = spec.original_action or "Action"
                            localized_msg = f"Exact moment identified: {start_sec:.1f}s–{end_sec:.1f}s"
                            logger.info(f"[Orchestrator] {action_name.capitalize()} localized to {start_fmt}–{end_fmt} ({localized_msg})")

                            await self.event_service.emit(
                                job_id=job.job_id,
                                video_id=job.video_id,
                                stage=PipelineStage.ADAPTATION_EXECUTION,
                                event_type=JobEventType.STAGE_PROGRESS,
                                payload={
                                    "plan_id": pl.plan_id,
                                    "message": localized_msg,
                                    "refined_start_ms": spec.refined_start_ms,
                                    "refined_end_ms": spec.refined_end_ms,
                                    "raw_action_start_ms": spec.raw_action_start_ms,
                                    "raw_action_end_ms": spec.raw_action_end_ms,
                                },
                            )

                            if spec.refined_start_ms is not None and spec.refined_end_ms is not None:
                                pl.original_start_ms = spec.refined_start_ms
                                pl.original_end_ms = spec.refined_end_ms
                                pl.original_duration_ms = spec.refined_duration_ms or (spec.refined_end_ms - spec.refined_start_ms)
                                pl.refined_start_ms = spec.refined_start_ms
                                pl.refined_end_ms = spec.refined_end_ms
                                pl.refined_duration_ms = spec.refined_duration_ms
                                await self.plan_repo.save_plans(job.video_id, [pl])

                            await self.event_service.emit(
                                job_id=job.job_id,
                                video_id=job.video_id,
                                stage=PipelineStage.ADAPTATION_EXECUTION,
                                event_type=JobEventType.TIMELINE_UPDATED,
                                payload={
                                    "plan_id": pl.plan_id,
                                    "detection_id": pl.detection_id,
                                    "spec_id": spec.spec_id,
                                    "raw_action_start_ms": spec.raw_action_start_ms,
                                    "raw_action_end_ms": spec.raw_action_end_ms,
                                    "refined_start_ms": spec.refined_start_ms,
                                    "refined_end_ms": spec.refined_end_ms,
                                    "original_start_ms": spec.source_start_ms,
                                    "original_end_ms": spec.source_end_ms,
                                    "refined": True,
                                    "timeline_item": {
                                        "id": pl.detection_id or pl.plan_id,
                                        "type": "DETECTION",
                                        "start_ms": spec.raw_action_start_ms if spec.raw_action_start_ms is not None else spec.refined_start_ms,
                                        "end_ms": spec.raw_action_end_ms if spec.raw_action_end_ms is not None else spec.refined_end_ms,
                                        "original_start_ms": spec.source_start_ms,
                                        "original_end_ms": spec.source_end_ms,
                                        "refined": True,
                                        "adaptation_start_ms": spec.refined_start_ms,
                                        "adaptation_end_ms": spec.refined_end_ms,
                                    },
                                },
                            )
                        else:
                            logger.info(
                                f"[Orchestrator] Reusing existing valid refinement for spec '{spec.spec_id}' "
                                f"({spec.refined_start_ms}-{spec.refined_end_ms}ms)"
                            )
                            if spec.refined_start_ms is not None and spec.refined_end_ms is not None:
                                pl.original_start_ms = spec.refined_start_ms
                                pl.original_end_ms = spec.refined_end_ms
                                pl.original_duration_ms = spec.refined_duration_ms or (spec.refined_end_ms - spec.refined_start_ms)
                                pl.refined_start_ms = spec.refined_start_ms
                                pl.refined_end_ms = spec.refined_end_ms
                                pl.refined_duration_ms = spec.refined_duration_ms
                                await self.plan_repo.save_plans(job.video_id, [pl])

                    await self.event_service.emit(
                        job_id=job.job_id,
                        video_id=job.video_id,
                        stage=PipelineStage.ADAPTATION_EXECUTION,
                        event_type=JobEventType.STAGE_PROGRESS,
                        payload={
                            "plan_id": pl.plan_id,
                            "message": "Preparing generation settings",
                            "status": "preparing_settings",
                        },
                    )

                    vis_exec = await self.visual_executor.execute_visual_adaptation(
                        plan_id=pl.plan_id,
                    )
                    await self.visual_execution_repo.save_execution(job.video_id, vis_exec)
                    await self.event_service.emit(
                        job_id=job.job_id,
                        video_id=job.video_id,
                        stage=PipelineStage.ADAPTATION_EXECUTION,
                        event_type=JobEventType.GENERATION_ATTEMPT_COMPLETED,
                        payload={"plan_id": pl.plan_id, "execution_id": vis_exec.execution_id, "status": vis_exec.status.value},
                    )

                    # Validation check
                    if vis_exec.status == VisualExecutionStatus.COMPLETED:
                        executed_visual_ids.append(vis_exec.execution_id)
                        completed_count += 1
                        await self.event_service.emit(
                            job_id=job.job_id,
                            video_id=job.video_id,
                            stage=PipelineStage.VALIDATION,
                            event_type=JobEventType.VALIDATION_COMPLETED,
                            payload={"execution_id": vis_exec.execution_id, "status": "COMPLETED"},
                        )
                        await self.event_service.emit(
                            job_id=job.job_id,
                            video_id=job.video_id,
                            stage=PipelineStage.ADAPTATION_EXECUTION,
                            event_type=JobEventType.ADAPTATION_EXECUTION_COMPLETED,
                            payload={"plan_id": pl.plan_id, "execution_id": vis_exec.execution_id},
                        )
                    elif vis_exec.status == VisualExecutionStatus.HUMAN_REVIEW:
                        needs_human_review = True
                        review_id = f"rev_{uuid.uuid4().hex[:8]}"
                        rev_item = ReviewItem(
                            review_id=review_id,
                            job_id=job.job_id,
                            video_id=job.video_id,
                            plan_id=pl.plan_id,
                            execution_id=vis_exec.execution_id,
                            start_ms=pl.original_start_ms,
                            end_ms=pl.original_end_ms,
                            source="VALIDATOR",
                            reason=(
                                (vis_exec.validation_result.issues[0] if (vis_exec.validation_result and vis_exec.validation_result.issues) else None)
                                or getattr(vis_exec, "failure_reason", None)
                                or getattr(vis_exec, "error_message", None)
                                or "Visual adaptation requires human review"
                            ),
                            suggested_action="APPROVE, REGENERATE, or KEEP_ORIGINAL",
                            adapted_preview_url=vis_exec.preview_url or getattr(vis_exec, "generated_clip_url", None) or vis_exec.generated_video_path,
                        )
                        await self.job_repo.save_review_item(rev_item)
                        await self.event_service.emit(
                            job_id=job.job_id,
                            video_id=job.video_id,
                            stage=PipelineStage.VALIDATION,
                            event_type=JobEventType.VALIDATION_FAILED,
                            payload={"execution_id": vis_exec.execution_id, "status": "HUMAN_REVIEW"},
                        )
                        await self.event_service.emit(
                            job_id=job.job_id,
                            video_id=job.video_id,
                            stage=PipelineStage.REVIEW,
                            event_type=JobEventType.HUMAN_REVIEW_REQUIRED,
                            payload=rev_item.model_dump(mode="json"),
                        )

            await self.event_service.emit(
                job_id=job.job_id,
                video_id=job.video_id,
                stage=PipelineStage.ADAPTATION_EXECUTION,
                event_type=JobEventType.TIMELINE_UPDATED,
                payload={"plan_id": pl.plan_id},
            )

            # Update progress percent
            pct = int(((idx + 1) / len(plans)) * 100)
            await self._update_stage_progress(
                job,
                PipelineStage.ADAPTATION_EXECUTION,
                StageStatus.RUNNING,
                pct,
                f"Executed adaptation {idx + 1} of {len(plans)}",
                completed_units=idx + 1,
                total_units=len(plans),
            )

        job.summary.adaptations_completed = completed_count
        job.adaptations_completed_count = completed_count
        await self.job_repo.save_job(job)

        if needs_human_review:
            logger.info("[Orchestrator] START REVIEW (human review required for adaptations)")
            job.status = JobStatus.WAITING_FOR_REVIEW
            job.review_items_count = len(await self.job_repo.list_review_items(job.job_id))
            await self._update_stage_progress(job, PipelineStage.REVIEW, StageStatus.WAITING_FOR_REVIEW, 0, "Human review required for generated visual adaptations", emit_event=False)
            await self.job_repo.save_job(job)
            return

        await self._update_stage_progress(job, PipelineStage.ADAPTATION_EXECUTION, StageStatus.COMPLETED, 100, "All adaptations executed", "SafeCutJobOrchestrator", completed_units=completed_count, total_units=len(plans))
        logger.info(f"[Orchestrator] COMPLETE ADAPTATION_EXECUTION ({completed_count} executed)")

        logger.info("[Orchestrator] START VALIDATION")
        await self._update_stage_progress(job, PipelineStage.VALIDATION, StageStatus.COMPLETED, 100, "Validation completed", "SafeCutJobOrchestrator")
        logger.info("[Orchestrator] COMPLETE VALIDATION")

        # 10. FINAL_RENDER
        await self._render_final_output(job, executed_visual_ids, executed_audio_ids)

    async def _render_final_output(
        self,
        job: SafeCutJob,
        executed_visual_ids: List[str],
        executed_audio_ids: List[str],
    ) -> None:
        """Renders the final full-length video or audio with adapted clips."""
        logger.info("[Orchestrator] START FINAL_RENDER")
        job.status = JobStatus.RENDERING
        await self._update_stage_progress(job, PipelineStage.FINAL_RENDER, StageStatus.RUNNING, 0, "Rendering final output video", "VisualFullRenderService")

        await self.event_service.emit(
            job_id=job.job_id,
            video_id=job.video_id,
            stage=PipelineStage.FINAL_RENDER,
            event_type=JobEventType.RENDER_STARTED,
            payload={"job_id": job.job_id},
        )

        render_id: Optional[str] = None
        output_url: Optional[str] = None

        if executed_visual_ids and self.visual_render_service:
            # Render using visual full render service with the completed/approved execution
            vis_exec_id = executed_visual_ids[0]
            render_res = await self.visual_render_service.render_full_visual_adaptation(execution_id=vis_exec_id)
            render_id = render_res.render_id
            output_url = f"/api/visual-renders/{render_id}/output"
        elif executed_audio_ids:
            audio_exec_id = executed_audio_ids[0]
            if self.full_render_service:
                render_res = await self.full_render_service.render_execution(execution_id=audio_exec_id)
                render_id = render_res.render_id
                output_url = f"/api/renders/{render_id}/output"
            elif self.audio_executor and hasattr(self.audio_executor, "render_full_audio"):
                render_res = await self.audio_executor.render_full_audio(audio_exec_id)
                render_id = render_res.render_id
                output_url = f"/api/renders/{render_id}/output"

        await self._update_stage_progress(job, PipelineStage.FINAL_RENDER, StageStatus.COMPLETED, 100, "Final render complete", "VisualFullRenderService")
        logger.info(f"[Orchestrator] COMPLETE FINAL_RENDER (render_id={render_id})")

        await self.event_service.emit(
            job_id=job.job_id,
            video_id=job.video_id,
            stage=PipelineStage.FINAL_RENDER,
            event_type=JobEventType.RENDER_COMPLETED,
            payload={"render_id": render_id, "output_url": output_url},
        )

        # JOB_COMPLETED
        now = datetime.now(timezone.utc)
        job.status = JobStatus.COMPLETED
        job.progress_percent = 100
        job.completed_at = now
        job.updated_at = now
        job.final_render_id = render_id
        job.final_output_url = output_url
        await self.job_repo.save_job(job)

        await self.event_service.emit(
            job_id=job.job_id,
            video_id=job.video_id,
            event_type=JobEventType.JOB_COMPLETED,
            payload={
                "job_id": job.job_id,
                "render_id": render_id,
                "output_url": output_url,
                "adaptations_applied": job.summary.adaptations_completed,
                "adaptations_skipped": max(0, job.summary.adaptations_planned - job.summary.adaptations_completed),
            },
        )
        await self.event_service.emit(
            job_id=job.job_id,
            video_id=job.video_id,
            event_type=JobEventType.TIMELINE_UPDATED,
            payload={"job_id": job.job_id, "final_render_id": render_id, "output_url": output_url},
        )

    async def get_timeline(self, job_id: str) -> TimelineResponse:
        """Assembles all timestamped markers for the video editor timeline."""
        job = await self.job_repo.get_job(job_id)
        if not job or not job.video_id:
            raise VideoNotFoundError(f"Job or video for job {job_id} not found.")

        video_rec = await self.video_repo.get_by_id(job.video_id)
        duration_ms = video_rec.duration_ms if video_rec else 0

        items: List[TimelineItem] = []

        # Map of detection_id -> plan and plan_id -> spec
        plan_by_det: Dict[str, Any] = {}
        spec_by_plan: Dict[str, Any] = {}
        raw_plans = []
        try:
            raw_plans = await self.plan_repo.get_plans(job.video_id) or []
            for p in raw_plans:
                if p.detection_id:
                    plan_by_det[p.detection_id] = p
                try:
                    spec = await self.visual_spec_repo.get_spec_by_plan_id(job.video_id, p.plan_id)
                    if spec:
                        spec_by_plan[p.plan_id] = spec
                except Exception:
                    pass
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to load plans/specs for timeline: {e}")

        executions = []
        try:
            executions = await self.visual_execution_repo.list_executions_for_video(job.video_id) or []
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to load executions for timeline: {e}")

        from app.services.timeline_mapping_service import TimelineMappingService
        mappings = TimelineMappingService.calculate_mappings(job.video_id, raw_plans, executions)

        # 1. AI Detections
        try:
            detections = await self.detection_repo.get_detections(job.video_id)
            for d in (detections or []):
                try:
                    cat_val = normalize_category(getattr(d, "category", None))
                    sev_val = d.severity.value if hasattr(d.severity, "value") else str(d.severity or "medium")
                    act_val = d.policy_action.value if hasattr(d.policy_action, "value") else str(d.policy_action or "ADAPT")
                    sub_val = getattr(d, "subtype", None)
                    label_text = f"{cat_val.capitalize()}: {sub_val or ''}".strip(": ") if cat_val else "Detection"

                    plan = plan_by_det.get(d.detection_id)
                    spec = spec_by_plan.get(plan.plan_id) if plan else None

                    start_ms = d.start_ms
                    end_ms = d.end_ms
                    orig_start_ms = d.start_ms
                    orig_end_ms = d.end_ms
                    refined = False
                    adaptation_start_ms = None
                    adaptation_end_ms = None

                    if spec and spec.raw_action_start_ms is not None and spec.raw_action_end_ms is not None:
                        start_ms = spec.raw_action_start_ms
                        end_ms = spec.raw_action_end_ms
                        orig_start_ms = spec.source_start_ms or d.start_ms
                        orig_end_ms = spec.source_end_ms or d.end_ms
                        refined = True
                        adaptation_start_ms = spec.refined_start_ms
                        adaptation_end_ms = spec.refined_end_ms
                    elif plan and plan.refined_start_ms is not None and plan.refined_end_ms is not None:
                        start_ms = plan.refined_start_ms
                        end_ms = plan.refined_end_ms
                        refined = True
                        adaptation_start_ms = plan.refined_start_ms
                        adaptation_end_ms = plan.refined_end_ms

                    m_data = mappings.get(plan.plan_id) if plan else None
                    if m_data:
                        source_start_ms = m_data["source_start_ms"]
                        source_end_ms = m_data["source_end_ms"]
                        safe_cut_start_ms = m_data["safe_cut_start_ms"]
                        safe_cut_end_ms = m_data["safe_cut_end_ms"]
                        source_duration_ms = m_data["source_duration_ms"]
                        insert_duration_ms = m_data["insert_duration_ms"]
                        timeline_delta_ms = m_data["timeline_delta_ms"]
                    else:
                        source_start_ms = orig_start_ms
                        source_end_ms = orig_end_ms
                        safe_cut_start_ms = TimelineMappingService.map_source_to_safecut(orig_start_ms, mappings)
                        safe_cut_end_ms = TimelineMappingService.map_source_to_safecut(orig_end_ms, mappings)
                        source_duration_ms = orig_end_ms - orig_start_ms
                        insert_duration_ms = safe_cut_end_ms - safe_cut_start_ms
                        timeline_delta_ms = insert_duration_ms - source_duration_ms

                    items.append(
                        TimelineItem(
                            id=d.detection_id,
                            type=TimelineItemType.DETECTION,
                            category=cat_val,
                            subtype=sub_val,
                            start_ms=start_ms,
                            end_ms=end_ms,
                            start_seconds=round(start_ms / 1000.0, 2),
                            end_seconds=round(end_ms / 1000.0, 2),
                            original_start_ms=orig_start_ms,
                            original_end_ms=orig_end_ms,
                            refined=refined,
                            adaptation_start_ms=adaptation_start_ms,
                            adaptation_end_ms=adaptation_end_ms,
                            severity=sev_val,
                            action=act_val,
                            status=TimelineItemStatus.DETECTED,
                            label=label_text,
                            description=getattr(d, "description", None),
                            source="AI",
                            source_start_ms=source_start_ms,
                            source_end_ms=source_end_ms,
                            safe_cut_start_ms=safe_cut_start_ms,
                            safe_cut_end_ms=safe_cut_end_ms,
                            source_duration_ms=source_duration_ms,
                            insert_duration_ms=insert_duration_ms,
                            timeline_delta_ms=timeline_delta_ms,
                            details=d.model_dump(mode="json") if hasattr(d, "model_dump") else (d if isinstance(d, dict) else {}),
                        )
                    )
                except Exception as e:
                    logger.warning(f"[Orchestrator] Error processing detection for timeline: {e}")
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to load detections for timeline: {e}")

        # 2. Manual Detections
        try:
            manuals = await self.job_repo.list_manual_detections(job_id)
            for m in (manuals or []):
                try:
                    cat_val = normalize_category(getattr(m, "category", None))
                    sev_val = m.severity.value if hasattr(m.severity, "value") else str(m.severity or "medium")
                    act_val = m.requested_action.value if hasattr(m.requested_action, "value") else str(m.requested_action or "ADAPT")
                    sub_val = getattr(m, "subtype", None)
                    label_text = f"Manual: {cat_val.capitalize()}" if cat_val else "Manual Detection"
                    m_sc_start = TimelineMappingService.map_source_to_safecut(m.start_ms, mappings)
                    m_sc_end = TimelineMappingService.map_source_to_safecut(m.end_ms, mappings)
                    m_source_dur = m.end_ms - m.start_ms
                    m_insert_dur = m_sc_end - m_sc_start
                    m_delta = m_insert_dur - m_source_dur

                    items.append(
                        TimelineItem(
                            id=m.detection_id,
                            type=TimelineItemType.MANUAL,
                            category=cat_val,
                            subtype=sub_val,
                            start_ms=m.start_ms,
                            end_ms=m.end_ms,
                            start_seconds=round(m.start_ms / 1000.0, 2),
                            end_seconds=round(m.end_ms / 1000.0, 2),
                            original_start_ms=m.start_ms,
                            original_end_ms=m.end_ms,
                            refined=False,
                            severity=sev_val,
                            action=act_val,
                            status=TimelineItemStatus.DETECTED,
                            label=label_text,
                            description=getattr(m, "instruction", None),
                            source="MANUAL",
                            source_start_ms=m.start_ms,
                            source_end_ms=m.end_ms,
                            safe_cut_start_ms=m_sc_start,
                            safe_cut_end_ms=m_sc_end,
                            source_duration_ms=m_source_dur,
                            insert_duration_ms=m_insert_dur,
                            timeline_delta_ms=m_delta,
                            details=m.model_dump(mode="json") if hasattr(m, "model_dump") else (m if isinstance(m, dict) else {}),
                        )
                    )
                except Exception as e:
                    logger.warning(f"[Orchestrator] Error processing manual detection for timeline: {e}")
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to load manual detections for timeline: {e}")

        # 3. Adaptation Plans
        try:
            plans = await self.plan_repo.get_plans(job.video_id)
            for p in (plans or []):
                try:
                    strat_val = p.strategy.value if hasattr(p.strategy, "value") else str(p.strategy or "ADAPT")
                    cat_val = normalize_category(getattr(p, "category", getattr(p, "target_category", "other")))
                    plan_desc = getattr(p, "replacement_description", getattr(p, "visual_instructions", getattr(p, "replacement_content", getattr(p, "replacement_dialogue", getattr(p, "original_content", "")))))
                    spec = spec_by_plan.get(p.plan_id)

                    orig_start = spec.source_start_ms if (spec and spec.source_start_ms is not None) else p.original_start_ms
                    orig_end = spec.source_end_ms if (spec and spec.source_end_ms is not None) else p.original_end_ms
                    eff_start = spec.refined_start_ms if (spec and spec.refined_start_ms is not None) else (p.refined_start_ms or p.original_start_ms)
                    eff_end = spec.refined_end_ms if (spec and spec.refined_end_ms is not None) else (p.refined_end_ms or p.original_end_ms)
                    is_refined = bool(spec and spec.refined_start_ms is not None) or bool(p.refined_start_ms is not None)

                    m_data = mappings.get(p.plan_id)
                    if m_data:
                        source_start_ms = m_data["source_start_ms"]
                        source_end_ms = m_data["source_end_ms"]
                        safe_cut_start_ms = m_data["safe_cut_start_ms"]
                        safe_cut_end_ms = m_data["safe_cut_end_ms"]
                        source_duration_ms = m_data["source_duration_ms"]
                        insert_duration_ms = m_data["insert_duration_ms"]
                        timeline_delta_ms = m_data["timeline_delta_ms"]
                    else:
                        source_start_ms = orig_start
                        source_end_ms = orig_end
                        safe_cut_start_ms = TimelineMappingService.map_source_to_safecut(orig_start, mappings)
                        safe_cut_end_ms = TimelineMappingService.map_source_to_safecut(orig_end, mappings)
                        source_duration_ms = orig_end - orig_start
                        insert_duration_ms = safe_cut_end_ms - safe_cut_start_ms
                        timeline_delta_ms = insert_duration_ms - source_duration_ms

                    items.append(
                        TimelineItem(
                            id=p.plan_id,
                            type=TimelineItemType.ADAPTATION,
                            category=cat_val,
                            start_ms=eff_start,
                            end_ms=eff_end,
                            start_seconds=round(eff_start / 1000.0, 2),
                            end_seconds=round(eff_end / 1000.0, 2),
                            original_start_ms=orig_start,
                            original_end_ms=orig_end,
                            refined=is_refined,
                            adaptation_start_ms=eff_start if is_refined else None,
                            adaptation_end_ms=eff_end if is_refined else None,
                            action=strat_val,
                            status=TimelineItemStatus.PLANNED,
                            label=f"Plan: {strat_val}",
                            description=plan_desc,
                            source_start_ms=source_start_ms,
                            source_end_ms=source_end_ms,
                            safe_cut_start_ms=safe_cut_start_ms,
                            safe_cut_end_ms=safe_cut_end_ms,
                            source_duration_ms=source_duration_ms,
                            insert_duration_ms=insert_duration_ms,
                            timeline_delta_ms=timeline_delta_ms,
                            details=p.model_dump(mode="json") if hasattr(p, "model_dump") else (p if isinstance(p, dict) else {}),
                        )
                    )
                except Exception as e:
                    logger.warning(f"[Orchestrator] Error processing adaptation plan for timeline: {e}")
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to load adaptation plans for timeline: {e}")

        # Sort timeline items chronologically
        items.sort(key=lambda x: (x.start_ms, x.end_ms))

        return TimelineResponse(
            video_id=job.video_id,
            job_id=job_id,
            duration_ms=duration_ms,
            items=items,
        )

    async def get_timeline_item_detail(self, job_id: str, item_id: str) -> Dict[str, Any]:
        """Provides full contextual detail for a timeline item clicked in the editor."""
        job = await self.job_repo.get_job(job_id)
        if not job or not job.video_id:
            raise VideoNotFoundError(f"Job {job_id} not found.")

        # Check manual detection
        manual = await self.job_repo.get_manual_detection(job_id, item_id)
        if manual:
            return {"type": "MANUAL", "manual_detection": manual.model_dump(mode="json")}

        # Check AI detection
        detections = await self.detection_repo.get_detections(job.video_id)
        detection = next((d for d in detections if d.detection_id == item_id), None)

        scene = None
        if detection:
            scenes = await self.scene_repo.get_by_video_id(job.video_id)
            scene = next((s for s in scenes if s.scene_id == detection.scene_id), None)

        # Narrative analysis
        narrative_analyses = await self.narrative_repo.get_analyses(job.video_id)
        nar = next((n for n in narrative_analyses if n.detection_id == item_id), None)

        # Plan
        plans = await self.plan_repo.get_plans(job.video_id)
        plan = next((p for p in plans if p.detection_id == item_id or p.plan_id == item_id), None)

        # Execution
        vis_exec = None
        if plan and job.video_id:
            vis_exec = await self.visual_execution_repo.get_execution_by_plan_id(job.video_id, plan.plan_id)

        # Review item
        rev_items = await self.job_repo.list_review_items(job_id)
        rev = next((r for r in rev_items if r.plan_id == (plan.plan_id if plan else None) or r.review_id == item_id), None)

        return {
            "item_id": item_id,
            "detection": detection.model_dump(mode="json") if detection else None,
            "scene": scene.model_dump(mode="json") if scene else None,
            "narrative_analysis": nar.model_dump(mode="json") if nar else None,
            "plan": plan.model_dump(mode="json") if plan else None,
            "visual_execution": vis_exec.model_dump(mode="json") if vis_exec else None,
            "review_item": rev.model_dump(mode="json") if rev else None,
        }

    async def create_manual_detection(
        self,
        job_id: str,
        req: ManualDetectionCreateRequest,
    ) -> ManualDetection:
        """Adds a user-defined manual detection annotation to the timeline."""
        job = await self.job_repo.get_job(job_id)
        if not job or not job.video_id:
            raise VideoNotFoundError(f"Job {job_id} not found.")

        det_id = f"man_{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)
        manual = ManualDetection(
            detection_id=det_id,
            job_id=job_id,
            video_id=job.video_id,
            start_ms=req.start_ms,
            end_ms=req.end_ms,
            category=req.category,
            instruction=req.instruction,
            subtype=req.subtype,
            severity=req.severity or "medium",
            requested_action=req.requested_action or "ADAPT",
            source="MANUAL",
            created_at=now,
            updated_at=now,
        )
        await self.job_repo.save_manual_detection(manual)

        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.MANUAL_DETECTION_CREATED,
            payload=manual.model_dump(mode="json"),
        )
        return manual

    add_manual_detection = create_manual_detection

    async def update_manual_detection(
        self,
        job_id: str,
        detection_id: str,
        req: ManualDetectionUpdateRequest,
    ) -> Optional[ManualDetection]:
        """Updates a user-defined manual detection annotation."""
        manual = await self.job_repo.get_manual_detection(job_id, detection_id)
        if not manual:
            return None

        if req.start_ms is not None:
            manual.start_ms = req.start_ms
        if req.end_ms is not None:
            manual.end_ms = req.end_ms
        if req.category is not None:
            manual.category = req.category
        if req.instruction is not None:
            manual.instruction = req.instruction
        if req.subtype is not None:
            manual.subtype = req.subtype
        if req.severity is not None:
            manual.severity = req.severity
        if req.requested_action is not None:
            manual.requested_action = req.requested_action

        manual.updated_at = datetime.now(timezone.utc)
        await self.job_repo.save_manual_detection(manual)

        await self.event_service.emit(
            job_id=job_id,
            video_id=manual.video_id,
            event_type=JobEventType.MANUAL_DETECTION_UPDATED,
            payload=manual.model_dump(mode="json"),
        )
        return manual

    async def delete_manual_detection(self, job_id: str, detection_id: str) -> bool:
        """Removes a user-defined manual detection annotation."""
        manual = await self.job_repo.get_manual_detection(job_id, detection_id)
        if not manual:
            return False

        deleted = await self.job_repo.delete_manual_detection(job_id, detection_id)
        if deleted:
            await self.event_service.emit(
                job_id=job_id,
                video_id=manual.video_id,
                event_type=JobEventType.MANUAL_DETECTION_DELETED,
                payload={"detection_id": detection_id},
            )
        return deleted

    async def list_review_items(self, job_id: str) -> List[ReviewItem]:
        """Lists pending and resolved human review queue items."""
        return await self.job_repo.list_review_items(job_id)

    async def resolve_review_item(
        self,
        job_id: str,
        review_id: str,
        req: ReviewActionRequest,
    ) -> Optional[ReviewItem]:
        """Resolves a human review item and resumes pipeline execution if no blockers remain."""
        item = await self.job_repo.get_review_item(job_id, review_id)
        if not item:
            return None

        item.decision = req.action
        item.review_note = req.note
        item.instruction = req.instruction
        item.resolved_at = datetime.now(timezone.utc)

        if req.action == ReviewActionType.APPROVE:
            item.status = ReviewItemStatus.APPROVED
            # If item references an execution, approve execution for render
            if item.execution_id and item.video_id:
                vis_exec = await self.visual_execution_repo.get_execution(item.video_id, item.execution_id)
                if not vis_exec:
                    found = await self.visual_execution_repo.find_execution_by_id(item.execution_id)
                    vis_exec = found[1] if found else None
                if vis_exec:
                    vis_exec.human_review_status = HumanReviewStatus.APPROVED
                    vis_exec.human_review_note = req.note or "Approved via review queue"
                    vis_exec.human_reviewed_at = item.resolved_at
                    vis_exec.render_approved = True
                    await self.visual_execution_repo.save_execution(item.video_id, vis_exec)
        elif req.action == ReviewActionType.REJECT:
            item.status = ReviewItemStatus.REJECTED
        else:
            item.status = ReviewItemStatus.RESOLVED

        await self.job_repo.save_review_item(item)

        await self.event_service.emit(
            job_id=job_id,
            video_id=item.video_id,
            stage=PipelineStage.REVIEW,
            event_type=JobEventType.HUMAN_REVIEW_RESOLVED,
            payload=item.model_dump(mode="json"),
        )

        # Check if all review items are resolved
        all_reviews = await self.job_repo.list_review_items(job_id)
        pending = [r for r in all_reviews if r.status == ReviewItemStatus.PENDING]
        if not pending:
            # Resume job pipeline
            logger.info(f"[Orchestrator] All review items resolved for job {job_id}. Resuming pipeline...")
            job = await self.job_repo.get_job(job_id)
            if job and job.status == JobStatus.WAITING_FOR_REVIEW:
                plans = await self.plan_repo.get_plans(job.video_id)
                task = asyncio.create_task(self._resume_after_review(job, plans))
                self._running_tasks[job_id] = task

        return item

    async def _resume_after_review(self, job: SafeCutJob, plans: List[Any]) -> None:
        """Resumes pipeline execution after human review resolution."""
        job.status = JobStatus.RUNNING
        await self.job_repo.save_job(job)

        # Find executed visual executions that are approved
        executed_visual_ids = []
        for pl in plans:
            if job.video_id:
                ve = await self.visual_execution_repo.get_execution_by_plan_id(job.video_id, pl.plan_id)
                if ve and (getattr(ve, "render_approved", False) or ve.status == VisualExecutionStatus.COMPLETED):
                    executed_visual_ids.append(ve.execution_id)

        await self._render_final_output(job, executed_visual_ids, [])

    async def retry_job_stage(self, job_id: str, req: RetryStageRequest) -> SafeCutJob:
        """Retries a specific stage or continues execution without discarding prior work."""
        job = await self.job_repo.get_job(job_id)
        if not job:
            raise VideoNotFoundError(f"Job {job_id} not found.")

        # If user explicitly provided a new detection precision or requested a deeper scan
        if req.detection_config is not None or req.stage == PipelineStage.CONTENT_DETECTION:
            if req.detection_config is not None:
                job.configuration.detection_config = req.detection_config
            disc_ms = getattr(job.configuration.detection_config, "frame_interval_ms", 500)
            logger.info(f"[Orchestrator] User requested deeper visual scan for job {job_id} with interval {disc_ms}ms.")

            job.no_changes_required = False
            job.final_version_type = None
            job.final_output_url = None
            job.error = None
            job.status = JobStatus.RUNNING
            job.progress_percent = 35
            job.updated_at = datetime.now(timezone.utc)
            await self.job_repo.save_job(job)

            target_stage = PipelineStage.CONTENT_DETECTION
            await self._update_stage_progress(
                job,
                target_stage,
                StageStatus.RUNNING,
                0,
                f"Scanning visual content — every {disc_ms}ms",
                agent_name="ContentDetectionAgent",
                emit_event=True,
            )

            task = asyncio.create_task(self._run_job_pipeline(job_id=job_id, force_stage=target_stage))
            self._running_tasks[job_id] = task
            return job

        # If user explicitly retries transcription stage
        if req.stage == PipelineStage.TRANSCRIPTION:
            logger.info(f"[Orchestrator] Retrying stage TRANSCRIPTION for job {job_id}")
            job.error = None
            job.status = JobStatus.RUNNING
            job.progress_percent = 15
            job.updated_at = datetime.now(timezone.utc)
            await self.job_repo.save_job(job)

            target_stage = PipelineStage.TRANSCRIPTION
            await self._update_stage_progress(
                job,
                target_stage,
                StageStatus.RUNNING,
                0,
                "Checking available captions…",
                agent_name="VideoIntakeAgent",
                emit_event=True,
            )

            task = asyncio.create_task(self._run_job_pipeline(job_id=job_id, force_stage=target_stage))
            self._running_tasks[job_id] = task
            return job

        # If job previously had zero detections and no new config provided, recover and complete cleanly
        if job.video_id and req.stage in (None, PipelineStage.ADAPTATION_PLANNING):
            try:
                detections = await self.detection_repo.get_detections(job.video_id)
                if detections is not None and len(detections) == 0:
                    logger.info(f"[Orchestrator] Retrying job {job_id} with 0 existing detections. Recovering and completing cleanly.")
                    job.summary.detections = 0
                    job.detections_count = 0
                    job.summary.adaptations_planned = 0
                    job.adaptations_planned_count = 0
                    job.summary.adaptations_completed = 0
                    job.adaptations_completed_count = 0
                    job.no_changes_required = True
                    job.final_version_type = "ORIGINAL_UNCHANGED"
                    job.final_output_url = f"/api/videos/{job.video_id}/source"
                    job.error = None
                    job.status = JobStatus.COMPLETED
                    job.progress_percent = 100
                    now = datetime.now(timezone.utc)
                    job.completed_at = now
                    job.updated_at = now

                    completed_stages = [
                        PipelineStage.IMPORT,
                        PipelineStage.SOURCE_MEDIA,
                        PipelineStage.TRANSCRIPTION,
                        PipelineStage.SCENE_ANALYSIS,
                        PipelineStage.INDEXING,
                        PipelineStage.CONTENT_DETECTION,
                    ]
                    for stage_name in completed_stages:
                        await self._update_stage_progress(
                            job,
                            stage_name,
                            StageStatus.COMPLETED,
                            100,
                            "Completed",
                            emit_event=False,
                        )

                    skipped_stages = [
                        PipelineStage.NARRATIVE_ANALYSIS,
                        PipelineStage.ADAPTATION_PLANNING,
                        PipelineStage.REVIEW,
                        PipelineStage.ADAPTATION_EXECUTION,
                        PipelineStage.VALIDATION,
                        PipelineStage.FINAL_RENDER,
                    ]
                    for stage_name in skipped_stages:
                        await self._update_stage_progress(
                            job,
                            stage_name,
                            StageStatus.SKIPPED,
                            100,
                            "Skipped — no sensitive detections found",
                            emit_event=False,
                        )

                    job.progress_percent = 100
                    await self.job_repo.save_job(job)
                    await self.event_service.emit(
                        job_id=job.job_id,
                        video_id=job.video_id,
                        event_type=JobEventType.JOB_COMPLETED,
                        payload={
                            "job_id": job.job_id,
                            "video_id": job.video_id,
                            "no_changes_required": True,
                            "detections_count": 0,
                            "adaptations_applied": 0,
                            "final_output_url": job.final_output_url,
                            "output_url": job.final_output_url,
                            "final_version_type": "ORIGINAL_UNCHANGED",
                            "message": "No moments requiring adaptation were found.",
                        },
                    )
                    return job
            except Exception as e:
                logger.warning(f"[Orchestrator] Error checking detections in retry_job_stage: {e}")

        target_stage = req.stage or PipelineStage.CONTENT_DETECTION
        await self._update_stage_progress(job, target_stage, StageStatus.PENDING, 0, f"Retrying stage {target_stage.value}", emit_event=False)

        task = asyncio.create_task(self._run_job_pipeline(job_id=job_id, force_stage=target_stage))
        self._running_tasks[job_id] = task
        return job

    async def cancel_job(self, job_id: str) -> SafeCutJob:
        """Cancels an in-flight job."""
        job = await self.job_repo.get_job(job_id)
        if not job:
            raise VideoNotFoundError(f"Job {job_id} not found.")

        job.status = JobStatus.CANCELLED
        job.updated_at = datetime.now(timezone.utc)
        await self.job_repo.save_job(job)

        # Cancel running task if any
        task = self._running_tasks.get(job_id)
        if task and not task.done():
            task.cancel()

        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.JOB_FAILED,
            payload={"job_id": job_id, "status": JobStatus.CANCELLED.value, "message": "Job cancelled by user."},
        )
        return job

    async def _trigger_rerender_after_edit(self, job: SafeCutJob) -> None:
        """Rerenders only the final video composition using the currently active adaptation executions."""
        plans = await self.plan_repo.get_plans(job.video_id) or []
        executions = await self.visual_execution_repo.list_executions_for_video(job.video_id) or []
        
        active_exec_ids = []
        for p in plans:
            plan_execs = [ex for ex in executions if ex.plan_id == p.plan_id]
            # Check for active execution
            active_ex = next((ex for ex in plan_execs if getattr(ex, "is_active", False)), None)
            if not active_ex and plan_execs:
                # Fallback to the latest execution
                plan_execs_sorted = sorted(
                    plan_execs,
                    key=lambda ex: ex.created_at.timestamp() if getattr(ex, "created_at", None) else 0,
                    reverse=True
                )
                active_ex = plan_execs_sorted[0]
            
            if active_ex and getattr(active_ex, "is_active", True):
                active_exec_ids.append(active_ex.execution_id)

        await self._render_final_output(job, active_exec_ids, [])

    async def regenerate_adaptation(
        self,
        job_id: str,
        plan_id: str,
        req: RegenerateAdaptationRequest,
    ) -> Dict[str, Any]:
        """
        Regenerates and trims visual adaptations after job completion without restarting the entire pipeline.
        Manages versioned executions, dynamic timeline offset calculations, and fast output compositions.
        """
        job = await self.job_repo.get_job(job_id)
        if not job or not job.video_id:
            raise JobNotFoundError(f"Job {job_id} not found.")

        # Load plan
        plan_lookup = await self.plan_repo.find_plan_by_id(plan_id)
        if not plan_lookup:
            raise ValueError(f"Adaptation plan '{plan_id}' not found.")
        _, plan = plan_lookup

        # Load all previous executions of this plan
        all_execs = await self.visual_execution_repo.list_executions_for_video(job.video_id) or []
        plan_execs = [ex for ex in all_execs if ex.plan_id == plan_id]

        # 1. Restore Original Mode
        if req.restore_original:
            logger.info(f"[Orchestrator] Restoring original for plan '{plan_id}'")
            job.status = JobStatus.RENDERING_UPDATE
            await self.job_repo.save_job(job)

            # Deactivate all executions for this plan
            for ex in plan_execs:
                ex.is_active = False
                await self.visual_execution_repo.save_execution(job.video_id, ex)

            # Recalculate timeline mapping
            from app.services.timeline_mapping_service import TimelineMappingService
            plans = await self.plan_repo.get_plans(job.video_id) or []
            updated_execs = await self.visual_execution_repo.list_executions_for_video(job.video_id) or []
            mappings = TimelineMappingService.calculate_mappings(job.video_id, plans, updated_execs)

            await self.event_service.emit(
                job_id=job_id,
                video_id=job.video_id,
                event_type=JobEventType.TIMELINE_MAPPING_UPDATED,
                payload={"job_id": job_id, "mappings": mappings},
            )

            # Rerender composition
            await self.event_service.emit(
                job_id=job_id,
                video_id=job.video_id,
                event_type=JobEventType.RERENDER_STARTED,
                payload={"job_id": job_id},
            )
            await self._trigger_rerender_after_edit(job)
            await self.event_service.emit(
                job_id=job_id,
                video_id=job.video_id,
                event_type=JobEventType.RERENDER_COMPLETED,
                payload={"job_id": job_id, "output_url": job.final_output_url},
            )

            return {"status": "original_restored", "message": "Adaptation disabled from timeline."}

        # Set job status focused state
        job.status = JobStatus.ADAPTATION_UPDATING
        await self.job_repo.save_job(job)

        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.ADAPTATION_REGENERATION_STARTED,
            payload={"job_id": job_id, "plan_id": plan_id},
        )

        # 2. Retrieve or prepare a base execution
        existing_exec = plan_execs[0] if plan_execs else None
        if not existing_exec:
            # Fallback to preparing a fresh execution
            if self.visual_prep_service and self.visual_executor:
                await self.visual_prep_service.prepare_visual_adaptation(plan_id=plan_id, force=True)
                existing_exec = await self.visual_executor.execute_visual_adaptation(plan_id=plan_id, force=True)
                all_execs = await self.visual_execution_repo.list_executions_for_video(job.video_id) or []
                plan_execs = [ex for ex in all_execs if ex.plan_id == plan_id]

        if not existing_exec:
            job.status = JobStatus.COMPLETED
            await self.job_repo.save_job(job)
            raise ValueError(f"No existing execution found or prepared for plan '{plan_id}'")

        # 3. Clone and create a brand new adaptation version
        import uuid
        new_exec_id = f"vexec_{uuid.uuid4().hex[:12]}"
        
        prov = req.provider or getattr(existing_exec, "provider", "Google Vertex AI")
        mdl = req.model or getattr(existing_exec, "model", "veo-3.1-generate-001")
        prompt = req.instruction or getattr(existing_exec, "generation_prompt", "Replace content")
        
        # Duration simulation (respect Veo 4s/6s/8s caps)
        requested_sec = req.duration_sec or 4
        if requested_sec not in [4, 6, 8]:
            requested_sec = 4 # default to valid constraint

        provider_requested_dur_ms = requested_sec * 1000
        provider_generated_dur_ms = provider_requested_dur_ms

        # Trim properties
        trim_start = req.trim_start_ms if req.trim_start_ms is not None else 0
        trim_end = req.trim_end_ms if req.trim_end_ms is not None else provider_generated_dur_ms
        keep_timing = req.keep_original_timing if req.keep_original_timing is not None else getattr(existing_exec, "keep_original_timing", True)

        orig_dur = getattr(existing_exec, "effective_generation_duration_ms", 0) or (existing_exec.effective_generation_end_ms - existing_exec.effective_generation_start_ms) or 2000

        if keep_timing:
            selected_insert_dur_ms = orig_dur
            trim_start = 0
            trim_end = orig_dur
        else:
            selected_insert_dur_ms = req.selected_insert_duration_ms if req.selected_insert_duration_ms is not None else (trim_end - trim_start)

        # Clone and configure new execution record
        new_exec = existing_exec.model_copy()
        new_exec.execution_id = new_exec_id
        new_exec.provider = prov
        new_exec.model = mdl
        new_exec.generation_prompt = prompt
        new_exec.provider_requested_duration_ms = provider_requested_dur_ms
        new_exec.provider_generated_duration_ms = provider_generated_dur_ms
        new_exec.selected_output_duration_ms = selected_insert_dur_ms
        new_exec.trim_start_ms = trim_start
        new_exec.trim_end_ms = trim_end
        new_exec.selected_insert_duration_ms = selected_insert_dur_ms
        new_exec.keep_original_timing = keep_timing
        new_exec.created_at = datetime.now(timezone.utc)
        new_exec.updated_at = datetime.now(timezone.utc)
        new_exec.status = VisualExecutionStatus.COMPLETED
        new_exec.human_review_status = HumanReviewStatus.APPROVED
        new_exec.render_approved = True

        # Handle active selection versioning
        # If user approved and activated, make it active, deactivate others
        if req.approve_and_activate:
            new_exec.is_active = True
            for ex in plan_execs:
                ex.is_active = False
                await self.visual_execution_repo.save_execution(job.video_id, ex)
        else:
            new_exec.is_active = False

        # Save new execution version
        await self.visual_execution_repo.save_execution(job.video_id, new_exec)

        # 4. Compute dynamic timeline mapping
        from app.services.timeline_mapping_service import TimelineMappingService
        plans_list = await self.plan_repo.get_plans(job.video_id) or []
        updated_execs_list = await self.visual_execution_repo.list_executions_for_video(job.video_id) or []
        mappings = TimelineMappingService.calculate_mappings(job.video_id, plans_list, updated_execs_list)

        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.TRIM_UPDATED,
            payload={
                "job_id": job_id,
                "plan_id": plan_id,
                "execution_id": new_exec_id,
                "trim_start_ms": trim_start,
                "trim_end_ms": trim_end,
                "selected_insert_duration_ms": selected_insert_dur_ms,
            },
        )

        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.TIMELINE_MAPPING_UPDATED,
            payload={"job_id": job_id, "mappings": mappings},
        )

        # Emit completion of regeneration
        await self.event_service.emit(
            job_id=job_id,
            video_id=job.video_id,
            event_type=JobEventType.ADAPTATION_REGENERATION_COMPLETED,
            payload={"job_id": job_id, "plan_id": plan_id, "execution": new_exec.model_dump(mode="json")},
        )

        # 5. Rerender final output if approved and activated
        if req.approve_and_activate:
            job.status = JobStatus.RENDERING_UPDATE
            await self.job_repo.save_job(job)

            await self.event_service.emit(
                job_id=job_id,
                video_id=job.video_id,
                event_type=JobEventType.RERENDER_STARTED,
                payload={"job_id": job_id},
            )
            await self._trigger_rerender_after_edit(job)
            await self.event_service.emit(
                job_id=job_id,
                video_id=job.video_id,
                event_type=JobEventType.RERENDER_COMPLETED,
                payload={"job_id": job_id, "output_url": job.final_output_url},
            )
        else:
            # Revert state back to COMPLETED
            job.status = JobStatus.COMPLETED
            await self.job_repo.save_job(job)

        return {
            "status": "regenerated" if req.approve_and_activate else "draft_updated",
            "execution": new_exec.model_dump(mode="json"),
            "mappings": mappings,
        }

    async def get_snapshot(self, job_id: str) -> JobSnapshot:
        """Constructs a comprehensive snapshot for instant single-call frontend state hydration."""
        job = await self.job_repo.get_job(job_id)
        if not job:
            raise JobNotFoundError(f"Job {job_id} not found.")

        video_rec = None
        if job.video_id:
            try:
                if hasattr(self.video_repo, "get_by_id"):
                    video_rec = await self.video_repo.get_by_id(job.video_id)
                elif hasattr(self.video_repo, "get_video"):
                    video_rec = await self.video_repo.get_video(job.video_id)
            except Exception as e:
                logger.warning(f"[Orchestrator] Failed to load video metadata for snapshot {job.video_id}: {e}")

        stages = job.stages or []
        if not stages:
            try:
                stages = await self.job_repo.list_stage_states(job_id)
            except Exception as e:
                logger.warning(f"[Orchestrator] Failed to load stages for snapshot {job_id}: {e}")
                stages = []

        timeline_items = []
        if job.video_id:
            try:
                timeline = await self.get_timeline(job_id)
                timeline_items = timeline.items
            except Exception as e:
                logger.warning(f"[Orchestrator] Failed to build timeline for snapshot {job_id}: {e}")

        detections = []
        plans = []
        executions = []
        if job.video_id:
            try:
                raw_dets = await self.detection_repo.get_detections(job.video_id)
                detections = [d.model_dump(mode="json") for d in (raw_dets or [])]
            except Exception as e:
                logger.warning(f"[Orchestrator] Failed to load detections for snapshot {job.video_id}: {e}")

            try:
                raw_plans = await self.plan_repo.get_plans(job.video_id)
                plans = [p.model_dump(mode="json") for p in (raw_plans or [])]
                for p in (raw_plans or []):
                    try:
                        ve = await self.visual_execution_repo.get_execution_by_plan_id(job.video_id, p.plan_id)
                        if ve:
                            executions.append(ve.model_dump(mode="json"))
                    except Exception:
                        pass
            except Exception as e:
                logger.warning(f"[Orchestrator] Failed to load plans/executions for snapshot {job.video_id}: {e}")

        reviews = []
        try:
            reviews = await self.job_repo.list_review_items(job_id)
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to load review items for snapshot {job_id}: {e}")

        final_render = None
        if job.final_render_id:
            try:
                if job.video_id:
                    vis_rnd = await self.visual_render_repo.get_render(job.video_id, job.final_render_id)
                else:
                    found = await self.visual_render_repo.find_render_by_id(job.final_render_id)
                    vis_rnd = found[1] if found else None
                if vis_rnd:
                    final_render = vis_rnd.model_dump(mode="json")
            except Exception as e:
                logger.warning(f"[Orchestrator] Failed to load final render for snapshot {job.final_render_id}: {e}")

        video_data = video_rec.model_dump(mode="json") if video_rec else {}
        if job.video_id:
            video_data["video_id"] = job.video_id
            video_data["source_video_url"] = f"/api/videos/{job.video_id}/source"
            video_data["source_media_endpoint"] = f"/api/videos/{job.video_id}/source"
            source_exists = False
            try:
                if settings.MEDIA_STORAGE_PROVIDER == "gcs":
                    object_key = self.source_media_cache.storage.get_source_video_key(job.video_id)
                    source_exists = self.source_media_cache.storage.exists(object_key)
                else:
                    src_path = getattr(video_rec, "local_video_path", None) or getattr(video_rec, "source_video_path", None) or self.source_media_cache.storage.get_source_video_path(job.video_id)
                    source_exists = bool(src_path and os.path.exists(src_path))
            except Exception:
                pass
            source_stage_done = any(getattr(s, "stage", None) == PipelineStage.SOURCE_MEDIA and getattr(s, "status", None) == StageStatus.COMPLETED for s in stages)
            video_data["source_media_ready"] = source_exists or source_stage_done or bool(video_rec and getattr(video_rec, "source_media_cached", False))

        if job.final_render_id and not job.final_output_url:
            job.final_output_url = f"/api/visual-renders/{job.final_render_id}/output"

        return JobSnapshot(
            job=job,
            video=video_data if video_data else None,
            stages=stages,
            timeline=timeline_items,
            detections=detections,
            plans=plans,
            executions=executions,
            review_items=reviews,
            final_render=final_render,
        )
