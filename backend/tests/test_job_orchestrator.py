import asyncio
import json
from datetime import datetime, timezone
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models.enums import (
    JobStatus,
    PipelineStage,
    StageStatus,
    JobEventType,
    TimelineItemType,
    TimelineItemStatus,
    ReviewActionType,
    ReviewItemStatus,
    ContentCategory,
    ContentSeverity,
    PolicyAction,
    AdaptationStrategy,
    AdaptationRisk,
    VisualExecutionStatus,
    HumanReviewStatus,
    AdaptationFreedom,
)
from app.models.job import (
    SafeCutJob,
    SafeCutJobConfig,
    JobStageState,
    JobSummary,
    SafeCutJobEvent,
    ManualDetectionCreateRequest,
    ManualDetectionUpdateRequest,
    ReviewItem,
    ReviewActionRequest,
    CreateJobRequest,
    RetryStageRequest,
    RegenerateAdaptationRequest,
)
from app.models.video import VideoRecord, VideoStatus, VideoSource
from app.models.transcript import Transcript, TranscriptSegment
from app.models.scene import Scene
from app.models.detection import ContentDetection
from app.models.narrative import NarrativeAnalysis
from app.models.adaptation import AdaptationPlan
from app.models.visual_execution import VisualAdaptationExecution, VisualValidationResult
from app.models.visual_render import VisualAdaptationRender, VisualRenderStatus

from app.repositories.memory.job_repository import (
    InMemoryJobRepository,
    InMemoryJobEventRepository,
)
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.memory.execution_repository import InMemoryAdaptationExecutionRepository
from app.repositories.memory.visual_execution_repository import InMemoryVisualAdaptationExecutionRepository
from app.repositories.memory.visual_spec_repository import InMemoryVisualGenerationSpecRepository
from app.repositories.memory.render_repository import InMemoryAdaptationRenderRepository
from app.repositories.memory.visual_render_repository import InMemoryVisualRenderRepository

from app.services.job_event_service import JobEventService
from app.services.safe_cut_job_orchestrator import SafeCutJobOrchestrator
from app.api.deps import (
    get_job_repository,
    get_job_event_repository,
    get_job_event_service,
    get_job_orchestrator,
    get_video_repository,
    get_transcript_repository,
    get_scene_repository,
    get_content_detection_repository,
    get_narrative_analysis_repository,
    get_adaptation_plan_repository,
    get_visual_adaptation_execution_repository,
    get_visual_render_repository,
)


@pytest.fixture
def test_repos():
    job_repo = InMemoryJobRepository()
    event_repo = InMemoryJobEventRepository()
    event_service = JobEventService(event_repo=event_repo)
    video_repo = InMemoryVideoRepository()
    transcript_repo = InMemoryTranscriptRepository()
    scene_repo = InMemorySceneRepository()
    detection_repo = InMemoryContentDetectionRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    plan_repo = InMemoryAdaptationPlanRepository()
    audio_exec_repo = InMemoryAdaptationExecutionRepository()
    visual_exec_repo = InMemoryVisualAdaptationExecutionRepository()
    visual_spec_repo = InMemoryVisualGenerationSpecRepository()
    render_repo = InMemoryAdaptationRenderRepository()
    visual_render_repo = InMemoryVisualRenderRepository()

    return {
        "job_repo": job_repo,
        "event_repo": event_repo,
        "event_service": event_service,
        "video_repo": video_repo,
        "transcript_repo": transcript_repo,
        "scene_repo": scene_repo,
        "detection_repo": detection_repo,
        "narrative_repo": narrative_repo,
        "plan_repo": plan_repo,
        "audio_exec_repo": audio_exec_repo,
        "visual_exec_repo": visual_exec_repo,
        "visual_spec_repo": visual_spec_repo,
        "render_repo": render_repo,
        "visual_render_repo": visual_render_repo,
    }


@pytest.fixture
def mock_services(test_repos):
    video_intake_service = MagicMock()
    video_intake_service.import_video = AsyncMock(return_value=VideoRecord(
        video_id="vid_test_123",
        external_id="123",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=123",
        title="Test Video",
        duration_ms=30000,
        status=VideoStatus.IMPORTED,
    ))

    source_media_cache = MagicMock()
    source_media_cache.ensure_source_video = AsyncMock(return_value="/tmp/test.mp4")

    video_intake_agent = MagicMock()
    video_intake_agent.run = AsyncMock(return_value=Transcript(
        video_id="vid_test_123",
        segments=[
            TranscriptSegment(
                segment_id="seg_1",
                start_ms=1000,
                end_ms=5000,
                text="Hello world",
                words=[],
            )
        ],
        status="transcribed",
        language="en",
        method="speech_to_text",
    ))

    scene_agent = MagicMock()
    scene_agent.run = AsyncMock(return_value=[
        Scene(
            scene_id="scene_001",
            video_id="vid_test_123",
            start_ms=0,
            end_ms=15000,
            summary="Scene 1 characters talking",
            visual_description="Two people standing in a room",
            narrative_purpose="Introduction",
            dialogue_segment_ids=["seg_1"],
        ),
        Scene(
            scene_id="scene_002",
            video_id="vid_test_123",
            start_ms=15000,
            end_ms=30000,
            summary="Scene 2 romantic approach",
            visual_description="Two people moving closer",
            narrative_purpose="Climax",
            dialogue_segment_ids=[],
        ),
    ])

    indexing_service = MagicMock()
    indexing_service.index_video = AsyncMock()

    detection_service = MagicMock()
    detection_service.detect_content = AsyncMock()

    narrative_service = MagicMock()
    narrative_service.analyze_narrative = AsyncMock()

    planning_service = MagicMock()
    planning_service.plan_adaptations = AsyncMock()

    audio_executor = MagicMock()
    audio_executor.execute_plan = AsyncMock()
    audio_executor.render_full_audio = AsyncMock(return_value=MagicMock(render_id="arender_123"))

    visual_prep_service = MagicMock()
    visual_spec = MagicMock()
    visual_spec.spec_id = "vspec_123"
    visual_prep_service.prepare_visual_adaptation = AsyncMock(return_value=visual_spec)
    visual_prep_service.prepare_spec = AsyncMock(return_value=visual_spec)

    visual_executor = MagicMock()
    mock_vis_exec = VisualAdaptationExecution(
        execution_id="vexec_123",
        spec_id="vspec_123",
        plan_id="plan_123",
        video_id="vid_test_123",
        status=VisualExecutionStatus.COMPLETED,
        provider="vertex_ai_veo",
        model="veo-3.1-generate-preview",
        refined_start_ms=28000,
        refined_end_ms=30000,
        effective_generation_start_ms=28000,
        effective_generation_end_ms=30000,
        effective_generation_duration_ms=2000,
        generated_video_path="/tmp/gen.mp4",
        preview_url="http://localhost:8000/media/gen.mp4",
        validation_result=VisualValidationResult(
            media_pass=True,
            audience_pass=True,
            replacement_action_pass=True,
            overall_pass=True,
        ),
    )
    visual_executor.execute_visual_adaptation = AsyncMock(return_value=mock_vis_exec)
    visual_executor.execute_adaptation = AsyncMock(return_value=mock_vis_exec)

    visual_render_service = MagicMock()
    mock_render = VisualAdaptationRender(
        render_id="vrender_123",
        visual_execution_id="vexec_123",
        plan_id="plan_123",
        video_id="vid_test_123",
        status=VisualRenderStatus.COMPLETED,
        output_path="/tmp/full_render.mp4",
        output_url="http://localhost:8000/api/visual-renders/vrender_123/output",
        replacement_start_ms=28000,
        replacement_end_ms=30000,
        original_duration_ms=30000,
        final_duration_ms=30000,
    )
    visual_render_service.render_full_visual_adaptation = AsyncMock(return_value=mock_render)
    visual_render_service.render_full_video = AsyncMock(return_value=mock_render)

    video_understanding_agent = MagicMock()
    from app.agents.interfaces import AgentExecutionResult
    video_understanding_agent.run = AsyncMock(return_value=AgentExecutionResult(
        agent_name="SafeCutVideoUnderstandingAgent",
        success=True,
        summary="Analysis completed",
        data={"detections_count": 1, "scenes_requiring_action": 1}
    ))

    return {
        "video_intake_service": video_intake_service,
        "source_media_cache": source_media_cache,
        "video_understanding_agent": video_understanding_agent,
        "video_intake_agent": video_intake_agent,
        "scene_agent": scene_agent,
        "indexing_service": indexing_service,
        "detection_service": detection_service,
        "narrative_service": narrative_service,
        "planning_service": planning_service,
        "audio_executor": audio_executor,
        "visual_prep_service": visual_prep_service,
        "visual_executor": visual_executor,
        "visual_render_service": visual_render_service,
    }


