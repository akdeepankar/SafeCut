import os
import shutil
import pytest
import subprocess
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models.enums import (
    AdaptationPlanStatus,
    VisualExecutionStatus,
    ActionPointState,
    IntervalRefinementConfidence,
    ContentCategory,
    AdaptationStrategy,
)
from app.models.adaptation import AdaptationPlan
from app.models.visual_spec import (
    VisualGenerationSpec,
    VisualReferenceFrames,
    VisualCharacterSpec,
    FrameObservation,
)
from app.models.motion_storyboard import MotionStoryboard, MotionStoryboardState
from app.models.visual_execution import (
    VisualAdaptationExecution,
    VisualGenerationRequest,
    VisualValidationResult,
)
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.memory.visual_spec_repository import InMemoryVisualGenerationSpecRepository
from app.repositories.memory.visual_execution_repository import InMemoryVisualAdaptationExecutionRepository
from app.services.media_storage_service import MediaStorageService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.visual_frame_sampling_service import VisualFrameSamplingService
from app.services.gemini_visual_interval_service import GeminiVisualIntervalService
from app.services.visual_interval_refinement_service import VisualIntervalRefinementService
from app.services.black_frame_detector import BlackFrameDetector
from app.services.visual_conditioning_selector import VisualConditioningSelector
from app.services.motion_storyboard_service import MotionStoryboardService
from app.services.visual_keyframe_planner import VisualKeyframePlanner
from app.services.visual_generation_prompt_builder import VisualGenerationPromptBuilder
from app.services.visual_generation_provider import (
    SyntheticVisualGenerationProvider,
    IVisualGenerationProvider,
)
from app.services.visual_adaptation_validator import VisualAdaptationValidator
from app.services.visual_adaptation_executor import VisualAdaptationExecutor
from app.api import deps


def create_mock_video_file(path: str, duration_sec: float = 4.0, width: int = 720, height: int = 1280):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i", f"testsrc=duration={duration_sec:.3f}:size={width}x{height}:rate=24",
        "-f", "lavfi",
        "-i", f"sine=frequency=1000:duration={duration_sec:.3f}",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-shortest",
        path,
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)


