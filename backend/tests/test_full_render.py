import os
import subprocess
import tempfile
import pytest
import shutil
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models.enums import (
    VideoStatus,
    VideoSource,
    AdaptationStrategy,
    ExecutionStatus,
    AdaptationRenderStatus,
    ContentCategory,
)
from app.models.video import VideoRecord
from app.models.execution import AdaptationExecution, ValidationResult
from app.models.render import AdaptationRender, RenderResponse
from app.services.media_storage_service import MediaStorageService
from app.services.full_render_validator import FullRenderValidator
from app.services.full_render_service import FullRenderService
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.execution_repository import InMemoryAdaptationExecutionRepository
from app.repositories.memory.render_repository import InMemoryAdaptationRenderRepository
from app.api.deps import (
    get_video_repository,
    get_adaptation_execution_repository,
    get_adaptation_render_repository,
    get_full_render_service,
)


def _create_synthetic_mp4(output_path: str, duration_sec: float = 6.0, width: int = 640, height: int = 360) -> None:
    """Generates a synthetic MP4 with test video pattern and audio tone."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i", f"testsrc=duration={duration_sec}:size={width}x{height}:rate=24",
        "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={duration_sec}",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        output_path,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to generate synthetic video: {res.stderr.decode('utf-8', errors='ignore')}")


def _create_synthetic_wav(output_path: str, duration_sec: float = 6.0) -> None:
    """Generates a synthetic WAV audio track with audible tone."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i", f"sine=frequency=880:duration={duration_sec}",
        "-c:a", "pcm_s16le",
        output_path,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to generate synthetic audio: {res.stderr.decode('utf-8', errors='ignore')}")


@pytest.fixture
def temp_media_dir():
    temp_dir = tempfile.mkdtemp(prefix="safecut_render_test_")
    yield temp_dir
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)


