import os
import shutil
import tempfile
import subprocess
import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models.enums import (
    AdaptationStrategy,
    VisualExecutionMode,
    VisualSpecStatus,
    ActionPointState,
    IntervalRefinementConfidence,
)
from app.models.visual_spec import (
    VisualGenerationSpec,
    VisualReferenceFrames,
    FrameObservation,
)
from app.services.media_storage_service import MediaStorageService
from app.services.visual_frame_sampling_service import VisualFrameSamplingService
from app.services.gemini_visual_interval_service import GeminiVisualIntervalService
from app.services.visual_interval_refinement_service import (
    VisualIntervalRefinementService,
    VisualIntervalRefinementError,
)
from app.repositories.memory.visual_spec_repository import InMemoryVisualGenerationSpecRepository
from app.api.deps import (
    get_visual_generation_spec_repository,
    get_visual_interval_refinement_service,
    get_media_storage_service,
)


@pytest.fixture
def temp_media_dir():
    temp_dir = tempfile.mkdtemp(prefix="safecut_refine_test_")
    yield temp_dir
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir, ignore_errors=True)


def _create_synthetic_mp4(output_path: str, duration_sec: float = 35.0, width: int = 640, height: int = 360) -> str:
    """Generates a valid test MP4 video using ffmpeg testsrc."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i", f"testsrc=duration={duration_sec}:size={width}x{height}:rate=24",
        "-f", "lavfi",
        "-i", f"sine=frequency=1000:duration={duration_sec}",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-shortest",
        output_path,
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return output_path


class MockGeminiVisualIntervalService(GeminiVisualIntervalService):
    """Mock Gemini service returning predictable action observations for testing."""

    def __init__(self, kiss_start_ms: int = 25300, kiss_end_ms: int = 28100) -> None:
        super().__init__()
        self.kiss_start_ms = kiss_start_ms
        self.kiss_end_ms = kiss_end_ms

    async def analyze_frame_sequence(self, target_action, restricted_content, frames):
        observations = []
        for ts, path in frames:
            if ts < self.kiss_start_ms - 600:
                state = ActionPointState.BEFORE_ACTION
                conf = 0.95
            elif ts < self.kiss_start_ms:
                state = ActionPointState.APPROACH
                conf = 0.92
            elif ts <= self.kiss_end_ms:
                state = ActionPointState.ACTION_ACTIVE
                conf = 0.97
            elif ts <= self.kiss_end_ms + 600:
                state = ActionPointState.ACTION_ENDING
                conf = 0.91
            else:
                state = ActionPointState.AFTER_ACTION
                conf = 0.96

            observations.append(
                FrameObservation(
                    timestamp_ms=ts,
                    state=state,
                    confidence=conf,
                    description=f"Observed state {state.value} at {ts}ms",
                    frame_path=path,
                )
            )
        return observations


class MockNoActionGeminiService(GeminiVisualIntervalService):
    """Mock Gemini service returning only BEFORE_ACTION or UNCERTAIN."""

    async def analyze_frame_sequence(self, target_action, restricted_content, frames):
        return [
            FrameObservation(
                timestamp_ms=ts,
                state=ActionPointState.BEFORE_ACTION,
                confidence=0.88,
                description="No sensitive action observed.",
                frame_path=path,
            )
            for ts, path in frames
        ]


@pytest.mark.asyncio
async def test_visual_frame_sampling_service(temp_media_dir):
    """Tests coarse (500ms) and boundary (100ms) frame sampling."""
    storage = MediaStorageService(temp_media_dir)
    sampling = VisualFrameSamplingService(storage_service=storage)

    video_id = "vid_sample_test"
    plan_id = "plan_sample_test"
    source_video = storage.get_source_video_path(video_id)
    _create_synthetic_mp4(source_video, duration_sec=10.0)

    # 1. Coarse sampling 2000ms -> 5000ms (interval=500ms)
    coarse_frames = await sampling.sample_coarse_frames(
        video_id=video_id,
        plan_id=plan_id,
        source_video_path=source_video,
        start_ms=2000,
        end_ms=5000,
        interval_ms=500,
    )
    assert len(coarse_frames) >= 7  # 2000, 2500, 3000, 3500, 4000, 4500, 5000
    for ts, path in coarse_frames:
        assert os.path.exists(path)
        assert os.path.getsize(path) > 0
        assert f"frame_{ts:06d}.jpg" in path

    # 2. Boundary fine sampling 2400ms -> 2800ms (interval=100ms)
    boundary_frames = await sampling.sample_boundary_frames(
        video_id=video_id,
        plan_id=plan_id,
        source_video_path=source_video,
        stage="start_boundary",
        window_start_ms=2400,
        window_end_ms=2800,
        interval_ms=100,
    )
    assert len(boundary_frames) >= 5
    for ts, path in boundary_frames:
        assert os.path.exists(path)
        assert "start_boundary" in path


@pytest.mark.asyncio
async def test_visual_interval_refinement_coarse_to_fine_success(temp_media_dir):
    """Verifies coarse-to-fine localization, adaptive context margins, and validation rules."""
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_f33ca12fcab1"
    plan_id = "plan_fbefa4fc242f"
    spec_id = "vspec_3f3d4e1fa75e"

    source_video = storage.get_source_video_path(video_id)
    source_clip = storage.get_visual_source_clip_path(video_id, plan_id)
    _create_synthetic_mp4(source_video, duration_sec=35.0)
    _create_synthetic_mp4(source_clip, duration_sec=12.0)

    spec_repo = InMemoryVisualGenerationSpecRepository()
    spec = VisualGenerationSpec(
        spec_id=spec_id,
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_001",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        execution_mode=VisualExecutionMode.GENERATION_REQUIRED,
        status=VisualSpecStatus.READY_FOR_GENERATION,
        source_start_ms=20000,
        source_end_ms=32000,
        target_duration_ms=12000,
        original_action="A young man and a young woman share a romantic kiss on a decorated porch.",
        replacement_action="The young man and young woman share a warm embrace.",
        narrative_intent="Preserve romantic connection.",
        source_clip_path=source_clip,
    )
    await spec_repo.save_spec(video_id, spec)

    sampling = VisualFrameSamplingService(storage_service=storage)
    mock_gemini = MockGeminiVisualIntervalService(kiss_start_ms=25300, kiss_end_ms=28100)

    refinement_service = VisualIntervalRefinementService(
        spec_repo=spec_repo,
        sampling_service=sampling,
        gemini_service=mock_gemini,
        storage_service=storage,
    )

    refined_spec = await refinement_service.refine_interval_for_spec(spec_id=spec_id)

    # Validate boundaries
    assert refined_spec.raw_action_start_ms is not None
    assert refined_spec.raw_action_end_ms is not None
    assert refined_spec.refined_start_ms is not None
    assert refined_spec.refined_end_ms is not None

    # Precise action should be around 25300-28100ms
    assert 25000 <= refined_spec.raw_action_start_ms <= 25500
    assert 28000 <= refined_spec.raw_action_end_ms <= 28500

    # Context margins should be ~600ms
    assert refined_spec.context_before_ms == 600
    assert refined_spec.context_after_ms == 600

    # Refined duration should be ~3800-4400ms (much smaller than 12000ms broad detection)
    assert 3000 <= refined_spec.refined_duration_ms <= 5000
    assert refined_spec.refined_duration_ms < refined_spec.target_duration_ms

    # Validation rules (Section 15)
    assert refined_spec.source_start_ms <= refined_spec.refined_start_ms
    assert refined_spec.refined_start_ms < refined_spec.refined_end_ms
    assert refined_spec.refined_end_ms <= refined_spec.source_end_ms
    assert refined_spec.raw_action_start_ms >= refined_spec.refined_start_ms
    assert refined_spec.raw_action_end_ms <= refined_spec.refined_end_ms

    # Metadata & Confidence
    assert refined_spec.interval_refinement_confidence == IntervalRefinementConfidence.HIGH
    assert refined_spec.interval_refinement_score is not None and refined_spec.interval_refinement_score > 0.8
    assert refined_spec.interval_refinement_method == "gemini_frame_sampling_coarse_to_fine"
    assert refined_spec.requires_human_review is False
    assert refined_spec.refinement_observations is not None and len(refined_spec.refinement_observations) > 0


@pytest.mark.asyncio
async def test_visual_interval_refinement_no_action_fallback(temp_media_dir):
    """Verifies graceful fallback when no action is found (LOW confidence + human review)."""
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_no_action"
    plan_id = "plan_no_action"
    spec_id = "vspec_no_action"

    source_video = storage.get_source_video_path(video_id)
    source_clip = storage.get_visual_source_clip_path(video_id, plan_id)
    _create_synthetic_mp4(source_video, duration_sec=30.0)
    _create_synthetic_mp4(source_clip, duration_sec=10.0)

    spec_repo = InMemoryVisualGenerationSpecRepository()
    spec = VisualGenerationSpec(
        spec_id=spec_id,
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        execution_mode=VisualExecutionMode.GENERATION_REQUIRED,
        status=VisualSpecStatus.READY_FOR_GENERATION,
        source_start_ms=10000,
        source_end_ms=20000,
        target_duration_ms=10000,
        original_action="Violent altercation",
        replacement_action="Verbal disagreement",
        narrative_intent="Tension",
        source_clip_path=source_clip,
    )
    await spec_repo.save_spec(video_id, spec)

    sampling = VisualFrameSamplingService(storage_service=storage)
    no_action_gemini = MockNoActionGeminiService()

    refinement_service = VisualIntervalRefinementService(
        spec_repo=spec_repo,
        sampling_service=sampling,
        gemini_service=no_action_gemini,
        storage_service=storage,
    )

    refined_spec = await refinement_service.refine_interval_for_spec(spec_id=spec_id)

    assert refined_spec.interval_refinement_confidence == IntervalRefinementConfidence.LOW
    assert refined_spec.requires_human_review is True
    assert refined_spec.refined_start_ms == 10000
    assert refined_spec.refined_end_ms == 20000
    assert refined_spec.refined_duration_ms == 10000


@pytest.mark.asyncio
async def test_api_refine_interval_endpoint_end_to_end(temp_media_dir):
    """Tests POST /api/visual-specs/{spec_id}/refine-interval and retrieval endpoints."""
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_api_test"
    plan_id = "plan_api_test"
    spec_id = "vspec_api_test"

    source_video = storage.get_source_video_path(video_id)
    source_clip = storage.get_visual_source_clip_path(video_id, plan_id)
    _create_synthetic_mp4(source_video, duration_sec=35.0)
    _create_synthetic_mp4(source_clip, duration_sec=12.0)

    spec_repo = InMemoryVisualGenerationSpecRepository()
    spec = VisualGenerationSpec(
        spec_id=spec_id,
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        execution_mode=VisualExecutionMode.GENERATION_REQUIRED,
        status=VisualSpecStatus.READY_FOR_GENERATION,
        source_start_ms=20000,
        source_end_ms=32000,
        target_duration_ms=12000,
        original_action="A young man and a young woman share a romantic kiss on a decorated porch.",
        replacement_action="The young man and young woman share a warm embrace.",
        narrative_intent="Preserve romantic bond.",
        source_clip_path=source_clip,
    )
    await spec_repo.save_spec(video_id, spec)

    sampling = VisualFrameSamplingService(storage_service=storage)
    mock_gemini = MockGeminiVisualIntervalService(kiss_start_ms=25000, kiss_end_ms=28000)

    refinement_service = VisualIntervalRefinementService(
        spec_repo=spec_repo,
        sampling_service=sampling,
        gemini_service=mock_gemini,
        storage_service=storage,
    )

    app.dependency_overrides[get_visual_generation_spec_repository] = lambda: spec_repo
    app.dependency_overrides[get_visual_interval_refinement_service] = lambda: refinement_service
    app.dependency_overrides[get_media_storage_service] = lambda: storage

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. POST /api/visual-specs/{spec_id}/refine-interval
            post_resp = await client.post(f"/api/visual-specs/{spec_id}/refine-interval")
            assert post_resp.status_code == 200
            data = post_resp.json()

            assert data["spec_id"] == spec_id
            assert data["source_start_ms"] == 20000
            assert data["source_end_ms"] == 32000
            assert data["raw_action_start_ms"] is not None
            assert data["raw_action_end_ms"] is not None
            assert data["refined_start_ms"] is not None
            assert data["refined_end_ms"] is not None
            assert data["refined_duration_ms"] < 12000
            assert data["interval_refinement_confidence"] == "HIGH"
            assert data["requires_human_review"] is False

            # 2. GET /api/visual-specs/{spec_id}
            get_spec_resp = await client.get(f"/api/visual-specs/{spec_id}")
            assert get_spec_resp.status_code == 200
            spec_data = get_spec_resp.json()
            assert spec_data["refined_start_ms"] == data["refined_start_ms"]
            assert spec_data["refined_end_ms"] == data["refined_end_ms"]
            assert spec_data["interval_refinement_confidence"] == "HIGH"

            # 3. GET /api/adaptations/{plan_id}/visual-spec
            get_plan_resp = await client.get(f"/api/adaptations/{plan_id}/visual-spec")
            assert get_plan_resp.status_code == 200
            plan_data = get_plan_resp.json()
            assert plan_data["spec_id"] == spec_id
            assert plan_data["refined_start_ms"] == data["refined_start_ms"]

    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_requires_refinement_conditions(temp_media_dir):
    """Verifies all conditional triggers for interval refinement before generation."""
    storage = MediaStorageService(temp_media_dir)
    spec_repo = InMemoryVisualGenerationSpecRepository()
    refinement_service = VisualIntervalRefinementService(spec_repo=spec_repo, storage_service=storage)

    # 1. Broad detection (12s > 5s threshold) -> requires refinement
    spec_broad = VisualGenerationSpec(
        plan_id="plan_broad",
        video_id="vid_test",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_start_ms=20000,
        source_end_ms=32000,
        target_duration_ms=12000,
        original_action="A kiss",
        replacement_action="A hug",
        narrative_intent="Preserve bond",
        source_clip_path="/tmp/clip.mp4",
    )
    assert refinement_service.requires_refinement(spec_broad, threshold_ms=5000) is True

    # 2. Already validly refined spec -> should NOT require refinement (reuse)
    spec_refined = VisualGenerationSpec(
        plan_id="plan_already_refined",
        video_id="vid_test",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_start_ms=20000,
        source_end_ms=32000,
        target_duration_ms=12000,
        raw_action_start_ms=25000,
        raw_action_end_ms=28000,
        refined_start_ms=24400,
        refined_end_ms=28600,
        refined_duration_ms=4200,
        interval_refinement_confidence=IntervalRefinementConfidence.HIGH,
        original_action="A kiss",
        replacement_action="A hug",
        narrative_intent="Preserve bond",
        source_clip_path="/tmp/clip.mp4",
    )
    assert refinement_service.is_refinement_valid(spec_refined) is True
    assert refinement_service.requires_refinement(spec_refined, threshold_ms=5000) is False

    # 3. Detection equals full scene boundaries
    spec_scene = VisualGenerationSpec(
        plan_id="plan_scene",
        video_id="vid_test",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_start_ms=10000,
        source_end_ms=18000,
        target_duration_ms=8000,
        original_action="A kiss",
        replacement_action="A hug",
        narrative_intent="Preserve bond",
        source_clip_path="/tmp/clip.mp4",
    )
    # Scene duration is 10000ms, source interval is 8000ms (80% of scene) -> requires refinement
    assert refinement_service.requires_refinement(spec_scene, threshold_ms=5000, scene_duration_ms=10000) is True


@pytest.mark.asyncio
async def test_orchestrator_refinement_workflow_and_timeline_event(temp_media_dir):
    """
    Tests the complete orchestrator visual refinement workflow:
    - Broad interval detection (20s-32s)
    - Emits STAGE_PROGRESS ("Locating...", "Scanning...", "Kiss localized to...")
    - Emits TIMELINE_UPDATED with refined interval
    - Updates AdaptationPlan in repository
    - Reuses refinement on subsequent execution without re-refining
    """
    from app.services.safe_cut_job_orchestrator import SafeCutJobOrchestrator
    from app.services.job_event_service import JobEventService
    from app.repositories.memory.job_repository import InMemoryJobRepository, InMemoryJobEventRepository
    from app.repositories.memory.video_repository import InMemoryVideoRepository
    from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
    from app.repositories.memory.scene_repository import InMemorySceneRepository
    from app.repositories.memory.content_detection_repository import InMemoryContentDetectionRepository
    from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
    from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
    from app.repositories.memory.execution_repository import InMemoryAdaptationExecutionRepository
    from app.repositories.memory.visual_execution_repository import InMemoryVisualAdaptationExecutionRepository
    from app.repositories.memory.render_repository import InMemoryAdaptationRenderRepository
    from app.repositories.memory.visual_render_repository import InMemoryVisualRenderRepository
    from app.models.job import SafeCutJob, SafeCutJobConfig
    from app.models.adaptation import AdaptationPlan
    from app.models.enums import ContentCategory, PipelineStage, JobEventType
    from app.services.visual_adaptation_executor import VisualAdaptationExecutor
    from unittest.mock import AsyncMock, MagicMock

    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_orch_refine_test"
    plan_id = "plan_orch_refine_test"
    spec_id = "vspec_orch_refine_test"

    source_video = storage.get_source_video_path(video_id)
    source_clip = storage.get_visual_source_clip_path(video_id, plan_id)
    _create_synthetic_mp4(source_video, duration_sec=35.0)
    _create_synthetic_mp4(source_clip, duration_sec=12.0)

    spec_repo = InMemoryVisualGenerationSpecRepository()
    spec = VisualGenerationSpec(
        spec_id=spec_id,
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_001",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        execution_mode=VisualExecutionMode.GENERATION_REQUIRED,
        status=VisualSpecStatus.READY_FOR_GENERATION,
        source_start_ms=20000,
        source_end_ms=32000,
        target_duration_ms=12000,
        original_action="kiss on the porch",
        replacement_action="embrace on the porch",
        narrative_intent="Preserve romance",
        source_clip_path=source_clip,
    )
    await spec_repo.save_spec(video_id, spec)

    plan = AdaptationPlan(
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_001",
        category=ContentCategory.INTIMACY,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=20000,
        original_end_ms=32000,
        original_duration_ms=12000,
        original_content="kiss on the porch",
        replacement_content="embrace on the porch",
    )
    plan_repo = InMemoryAdaptationPlanRepository()
    await plan_repo.save_plans(video_id, [plan])

    job_repo = InMemoryJobRepository()
    job_event_repo = InMemoryJobEventRepository()
    event_service = JobEventService(event_repo=job_event_repo)

    sampling = VisualFrameSamplingService(storage_service=storage)
    mock_gemini = MockGeminiVisualIntervalService(kiss_start_ms=25300, kiss_end_ms=28100)
    refinement_service = VisualIntervalRefinementService(
        spec_repo=spec_repo,
        sampling_service=sampling,
        gemini_service=mock_gemini,
        storage_service=storage,
    )

    # Mock VisualPrepService to return spec
    mock_prep_service = MagicMock()
    mock_prep_service.prepare_visual_adaptation = AsyncMock(return_value=spec)

    # Mock VisualExecutor
    mock_executor = MagicMock()
    from app.models.visual_execution import VisualAdaptationExecution, VisualExecutionStatus
    mock_exec_record = VisualAdaptationExecution(
        execution_id="vexec_test_123",
        plan_id=plan_id,
        spec_id=spec_id,
        video_id=video_id,
        provider="mock_veo",
        model="veo-3.1",
        status=VisualExecutionStatus.COMPLETED,
        refined_start_ms=24700,
        refined_end_ms=28700,
        effective_generation_start_ms=24700,
        effective_generation_end_ms=28700,
        effective_generation_duration_ms=4000,
        safecut_required_duration_ms=4000,
        provider_requested_duration_ms=5000,
        generated_video_path=source_clip,
    )
    mock_executor.execute_visual_adaptation = AsyncMock(return_value=mock_exec_record)

    orchestrator = SafeCutJobOrchestrator(
        job_repo=job_repo,
        event_service=event_service,
        video_repo=InMemoryVideoRepository(),
        transcript_repo=InMemoryTranscriptRepository(),
        scene_repo=InMemorySceneRepository(),
        detection_repo=InMemoryContentDetectionRepository(),
        narrative_repo=InMemoryNarrativeAnalysisRepository(),
        plan_repo=plan_repo,
        audio_execution_repo=InMemoryAdaptationExecutionRepository(),
        visual_execution_repo=InMemoryVisualAdaptationExecutionRepository(),
        visual_spec_repo=spec_repo,
        render_repo=InMemoryAdaptationRenderRepository(),
        visual_render_repo=InMemoryVisualRenderRepository(),
        video_intake_service=MagicMock(),
        source_media_cache=MagicMock(),
        video_intake_agent=MagicMock(),
        scene_agent=MagicMock(),
        indexing_service=MagicMock(),
        detection_service=MagicMock(),
        narrative_service=MagicMock(),
        planning_service=MagicMock(),
        visual_prep_service=mock_prep_service,
        refinement_service=refinement_service,
        visual_executor=mock_executor,
    )

    job = SafeCutJob(
        job_id="job_orch_refine",
        video_id=video_id,
        configuration=SafeCutJobConfig(),
    )
    await job_repo.save_job(job)

    # Run adaptation execution stage
    await orchestrator._execute_adaptations(job=job, plans=[plan])

    # 1. Verify spec was refined
    _, updated_spec = await spec_repo.find_spec_by_id(spec_id)
    assert updated_spec.raw_action_start_ms is not None
    assert updated_spec.refined_start_ms is not None
    assert updated_spec.refined_duration_ms < 12000

    # 2. Verify plan timestamps were updated to refined interval
    saved_plans = await plan_repo.get_plans(video_id)
    assert len(saved_plans) == 1
    updated_plan = saved_plans[0]
    assert updated_plan.original_start_ms == updated_spec.refined_start_ms
    assert updated_plan.original_end_ms == updated_spec.refined_end_ms
    assert updated_plan.refined_start_ms == updated_spec.refined_start_ms

    # 3. Verify emitted events
    events = await job_event_repo.get_events(job.job_id)
    event_types = [e.type for e in events]
    assert JobEventType.STAGE_PROGRESS in event_types
    assert JobEventType.TIMELINE_UPDATED in event_types

    progress_messages = [
        e.payload.get("message") for e in events if e.type == JobEventType.STAGE_PROGRESS and "message" in e.payload
    ]
    assert any("Locating the exact sensitive moment" in str(msg) or "Refining interval" in str(msg) for msg in progress_messages)
    assert any("Scanning candidate frames" in str(msg) for msg in progress_messages)
    assert any("Kiss on the porch localized to" in str(msg) or "localized to" in str(msg) or "Exact moment identified" in str(msg) for msg in progress_messages)

    # 4. Verify subsequent run with already refined spec REUSES refinement
    mock_gemini_spy = MagicMock(wraps=mock_gemini)
    refinement_service.gemini_service = mock_gemini_spy
    mock_gemini_spy.analyze_frame_sequence.reset_mock()

    # Re-run adaptations with the now-refined spec
    await orchestrator._execute_adaptations(job=job, plans=[updated_plan])
    # Gemini should NOT have been called again because refinement is already valid
    mock_gemini_spy.analyze_frame_sequence.assert_not_called()