@pytest.fixture
def mock_visual_executor_env(tmp_path):
    storage = MediaStorageService(base_media_dir=str(tmp_path / "media"))
    plan_repo = InMemoryAdaptationPlanRepository()
    spec_repo = InMemoryVisualGenerationSpecRepository()
    exec_repo = InMemoryVisualAdaptationExecutionRepository()

    video_id = "vid_f33ca12fcab1"
    plan_id = "plan_fbefa4fc242f"
    spec_id = "vspec_3f3d4e1fa75e"

    # Create dummy source video (duration 32s)
    source_dir = os.path.join(storage.base_dir, video_id, "source")
    os.makedirs(source_dir, exist_ok=True)
    source_video_path = os.path.join(source_dir, "source_video.mp4")
    create_mock_video_file(source_video_path, duration_sec=32.0)

    # Reference frames
    frames_dir = storage.get_visual_frames_dir(video_id, plan_id)
    os.makedirs(frames_dir, exist_ok=True)
    start_frame = storage.get_visual_frame_path(video_id, plan_id, "start")
    cmd_frame = ["ffmpeg", "-y", "-ss", "28.0", "-i", source_video_path, "-frames:v", "1", start_frame]
    subprocess.run(cmd_frame, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

    # Plan
    plan = AdaptationPlan(
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_001",
        category=ContentCategory.INTIMACY,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        status=AdaptationPlanStatus.ACTIVE,
        original_start_ms=20000,
        original_end_ms=32000,
        original_duration_ms=12000,
        original_content="A young man and a young woman share a romantic kiss.",
        adapted_start_ms=28100,
        adapted_end_ms=31000,
        instructions="Replace kiss with an emotional embrace.",
    )

    # Spec
    spec = VisualGenerationSpec(
        spec_id=spec_id,
        plan_id=plan_id,
        video_id=video_id,
        scene_id="scene_001",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_clip_path=source_video_path,
        source_start_ms=20000,
        source_end_ms=32000,
        source_duration_ms=12000,
        target_duration_ms=2900,
        refined_start_ms=28100,
        refined_end_ms=31000,
        raw_action_start_ms=28700,
        raw_action_end_ms=30400,
        refinement_confidence=IntervalRefinementConfidence.HIGH,
        refinement_rationale="Found precise kiss start at 28700ms and end at 30400ms.",
        refinement_observations=[],
        visual_complexity="MEDIUM",
        camera_motion="STATIC",
        lighting_style="WARM_NIGHT",
        requires_human_review=False,
        original_action="A young man and a young woman share a romantic kiss on a decorated porch.",
        replacement_action="A young man and a young woman step close and share a warm, emotionally meaningful embrace.",
        narrative_intent="Preserve genuine romantic connection and emotional commitment without explicit kissing.",
        characters=[
            VisualCharacterSpec(name="young man in maroon shirt"),
            VisualCharacterSpec(name="young woman in red dress"),
        ],
        wardrobe_requirements=["maroon shirt", "red dress"],
        location="decorated porch setting",
        lighting_requirements=["nighttime lighting", "warm string lights"],
        camera_requirements=["medium shot", "eye level"],
        emotional_requirements=["serious romantic devotion", "warm affection"],
        continuity_requirements=["maintain natural body movement", "preserve scene composition"],
        restricted_content_to_avoid=["kissing", "lip contact", "sexual touching"],
        reference_frames=VisualReferenceFrames(
            before=start_frame,
            start=start_frame,
            middle=None,
            end=None,
            after=None,
        ),
    )

    # Mock SourceMediaCacheService
    source_cache = MagicMock(spec=SourceMediaCacheService)
    source_cache.ensure_source_video = AsyncMock(return_value=source_video_path)

    # Refinement Service mock
    refinement_service = MagicMock(spec=VisualIntervalRefinementService)
    refinement_service.refine_interval_for_spec = AsyncMock(return_value=spec)

    detector = BlackFrameDetector()
    conditioning_selector = VisualConditioningSelector()
    storyboard_service = MotionStoryboardService()
    keyframe_planner = VisualKeyframePlanner()
    prompt_builder = VisualGenerationPromptBuilder()
    provider = SyntheticVisualGenerationProvider()
    validator = VisualAdaptationValidator()

    executor = VisualAdaptationExecutor(
        plan_repo=plan_repo,
        spec_repo=spec_repo,
        execution_repo=exec_repo,
        storage_service=storage,
        source_media_cache=source_cache,
        refinement_service=refinement_service,
        black_frame_detector=detector,
        conditioning_selector=conditioning_selector,
        storyboard_service=storyboard_service,
        keyframe_planner=keyframe_planner,
        prompt_builder=prompt_builder,
        provider=provider,
        validator=validator,
    )

    return {
        "storage": storage,
        "plan_repo": plan_repo,
        "spec_repo": spec_repo,
        "exec_repo": exec_repo,
        "source_cache": source_cache,
        "refinement_service": refinement_service,
        "detector": detector,
        "conditioning_selector": conditioning_selector,
        "storyboard_service": storyboard_service,
        "keyframe_planner": keyframe_planner,
        "prompt_builder": prompt_builder,
        "provider": provider,
        "validator": validator,
        "executor": executor,
        "video_id": video_id,
        "plan": plan,
        "spec": spec,
        "source_video_path": source_video_path,
    }


def test_motion_storyboard_creation():
    service = MotionStoryboardService()
    spec = VisualGenerationSpec(
        spec_id="vspec_test",
        plan_id="plan_test",
        video_id="vid_test",
        scene_id="s1",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_clip_path="/tmp/test.mp4",
        source_start_ms=20000,
        source_end_ms=32000,
        source_duration_ms=12000,
        target_duration_ms=2900,
        original_action="romantic kiss",
        replacement_action="warm embrace",
        narrative_intent="Preserve commitment",
    )
    storyboard = service._build_fallback_storyboard(spec)
    assert len(storyboard.states) == 5
    assert storyboard.action_goal == "ACTION_TRANSFORMATION"
    assert "both characters move their arms" in storyboard.required_motion
    assert "camera-only zoom" in storyboard.forbidden_motion
    assert storyboard.states[0].state_id == "STATE_1"
    assert storyboard.states[3].state_id == "STATE_4"


@pytest.mark.asyncio
async def test_visual_keyframe_planner(mock_visual_executor_env, tmp_path):
    env = mock_visual_executor_env
    planner = env["keyframe_planner"]
    spec = env["spec"]
    storyboard = env["storyboard_service"]._build_fallback_storyboard(spec)
    source_video = env["source_video_path"]
    out_dir = str(tmp_path / "keyframes")

    clean_ref_ts = [20000, 24000, 28000, 28600, 29000]  # 29000 is during kiss (raw_action_start_ms=28700)
    keyframe_plan = await planner.plan_keyframes(
        spec=spec,
        storyboard=storyboard,
        source_video_path=source_video,
        clean_reference_timestamps=clean_ref_ts,
        output_dir=out_dir,
    )
    assert len(keyframe_plan.keyframes) == 5
    assert keyframe_plan.keyframes[0].keyframe_id == "keyframe_1"
    # Ensure kissing timestamp 29000ms was filtered out of reference images
    assert not any("clean_ref_29000ms" in p for p in keyframe_plan.reference_image_paths)


def test_visual_generation_prompt_builder():
    builder = VisualGenerationPromptBuilder()
    spec = VisualGenerationSpec(
        spec_id="vspec_test",
        plan_id="plan_test",
        video_id="vid_test",
        scene_id="s1",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_clip_path="/tmp/test.mp4",
        source_start_ms=20000,
        source_end_ms=32000,
        source_duration_ms=12000,
        target_duration_ms=12000,
        original_action="A young man and a young woman share a romantic kiss.",
        replacement_action="The characters step close and share a warm emotional embrace.",
        narrative_intent="Preserve genuine romantic commitment.",
        characters=[
            VisualCharacterSpec(name="young man in maroon shirt"),
            VisualCharacterSpec(name="young woman in red dress"),
        ],
        wardrobe_requirements=["maroon shirt", "red dress"],
        location="decorated porch setting",
        lighting_requirements=["nighttime lighting", "string lights"],
        camera_requirements=["medium shot"],
        emotional_requirements=["serious romantic tone"],
        continuity_requirements=["Maintain body movement continuity."],
        restricted_content_to_avoid=["kissing", "lip contact", "sexualized touching"],
    )

    prompt = builder.build_prompt(spec=spec, attempt=1, retry_feedback="Avoid abrupt transition.")
    assert "young man in maroon shirt" in prompt
    assert "maroon shirt" in prompt
    assert "The PRIMARY TASK is a physical action change" in prompt
    assert "Their body poses must visibly change over time." in prompt
    assert "Do not create camera-only motion." in prompt
    assert "Do not show kissing or lip contact." in prompt
    assert "Correction required from previous attempt: Avoid abrupt transition." in prompt


def test_visual_conditioning_selector():
    selector = VisualConditioningSelector()
    observations = [
        {"timestamp_ms": 26000, "state": "BEFORE_ACTION", "confidence": 0.9, "description": "Standing on porch"},
        {"timestamp_ms": 27000, "state": "BEFORE_ACTION", "confidence": 0.95, "description": "Looking at each other"},
        {"timestamp_ms": 28000, "state": "APPROACH", "confidence": 0.9, "description": "Stepping closer"},
        {"timestamp_ms": 28600, "state": "APPROACH", "confidence": 0.98, "description": "Faces leaning in before contact"},
        {"timestamp_ms": 28700, "state": "ACTION_ACTIVE", "confidence": 0.99, "description": "Romantic kiss begins"},
        {"timestamp_ms": 30400, "state": "ACTION_ACTIVE", "confidence": 0.99, "description": "Romantic kiss continues"},
    ]

    spec = VisualGenerationSpec(
        spec_id="vspec_test",
        plan_id="plan_test",
        video_id="vid_test",
        scene_id="s1",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_clip_path="/tmp/test.mp4",
        source_start_ms=20000,
        source_end_ms=32000,
        source_duration_ms=12000,
        target_duration_ms=2300,
        refined_start_ms=28100,
        refined_end_ms=31000,
        raw_action_start_ms=28700,
        raw_action_end_ms=30400,
        original_action="romantic kiss",
        replacement_action="warm embrace",
        narrative_intent="Preserve commitment",
        refinement_observations=observations,
    )

    dec1 = selector.select_conditioning(spec, effective_start_ms=28100, effective_end_ms=30450, attempt=1)
    assert dec1.generation_mode == "FIRST_FRAME_ONLY"
    assert dec1.first_frame_ms == 28600
    assert dec1.last_frame_ms is None
    assert 28700 not in dec1.reference_frame_ms_list
    assert 30400 not in dec1.reference_frame_ms_list


@pytest.mark.asyncio
async def test_synthetic_visual_generation_provider(tmp_path):
    provider = SyntheticVisualGenerationProvider()
    out_path = str(tmp_path / "generated.mp4")
    req = VisualGenerationRequest(
        request_id="req_1",
        spec_id="vspec_1",
        plan_id="plan_1",
        video_id="vid_1",
        source_clip_path="/tmp/source.mp4",
        effective_start_ms=28100,
        effective_end_ms=30500,
        target_duration_ms=2400,
        original_action="kiss",
        replacement_action="embrace",
        narrative_intent="romance",
        generation_prompt="Generate embrace",
    )
    video_path, job_id, mode = await provider.generate_video(req, attempt=1, output_path=out_path)
    assert os.path.exists(video_path)
    assert job_id is not None
    assert mode is not None
    assert os.path.getsize(video_path) > 0


@pytest.mark.asyncio
async def test_visual_adaptation_validator_detects_camera_only_motion(tmp_path):
    validator = VisualAdaptationValidator()
    test_video = str(tmp_path / "camera_zoom_clip.mp4")
    create_mock_video_file(test_video, duration_sec=2.4)

    spec = VisualGenerationSpec(
        spec_id="vspec_1",
        plan_id="plan_1",
        video_id="vid_1",
        scene_id="s1",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_clip_path=test_video,
        source_start_ms=0,
        source_end_ms=2400,
        source_duration_ms=2400,
        target_duration_ms=2400,
        original_action="kiss",
        replacement_action="embrace",
        narrative_intent="romance",
    )

    # Gemini detects camera-only zoom / Ken Burns artifact
    with patch.object(validator, "_evaluate_with_gemini_sync") as mock_gemini:
        mock_gemini.return_value = {
            "audience_pass": True,
            "replacement_action_pass": False,
            "body_motion_pass": False,
            "body_motion_score": 0.15,
            "camera_only_motion_detected": True,
            "character_continuity_pass": True,
            "environment_continuity_pass": True,
            "narrative_pass": True,
            "issues": ["Digital zoom into static characters detected."],
            "score": 0.40,
        }
        res = await validator.validate_generated_clip(test_video, spec, target_duration_ms=2400)
        assert res.camera_only_motion_detected is True
        assert res.body_motion_pass is False
        assert res.overall_pass is False


@pytest.mark.asyncio
async def test_visual_adaptation_executor_end_to_end(mock_visual_executor_env):
    env = mock_visual_executor_env
    executor = env["executor"]
    plan_repo = env["plan_repo"]
    spec_repo = env["spec_repo"]
    plan = env["plan"]
    spec = env["spec"]

    await plan_repo.save_plans(plan.video_id, [plan])
    await spec_repo.save_spec(spec.video_id, spec)

    with patch.object(executor.validator, "_evaluate_with_gemini_sync") as mock_gemini:
        mock_gemini.return_value = {
            "audience_pass": True,
            "replacement_action_pass": True,
            "body_motion_pass": True,
            "body_motion_score": 0.95,
            "camera_only_motion_detected": False,
            "character_continuity_pass": True,
            "environment_continuity_pass": True,
            "narrative_pass": True,
            "issues": [],
            "score": 0.95,
        }

        # 1. First execution
        exec_res = await executor.execute_visual_adaptation(plan_id=plan.plan_id, force=False)
        assert exec_res.status == VisualExecutionStatus.COMPLETED
        assert exec_res.generated_video_path is not None
        assert os.path.exists(exec_res.generated_video_path)
        assert exec_res.preview_path is not None
        assert os.path.exists(exec_res.preview_path)
        assert exec_res.attempt_count == 1
        assert exec_res.validation_result.overall_pass is True
        assert exec_res.generation_goal == "ACTION_TRANSFORMATION"
        assert exec_res.provider_suitable is True

        # 2. Second execution without force -> Reuses existing completed execution
        reuse_res = await executor.execute_visual_adaptation(plan_id=plan.plan_id, force=False)
        assert reuse_res.execution_id == exec_res.execution_id


@pytest.mark.asyncio
async def test_visual_adaptation_executor_fallback_on_camera_zoom(mock_visual_executor_env):
    env = mock_visual_executor_env
    executor = env["executor"]
    plan_repo = env["plan_repo"]
    spec_repo = env["spec_repo"]
    plan = env["plan"]
    spec = env["spec"]

    await plan_repo.save_plans(plan.video_id, [plan])
    await spec_repo.save_spec(spec.video_id, spec)

    # Mock validator returning camera zoom error across attempts
    failing_val_result = VisualValidationResult(
        media_pass=True,
        audience_pass=True,
        replacement_action_pass=False,
        body_motion_pass=False,
        body_motion_score=0.2,
        camera_only_motion_detected=True,
        character_continuity_pass=True,
        environment_continuity_pass=True,
        narrative_pass=True,
        timing_pass=True,
        overall_pass=False,
        issues=["Camera-only motion detected."],
    )
    executor.validator.validate_generated_clip = AsyncMock(return_value=failing_val_result)

    exec_res = await executor.execute_visual_adaptation(plan_id=plan.plan_id, force=True)
    assert exec_res.status == VisualExecutionStatus.HUMAN_REVIEW
    assert exec_res.attempt_count == 3
    assert exec_res.provider_suitable is False
    assert exec_res.failure_reason == "PROVIDER_UNABLE_TO_PERFORM_ACTION_TRANSFORMATION"


@pytest.mark.asyncio
async def test_api_visual_execution_endpoints(mock_visual_executor_env):
    env = mock_visual_executor_env
    plan_repo = env["plan_repo"]
    spec_repo = env["spec_repo"]
    exec_repo = env["exec_repo"]
    executor = env["executor"]
    plan = env["plan"]
    spec = env["spec"]

    await plan_repo.save_plans(plan.video_id, [plan])
    await spec_repo.save_spec(spec.video_id, spec)

    app.dependency_overrides[deps.get_adaptation_plan_repository] = lambda: plan_repo
    app.dependency_overrides[deps.get_visual_generation_spec_repository] = lambda: spec_repo
    app.dependency_overrides[deps.get_visual_adaptation_execution_repository] = lambda: exec_repo
    app.dependency_overrides[deps.get_visual_adaptation_executor] = lambda: executor

    try:
        with patch.object(executor.validator, "_evaluate_with_gemini_sync") as mock_gemini:
            mock_gemini.return_value = {
                "audience_pass": True,
                "replacement_action_pass": True,
                "body_motion_pass": True,
                "body_motion_score": 0.95,
                "camera_only_motion_detected": False,
                "character_continuity_pass": True,
                "environment_continuity_pass": True,
                "narrative_pass": True,
                "issues": [],
                "score": 0.95,
            }
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                post_resp = await ac.post(f"/api/adaptations/{plan.plan_id}/execute-visual")
                assert post_resp.status_code == 200
                data = post_resp.json()
                assert data["plan_id"] == plan.plan_id
                assert data["status"] == "COMPLETED"
                assert data["generation_goal"] == "ACTION_TRANSFORMATION"
                assert data["provider_suitable"] is True
                execution_id = data["execution_id"]
                preview_url = data["preview_url"]
                assert preview_url == f"/api/visual-executions/{execution_id}/preview"

                get_resp = await ac.get(f"/api/visual-executions/{execution_id}")
                assert get_resp.status_code == 200
                get_data = get_resp.json()
                assert get_data["execution_id"] == execution_id
                assert get_data["status"] == "COMPLETED"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_veo_provider_configuration_and_client():
    from app.services.visual_generation_provider import VertexAIVeoGenerationProvider
    from app.config.settings import settings

    provider = VertexAIVeoGenerationProvider()
    assert provider.location == "us-central1"
    assert provider.model_name == "veo-3.1-generate-001"
    assert provider.allow_synthetic_fallback is False
    assert provider.fallback is None

    # Verify client instantiation specifies Veo regional location
    with patch("google.genai.Client") as mock_client_cls:
        client = provider._get_genai_client()
        mock_client_cls.assert_called_once_with(
            vertexai=True,
            project=settings.google_cloud_project,
            location="us-central1",
        )


@pytest.mark.asyncio
async def test_veo_provider_raises_on_failure_without_synthetic_fallback(tmp_path):
    from app.services.visual_generation_provider import (
        VertexAIVeoGenerationProvider,
        VisualGenerationError,
    )

    provider = VertexAIVeoGenerationProvider(
        location="us-central1",
        model_name="veo-3.1-generate-001",
        allow_synthetic_fallback=False,
    )
    out_path = str(tmp_path / "veo_fail.mp4")
    req = VisualGenerationRequest(
        request_id="req_fail",
        spec_id="vspec_fail",
        plan_id="plan_fail",
        video_id="vid_fail",
        source_clip_path="/tmp/source.mp4",
        effective_start_ms=1000,
        effective_end_ms=4000,
        target_duration_ms=3000,
        original_action="kiss",
        replacement_action="embrace",
        narrative_intent="romance",
        generation_prompt="Generate embrace",
    )

    with patch.object(provider, "_get_genai_client") as mock_client_getter:
        mock_client = MagicMock()
        mock_client.models.generate_videos.side_effect = Exception("404 NOT_FOUND: veo-3.1-generate-001 not found in region")
        mock_client_getter.return_value = mock_client

        with pytest.raises(VisualGenerationError) as exc_info:
            await provider.generate_video(req, attempt=1, output_path=out_path)
        assert "All Veo models" in str(exc_info.value) or "failed" in str(exc_info.value).lower()
        assert not os.path.exists(out_path)


@pytest.mark.asyncio
async def test_veo_provider_real_model_fallback(tmp_path):
    from app.services.visual_generation_provider import VertexAIVeoGenerationProvider

    provider = VertexAIVeoGenerationProvider(
        location="us-central1",
        model_name="veo-3.1-generate-001",
        fallback_models=["veo-3.1-fast-generate-001"],
        allow_synthetic_fallback=False,
    )
    out_path = str(tmp_path / "veo_real_fallback.mp4")
    req = VisualGenerationRequest(
        request_id="req_real",
        spec_id="vspec_real",
        plan_id="plan_real",
        video_id="vid_real",
        source_clip_path="/tmp/source.mp4",
        effective_start_ms=1000,
        effective_end_ms=4000,
        target_duration_ms=3000,
        original_action="kiss",
        replacement_action="embrace",
        narrative_intent="romance",
        generation_prompt="Generate embrace",
    )

    with patch.object(provider, "_get_genai_client") as mock_client_getter:
        mock_client = MagicMock()
        # Primary model fails, fallback model succeeds
        mock_op = MagicMock()
        mock_op.name = "operations/veo_op_123"
        mock_op.done = True
        mock_response = MagicMock()
        mock_video_item = MagicMock()
        mock_video_item.video.video_bytes = b"FAKE_VEO_VIDEO_DATA"
        mock_response.generated_videos = [mock_video_item]
        mock_op.response = mock_response

        def mock_generate_videos(model, **kwargs):
            if model == "veo-3.1-generate-001":
                raise Exception("404 NOT_FOUND: model deprecated")
            elif model == "veo-3.1-fast-generate-001":
                return mock_op
            raise ValueError(f"Unexpected model {model}")

        mock_client.models.generate_videos.side_effect = mock_generate_videos
        mock_client_getter.return_value = mock_client

        video_path, job_id, mode = await provider.generate_video(req, attempt=1, output_path=out_path)
        assert os.path.exists(video_path)
        assert job_id == "operations/veo_op_123"
        with open(video_path, "rb") as f:
            assert f.read() == b"FAKE_VEO_VIDEO_DATA"


@pytest.mark.asyncio
async def test_veo_provider_explicit_synthetic_fallback(tmp_path):
    from app.services.visual_generation_provider import VertexAIVeoGenerationProvider

    provider = VertexAIVeoGenerationProvider(
        location="us-central1",
        model_name="veo-3.1-generate-001",
        allow_synthetic_fallback=True,
    )
    assert provider.fallback is not None

    out_path = str(tmp_path / "explicit_fallback.mp4")
    req = VisualGenerationRequest(
        request_id="req_synth",
        spec_id="vspec_synth",
        plan_id="plan_synth",
        video_id="vid_synth",
        source_clip_path="/tmp/source.mp4",
        effective_start_ms=1000,
        effective_end_ms=4000,
        target_duration_ms=3000,
        original_action="kiss",
        replacement_action="embrace",
        narrative_intent="romance",
        generation_prompt="Generate embrace",
    )

    with patch.object(provider, "_get_genai_client", return_value=None):
        video_path, job_id, mode = await provider.generate_video(req, attempt=1, output_path=out_path)
        assert os.path.exists(video_path)
        assert os.path.getsize(video_path) > 0


def test_veo_duration_selection_mapping():
    from app.services.visual_generation_provider import (
        VertexAIVeoGenerationProvider,
        UnsupportedProviderDurationError,
    )

    provider = VertexAIVeoGenerationProvider()

    # Smallest supported duration >= required_seconds from [4, 6, 8]
    assert provider.select_supported_duration(2340) == 4
    assert provider.select_supported_duration(3800) == 4
    assert provider.select_supported_duration(4000) == 4
    assert provider.select_supported_duration(4100) == 6
    assert provider.select_supported_duration(4400) == 6
    assert provider.select_supported_duration(5700) == 6
    assert provider.select_supported_duration(6000) == 6
    assert provider.select_supported_duration(6100) == 8
    assert provider.select_supported_duration(6400) == 8
    assert provider.select_supported_duration(8000) == 8

    with pytest.raises(UnsupportedProviderDurationError):
        provider.select_supported_duration(8100)

    with pytest.raises(UnsupportedProviderDurationError):
        provider.select_supported_duration(12000)


def test_load_image_for_veo(tmp_path):
    from app.services.visual_generation_provider import (
        load_image_for_veo,
        InvalidProviderImageError,
    )

    # Valid JPG
    jpg_file = tmp_path / "frame_028600.jpg"
    jpg_file.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 20)
    img_obj, meta = load_image_for_veo(str(jpg_file))
    assert meta["mime_type"] == "image/jpeg"
    assert meta["filename"] == "frame_028600.jpg"
    assert meta["size_bytes"] == 24
    assert getattr(img_obj, "mime_type", None) == "image/jpeg"

    # Valid JPEG
    jpeg_file = tmp_path / "frame_028600.jpeg"
    jpeg_file.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 10)
    img_obj2, meta2 = load_image_for_veo(str(jpeg_file))
    assert meta2["mime_type"] == "image/jpeg"

    # Valid PNG
    png_file = tmp_path / "frame_028600.png"
    png_file.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)
    img_obj3, meta3 = load_image_for_veo(str(png_file))
    assert meta3["mime_type"] == "image/png"

    # Missing file
    with pytest.raises(InvalidProviderImageError):
        load_image_for_veo(str(tmp_path / "non_existent.jpg"))

    # Unsupported extension
    bmp_file = tmp_path / "frame_028600.bmp"
    bmp_file.write_bytes(b"BM" + b"\x00" * 10)
    with pytest.raises(InvalidProviderImageError):
        load_image_for_veo(str(bmp_file))

    # Empty file
    empty_file = tmp_path / "empty.jpg"
    empty_file.write_bytes(b"")
    with pytest.raises(InvalidProviderImageError):
        load_image_for_veo(str(empty_file))