@pytest.fixture
def orchestrator(test_repos, mock_services):
    return SafeCutJobOrchestrator(
        job_repo=test_repos["job_repo"],
        event_service=test_repos["event_service"],
        video_repo=test_repos["video_repo"],
        transcript_repo=test_repos["transcript_repo"],
        scene_repo=test_repos["scene_repo"],
        detection_repo=test_repos["detection_repo"],
        narrative_repo=test_repos["narrative_repo"],
        plan_repo=test_repos["plan_repo"],
        audio_execution_repo=test_repos["audio_exec_repo"],
        visual_execution_repo=test_repos["visual_exec_repo"],
        visual_spec_repo=test_repos["visual_spec_repo"],
        render_repo=test_repos["render_repo"],
        visual_render_repo=test_repos["visual_render_repo"],
        video_intake_service=mock_services["video_intake_service"],
        source_media_cache=mock_services["source_media_cache"],
        video_understanding_agent=mock_services["video_understanding_agent"],
        video_intake_agent=mock_services["video_intake_agent"],
        scene_agent=mock_services["scene_agent"],
        indexing_service=mock_services["indexing_service"],
        detection_service=mock_services["detection_service"],
        narrative_service=mock_services["narrative_service"],
        planning_service=mock_services["planning_service"],
        audio_executor=mock_services["audio_executor"],
        visual_prep_service=mock_services["visual_prep_service"],
        visual_executor=mock_services["visual_executor"],
        visual_render_service=mock_services["visual_render_service"],
    )


@pytest.mark.asyncio
async def test_create_and_run_existing_video_job(test_repos, orchestrator):
    # Setup test video and artifacts
    video_id = "vid_test_123"
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="123",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=123",
        title="Test Video",
        duration_ms=30000,
        status=VideoStatus.IMPORTED,
    ))
    await test_repos["transcript_repo"].save(Transcript(
        video_id=video_id,
        segments=[TranscriptSegment(segment_id="s1", start_ms=0, end_ms=1000, text="hi", words=[])],
        status="transcribed",
        language="en",
        method="speech_to_text",
    ))
    await test_repos["detection_repo"].save_detections(video_id, [
        ContentDetection(
            detection_id="det_1",
            video_id=video_id,
            scene_id="scene_002",
            category=ContentCategory.INTIMACY,
            subtype="kissing",
            start_ms=28000,
            end_ms=30000,
            severity=ContentSeverity.MEDIUM,
            policy_action=PolicyAction.ADAPT,
            description="Kissing scene",
            reason="Not suitable for family audience",
            confidence=0.95,
            requires_action=True,
            audience_profile_id="FAMILY",
        )
    ])
    await test_repos["plan_repo"].save_plans(video_id, [
        AdaptationPlan(
            plan_id="plan_1",
            video_id=video_id,
            scene_id="scene_002",
            detection_id="det_1",
            category=ContentCategory.INTIMACY,
            strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
            original_start_ms=28000,
            original_end_ms=30000,
            original_duration_ms=2000,
            original_content="Kissing",
            replacement_description="Transition into a warm hug",
            audience_profile_id="FAMILY",
        )
    ])

    req = CreateJobRequest(
        video_id=video_id,
        audience_profile_id="FAMILY",
        visual_provider="vertex_ai_veo",
        visual_model="veo-3.1-generate-preview",
    )
    job = await orchestrator.create_job(req)
    assert job.job_id.startswith("job_")
    assert job.status == JobStatus.QUEUED
    assert job.configuration.visual_provider == "vertex_ai_veo"
    assert job.configuration.visual_model == "veo-3.1-generate-preview"

    # Allow async execution task to finish
    await asyncio.sleep(0.3)

    updated_job = await orchestrator.get_job(job.job_id)
    assert updated_job.status == JobStatus.COMPLETED
    assert updated_job.progress_percent == 100
    assert updated_job.final_render_id == "vrender_123"
    assert updated_job.final_output_url == "/api/visual-renders/vrender_123/output"

    # Check durable events
    history = await test_repos["event_service"].get_history(job.job_id)
    assert len(history) > 5
    event_types = [e.type for e in history]
    assert JobEventType.JOB_CREATED in event_types
    assert JobEventType.JOB_STARTED in event_types
    assert JobEventType.STAGE_STARTED in event_types
    assert JobEventType.DETECTION_CREATED in event_types
    assert JobEventType.ADAPTATION_PLAN_CREATED in event_types
    assert JobEventType.VALIDATION_COMPLETED in event_types
    assert JobEventType.RENDER_COMPLETED in event_types
    assert JobEventType.JOB_COMPLETED in event_types


@pytest.mark.asyncio
async def test_url_created_job(test_repos, orchestrator):
    req = CreateJobRequest(
        source_url="https://youtube.com/watch?v=123",
        audience_profile_id="FAMILY",
    )
    job = await orchestrator.create_job(req)
    assert job.job_id.startswith("job_")

    await asyncio.sleep(0.3)

    updated_job = await orchestrator.get_job(job.job_id)
    assert updated_job.video_id == "vid_test_123"
    assert updated_job.status == JobStatus.COMPLETED


@pytest.mark.asyncio
async def test_sse_event_streaming_and_reconnect(test_repos):
    event_service = test_repos["event_service"]
    job_id = "job_test_sse"

    # Emit 2 initial events
    await event_service.emit(job_id=job_id, event_type=JobEventType.JOB_CREATED, payload={"test": 1})
    await event_service.emit(job_id=job_id, event_type=JobEventType.JOB_STARTED, payload={"test": 2})

    # Test replaying with Last-Event-ID = 1
    gen = event_service.event_generator(job_id=job_id, last_event_id="1")
    first_replayed = await gen.__anext__()
    assert "event: JOB_STARTED" in first_replayed
    assert "id: 2" in first_replayed

    # Test streaming live event while connected
    async def push_live_event():
        await asyncio.sleep(0.05)
        await event_service.emit(job_id=job_id, event_type=JobEventType.STAGE_STARTED, payload={"stage": "IMPORT"})

    asyncio.create_task(push_live_event())
    live_chunk = await gen.__anext__()
    assert "event: STAGE_STARTED" in live_chunk
    assert "id: 3" in live_chunk


@pytest.mark.asyncio
async def test_timeline_annotations_and_manual_detection(test_repos, orchestrator):
    video_id = "vid_timeline_test"
    job_id = "job_timeline_test"

    job = SafeCutJob(
        job_id=job_id,
        video_id=video_id,
        audience_profile_id="FAMILY",
        status=JobStatus.RUNNING,
    )
    await test_repos["job_repo"].save_job(job)
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="123",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=123",
        title="Test Video",
        duration_ms=45000,
        status=VideoStatus.IMPORTED,
    ))
    await test_repos["detection_repo"].save_detections(video_id, [
        ContentDetection(
            detection_id="det_auto_1",
            video_id=video_id,
            scene_id="s1",
            category=ContentCategory.LANGUAGE,
            subtype="profanity",
            start_ms=5000,
            end_ms=5500,
            severity=ContentSeverity.HIGH,
            policy_action=PolicyAction.ADAPT,
            description="Profanity detected",
            reason="Not allowed for family",
            confidence=0.99,
            audience_profile_id="FAMILY",
        )
    ])

    # 1. Create manual detection
    man = await orchestrator.create_manual_detection(
        job_id=job_id,
        req=ManualDetectionCreateRequest(
            start_ms=12000,
            end_ms=14000,
            category="violence",
            instruction="Mute punch sound effect",
            severity="high",
        )
    )
    assert man.detection_id.startswith("man_")
    assert man.source == "MANUAL"

    # 2. Fetch timeline
    timeline = await orchestrator.get_timeline(job_id)
    assert len(timeline.items) == 2
    assert timeline.items[0].id == "det_auto_1"
    assert timeline.items[0].type == TimelineItemType.DETECTION
    assert timeline.items[1].id == man.detection_id
    assert timeline.items[1].type == TimelineItemType.MANUAL
    assert timeline.items[1].start_seconds == 12.0
    assert timeline.items[1].end_seconds == 14.0

    # 3. Update manual detection
    updated_man = await orchestrator.update_manual_detection(
        job_id=job_id,
        detection_id=man.detection_id,
        req=ManualDetectionUpdateRequest(start_ms=12500, instruction="Trim frame range"),
    )
    assert updated_man.start_ms == 12500
    assert updated_man.instruction == "Trim frame range"

    # 4. Delete manual detection
    del_res = await orchestrator.delete_manual_detection(job_id, man.detection_id)
    assert del_res is True

    timeline_after = await orchestrator.get_timeline(job_id)
    assert len(timeline_after.items) == 1


