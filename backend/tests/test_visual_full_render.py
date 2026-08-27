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
    VisualRenderStatus,
    TimingFit,
    ContentCategory,
    AdaptationStrategy,
)
from app.models.adaptation import AdaptationPlan
from app.models.visual_spec import VisualGenerationSpec, VisualCharacterSpec
from app.models.visual_execution import VisualAdaptationExecution, VisualValidationResult
from app.models.visual_render import VisualAdaptationRender, VisualFullRenderValidationResult
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.memory.visual_execution_repository import InMemoryVisualAdaptationExecutionRepository
from app.repositories.memory.visual_render_repository import InMemoryVisualRenderRepository
from app.services.media_storage_service import MediaStorageService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.visual_timing_service import VisualTimingService
from app.services.visual_full_render_validator import VisualFullRenderValidator
from app.services.visual_full_render_service import VisualFullRenderService
from app.api import deps


def create_mock_video_with_audio(path: str, duration_sec: float = 4.0, width: int = 720, height: int = 1280):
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
def mock_visual_render_env(tmp_path):
    storage = MediaStorageService(base_media_dir=str(tmp_path / "media"))
    plan_repo = InMemoryAdaptationPlanRepository()
    exec_repo = InMemoryVisualAdaptationExecutionRepository()
    render_repo = InMemoryVisualRenderRepository()

    video_id = "vid_f33ca12fcab1"
    plan_id = "plan_fbefa4fc242f"
    execution_id = "vexec_test_123"

    # Create dummy source video (duration 32.0s)
    source_dir = os.path.join(storage.base_dir, video_id, "source")
    os.makedirs(source_dir, exist_ok=True)
    source_video_path = os.path.join(source_dir, "source_video.mp4")
    create_mock_video_with_audio(source_video_path, duration_sec=32.0)

    # Create dummy generated replacement clip (duration 2.34s)
    gen_dir = storage.get_visual_generated_dir(video_id)
    os.makedirs(gen_dir, exist_ok=True)
    gen_video_path = os.path.join(gen_dir, f"generated_{execution_id}.mp4")
    create_mock_video_with_audio(gen_video_path, duration_sec=2.34)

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
        original_content="A romantic kiss on a porch.",
        adapted_start_ms=28100,
        adapted_end_ms=30440,
        instructions="Replace kiss with warm embrace.",
    )

    # Execution
    execution = VisualAdaptationExecution(
        execution_id=execution_id,
        spec_id="vspec_3f3d4e1fa75e",
        plan_id=plan_id,
        video_id=video_id,
        status=VisualExecutionStatus.COMPLETED,
        provider="vertex_ai_veo",
        model="veo-3.1-generate-preview",
        generation_mode="FIRST_FRAME_ONLY",
        generation_goal="ACTION_TRANSFORMATION",
        refined_start_ms=28700,
        refined_end_ms=30400,
        effective_generation_start_ms=28100,
        effective_generation_end_ms=30440,
        effective_generation_duration_ms=2340,
        generated_video_path=gen_video_path,
        attempt_count=1,
        provider_suitable=True,
        validation_result=VisualValidationResult(
            media_pass=True,
            audience_pass=True,
            replacement_action_pass=True,
            character_continuity_pass=True,
            environment_continuity_pass=True,
            narrative_pass=True,
            timing_pass=True,
            overall_pass=True,
        ),
    )

    source_cache = MagicMock(spec=SourceMediaCacheService)
    source_cache.ensure_source_video = AsyncMock(return_value=source_video_path)

    timing_service = VisualTimingService()
    validator = VisualFullRenderValidator()

    render_service = VisualFullRenderService(
        execution_repo=exec_repo,
        render_repo=render_repo,
        plan_repo=plan_repo,
        storage_service=storage,
        source_media_cache=source_cache,
        timing_service=timing_service,
        validator=validator,
    )

    return {
        "storage": storage,
        "plan_repo": plan_repo,
        "exec_repo": exec_repo,
        "render_repo": render_repo,
        "source_cache": source_cache,
        "timing_service": timing_service,
        "validator": validator,
        "render_service": render_service,
        "video_id": video_id,
        "plan": plan,
        "execution": execution,
        "source_video_path": source_video_path,
        "gen_video_path": gen_video_path,
    }


def test_visual_timing_service(tmp_path):
    service = VisualTimingService()
    test_clip = str(tmp_path / "test_clip.mp4")
    create_mock_video_with_audio(test_clip, duration_sec=2.34)

    # 1. Duration probing
    dur_ms = service.probe_video_duration_ms(test_clip)
    assert 2200 <= dur_ms <= 2500

    # 2. Timing fit analysis
    fit_good, ratio_good, _ = service.analyze_duration_fit(actual_duration_ms=2340, target_duration_ms=2340)
    assert fit_good == TimingFit.GOOD
    assert ratio_good == 1.0

    fit_acc, ratio_acc, _ = service.analyze_duration_fit(actual_duration_ms=2600, target_duration_ms=2340)
    assert fit_acc in (TimingFit.GOOD, TimingFit.ACCEPTABLE)

    fit_poor, _, _ = service.analyze_duration_fit(actual_duration_ms=5000, target_duration_ms=2340)
    assert fit_poor == TimingFit.POOR