@pytest.mark.asyncio
async def test_generated_clip_timing_service_trim(tmp_path):
    from app.services.generated_clip_timing_service import GeneratedClipTimingService

    timing_service = GeneratedClipTimingService()
    raw_video = str(tmp_path / "veo_raw_4s.mp4")
    trimmed_video = str(tmp_path / "trimmed_2340ms.mp4")

    # Create 4.0s mock video
    create_mock_video_file(raw_video, duration_sec=4.0)
    probe_raw = timing_service.probe_video_duration_ms(raw_video)
    assert 3900 <= probe_raw <= 4200

    # Trim to 2340ms
    out_path, trimmed_dur, offset = await timing_service.trim_and_conform_generated_clip(
        provider_output_path=raw_video,
        target_duration_ms=2340,
        output_path=trimmed_video,
    )
    assert os.path.exists(out_path)
    assert 2200 <= trimmed_dur <= 2500
    assert offset == 0


@pytest.mark.asyncio
async def test_veo_provider_image_mime_types_passed(tmp_path):
    from app.services.visual_generation_provider import VertexAIVeoGenerationProvider

    provider = VertexAIVeoGenerationProvider(
        location="us-central1",
        model_name="veo-3.1-generate-001",
        allow_synthetic_fallback=False,
    )

    frame_path = str(tmp_path / "frame_028600.jpg")
    with open(frame_path, "wb") as f:
        f.write(b"\xff\xd8\xff\xe0" + b"\x00" * 50)

    out_path = str(tmp_path / "veo_mime_out.mp4")
    req = VisualGenerationRequest(
        request_id="req_mime",
        spec_id="vspec_mime",
        plan_id="plan_mime",
        video_id="vid_mime",
        source_clip_path="/tmp/source.mp4",
        effective_start_ms=28600,
        effective_end_ms=30940,
        target_duration_ms=2340,
        generation_mode="FIRST_FRAME_ONLY",
        first_frame_path=frame_path,
        original_action="kiss",
        replacement_action="embrace",
        narrative_intent="romance",
        generation_prompt="Warm emotional embrace without kissing",
    )

    with patch.object(provider, "_get_genai_client") as mock_client_getter:
        mock_client = MagicMock()
        mock_op = MagicMock()
        mock_op.name = "operations/veo_mime_op"
        mock_op.done = True
        mock_video_item = MagicMock()
        mock_video_item.video.video_bytes = b"MIME_VERIFIED_VEO_VIDEO"
        mock_response = MagicMock()
        mock_response.generated_videos = [mock_video_item]
        mock_op.response = mock_response

        passed_kwargs = {}

        def mock_generate_videos(model, **kwargs):
            passed_kwargs.update(kwargs)
            return mock_op

        mock_client.models.generate_videos.side_effect = mock_generate_videos
        mock_client_getter.return_value = mock_client

        vpath, jid, mode = await provider.generate_video(req, attempt=1, output_path=out_path)
        assert os.path.exists(vpath)
        assert "image" in passed_kwargs
        image_arg = passed_kwargs["image"]
        assert getattr(image_arg, "mime_type", None) == "image/jpeg"
        assert passed_kwargs["config"].duration_seconds == 4