@pytest.mark.asyncio
async def test_human_review_pause_and_approval_workflow(test_repos, mock_services):
    # Set visual executor to return HUMAN_REVIEW status
    mock_review_exec = VisualAdaptationExecution(
        execution_id="vexec_rev_1",
        spec_id="vspec_1",
        plan_id="plan_rev_1",
        video_id="vid_test_rev",
        status=VisualExecutionStatus.HUMAN_REVIEW,
        provider="vertex_ai_veo",
        model="veo-3.1-generate-preview",
        refined_start_ms=28000,
        refined_end_ms=30000,
        effective_generation_start_ms=28000,
        effective_generation_end_ms=30000,
        effective_generation_duration_ms=2000,
        generated_video_path="/tmp/rev.mp4",
        preview_url="http://localhost:8000/media/rev.mp4",
        validation_result=VisualValidationResult(
            media_pass=True,
            audience_pass=False,
            replacement_action_pass=False,
            overall_pass=False,
            issues=["Embrace action not fully verified"],
        ),
    )
    mock_services["visual_executor"].execute_visual_adaptation = AsyncMock(return_value=mock_review_exec)
    mock_services["visual_executor"].execute_adaptation = AsyncMock(return_value=mock_review_exec)

    orchestrator = SafeCutJobOrchestrator(
        job_repo=test_repos["job_repo"],
        event_service=test_repos["event_service"],
        video_repo=test_repos["video_repo"],
        transcript_repo=test_repos["transcript_repo"],
        scene_repo=test_repos["scene_repo"],
        detection_repo=test_repos["detection_repo"],
        narrative_repo=test_repos["narrative_repo"],
        plan_repo=test_repos["plan_repo"],
        audio_execution_repo=test_repos["audio_exec_repo"],
        visual_execution_repo=test_repos["visual_exec_repo"],
        visual_spec_repo=test_repos["visual_spec_repo"],
        render_repo=test_repos["render_repo"],
        visual_render_repo=test_repos["visual_render_repo"],
        video_intake_service=mock_services["video_intake_service"],
        source_media_cache=mock_services["source_media_cache"],
        video_understanding_agent=mock_services["video_understanding_agent"],
        video_intake_agent=mock_services["video_intake_agent"],
        scene_agent=mock_services["scene_agent"],
        indexing_service=mock_services["indexing_service"],
        detection_service=mock_services["detection_service"],
        narrative_service=mock_services["narrative_service"],
        planning_service=mock_services["planning_service"],
        audio_executor=mock_services["audio_executor"],
        visual_prep_service=mock_services["visual_prep_service"],
        visual_executor=mock_services["visual_executor"],
        visual_render_service=mock_services["visual_render_service"],
    )

    video_id = "vid_test_rev"
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="123",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=123",
        title="Test",
        duration_ms=30000,
        status=VideoStatus.IMPORTED,
    ))
    await test_repos["detection_repo"].save_detections(video_id, [
        ContentDetection(
            detection_id="det_rev_1",
            video_id=video_id,
            scene_id="scene_002",
            audience_profile_id="FAMILY",
            category=ContentCategory.INTIMACY,
            subtype="kiss",
            start_ms=28000,
            end_ms=30000,
            severity=ContentSeverity.MEDIUM,
            policy_action=PolicyAction.ADAPT,
            confidence=0.95,
            reason="Intense romantic kiss",
            description="Intense romantic kiss",
            requires_action=True,
        )
    ])
    await test_repos["plan_repo"].save_plans(video_id, [
        AdaptationPlan(
            plan_id="plan_rev_1",
            video_id=video_id,
            scene_id="scene_002",
            detection_id="det_rev_1",
            category=ContentCategory.INTIMACY,
            strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
            original_start_ms=28000,
            original_end_ms=30000,
            original_duration_ms=2000,
            original_content="Kissing",
            replacement_description="Warm hug",
            audience_profile_id="FAMILY",
        )
    ])

    job = await orchestrator.create_job(CreateJobRequest(video_id=video_id))
    await asyncio.sleep(0.3)

    # Job should be paused in WAITING_FOR_REVIEW
    paused_job = await orchestrator.get_job(job.job_id)
    assert paused_job.status == JobStatus.WAITING_FOR_REVIEW
    assert paused_job.review_items_count == 1

    review_items = await orchestrator.list_review_items(job.job_id)
    assert len(review_items) == 1
    rev_id = review_items[0].review_id
    assert review_items[0].status == ReviewItemStatus.PENDING

    # User approves review item
    resolved = await orchestrator.resolve_review_item(
        job_id=job.job_id,
        review_id=rev_id,
        req=ReviewActionRequest(action=ReviewActionType.APPROVE, note="Movement acceptable for context"),
    )
    assert resolved.status == ReviewItemStatus.APPROVED

    # Job resumes and renders final output
    await asyncio.sleep(0.3)
    completed_job = await orchestrator.get_job(job.job_id)
    assert completed_job.status == JobStatus.COMPLETED
    assert completed_job.final_render_id == "vrender_123"


@pytest.mark.asyncio
async def test_job_retry_and_cancel(test_repos, orchestrator):
    video_id = "vid_retry_test"
    job = SafeCutJob(
        job_id="job_retry_1",
        video_id=video_id,
        status=JobStatus.FAILED,
        error="Temporary indexing error",
    )
    await test_repos["job_repo"].save_job(job)

    # 1. Retry stage
    retried_job = await orchestrator.retry_job_stage(
        job_id="job_retry_1",
        req=RetryStageRequest(stage=PipelineStage.SCENE_ANALYSIS),
    )
    assert retried_job.job_id == "job_retry_1"

    # 2. Cancel job
    cancelled_job = await orchestrator.cancel_job(job_id="job_retry_1")
    assert cancelled_job.status == JobStatus.CANCELLED


@pytest.mark.asyncio
async def test_snapshot_restore(test_repos, orchestrator):
    video_id = "vid_snap_test"
    job_id = "job_snap_test"

    job = SafeCutJob(
        job_id=job_id,
        video_id=video_id,
        status=JobStatus.COMPLETED,
        progress_percent=100,
        final_render_id="vrender_snap",
    )
    await test_repos["job_repo"].save_job(job)
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="123",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=123",
        title="Snapshot Test",
        duration_ms=25000,
        status=VideoStatus.COMPLETED,
    ))
    await test_repos["visual_render_repo"].save_render(video_id, VisualAdaptationRender(
        render_id="vrender_snap",
        visual_execution_id="vexec_1",
        plan_id="plan_1",
        video_id=video_id,
        status=VisualRenderStatus.COMPLETED,
        output_path="/tmp/snap.mp4",
        output_url="http://localhost:8000/api/visual-renders/vrender_snap/output",
        replacement_start_ms=1000,
        replacement_end_ms=2000,
        original_duration_ms=25000,
        final_duration_ms=25000,
    ))

    snapshot = await orchestrator.get_snapshot(job_id)
    assert snapshot.job.job_id == job_id
    assert snapshot.video["title"] == "Snapshot Test"
    assert snapshot.final_render["render_id"] == "vrender_snap"