@pytest.mark.asyncio
async def test_visual_timing_service_fitting(tmp_path):
    service = VisualTimingService()
    in_clip = str(tmp_path / "in_clip.mp4")
    out_clip = str(tmp_path / "out_clip.mp4")
    create_mock_video_with_audio(in_clip, duration_sec=3.0, width=640, height=480)

    # Fit 3.0s clip to 2.0s at 720x1280
    await service.fit_clip_to_duration(
        generated_clip_path=in_clip,
        target_duration_ms=2000,
        output_path=out_clip,
        target_width=720,
        target_height=1280,
        target_fps=24.0,
    )
    assert os.path.exists(out_clip)
    fitted_dur = service.probe_video_duration_ms(out_clip)
    assert 1900 <= fitted_dur <= 2100


def test_visual_full_render_validator(tmp_path):
    validator = VisualFullRenderValidator(duration_tolerance_ms=500)
    src_video = str(tmp_path / "src.mp4")
    rendered_video = str(tmp_path / "rendered.mp4")
    create_mock_video_with_audio(src_video, duration_sec=10.0)
    create_mock_video_with_audio(rendered_video, duration_sec=10.0)

    val_res = validator.validate_render(
        output_path=rendered_video,
        source_video_path=src_video,
        replacement_start_ms=4000,
        replacement_end_ms=6000,
        expected_duration_ms=10000,
    )
    assert val_res.is_valid is True
    assert val_res.video_stream_valid is True
    assert val_res.audio_stream_valid is True
    assert val_res.duration_valid is True
    assert val_res.overall_pass is True


@pytest.mark.asyncio
async def test_visual_full_render_service_end_to_end(mock_visual_render_env):
    env = mock_visual_render_env
    render_service = env["render_service"]
    plan_repo = env["plan_repo"]
    exec_repo = env["exec_repo"]
    render_repo = env["render_repo"]
    plan = env["plan"]
    execution = env["execution"]

    await plan_repo.save_plans(plan.video_id, [plan])
    await exec_repo.save_execution(execution.video_id, execution)

    # 1. First execution -> creates full-length render
    render = await render_service.render_full_visual_adaptation(execution_id=execution.execution_id, force=False)
    assert render.status == VisualRenderStatus.COMPLETED
    assert render.output_path is not None
    assert os.path.exists(render.output_path)
    assert render.replacement_start_ms == 28100
    assert render.replacement_end_ms == 30440
    assert 31500 <= render.original_duration_ms <= 32500
    assert render.validation_result.overall_pass is True
    assert render.provider == "vertex_ai_veo"
    assert render.model == "veo-3.1-generate-preview"
    assert render.generation_mode == "FIRST_FRAME_ONLY"

    # 2. Second render without force -> reuses existing render
    reuse_render = await render_service.render_full_visual_adaptation(execution_id=execution.execution_id, force=False)
    assert reuse_render.render_id == render.render_id

    # 3. Third render with force -> generates new render
    force_render = await render_service.render_full_visual_adaptation(execution_id=execution.execution_id, force=True)
    assert force_render.render_id != render.render_id
    assert force_render.status == VisualRenderStatus.COMPLETED