@pytest.mark.asyncio
async def test_missing_execution_raises_error(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    service = FullRenderService(
        render_repo=InMemoryAdaptationRenderRepository(),
        execution_repo=InMemoryAdaptationExecutionRepository(),
        video_repo=InMemoryVideoRepository(),
        storage_service=storage,
    )
    with pytest.raises(ValueError, match="Execution 'non_existent_exec' not found"):
        await service.render_execution("non_existent_exec")


@pytest.mark.asyncio
async def test_incomplete_execution_raises_error(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    exec_repo = InMemoryAdaptationExecutionRepository()
    video_id = "vid_inc_01"
    
    execution = AdaptationExecution(
        execution_id="exec_pending",
        plan_id="plan_01",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.PENDING,
        planned_start_ms=1000,
        planned_end_ms=2000,
        target_duration_ms=1000,
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=InMemoryAdaptationRenderRepository(),
        execution_repo=exec_repo,
        video_repo=InMemoryVideoRepository(),
        storage_service=storage,
    )
    with pytest.raises(ValueError, match="is not COMPLETED"):
        await service.render_execution("exec_pending")


@pytest.mark.asyncio
async def test_missing_source_assets_raises_error(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    exec_repo = InMemoryAdaptationExecutionRepository()
    video_repo = InMemoryVideoRepository()
    video_id = "vid_missing_assets"

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_01",
        title="Test",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=6000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    execution = AdaptationExecution(
        execution_id="exec_ready",
        plan_id="plan_01",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.COMPLETED,
        planned_start_ms=1000,
        planned_end_ms=2000,
        target_duration_ms=1000,
        blended_audio_path="/path/does/not/exist.wav",
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=InMemoryAdaptationRenderRepository(),
        execution_repo=exec_repo,
        video_repo=video_repo,
        storage_service=storage,
    )
    with pytest.raises(FileNotFoundError, match="Blended audio file not found"):
        await service.render_execution("exec_ready")


@pytest.mark.asyncio
async def test_full_render_service_success_and_duration_preservation(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_full_01"
    storage.ensure_video_media_dirs(video_id)

    # 1. Prepare authentic 6.0s source video and blended audio
    source_video = storage.get_source_video_path(video_id)
    blended_audio = storage.get_blended_audio_path(video_id, "plan_01", "exec_full_01")
    _create_synthetic_mp4(source_video, duration_sec=6.0, width=640, height=360)
    _create_synthetic_wav(blended_audio, duration_sec=6.0)

    video_repo = InMemoryVideoRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    render_repo = InMemoryAdaptationRenderRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_full_01",
        title="Test Full Render",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=6000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    execution = AdaptationExecution(
        execution_id="exec_full_01",
        plan_id="plan_01",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.COMPLETED,
        planned_start_ms=2000,
        planned_end_ms=3500,
        target_duration_ms=1500,
        blended_audio_path=blended_audio,
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=render_repo,
        execution_repo=exec_repo,
        video_repo=video_repo,
        storage_service=storage,
    )

    # Execute Full Render
    render = await service.render_execution("exec_full_01", force=False)

    assert render is not None
    assert render.status == AdaptationRenderStatus.COMPLETED
    assert render.output_path is not None
    assert os.path.exists(render.output_path)
    assert os.path.getsize(render.output_path) > 0
    assert render.original_duration_ms == 6000
    assert render.final_duration_ms is not None
    assert abs(render.final_duration_ms - 6000) <= 500  # Within tolerance
    assert render.video_stream_preserved is True
    assert render.validation_result is not None
    assert render.validation_result.is_valid is True
    assert render.validation_result.audio_stream_present is True
    assert render.validation_result.width == 640
    assert render.validation_result.height == 360


@pytest.mark.asyncio
async def test_full_render_repeat_without_force_reuses_existing(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_reuse_01"
    storage.ensure_video_media_dirs(video_id)

    source_video = storage.get_source_video_path(video_id)
    blended_audio = storage.get_blended_audio_path(video_id, "plan_reuse", "exec_reuse_01")
    _create_synthetic_mp4(source_video, duration_sec=5.0)
    _create_synthetic_wav(blended_audio, duration_sec=5.0)

    video_repo = InMemoryVideoRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    render_repo = InMemoryAdaptationRenderRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_reuse",
        title="Test Reuse",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=5000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    execution = AdaptationExecution(
        execution_id="exec_reuse_01",
        plan_id="plan_reuse",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.COMPLETED,
        planned_start_ms=1000,
        planned_end_ms=2000,
        target_duration_ms=1000,
        blended_audio_path=blended_audio,
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=render_repo,
        execution_repo=exec_repo,
        video_repo=video_repo,
        storage_service=storage,
    )

    # First call
    render1 = await service.render_execution("exec_reuse_01", force=False)
    # Second call without force
    render2 = await service.render_execution("exec_reuse_01", force=False)

    assert render1.render_id == render2.render_id
    assert render1.output_path == render2.output_path


@pytest.mark.asyncio
async def test_full_render_force_generates_new_render_preserving_history(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_force_01"
    storage.ensure_video_media_dirs(video_id)

    source_video = storage.get_source_video_path(video_id)
    blended_audio = storage.get_blended_audio_path(video_id, "plan_force", "exec_force_01")
    _create_synthetic_mp4(source_video, duration_sec=5.0)
    _create_synthetic_wav(blended_audio, duration_sec=5.0)

    video_repo = InMemoryVideoRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    render_repo = InMemoryAdaptationRenderRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_force",
        title="Test Force",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=5000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    execution = AdaptationExecution(
        execution_id="exec_force_01",
        plan_id="plan_force",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.COMPLETED,
        planned_start_ms=1000,
        planned_end_ms=2000,
        target_duration_ms=1000,
        blended_audio_path=blended_audio,
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=render_repo,
        execution_repo=exec_repo,
        video_repo=video_repo,
        storage_service=storage,
    )

    # 1. First render
    render1 = await service.render_execution("exec_force_01", force=False)
    # 2. Second render with force=True
    render2 = await service.render_execution("exec_force_01", force=True)

    assert render1.render_id != render2.render_id
    assert render1.output_path != render2.output_path
    assert os.path.exists(render1.output_path)
    assert os.path.exists(render2.output_path)

    # Verify both renders exist in repository history
    all_renders = await render_repo.get_renders_for_execution(video_id, "exec_force_01")
    assert len(all_renders) == 2


@pytest.mark.asyncio
async def test_failed_rerender_preserves_previous_successful_render(temp_media_dir):
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_fail_safe"
    storage.ensure_video_media_dirs(video_id)

    source_video = storage.get_source_video_path(video_id)
    blended_audio = storage.get_blended_audio_path(video_id, "plan_fs", "exec_fs_01")
    _create_synthetic_mp4(source_video, duration_sec=5.0)
    _create_synthetic_wav(blended_audio, duration_sec=5.0)

    video_repo = InMemoryVideoRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    render_repo = InMemoryAdaptationRenderRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_fs",
        title="Test Fail Safe",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=5000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    execution = AdaptationExecution(
        execution_id="exec_fs_01",
        plan_id="plan_fs",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.COMPLETED,
        planned_start_ms=1000,
        planned_end_ms=2000,
        target_duration_ms=1000,
        blended_audio_path=blended_audio,
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=render_repo,
        execution_repo=exec_repo,
        video_repo=video_repo,
        storage_service=storage,
    )

    # 1. Initial successful render
    render1 = await service.render_execution("exec_fs_01", force=False)
    assert render1.status == AdaptationRenderStatus.COMPLETED

    # 2. Corrupt blended audio to make subsequent forced render fail
    with open(blended_audio, "w") as f:
        f.write("corrupt garbage")

    # Force render should result in FAILED status
    render2 = await service.render_execution("exec_fs_01", force=True)
    assert render2.status == AdaptationRenderStatus.FAILED

    # Historical lookup of initial render remains intact and COMPLETED
    prev_lookup = await render_repo.get_render(video_id, render1.render_id)
    assert prev_lookup is not None
    assert prev_lookup.status == AdaptationRenderStatus.COMPLETED


@pytest.mark.asyncio
async def test_render_api_endpoints_end_to_end(temp_media_dir):
    """Verifies POST /render, GET metadata, and GET /output MP4 streaming."""
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_api_render_01"
    storage.ensure_video_media_dirs(video_id)

    source_video = storage.get_source_video_path(video_id)
    blended_audio = storage.get_blended_audio_path(video_id, "plan_api_r", "exec_api_r_01")
    _create_synthetic_mp4(source_video, duration_sec=5.0)
    _create_synthetic_wav(blended_audio, duration_sec=5.0)

    video_repo = InMemoryVideoRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    render_repo = InMemoryAdaptationRenderRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_api_r",
        title="Test API Render",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=5000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    execution = AdaptationExecution(
        execution_id="exec_api_r_01",
        plan_id="plan_api_r",
        video_id=video_id,
        scene_id="scene_01",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        status=ExecutionStatus.COMPLETED,
        planned_start_ms=1000,
        planned_end_ms=2500,
        target_duration_ms=1500,
        blended_audio_path=blended_audio,
    )
    await exec_repo.save_execution(video_id, execution)

    service = FullRenderService(
        render_repo=render_repo,
        execution_repo=exec_repo,
        video_repo=video_repo,
        storage_service=storage,
    )

    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_adaptation_execution_repository] = lambda: exec_repo
    app.dependency_overrides[get_adaptation_render_repository] = lambda: render_repo
    app.dependency_overrides[get_full_render_service] = lambda: service

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. POST /api/executions/{execution_id}/render
            post_resp = await client.post("/api/executions/exec_api_r_01/render")
            assert post_resp.status_code == 200
            post_data = post_resp.json()
            assert post_data["execution_id"] == "exec_api_r_01"
            assert post_data["status"] == "COMPLETED"
            assert post_data["output_url"].startswith("/api/renders/render_")
            render_id = post_data["render_id"]

            # 2. GET /api/renders/{render_id} (metadata)
            meta_resp = await client.get(f"/api/renders/{render_id}")
            assert meta_resp.status_code == 200
            meta_data = meta_resp.json()
            assert meta_data["render_id"] == render_id
            assert meta_data["status"] == "COMPLETED"
            assert meta_data["original_duration_ms"] == 5000
            assert meta_data["video_stream_preserved"] is True

            # 3. GET /api/renders/{render_id}/output (stream MP4)
            out_resp = await client.get(f"/api/renders/{render_id}/output")
            assert out_resp.status_code == 200
            assert "video/mp4" in out_resp.headers.get("content-type", "")
            assert len(out_resp.content) > 0

    finally:
        app.dependency_overrides.clear()