@pytest.mark.asyncio
async def test_api_endpoints_integration(test_repos, orchestrator):
    # Override FastAPI dependency providers
    app.dependency_overrides[get_job_repository] = lambda: test_repos["job_repo"]
    app.dependency_overrides[get_job_event_repository] = lambda: test_repos["event_repo"]
    app.dependency_overrides[get_job_event_service] = lambda: test_repos["event_service"]
    app.dependency_overrides[get_job_orchestrator] = lambda: orchestrator
    app.dependency_overrides[get_video_repository] = lambda: test_repos["video_repo"]
    app.dependency_overrides[get_transcript_repository] = lambda: test_repos["transcript_repo"]
    app.dependency_overrides[get_scene_repository] = lambda: test_repos["scene_repo"]
    app.dependency_overrides[get_content_detection_repository] = lambda: test_repos["detection_repo"]
    app.dependency_overrides[get_narrative_analysis_repository] = lambda: test_repos["narrative_repo"]
    app.dependency_overrides[get_adaptation_plan_repository] = lambda: test_repos["plan_repo"]
    app.dependency_overrides[get_visual_adaptation_execution_repository] = lambda: test_repos["visual_exec_repo"]
    app.dependency_overrides[get_visual_render_repository] = lambda: test_repos["visual_render_repo"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Create Job via API
        resp = await client.post("/api/jobs", json={
            "video_id": "vid_test_123",
            "audience_profile_id": "FAMILY",
            "auto_execute_low_risk": True,
            "visual_provider": "vertex_ai_veo",
            "visual_model": "veo-3.1-generate-preview",
        })
        assert resp.status_code == 202
        data = resp.json()
        job_id = data["job_id"]
        assert data["events_url"] == f"/api/jobs/{job_id}/events"

        # 2. Get Job State
        get_res = await client.get(f"/api/jobs/{job_id}")
        assert get_res.status_code == 200
        assert get_res.json()["job_id"] == job_id

        # 3. Create Manual Detection
        man_res = await client.post(f"/api/jobs/{job_id}/manual-detections", json={
            "start_ms": 1000,
            "end_ms": 2000,
            "category": "language",
            "instruction": "Mute swear word",
        })
        assert man_res.status_code == 201
        det_id = man_res.json()["detection_id"]

        # 4. Get Timeline
        tl_res = await client.get(f"/api/jobs/{job_id}/timeline")
        assert tl_res.status_code == 200
        assert len(tl_res.json()["items"]) >= 1

        # 5. Get Snapshot
        snap_res = await client.get(f"/api/jobs/{job_id}/snapshot")
        assert snap_res.status_code == 200
        assert snap_res.json()["job"]["job_id"] == job_id

        # 6. Delete Manual Detection
        del_res = await client.delete(f"/api/jobs/{job_id}/manual-detections/{det_id}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_narrative_analysis_event_emission_and_schema_compatibility(test_repos, orchestrator):
    """Regression test: verifies orchestrator correctly emits NARRATIVE_ANALYSIS_CREATED event using emotional_intent."""
    video_id = "vid_narrative_test"
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="yt_nar_1",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=nar_1",
        title="Narrative Test Video",
        duration_ms=30000,
        status=VideoStatus.IMPORTED,
    ))
    await test_repos["transcript_repo"].save(Transcript(
        video_id=video_id,
        segments=[TranscriptSegment(segment_id="s1", start_ms=0, end_ms=1000, text="hi", words=[])],
        status="transcribed",
        language="en",
        method="speech_to_text",
    ))
    await test_repos["detection_repo"].save_detections(video_id, [
        ContentDetection(
            detection_id="det_nar_1",
            video_id=video_id,
            scene_id="scene_001",
            category=ContentCategory.INTIMACY,
            subtype="kissing",
            start_ms=10000,
            end_ms=12000,
            severity=ContentSeverity.MEDIUM,
            policy_action=PolicyAction.ADAPT,
            description="Characters approach a romantic kiss",
            reason="Audience profile requires adaptation",
            confidence=0.92,
            requires_action=True,
            audience_profile_id="FAMILY",
        )
    ])
    # Persist NarrativeAnalysis with actual schema fields
    narrative_analysis = NarrativeAnalysis(
        analysis_id="nar_test_abc123",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_nar_1",
        original_event="Characters embrace and kiss after resolving argument",
        narrative_purpose="Demonstrate reconciliation and confirmed commitment",
        emotional_intent="Warm relief and romantic reconciliation",
        character_relationship_state_before=["In unresolved dispute"],
        character_relationship_state_after=["Reconciled and mutually committed"],
        plot_information_preserved=["Dispute resolved", "Characters remain together"],
        required_story_state_after_scene=["Characters are on speaking terms"],
        continuity_requirements=["Setting remains garden terrace"],
        adaptation_freedom=AdaptationFreedom.MEDIUM,
        confidence=0.95,
    )
    await test_repos["narrative_repo"].save_analyses(video_id, [narrative_analysis])

    # Persist adaptation plan so pipeline proceeds into ADAPTATION_PLANNING
    await test_repos["plan_repo"].save_plans(video_id, [
        AdaptationPlan(
            plan_id="plan_nar_1",
            video_id=video_id,
            scene_id="scene_001",
            detection_id="det_nar_1",
            category=ContentCategory.INTIMACY,
            strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
            original_start_ms=10000,
            original_end_ms=12000,
            original_duration_ms=2000,
            original_content="Characters kiss",
            replacement_description="Characters share a warm embrace",
            audience_profile_id="FAMILY",
        )
    ])

    req = CreateJobRequest(
        video_id=video_id,
        audience_profile_id="FAMILY",
        visual_provider="vertex_ai_veo",
        visual_model="veo-3.1-generate-preview",
    )
    job = await orchestrator.create_job(req)
    assert job.job_id.startswith("job_")

    # Wait for async orchestrator task
    await asyncio.sleep(0.3)

    # Verify job ran past NARRATIVE_ANALYSIS without AttributeError and completed
    updated_job = await orchestrator.get_job(job.job_id)
    assert updated_job.status == JobStatus.COMPLETED
    assert updated_job.error is None

    # Inspect the emitted event payload containing narrative and story context
    events = await test_repos["event_service"].get_history(job.job_id)
    det_events = [e for e in events if e.type in (JobEventType.DETECTION_FOUND, JobEventType.DETECTION_CREATED)]
    assert len(det_events) >= 1
    det_event = det_events[0]
    payload = det_event.payload

    assert payload["detection_id"] == "det_nar_1"
    assert "narrative_function" in payload
    assert "emotional_intent" in payload


