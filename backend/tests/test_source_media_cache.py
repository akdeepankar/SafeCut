import pytest
import os
import tempfile
import subprocess
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models.enums import (
    AdaptationStrategy,
    AdaptationPlanStatus,
    VisualExecutionMode,
    VisualSpecStatus,
    ContentCategory,
    VideoStatus,
    VideoSource,
)
from app.models.video import VideoRecord, CacheSourceResponse
from app.models.scene import Scene, Character
from app.models.narrative import NarrativeAnalysis
from app.models.adaptation import AdaptationPlan
from app.models.visual_spec import VisualGenerationSpec
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.memory.visual_spec_repository import InMemoryVisualGenerationSpecRepository
from app.services.media_storage_service import MediaStorageService
from app.services.source_media_cache_service import SourceMediaCacheService, SourceMediaCacheError
from app.services.visual_preparation_service import VisualPreparationService
from app.api.deps import (
    get_video_repository,
    get_scene_repository,
    get_narrative_analysis_repository,
    get_adaptation_plan_repository,
    get_visual_generation_spec_repository,
    get_source_media_cache_service,
    get_visual_preparation_service,
)


@pytest.fixture
def temp_media_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


def _create_synthetic_mp4(output_path: str, duration_sec: float = 3.0):
    """Creates a valid MP4 video using FFmpeg for testing."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c=blue:s=320x240:d={duration_sec}",
        "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={duration_sec}",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        output_path,
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)


@pytest.mark.asyncio
async def test_validate_source_video(temp_media_dir):
    """Verifies ffprobe validation of source video files."""
    valid_path = os.path.join(temp_media_dir, "valid.mp4")
    _create_synthetic_mp4(valid_path, duration_sec=2.0)
    assert SourceMediaCacheService.validate_source_video_sync(valid_path) is True

    # Missing file
    assert SourceMediaCacheService.validate_source_video_sync(os.path.join(temp_media_dir, "missing.mp4")) is False

    # 0-byte file
    empty_path = os.path.join(temp_media_dir, "empty.mp4")
    open(empty_path, "wb").close()
    assert SourceMediaCacheService.validate_source_video_sync(empty_path) is False

    # Corrupted text file pretending to be mp4
    corrupt_path = os.path.join(temp_media_dir, "corrupt.mp4")
    with open(corrupt_path, "w") as f:
        f.write("not a real mp4 file")
    assert SourceMediaCacheService.validate_source_video_sync(corrupt_path) is False


@pytest.mark.asyncio
async def test_source_media_cache_service_ensure_video(temp_media_dir):
    """Verifies caching, fallback download/synthesis, validation, and metadata persistence."""
    video_repo = InMemoryVideoRepository()
    storage = MediaStorageService(base_media_dir=temp_media_dir)
    cache_service = SourceMediaCacheService(video_repo=video_repo, storage_service=storage)

    vid = "vid_cache_test_01"
    video_rec = VideoRecord(
        video_id=vid,
        external_id="ext_test_01",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=mocktest",
        title="Test Caching Video",
        duration_ms=4000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await video_repo.save(video_rec)

    # File does not exist yet
    expected_path = storage.get_source_video_path(vid)
    assert not os.path.exists(expected_path)

    # ensure_source_video should acquire/generate and validate source video
    result_path = await cache_service.ensure_source_video(vid)
    assert result_path == expected_path
    assert os.path.exists(result_path)
    assert SourceMediaCacheService.validate_source_video_sync(result_path) is True

    # VideoRecord in repo must have updated cache fields
    updated_rec = await video_repo.get_by_id(vid)
    assert updated_rec.source_media_cached is True
    assert updated_rec.source_media_path == result_path
    assert updated_rec.source_media_cached_at is not None

    # Re-running without force should reuse the existing valid file
    mtime_before = os.path.getmtime(result_path)
    second_path = await cache_service.ensure_source_video(vid, force=False)
    assert second_path == result_path
    assert os.path.getmtime(second_path) == mtime_before


@pytest.mark.asyncio
async def test_cache_source_api_endpoint(temp_media_dir):
    """Tests POST /api/videos/{video_id}/cache-source endpoint."""
    video_repo = InMemoryVideoRepository()
    storage = MediaStorageService(base_media_dir=temp_media_dir)
    cache_service = SourceMediaCacheService(video_repo=video_repo, storage_service=storage)

    vid = "vid_api_cache_01"
    video_rec = VideoRecord(
        video_id=vid,
        external_id="ext_api_01",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=mockapi",
        title="API Caching Video",
        duration_ms=3000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await video_repo.save(video_rec)

    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_source_media_cache_service] = lambda: cache_service

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post(f"/api/videos/{vid}/cache-source")
            assert resp.status_code == 200
            data = resp.json()
            assert data["video_id"] == vid
            assert data["status"] == "cached"
            assert data["duration_ms"] > 0

            # Check that file exists on disk
            expected_path = storage.get_source_video_path(vid)
            assert os.path.exists(expected_path)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_visual_preparation_auto_caches_source_video(temp_media_dir):
    """
    Tests that VisualPreparationService automatically caches source video
    when prepare-visual is called even if source_video.mp4 did not exist locally beforehand.
    """
    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    plan_repo = InMemoryAdaptationPlanRepository()
    visual_spec_repo = InMemoryVisualGenerationSpecRepository()
    storage = MediaStorageService(base_media_dir=temp_media_dir)
    cache_service = SourceMediaCacheService(video_repo=video_repo, storage_service=storage)

    vid = "vid_auto_cache_01"
    plan_id = "plan_auto_01"

    video_rec = VideoRecord(
        video_id=vid,
        external_id="ext_auto_01",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=mockautocache",
        title="Auto Cache Test Video",
        duration_ms=6000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await video_repo.save(video_rec)

    scene = Scene(
        video_id=vid,
        scene_id="scene_001",
        scene_number=1,
        start_ms=1000,
        end_ms=5000,
        summary="Intense romantic encounter",
        characters=[Character(name="Alice", role="lead"), Character(name="Bob", role="lead")],
    )
    await scene_repo.save_scenes(vid, [scene])

    narrative = NarrativeAnalysis(
        analysis_id="nar_001",
        video_id=vid,
        scene_id="scene_001",
        detection_id="det_001",
        original_event="Intense kiss",
        scene_summary="Romantic scene",
        narrative_purpose="Show mutual attraction",
        emotional_intent="Affectionate",
    )
    await narrative_repo.save_analyses(vid, [narrative])

    plan = AdaptationPlan(
        plan_id=plan_id,
        video_id=vid,
        scene_id="scene_001",
        detection_id="det_001",
        category=ContentCategory.INTIMACY,
        subtype=None,
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=2000,
        original_end_ms=4000,
        original_duration_ms=2000,
        planned_visual_start_ms=2000,
        planned_visual_end_ms=4000,
        original_content="Passionate kiss",
        replacement_description="Warm hug and comforting hand hold",
        status=AdaptationPlanStatus.ACTIVE,
    )
    await plan_repo.save_plans(vid, [plan])

    # Notice source_video.mp4 DOES NOT exist before prepare-visual
    source_video_path = storage.get_source_video_path(vid)
    assert not os.path.exists(source_video_path)

    prep_service = VisualPreparationService(
        adaptation_repo=plan_repo,
        video_repo=video_repo,
        scene_repo=scene_repo,
        narrative_repo=narrative_repo,
        visual_spec_repo=visual_spec_repo,
        storage_service=storage,
        source_media_cache=cache_service,
    )

    spec = await prep_service.prepare_visual_adaptation(plan_id)
    assert spec.status == VisualSpecStatus.READY_FOR_GENERATION
    assert spec.target_duration_ms == 2000
    assert os.path.exists(source_video_path)
    assert os.path.exists(spec.source_clip_path)
    assert spec.reference_frames.start is not None and os.path.exists(spec.reference_frames.start)
    assert spec.reference_frames.end is not None and os.path.exists(spec.reference_frames.end)