@pytest.mark.asyncio
async def test_api_visual_render_endpoints(mock_visual_render_env):
    env = mock_visual_render_env
    plan_repo = env["plan_repo"]
    exec_repo = env["exec_repo"]
    render_repo = env["render_repo"]
    render_service = env["render_service"]
    plan = env["plan"]
    execution = env["execution"]

    await plan_repo.save_plans(plan.video_id, [plan])
    await exec_repo.save_execution(execution.video_id, execution)

    app.dependency_overrides[deps.get_adaptation_plan_repository] = lambda: plan_repo
    app.dependency_overrides[deps.get_visual_adaptation_execution_repository] = lambda: exec_repo
    app.dependency_overrides[deps.get_visual_render_repository] = lambda: render_repo
    app.dependency_overrides[deps.get_visual_full_render_service] = lambda: render_service

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # 1. POST /api/visual-executions/{execution_id}/render
            post_resp = await ac.post(f"/api/visual-executions/{execution.execution_id}/render")
            assert post_resp.status_code == 200
            data = post_resp.json()
            assert data["execution_id"] == execution.execution_id
            assert data["status"] == "COMPLETED"
            assert data["provider"] == "vertex_ai_veo"
            render_id = data["render_id"]
            output_url = data["output_url"]
            assert output_url == f"/api/visual-renders/{render_id}/output"

            # 2. GET /api/visual-renders/{render_id}
            get_resp = await ac.get(f"/api/visual-renders/{render_id}")
            assert get_resp.status_code == 200
            get_data = get_resp.json()
            assert get_data["render_id"] == render_id
            assert get_data["status"] == "COMPLETED"

            # 3. GET /api/visual-renders/{render_id}/output
            stream_resp = await ac.get(f"/api/visual-renders/{render_id}/output")
            assert stream_resp.status_code == 200
            assert stream_resp.headers["content-type"] == "video/mp4"
            assert len(stream_resp.content) > 0
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_human_review_approval_and_render_workflow(mock_visual_render_env):
    env = mock_visual_render_env
    plan_repo = env["plan_repo"]
    exec_repo = env["exec_repo"]
    render_repo = env["render_repo"]
    render_service = env["render_service"]
    plan = env["plan"]
    
    # Create an execution in HUMAN_REVIEW status
    hr_execution = VisualAdaptationExecution(
        execution_id="vexec_a31370bb1af6",
        spec_id="vspec_3f3d4e1fa75e",
        plan_id=plan.plan_id,
        video_id=plan.video_id,
        status=VisualExecutionStatus.HUMAN_REVIEW,
        provider="vertex_ai_veo",
        model="veo-3.1-generate-preview",
        generation_mode="FIRST_FRAME_ONLY",
        generation_goal="ACTION_TRANSFORMATION",
        refined_start_ms=28700,
        refined_end_ms=30400,
        effective_generation_start_ms=28100,
        effective_generation_end_ms=30440,
        effective_generation_duration_ms=2340,
        generated_video_path=env["gen_video_path"],
        attempt_count=3,
        provider_suitable=False,
        failure_reason="Failed automatic body motion validation after 3 attempts.",
        validation_result=VisualValidationResult(
            media_pass=True,
            audience_pass=False,
            replacement_action_pass=False,
            character_continuity_pass=True,
            environment_continuity_pass=True,
            narrative_pass=False,
            timing_pass=True,
            body_motion_pass=False,
            camera_only_motion_detected=True,
            overall_pass=False,
            issues=["Veo performed camera zoom instead of requested embrace."],
        ),
        render_approved=False,
    )

    await plan_repo.save_plans(plan.video_id, [plan])
    await exec_repo.save_execution(hr_execution.video_id, hr_execution)

    app.dependency_overrides[deps.get_adaptation_plan_repository] = lambda: plan_repo
    app.dependency_overrides[deps.get_visual_adaptation_execution_repository] = lambda: exec_repo
    app.dependency_overrides[deps.get_visual_render_repository] = lambda: render_repo
    app.dependency_overrides[deps.get_visual_full_render_service] = lambda: render_service

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # 1. Attempt rendering unapproved HUMAN_REVIEW -> Rejected
            render_resp_unapproved = await ac.post(f"/api/visual-executions/{hr_execution.execution_id}/render")
            assert render_resp_unapproved.status_code == 400
            assert "has not been approved for rendering" in render_resp_unapproved.json()["detail"]

            # 2. Submit REJECT review
            reject_resp = await ac.post(
                f"/api/visual-executions/{hr_execution.execution_id}/review",
                json={"action": "REJECT", "note": "Quality is unacceptable."},
            )
            assert reject_resp.status_code == 200
            rej_data = reject_resp.json()
            assert rej_data["status"] == "HUMAN_REVIEW"
            assert rej_data["human_review_status"] == "REJECTED"
            assert rej_data["render_approved"] is False

            # Render still blocked
            render_resp_rejected = await ac.post(f"/api/visual-executions/{hr_execution.execution_id}/render")
            assert render_resp_rejected.status_code == 400

            # 3. Submit APPROVE review
            approve_resp = await ac.post(
                f"/api/visual-executions/{hr_execution.execution_id}/review",
                json={"action": "APPROVE", "note": "Approved for pipeline testing despite visual quality."},
            )
            assert approve_resp.status_code == 200
            appr_data = approve_resp.json()
            assert appr_data["status"] == "HUMAN_REVIEW"
            assert appr_data["human_review_status"] == "APPROVED"
            assert appr_data["human_review_note"] == "Approved for pipeline testing despite visual quality."
            assert appr_data["human_reviewed_at"] is not None
            assert appr_data["render_approved"] is True
            # Check auditability preserved
            assert appr_data["failure_reason"] == "Failed automatic body motion validation after 3 attempts."
            assert appr_data["validation_result"]["overall_pass"] is False

            # 4. GET /api/visual-executions/{execution_id}
            get_exec_resp = await ac.get(f"/api/visual-executions/{hr_execution.execution_id}")
            assert get_exec_resp.status_code == 200
            get_exec_data = get_exec_resp.json()
            assert get_exec_data["status"] == "HUMAN_REVIEW"
            assert get_exec_data["human_review_status"] == "APPROVED"
            assert get_exec_data["render_approved"] is True

            # 5. POST /api/visual-executions/{execution_id}/render now succeeds!
            render_resp_approved = await ac.post(f"/api/visual-executions/{hr_execution.execution_id}/render")
            assert render_resp_approved.status_code == 200
            render_data = render_resp_approved.json()
            assert render_data["status"] == "COMPLETED"
            assert render_data["execution_id"] == hr_execution.execution_id
            render_id = render_data["render_id"]

            # 6. GET /api/visual-renders/{render_id}
            get_render_resp = await ac.get(f"/api/visual-renders/{render_id}")
            assert get_render_resp.status_code == 200
            assert get_render_resp.json()["status"] == "COMPLETED"
    finally:
        app.dependency_overrides.clear()