@pytest.mark.asyncio
async def test_stage_progress_and_canonical_event_emission_flow(test_repos, orchestrator):
    """
    Verifies that SafeCutJobOrchestrator and JobEventService:
    1. Emit STAGE_STARTED, STAGE_PROGRESS, and STAGE_COMPLETED for pipeline stages.
    2. Persist events with strictly monotonic sequence numbers.
    3. Include both overall_progress_percent and job_progress_percent in payloads.
    4. Emit canonical domain events: DETECTION_DISCOVERED, PLAN_GENERATED, TIMELINE_UPDATED, RENDER_COMPLETED, JOB_COMPLETED.
    """
    video_id = "vid_flow_test"
    job_id = "job_flow_test"

    # Pre-seed video record
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="flow_ext_1",
        source=VideoSource.YOUTUBE,
        thumbnail_url="http://thumb.jpg",
        source_url="https://youtube.com/watch?v=flow1",
        title="Flow Test Video",
        duration_ms=5000,
        status=VideoStatus.IMPORTED,
    ))

    # Pre-seed transcript
    await test_repos["transcript_repo"].save(Transcript(
        transcript_id=f"tr_{video_id}",
        video_id=video_id,
        language="en",
        status="transcribed",
        method="speech_to_text",
        segments=[
            TranscriptSegment(
                segment_id="seg_0",
                start_ms=0,
                end_ms=4000,
                text="Hello world test",
                confidence=0.98,
                words=[
                    {"text": "Hello", "start_ms": 0, "end_ms": 1000, "confidence": 0.98},
                    {"text": "world", "start_ms": 1000, "end_ms": 2000, "confidence": 0.98},
                ]
            )
        ]
    ))

    # Pre-seed scenes
    await test_repos["scene_repo"].save_scenes(video_id, [
        Scene(
            scene_id=f"scn_{video_id}_1",
            video_id=video_id,
            start_ms=0,
            end_ms=5000,
            summary="A peaceful dialogue scene",
            visual_description="Two people standing in a room",
            narrative_purpose="Introduction",
            dialogue_segment_ids=["seg_0"],
        )
    ])

    # Pre-seed detections
    await test_repos["detection_repo"].save_detections(video_id, [
        ContentDetection(
            detection_id="det_flow_1",
            video_id=video_id,
            scene_id=f"scn_{video_id}_1",
            category=ContentCategory.INTIMACY,
            subtype="kiss",
            start_ms=1000,
            end_ms=3000,
            severity=ContentSeverity.LOW,
            confidence=0.90,
            policy_action=PolicyAction.ADAPT,
            description="Intense romantic moment",
            reason="Audience policy violation",
            audience_profile_id="FAMILY",
        )
    ])

    # Pre-seed plans
    await test_repos["plan_repo"].save_plans(video_id, [
        AdaptationPlan(
            plan_id="plan_flow_1",
            video_id=video_id,
            scene_id=f"scn_{video_id}_1",
            detection_id="det_flow_1",
            category=ContentCategory.INTIMACY,
            strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
            original_start_ms=1000,
            original_end_ms=3000,
            original_duration_ms=2000,
            original_content="I love you deeply",
            replacement_dialogue="I care about you as a friend",
            audience_profile_id="FAMILY",
        )
    ])

    req = CreateJobRequest(
        video_id=video_id,
        audience_profile_id="FAMILY",
    )
    created_job = await orchestrator.create_job(req)
    assert created_job.job_id.startswith("job_")

    # Allow background execution
    await asyncio.sleep(0.3)

    # Verify final completed job
    finished_job = await orchestrator.get_job(created_job.job_id)
    assert finished_job.status == JobStatus.COMPLETED
    assert finished_job.progress_percent == 100
    assert finished_job.final_render_id is not None

    # Fetch all events from event repository
    events = await test_repos["event_service"].get_history(created_job.job_id)
    assert len(events) >= 10

    # Verify strict monotonic sequence numbers: 1, 2, 3, ...
    sequences = [e.sequence for e in events]
    assert sequences == list(range(1, len(events) + 1))

    # Verify canonical event types emitted
    event_types = [e.type for e in events]
    assert JobEventType.JOB_CREATED in event_types
    assert JobEventType.JOB_STARTED in event_types
    assert JobEventType.STAGE_STARTED in event_types
    assert JobEventType.STAGE_COMPLETED in event_types
    assert (JobEventType.DETECTION_FOUND in event_types or JobEventType.DETECTION_CREATED in event_types or JobEventType.DETECTION_DISCOVERED in event_types)
    assert JobEventType.PLAN_GENERATED in event_types
    assert JobEventType.TIMELINE_UPDATED in event_types
    assert JobEventType.RENDER_STARTED in event_types
    assert JobEventType.RENDER_COMPLETED in event_types
    assert JobEventType.JOB_COMPLETED in event_types

    # Verify progress payload keys exist
    stage_events = [e for e in events if e.type in (JobEventType.STAGE_STARTED, JobEventType.STAGE_PROGRESS, JobEventType.STAGE_COMPLETED)]
    for se in stage_events:
        assert "overall_progress_percent" in se.payload
        assert "job_progress_percent" in se.payload
        assert isinstance(se.payload["overall_progress_percent"], int)
        assert 0 <= se.payload["overall_progress_percent"] <= 100


@pytest.mark.asyncio
async def test_immediate_job_progress_and_existing_video_skip(orchestrator, test_repos):
    """Verifies that creating a job with an existing video_id immediately starts,
    marks IMPORT completed without stalling, updates last_progress_at, and progresses."""
    video_id = "vid_immediate_test"
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="immediate",
        thumbnail_url="https://img.youtube.com/vi/immediate/hqdefault.jpg",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=immediate",
        duration_ms=30000,
        title="Immediate Test",
        status=VideoStatus.IMPORTED,
    ))

    req = CreateJobRequest(
        video_id=video_id,
        audience_profile_id="FAMILY",
    )
    job = await orchestrator.create_job(req)
    assert job.status == JobStatus.QUEUED
    assert job.last_progress_at is not None

    # Wait for orchestrator task to run
    await asyncio.sleep(0.3)

    finished_job = await orchestrator.get_job(job.job_id)
    assert finished_job is not None
    assert finished_job.status in (JobStatus.RUNNING, JobStatus.COMPLETED)
    assert finished_job.last_progress_at is not None

    events = await test_repos["event_service"].get_history(job.job_id)
    event_types = [e.type for e in events]
    
    # Assert critical first events exist in order
    assert event_types[0] == JobEventType.JOB_CREATED
    assert event_types[1] == JobEventType.JOB_STARTED
    assert event_types[2] == JobEventType.STAGE_STARTED

    # Verify IMPORT stage was completed with "Using existing video"
    import_stage = next(s for s in finished_job.stages if s.stage == PipelineStage.IMPORT)
    assert import_stage.status == StageStatus.COMPLETED
    assert "Using existing video" in import_stage.message


@pytest.mark.asyncio
async def test_visual_adaptation_calls_real_methods(test_repos, orchestrator, mock_services):
    """Verifies orchestrator executes visual adaptations using prepare_visual_adaptation and execute_visual_adaptation without AttributeError."""
    video_id = "vid_vis_real"
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="vis_real",
        thumbnail_url="http://thumb.jpg",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=vis_real",
        duration_ms=30000,
        title="Visual Adaptation Test",
        status=VideoStatus.IMPORTED,
    ))

    plan = AdaptationPlan(
        plan_id="plan_vis_001",
        video_id=video_id,
        scene_id="scene_002",
        detection_id="det_002",
        category=ContentCategory.INTIMACY,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=28000,
        original_end_ms=30000,
        original_duration_ms=2000,
        original_content="Kissing",
        replacement_description="Replace action with friendly gesture",
        audience_profile_id="FAMILY",
    )
    await test_repos["plan_repo"].save_plans(video_id, [plan])

    job = SafeCutJob(
        job_id="job_vis_001",
        video_id=video_id,
        status=JobStatus.RUNNING,
        current_stage=PipelineStage.ADAPTATION_EXECUTION,
        configuration=SafeCutJobConfig(pause_before_generation=False),
        stages=orchestrator._init_stages(),
    )
    await test_repos["job_repo"].save_job(job)

    # Run adaptation execution
    await orchestrator._execute_adaptations(job, [plan])

    # Assert real methods were called
    mock_services["visual_prep_service"].prepare_visual_adaptation.assert_called_once_with(plan_id="plan_vis_001")
    mock_services["visual_executor"].execute_visual_adaptation.assert_called_once_with(plan_id="plan_vis_001")


@pytest.mark.asyncio
async def test_job_snapshot_lifecycle_and_error_handling(test_repos, orchestrator):
    """Verifies that get_snapshot succeeds at all lifecycle stages and only returns 404 when job does not exist."""
    # 1. Non-existent job raises JobNotFoundError
    with pytest.raises(Exception):
        await orchestrator.get_snapshot("job_non_existent")

    # 2. Created/Queued job with no video_id yet
    job_queued = SafeCutJob(
        job_id="job_snap_queued",
        video_id="",
        status=JobStatus.QUEUED,
        stages=orchestrator._init_stages(),
    )
    await test_repos["job_repo"].save_job(job_queued)

    snap_queued = await orchestrator.get_snapshot("job_snap_queued")
    assert snap_queued.job.job_id == "job_snap_queued"
    assert snap_queued.job.status == JobStatus.QUEUED
    assert snap_queued.video is None
    assert snap_queued.detections == []
    assert snap_queued.plans == []
    assert snap_queued.executions == []

    # 3. Running job with empty child collections
    job_running = SafeCutJob(
        job_id="job_snap_running",
        video_id="vid_snap_test",
        status=JobStatus.RUNNING,
        current_stage=PipelineStage.CONTENT_DETECTION,
        stages=orchestrator._init_stages(),
    )
    await test_repos["job_repo"].save_job(job_running)

    snap_running = await orchestrator.get_snapshot("job_snap_running")
    assert snap_running.job.job_id == "job_snap_running"
    assert snap_running.job.status == JobStatus.RUNNING
    assert snap_running.detections == []

    # 4. Failed job with error message
    job_failed = SafeCutJob(
        job_id="job_snap_failed",
        video_id="vid_snap_test",
        status=JobStatus.FAILED,
        error="A processing stage experienced a failure",
        stages=orchestrator._init_stages(),
    )
    await test_repos["job_repo"].save_job(job_failed)

    snap_failed = await orchestrator.get_snapshot("job_snap_failed")
    assert snap_failed.job.job_id == "job_snap_failed"
    assert snap_failed.job.status == JobStatus.FAILED
    assert snap_failed.job.error == "A processing stage experienced a failure"


@pytest.mark.asyncio
async def test_service_method_aliases_exist():
    """Verifies that compatibility aliases exist on real service classes."""
    from app.services.visual_preparation_service import VisualPreparationService
    from app.services.visual_adaptation_executor import VisualAdaptationExecutor
    from app.services.visual_full_render_service import VisualFullRenderService

    assert hasattr(VisualPreparationService, "prepare_visual_adaptation")
    assert hasattr(VisualPreparationService, "prepare_spec")
    assert hasattr(VisualAdaptationExecutor, "execute_visual_adaptation")
    assert hasattr(VisualAdaptationExecutor, "execute_adaptation")
    assert hasattr(VisualFullRenderService, "render_full_visual_adaptation")
    assert hasattr(VisualFullRenderService, "render_full_video")


@pytest.mark.asyncio
async def test_snapshot_content_category_serialization_and_extensibility(test_repos, orchestrator):
    """Verifies snapshot building and timeline serialization handle AI detections, manual detections,
    ContentCategory enums, string values, intimacy, language, and unknown/extensible categories cleanly.
    """
    from app.models.enums import ContentCategory, ContentSeverity, PolicyAction
    from app.models.detection import ContentDetection
    from app.models.job import ManualDetectionCreateRequest

    video_id = "vid_category_test"
    job_id = "job_category_test"

    # Save video record
    await test_repos["video_repo"].save(VideoRecord(
        video_id=video_id,
        external_id="cat_test_ext",
        thumbnail_url="http://thumb.jpg",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=cat_test_ext",
        duration_ms=60000,
        title="Category Test Video",
        status=VideoStatus.IMPORTED,
    ))

    # 1. AI detection with ContentCategory enum (INTIMACY)
    det_enum_intimacy = ContentDetection(
        detection_id="det_enum_intim",
        video_id=video_id,
        scene_id="scene_001",
        category=ContentCategory.INTIMACY,
        subtype="romantic_kiss",
        start_ms=1000,
        end_ms=3000,
        severity=ContentSeverity.LOW,
        policy_action=PolicyAction.ADAPT,
        description="A romantic embrace and kiss",
        reason="Intimacy policy",
        confidence=0.95,
        audience_profile_id="FAMILY",
    )

    # 2. AI detection with ContentCategory enum (LANGUAGE)
    det_enum_language = ContentDetection(
        detection_id="det_enum_lang",
        video_id=video_id,
        scene_id="scene_002",
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        start_ms=5000,
        end_ms=6000,
        severity=ContentSeverity.HIGH,
        policy_action=PolicyAction.ADAPT,
        description="Strong language utterance",
        reason="Language policy",
        confidence=0.99,
        audience_profile_id="FAMILY",
    )

    # 3. AI detection with string category (persisted in DB or legacy schema)
    det_str_category = ContentDetection.model_construct(
        detection_id="det_str_cat",
        video_id=video_id,
        scene_id="scene_003",
        category="graphic_violence",
        subtype="fight",
        start_ms=10000,
        end_ms=15000,
        severity=ContentSeverity.MEDIUM,
        policy_action=PolicyAction.ADAPT,
        description="Physical fight",
        reason="Violence policy",
        confidence=0.88,
        audience_profile_id="FAMILY",
    )

    # 4. AI detection with unknown / extensible category
    det_unknown_category = ContentDetection.model_construct(
        detection_id="det_unknown_cat",
        video_id=video_id,
        scene_id="scene_004",
        category="custom_unrecognized_category_123",
        subtype="unusual_event",
        start_ms=20000,
        end_ms=22000,
        severity="medium",
        policy_action="FLAG",
        description="Novel event type",
        reason="Custom extensible policy",
        confidence=0.75,
        audience_profile_id="FAMILY",
    )

    await test_repos["detection_repo"].save_detections(
        video_id,
        [det_enum_intimacy, det_enum_language, det_str_category, det_unknown_category],
    )

    # 5. Adaptation Plans with enum, string, and unknown categories
    plan_intimacy = AdaptationPlan(
        plan_id="plan_cat_001",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_enum_intim",
        category=ContentCategory.INTIMACY,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=3000,
        original_duration_ms=2000,
        original_content="Kiss",
        replacement_description="Handshake",
        audience_profile_id="FAMILY",
    )

    plan_unknown = AdaptationPlan.model_construct(
        plan_id="plan_cat_002",
        video_id=video_id,
        scene_id="scene_004",
        detection_id="det_unknown_cat",
        category="future_custom_cat",
        strategy=AdaptationStrategy.CUTAWAY,
        original_start_ms=20000,
        original_end_ms=22000,
        original_duration_ms=2000,
        original_content="Event",
        replacement_description="Cutaway to scenery",
        audience_profile_id="FAMILY",
    )
    await test_repos["plan_repo"].save_plans(video_id, [plan_intimacy, plan_unknown])

    # 6. Save job
    job = SafeCutJob(
        job_id=job_id,
        video_id=video_id,
        status=JobStatus.RUNNING,
        current_stage=PipelineStage.ADAPTATION_PLANNING,
        stages=orchestrator._init_stages(),
    )
    await test_repos["job_repo"].save_job(job)

    # 7. Add manual detection with string category (intimacy) and unknown category
    await orchestrator.add_manual_detection(
        job_id,
        ManualDetectionCreateRequest(
            start_ms=30000,
            end_ms=35000,
            category="intimacy",
            instruction="Blur the background intimacy",
            subtype="kiss",
            severity="low",
            requested_action="ADAPT",
        ),
    )
    await orchestrator.add_manual_detection(
        job_id,
        ManualDetectionCreateRequest(
            start_ms=40000,
            end_ms=45000,
            category="brand_placement_custom",
            instruction="Obscure logo",
            subtype="logo",
            severity="medium",
            requested_action="FLAG",
        ),
    )

    # 8. Call get_snapshot
    snapshot = await orchestrator.get_snapshot(job_id)

    assert snapshot is not None
    assert snapshot.job.job_id == job_id
    assert snapshot.video is not None
    assert len(snapshot.detections) == 4
    assert len(snapshot.plans) == 2
    assert len(snapshot.timeline) >= 6  # 4 AI detections + 2 manual detections + 2 plans

    # Verify categories in timeline items
    timeline_categories = [item.category for item in snapshot.timeline]
    assert "intimacy" in timeline_categories
    assert "language" in timeline_categories
    assert "graphic_violence" in timeline_categories
    assert "custom_unrecognized_category_123" in timeline_categories
    assert "future_custom_cat" in timeline_categories
    assert "brand_placement_custom" in timeline_categories

    # Verify API snapshot integration using TestClient
    from fastapi.testclient import TestClient
    from app.main import app
    from app.api.deps import get_job_orchestrator, get_job_repository

    app.dependency_overrides[get_job_orchestrator] = lambda: orchestrator
    app.dependency_overrides[get_job_repository] = lambda: test_repos["job_repo"]

    client = TestClient(app)
    response = client.get(f"/api/jobs/{job_id}/snapshot")
    assert response.status_code == 200
    data = response.json()
    assert data["job"]["job_id"] == job_id
    assert len(data["timeline"]) >= 6

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_zero_content_detections_completes_job_cleanly(test_repos, mock_services):
    """Verifies that a video with zero detections finishes successfully without calling downstream agents."""
    video_id = "vid_zero_det_123"
    job_id = "job_zero_det_123"

    # Setup video
    video = VideoRecord(
        video_id=video_id,
        external_id="ext_zero_123",
        source_url="https://youtube.com/watch?v=ext_zero_123",
        thumbnail_url="http://thumb.jpg",
        title="Safe Family Video",
        source=VideoSource.DIRECT_UPLOAD,
        status=VideoStatus.IMPORTED,
        duration_ms=60000,
        local_video_path="/tmp/fake_family_vid.mp4",
    )
    await test_repos["video_repo"].save(video)

    # Setup scenes
    scene = Scene(
        scene_id="scene_001",
        video_id=video_id,
        scene_index=0,
        start_ms=0,
        end_ms=60000,
        start_seconds=0.0,
        end_seconds=60.0,
        duration_ms=60000,
        summary="A peaceful sunny day in the park.",
        description="A peaceful sunny day in the park.",
    )
    await test_repos["scene_repo"].save_scenes(video_id, [scene])

    # Setup transcript
    transcript = Transcript(
        transcript_id="trans_001",
        video_id=video_id,
        text="Hello world, what a wonderful sunny morning.",
        language="en",
        method="speech_to_text",
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=5000,
                text="Hello world, what a wonderful sunny morning.",
            )
        ],
    )
    await test_repos["transcript_repo"].save(transcript)

    # Empty detections in repo (zero detections found)
    await test_repos["detection_repo"].save_detections(video_id, [])

    # Mock detection service to return 0 detections
    mock_detection_svc = MagicMock()
    mock_detection_svc.detect_content = AsyncMock()

    # Downstream services that must NOT be called
    mock_narrative_svc = MagicMock()
    mock_narrative_svc.analyze_narrative = AsyncMock()

    mock_planning_svc = MagicMock()
    mock_planning_svc.plan_adaptations = AsyncMock()

    mock_visual_prep_svc = MagicMock()
    mock_visual_prep_svc.prepare_visual_adaptation = AsyncMock()

    mock_visual_exec_svc = MagicMock()
    mock_visual_exec_svc.execute_visual_adaptation = AsyncMock()

    mock_visual_render_svc = MagicMock()
    mock_visual_render_svc.render_full_visual_adaptation = AsyncMock()

    orchestrator = SafeCutJobOrchestrator(
        job_repo=test_repos["job_repo"],
        event_service=test_repos["event_service"],
        video_repo=test_repos["video_repo"],
        transcript_repo=test_repos["transcript_repo"],
        scene_repo=test_repos["scene_repo"],
        detection_repo=test_repos["detection_repo"],
        narrative_repo=test_repos["narrative_repo"],
        plan_repo=test_repos["plan_repo"],
        audio_execution_repo=test_repos["audio_exec_repo"],
        visual_execution_repo=test_repos["visual_exec_repo"],
        visual_spec_repo=test_repos["visual_spec_repo"],
        render_repo=test_repos["render_repo"],
        visual_render_repo=test_repos["visual_render_repo"],
        video_intake_service=mock_services["video_intake_service"],
        source_media_cache=mock_services["source_media_cache"],
        video_understanding_agent=mock_services["video_understanding_agent"],
        video_intake_agent=mock_services["video_intake_agent"],
        scene_agent=mock_services["scene_agent"],
        indexing_service=mock_services["indexing_service"],
        detection_service=mock_detection_svc,
        narrative_service=mock_narrative_svc,
        planning_service=mock_planning_svc,
        audio_executor=mock_services["audio_executor"],
        visual_prep_service=mock_visual_prep_svc,
        visual_executor=mock_visual_exec_svc,
        visual_render_service=mock_visual_render_svc,
    )

    # Create and run job
    job = SafeCutJob(
        job_id=job_id,
        video_id=video_id,
        audience_profile_id="FAMILY",
        status=JobStatus.QUEUED,
        stages=orchestrator._init_stages(),
        configuration=SafeCutJobConfig(),
        summary=JobSummary(),
    )
    await test_repos["job_repo"].save_job(job)

    # Run the pipeline directly
    await orchestrator._run_job_pipeline(job_id=job_id)

    # Verify downstream services were NOT called
    mock_narrative_svc.analyze_narrative.assert_not_called()
    mock_planning_svc.plan_adaptations.assert_not_called()
    mock_visual_prep_svc.prepare_visual_adaptation.assert_not_called()
    mock_visual_exec_svc.execute_visual_adaptation.assert_not_called()
    mock_visual_render_svc.render_full_visual_adaptation.assert_not_called()

    # Fetch updated job
    updated_job = await test_repos["job_repo"].get_job(job_id)
    assert updated_job is not None
    assert updated_job.status == JobStatus.COMPLETED
    assert updated_job.progress_percent == 100
    assert updated_job.no_changes_required is True
    assert updated_job.final_version_type == "ORIGINAL_UNCHANGED"
    assert updated_job.final_output_url == f"/api/videos/{video_id}/source"
    assert updated_job.detections_count == 0
    assert updated_job.adaptations_planned_count == 0
    assert updated_job.adaptations_completed_count == 0
    assert updated_job.error is None

    # Check stages
    stage_statuses = {s.stage: s.status for s in updated_job.stages}
    assert stage_statuses[PipelineStage.VIDEO_UNDERSTANDING] == StageStatus.COMPLETED
    assert stage_statuses[PipelineStage.ADAPTATION_PLANNING] == StageStatus.SKIPPED
    assert stage_statuses[PipelineStage.REVIEW] == StageStatus.SKIPPED
    assert stage_statuses[PipelineStage.ADAPTATION_EXECUTION] == StageStatus.SKIPPED
    assert stage_statuses[PipelineStage.VALIDATION] == StageStatus.SKIPPED
    assert stage_statuses[PipelineStage.FINAL_RENDER] == StageStatus.SKIPPED

    # Check timeline returns empty items
    timeline = await orchestrator.get_timeline(job_id)
    assert timeline.items == []

    # Check snapshot
    snapshot = await orchestrator.get_snapshot(job_id)
    assert snapshot.job.no_changes_required is True
    assert snapshot.job.status == JobStatus.COMPLETED
    assert len(snapshot.detections) == 0
    assert len(snapshot.plans) == 0
    assert len(snapshot.timeline) == 0

    # Check events emitted
    events = await test_repos["event_repo"].get_events(job_id)
    completed_events = [e for e in events if e.type == JobEventType.JOB_COMPLETED]
    assert len(completed_events) == 1
    completed_payload = completed_events[0].payload
    assert completed_payload["no_changes_required"] is True
    assert completed_payload["detections_count"] == 0
    assert completed_payload["adaptations_applied"] == 0
    assert completed_payload["message"] == "No moments requiring adaptation were found."


@pytest.mark.asyncio
async def test_retry_zero_detection_job_recovers_cleanly(test_repos, mock_services):
    """Verifies that retrying a job that previously failed on 0 detections recovers cleanly."""
    video_id = "vid_zero_det_retry_456"
    job_id = "job_zero_det_retry_456"

    # Setup video
    video = VideoRecord(
        video_id=video_id,
        external_id="ext_clean_456",
        source_url="https://youtube.com/watch?v=ext_clean_456",
        thumbnail_url="http://thumb.jpg",
        title="Clean Video",
        source=VideoSource.DIRECT_UPLOAD,
        status=VideoStatus.IMPORTED,
        duration_ms=45000,
    )
    await test_repos["video_repo"].save(video)

    # Empty detections in repo
    await test_repos["detection_repo"].save_detections(video_id, [])

    orchestrator = SafeCutJobOrchestrator(
        job_repo=test_repos["job_repo"],
        event_service=test_repos["event_service"],
        video_repo=test_repos["video_repo"],
        transcript_repo=test_repos["transcript_repo"],
        scene_repo=test_repos["scene_repo"],
        detection_repo=test_repos["detection_repo"],
        narrative_repo=test_repos["narrative_repo"],
        plan_repo=test_repos["plan_repo"],
        audio_execution_repo=test_repos["audio_exec_repo"],
        visual_execution_repo=test_repos["visual_exec_repo"],
        visual_spec_repo=test_repos["visual_spec_repo"],
        render_repo=test_repos["render_repo"],
        visual_render_repo=test_repos["visual_render_repo"],
        video_intake_service=mock_services["video_intake_service"],
        source_media_cache=mock_services["source_media_cache"],
        video_understanding_agent=mock_services["video_understanding_agent"],
        video_intake_agent=mock_services["video_intake_agent"],
        scene_agent=mock_services["scene_agent"],
        indexing_service=mock_services["indexing_service"],
        detection_service=mock_services["detection_service"],
        narrative_service=mock_services["narrative_service"],
        planning_service=mock_services["planning_service"],
        audio_executor=mock_services["audio_executor"],
        visual_prep_service=mock_services["visual_prep_service"],
        visual_executor=mock_services["visual_executor"],
        visual_render_service=mock_services["visual_render_service"],
    )

    # Job previously failed with DetectionsNotFoundError
    failed_job = SafeCutJob(
        job_id=job_id,
        video_id=video_id,
        audience_profile_id="FAMILY",
        status=JobStatus.FAILED,
        error="DetectionsNotFoundError: No content detections found for video ID 'vid_zero_det_retry_456'",
        stages=orchestrator._init_stages(),
        configuration=SafeCutJobConfig(),
        summary=JobSummary(),
    )
    await test_repos["job_repo"].save_job(failed_job)

    # Retry job
    retried_job = await orchestrator.retry_job_stage(job_id, RetryStageRequest())

    assert retried_job.status == JobStatus.COMPLETED
    assert retried_job.progress_percent == 100
    assert retried_job.no_changes_required is True
    assert retried_job.error is None
    assert retried_job.final_version_type == "ORIGINAL_UNCHANGED"

    # Verify event
    events = await test_repos["event_repo"].get_events(job_id)
    completed_events = [e for e in events if e.type == JobEventType.JOB_COMPLETED]
    assert len(completed_events) == 1
    assert completed_events[0].payload["no_changes_required"] is True


@pytest.mark.asyncio
async def test_job_event_service_sse_stream_realtime(test_repos):
    """
    Verifies that JobEventService:
    1. Yields SSE-formatted events in real-time as they are emitted.
    2. Preserves monotonic sequence IDs.
    3. Streams custom named events without blocking.
    """
    event_service: JobEventService = test_repos["event_service"]
    job_id = "job_sse_test_live_123"

    # Start generator
    gen = event_service.event_generator(job_id=job_id)

    # 1. Emit JOB_STARTED
    await event_service.emit(
        job_id=job_id,
        event_type=JobEventType.JOB_STARTED,
        payload={"message": "SafeCut analysis started"},
    )

    first_chunk = await gen.__anext__()
    assert "event: JOB_STARTED" in first_chunk
    assert "id: 1" in first_chunk
    assert "SafeCut analysis started" in first_chunk

    # 2. Emit STAGE_STARTED + TRANSCRIPTION
    await event_service.emit(
        job_id=job_id,
        stage=PipelineStage.TRANSCRIPTION,
        event_type=JobEventType.STAGE_STARTED,
        payload={"message": "Transcribing video dialogue…"},
    )

    second_chunk = await gen.__anext__()
    assert "event: STAGE_STARTED" in second_chunk
    assert "id: 2" in second_chunk
    assert "TRANSCRIPTION" in second_chunk

    # 3. Emit DETECTION_DISCOVERED
    await event_service.emit(
        job_id=job_id,
        stage=PipelineStage.CONTENT_DETECTION,
        event_type=JobEventType.DETECTION_DISCOVERED,
        payload={"category": "INTIMACY", "start_ms": 28700, "end_ms": 30400},
    )

    third_chunk = await gen.__anext__()
    assert "event: DETECTION_DISCOVERED" in third_chunk
    assert "id: 3" in third_chunk
    assert "INTIMACY" in third_chunk

    # 4. Emit JOB_COMPLETED
    await event_service.emit(
        job_id=job_id,
        event_type=JobEventType.JOB_COMPLETED,
        payload={"status": "COMPLETED"},
    )

    final_chunk = await gen.__anext__()
    assert "event: JOB_COMPLETED" in final_chunk
    assert "id: 4" in final_chunk

    # Close generator
    await gen.aclose()


@pytest.mark.asyncio
async def test_detection_precision_configuration_and_deeper_scan_retry(test_repos, mock_services):
    """Verifies user-configurable detection precision preset and retry deeper scan flow."""
    from app.models.job import DetectionPrecision, DetectionConfig

    job_repo = test_repos["job_repo"]
    event_service = JobEventService(test_repos["event_repo"])

    orchestrator = SafeCutJobOrchestrator(
        job_repo=job_repo,
        event_service=event_service,
        video_repo=test_repos["video_repo"],
        transcript_repo=test_repos["transcript_repo"],
        scene_repo=test_repos["scene_repo"],
        detection_repo=test_repos["detection_repo"],
        narrative_repo=test_repos["narrative_repo"],
        plan_repo=test_repos["plan_repo"],
        audio_execution_repo=test_repos["audio_exec_repo"],
        visual_execution_repo=test_repos["visual_exec_repo"],
        visual_spec_repo=test_repos["visual_spec_repo"],
        render_repo=test_repos["render_repo"],
        visual_render_repo=test_repos["visual_render_repo"],
        video_intake_service=mock_services["video_intake_service"],
        source_media_cache=mock_services["source_media_cache"],
        video_understanding_agent=mock_services["video_understanding_agent"],
        video_intake_agent=mock_services["video_intake_agent"],
        scene_agent=mock_services["scene_agent"],
        indexing_service=mock_services["indexing_service"],
        detection_service=mock_services["detection_service"],
        narrative_service=mock_services["narrative_service"],
        planning_service=mock_services["planning_service"],
        audio_executor=mock_services["audio_executor"],
        visual_prep_service=mock_services["visual_prep_service"],
        visual_executor=mock_services["visual_executor"],
        visual_render_service=mock_services["visual_render_service"],
    )

    # 1. Create job with THOROUGH precision (250ms)
    thorough_config = DetectionConfig(
        precision=DetectionPrecision.THOROUGH,
        frame_interval_ms=250,
        boundary_refinement_interval_ms=100,
    )
    req = CreateJobRequest(
        video_id="vid_precision_test",
        audience_profile_id="FAMILY",
        detection_config=thorough_config,
    )
    job = await orchestrator.create_job(req)
    assert job.configuration.detection_config.precision == DetectionPrecision.THOROUGH
    assert job.configuration.detection_config.frame_interval_ms == 250

    # 2. Test retry with deeper CUSTOM scan (100ms)
    custom_config = DetectionConfig(
        precision=DetectionPrecision.CUSTOM,
        frame_interval_ms=100,
        boundary_refinement_interval_ms=100,
    )
    retry_req = RetryStageRequest(
        stage=PipelineStage.CONTENT_DETECTION,
        detection_config=custom_config,
    )
    retried_job = await orchestrator.retry_job_stage(job.job_id, retry_req)
    assert retried_job.configuration.detection_config.precision == DetectionPrecision.CUSTOM
    assert retried_job.configuration.detection_config.frame_interval_ms == 100
    assert retried_job.no_changes_required is False


@pytest.mark.asyncio
async def test_job_orchestrator_transcription_retry_reuses_video_and_source_media(test_repos, mock_services):
    """Verifies that retrying from TRANSCRIPTION reuses imported video without re-importing."""
    orchestrator = SafeCutJobOrchestrator(
        job_repo=test_repos["job_repo"],
        event_service=test_repos["event_service"],
        video_repo=test_repos["video_repo"],
        transcript_repo=test_repos["transcript_repo"],
        scene_repo=test_repos["scene_repo"],
        detection_repo=test_repos["detection_repo"],
        narrative_repo=test_repos["narrative_repo"],
        plan_repo=test_repos["plan_repo"],
        audio_execution_repo=test_repos["audio_exec_repo"],
        visual_execution_repo=test_repos["visual_exec_repo"],
        visual_spec_repo=test_repos["visual_spec_repo"],
        render_repo=test_repos["render_repo"],
        visual_render_repo=test_repos["visual_render_repo"],
        video_intake_service=mock_services["video_intake_service"],
        source_media_cache=mock_services["source_media_cache"],
        video_understanding_agent=mock_services["video_understanding_agent"],
        video_intake_agent=mock_services["video_intake_agent"],
        scene_agent=mock_services["scene_agent"],
        indexing_service=mock_services["indexing_service"],
        detection_service=mock_services["detection_service"],
        narrative_service=mock_services["narrative_service"],
        planning_service=mock_services["planning_service"],
        audio_executor=mock_services["audio_executor"],
        visual_prep_service=mock_services["visual_prep_service"],
        visual_executor=mock_services["visual_executor"],
        visual_render_service=mock_services["visual_render_service"],
    )

    # 1. Create existing job with video_id
    video_id = "vid_transcription_retry_test"
    req = CreateJobRequest(
        video_id=video_id,
        audience_profile_id="FAMILY",
    )
    job = await orchestrator.create_job(req)
    assert job.video_id == video_id

    # 2. Retry TRANSCRIPTION stage
    retry_req = RetryStageRequest(
        stage=PipelineStage.TRANSCRIPTION,
    )
    retried_job = await orchestrator.retry_job_stage(job.job_id, retry_req)
    assert retried_job.status == JobStatus.RUNNING
    assert retried_job.video_id == video_id

    # Verify video_intake_service.import_video was NOT called
    mock_services["video_intake_service"].import_video.assert_not_called()








