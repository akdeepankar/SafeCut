import pytest
import os
import tempfile
import subprocess
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch, MagicMock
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
from app.models.video import VideoRecord, VideoMetadata
from app.models.scene import Scene, Character
from app.models.narrative import NarrativeAnalysis
from app.models.adaptation import AdaptationPlan
from app.models.visual_spec import (
    VisualGenerationSpec,
    VisualReferenceFrames,
    VisualCharacterSpec,
    VisualSpecValidationResult,
    VisualPreparationResponse,
)
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.memory.narrative_repository import InMemoryNarrativeAnalysisRepository
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.memory.visual_spec_repository import InMemoryVisualGenerationSpecRepository
from app.services.media_storage_service import MediaStorageService
from app.services.visual_clip_extraction_service import VisualClipExtractionService
from app.services.reference_frame_service import ReferenceFrameService
from app.services.visual_spec_validator import VisualSpecValidator
from app.services.visual_preparation_service import VisualPreparationService
from app.api.deps import (
    get_video_repository,
    get_scene_repository,
    get_narrative_analysis_repository,
    get_adaptation_plan_repository,
    get_visual_generation_spec_repository,
    get_visual_preparation_service,
)


@pytest.fixture
def temp_media_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


def _create_synthetic_mp4(output_path: str, duration_sec: float = 3.0):
    """Creates a tiny valid MP4 video using FFmpeg for testing."""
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
async def test_visual_spec_models_and_in_memory_repository(temp_media_dir):
    """Verifies VisualGenerationSpec serialization and InMemoryVisualGenerationSpecRepository."""
    repo = InMemoryVisualGenerationSpecRepository()
    spec = VisualGenerationSpec(
        plan_id="plan_test_01",
        video_id="vid_test_01",
        scene_id="scene_001",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        execution_mode=VisualExecutionMode.GENERATION_REQUIRED,
        status=VisualSpecStatus.READY_FOR_GENERATION,
        source_start_ms=2000,
        source_end_ms=5000,
        target_duration_ms=3000,
        original_action="Two characters kiss passionately.",
        replacement_action="Two characters share a warm embrace.",
        narrative_intent="Reconciliation after conflict.",
        characters=[
            VisualCharacterSpec(name="Alice", description="Protagonist in coat", role="Lead"),
            VisualCharacterSpec(name="Bob", description="Partner in sweater", role="Lead"),
        ],
        location="Living room",
        wardrobe_requirements=["Alice in brown wool coat", "Bob in navy knit sweater"],
        prop_requirements=["Coffee mug on side table"],
        lighting_requirements=["Warm indoor sunset light"],
        camera_requirements=["Medium two-shot, eye level"],
        emotional_requirements=["Relief, gentle affection"],
        continuity_requirements=["Preserve character screen positions"],
        restricted_content_to_avoid=["kissing", "sexualized contact"],
        source_clip_path=os.path.join(temp_media_dir, "clip.mp4"),
        reference_frames=VisualReferenceFrames(
            start=os.path.join(temp_media_dir, "start.jpg"),
            middle=os.path.join(temp_media_dir, "middle.jpg"),
            end=os.path.join(temp_media_dir, "end.jpg"),
        ),
    )

    saved = await repo.save_spec("vid_test_01", spec)
    assert saved.spec_id == spec.spec_id

    fetched = await repo.get_spec("vid_test_01", spec.spec_id)
    assert fetched is not None
    assert fetched.plan_id == "plan_test_01"
    assert fetched.strategy == AdaptationStrategy.VISUAL_REPLACEMENT
    assert fetched.execution_mode == VisualExecutionMode.GENERATION_REQUIRED

    by_plan = await repo.get_spec_by_plan_id("vid_test_01", "plan_test_01")
    assert by_plan is not None
    assert by_plan.spec_id == spec.spec_id

    found = await repo.find_spec_by_id(spec.spec_id)
    assert found is not None
    assert found[0] == "vid_test_01"
    assert found[1].spec_id == spec.spec_id

    all_specs = await repo.list_specs_for_video("vid_test_01")
    assert len(all_specs) == 1


@pytest.mark.asyncio
async def test_visual_clip_and_frame_extraction(temp_media_dir):
    """Verifies that VisualClipExtractionService and ReferenceFrameService produce valid media files."""
    source_video = os.path.join(temp_media_dir, "source_video.mp4")
    _create_synthetic_mp4(source_video, duration_sec=4.0)

    clip_service = VisualClipExtractionService()
    frame_service = ReferenceFrameService()

    clip_out = os.path.join(temp_media_dir, "visual", "source_clip_test.mp4")
    res = await clip_service.extract_clip(
        source_video_path=source_video,
        output_clip_path=clip_out,
        start_ms=1000,
        end_ms=3000,
    )
    assert os.path.exists(clip_out)
    assert res["target_duration_ms"] == 2000
    assert res["actual_duration_ms"] > 0
    assert res["width"] > 0

    frames_dir = os.path.join(temp_media_dir, "visual", "frames", "plan_test")
    ref_frames = await frame_service.extract_reference_frames(
        source_video_path=source_video,
        frames_dir=frames_dir,
        start_ms=1000,
        end_ms=3000,
        video_duration_ms=4000,
    )
    assert ref_frames.start is not None and os.path.exists(ref_frames.start)
    assert ref_frames.middle is not None and os.path.exists(ref_frames.middle)
    assert ref_frames.end is not None and os.path.exists(ref_frames.end)
    assert ref_frames.before is not None and os.path.exists(ref_frames.before)
    assert ref_frames.after is not None and os.path.exists(ref_frames.after)


@pytest.mark.asyncio
async def test_visual_spec_validator(temp_media_dir):
    """Verifies VisualSpecValidator detects missing assets, empty continuity, or invalid timing."""
    validator = VisualSpecValidator()

    # Case 1: Nonexistent files
    invalid_spec = VisualGenerationSpec(
        plan_id="plan_inv",
        video_id="vid_inv",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_start_ms=1000,
        source_end_ms=2000,
        target_duration_ms=1000,
        original_action="Action",
        replacement_action="Replacement",
        narrative_intent="Intent",
        source_clip_path="/nonexistent/clip.mp4",
        reference_frames=VisualReferenceFrames(),
        continuity_requirements=["Requirement"],
        restricted_content_to_avoid=["content"],
    )
    res_inv = validator.validate(invalid_spec, video_duration_ms=5000)
    assert res_inv.is_valid is False
    assert len(res_inv.issues) >= 2

    # Case 2: Valid files and full fields
    clip_path = os.path.join(temp_media_dir, "clip.mp4")
    _create_synthetic_mp4(clip_path, duration_sec=2.0)
    start_frame = os.path.join(temp_media_dir, "frame_start.jpg")
    with open(start_frame, "wb") as f:
        f.write(b"fake_jpeg_header")

    valid_spec = VisualGenerationSpec(
        plan_id="plan_val",
        video_id="vid_val",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        source_start_ms=500,
        source_end_ms=2500,
        target_duration_ms=2000,
        original_action="Characters kiss",
        replacement_action="Characters hug warmly",
        narrative_intent="Affectionate resolution",
        characters=[VisualCharacterSpec(name="Alice")],
        location="Living room",
        wardrobe_requirements=["Blue jacket"],
        restricted_content_to_avoid=["kissing"],
        source_clip_path=clip_path,
        reference_frames=VisualReferenceFrames(start=start_frame),
    )
    res_val = validator.validate(valid_spec, video_duration_ms=5000)
    assert res_val.is_valid is True
    assert res_val.source_clip_valid is True
    assert res_val.reference_frames_valid is True
    assert res_val.continuity_valid is True


@pytest.mark.asyncio
async def test_visual_preparation_service_intimacy_kiss_to_embrace(temp_media_dir):
    """
    Intimacy Scenario (Kiss -> Warm Embrace):
    Verifies that VisualPreparationService produces a complete VisualGenerationSpec
    preserving characters, wardrobe, emotional tone, and explicitly restricting sexualized contact.
    """
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_intimacy_01"
    dirs = storage.ensure_video_media_dirs(video_id)
    source_video = storage.get_source_video_path(video_id)
    _create_synthetic_mp4(source_video, duration_sec=10.0)

    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    adaptation_repo = InMemoryAdaptationPlanRepository()
    visual_spec_repo = InMemoryVisualGenerationSpecRepository()

    # Setup video
    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_intimacy_01",
        title="Romance Scene",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=10000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    # Setup scene
    scene = Scene(
        scene_id="scene_004",
        video_id=video_id,
        scene_number=4,
        start_ms=1000,
        end_ms=8000,
        duration_ms=7000,
        location="Sunlit Veranda",
        summary="Elena and Marcus discuss their past and reconcile.",
        visual_description="Medium shot, warm natural golden hour lighting.",
        emotional_tone="Vulnerable and deeply affectionate.",
        characters=[
            Character(name="Elena", description="Woman in green emerald dress", presence_type="visual_and_audio"),
            Character(name="Marcus", description="Man in charcoal linen shirt", presence_type="visual_and_audio"),
        ],
        important_objects=["Wooden railing", "Teacup"],
    )
    await scene_repo.save_scenes(video_id, [scene])

    # Setup narrative analysis
    narrative = NarrativeAnalysis(
        analysis_id="nar_004",
        video_id=video_id,
        scene_id="scene_004",
        detection_id="det_kiss_01",
        original_event="Elena and Marcus share a passionate kiss.",
        narrative_purpose="Romantic reconciliation after estrangement.",
        emotional_intent="Deep relief and tender affection.",
        plot_information_preserved=["Elena and Marcus forgive each other and reconcile."],
        character_relationship_state_before=["Estranged, hesitant"],
        character_relationship_state_after=["Reconciled, united"],
        continuity_requirements=["Preserve emerald dress and charcoal shirt", "Maintain sunset lighting"],
    )
    await narrative_repo.save_analyses(video_id, [narrative])

    # Setup active visual replacement plan
    plan = AdaptationPlan(
        plan_id="plan_kiss_01",
        video_id=video_id,
        scene_id="scene_004",
        detection_id="det_kiss_01",
        narrative_analysis_id="nar_004",
        status=AdaptationPlanStatus.ACTIVE,
        category=ContentCategory.INTIMACY,
        subtype="romantic_kiss",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=2500,
        original_end_ms=5500,
        original_duration_ms=3000,
        original_content="The two characters kiss passionately.",
        replacement_description="Elena and Marcus share a warm, tender embrace holding hands.",
        reason="Preserve romantic resolution without explicit sexualized kissing.",
        visual_continuity_requirements=["Elena in emerald dress", "Marcus in charcoal shirt"],
    )
    await adaptation_repo.save_plans(video_id, [plan])

    prep_service = VisualPreparationService(
        adaptation_repo=adaptation_repo,
        video_repo=video_repo,
        scene_repo=scene_repo,
        narrative_repo=narrative_repo,
        visual_spec_repo=visual_spec_repo,
        storage_service=storage,
    )

    spec = await prep_service.prepare_visual_adaptation("plan_kiss_01")

    assert spec.plan_id == "plan_kiss_01"
    assert spec.strategy == AdaptationStrategy.VISUAL_REPLACEMENT
    assert spec.execution_mode == VisualExecutionMode.GENERATION_REQUIRED
    assert spec.status == VisualSpecStatus.READY_FOR_GENERATION
    assert spec.source_start_ms == 2500
    assert spec.source_end_ms == 5500
    assert spec.target_duration_ms == 3000
    assert os.path.exists(spec.source_clip_path)
    assert os.path.exists(spec.reference_frames.start)
    assert os.path.exists(spec.reference_frames.middle)
    assert os.path.exists(spec.reference_frames.end)
    assert any("kissing" in r.lower() for r in spec.restricted_content_to_avoid)
    assert any("sexualized contact" in r.lower() for r in spec.restricted_content_to_avoid)
    assert len(spec.characters) == 2
    assert spec.validation.is_valid is True


@pytest.mark.asyncio
async def test_visual_preparation_service_violence_stabbing_to_implied_action(temp_media_dir):
    """
    Violence Scenario (Graphic Stabbing -> Implied Action Cutaway):
    Verifies that VisualPreparationService produces an EDIT_ONLY spec preserving injury narrative
    while avoiding gore and wound penetration.
    """
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_violence_01"
    dirs = storage.ensure_video_media_dirs(video_id)
    source_video = storage.get_source_video_path(video_id)
    _create_synthetic_mp4(source_video, duration_sec=10.0)

    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    adaptation_repo = InMemoryAdaptationPlanRepository()
    visual_spec_repo = InMemoryVisualGenerationSpecRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_violence_01",
        title="Action Scene",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=10000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    scene = Scene(
        scene_id="scene_008",
        video_id=video_id,
        scene_number=8,
        start_ms=1000,
        end_ms=7000,
        duration_ms=6000,
        location="Dark Alleyway",
        summary="Attacker strikes Detective Miller with a blade.",
        visual_description="High-contrast low-key shadows, street lamp glare.",
        emotional_tone="Tense, perilous.",
        characters=[
            Character(name="Miller", description="Detective in dark trenchcoat"),
            Character(name="Assailant", description="Masked figure in hoodie"),
        ],
    )
    await scene_repo.save_scenes(video_id, [scene])

    narrative = NarrativeAnalysis(
        analysis_id="nar_008",
        video_id=video_id,
        scene_id="scene_008",
        detection_id="det_stab_01",
        original_event="Graphic blade penetration into victim's torso.",
        narrative_purpose="Miller is severely injured and incapacitated.",
        emotional_intent="Shock and immediate mortal danger.",
        plot_information_preserved=["Miller is incapacitated and requires immediate medical rescue."],
    )
    await narrative_repo.save_analyses(video_id, [narrative])

    plan = AdaptationPlan(
        plan_id="plan_stab_01",
        video_id=video_id,
        scene_id="scene_008",
        detection_id="det_stab_01",
        narrative_analysis_id="nar_008",
        status=AdaptationPlanStatus.ACTIVE,
        category=ContentCategory.GRAPHIC_VIOLENCE,
        subtype="stabbing",
        strategy=AdaptationStrategy.IMPLIED_ACTION,
        original_start_ms=3000,
        original_end_ms=5000,
        original_duration_ms=2000,
        original_content="Graphic blade impact and blood splatter.",
        replacement_description="Cutaway to assailant swinging blade then cut to Miller falling to ground.",
        reason="Preserve narrative injury without visible wound penetration.",
    )
    await adaptation_repo.save_plans(video_id, [plan])

    prep_service = VisualPreparationService(
        adaptation_repo=adaptation_repo,
        video_repo=video_repo,
        scene_repo=scene_repo,
        narrative_repo=narrative_repo,
        visual_spec_repo=visual_spec_repo,
        storage_service=storage,
    )

    spec = await prep_service.prepare_visual_adaptation("plan_stab_01")
    assert spec.strategy == AdaptationStrategy.IMPLIED_ACTION
    assert spec.execution_mode == VisualExecutionMode.EDIT_ONLY
    assert spec.status == VisualSpecStatus.READY_FOR_GENERATION
    assert any("wound penetration" in r.lower() for r in spec.restricted_content_to_avoid)
    assert any("gore" in r.lower() for r in spec.restricted_content_to_avoid)


@pytest.mark.asyncio
async def test_visual_preparation_service_rejects_dialogue_or_superseded_plan(temp_media_dir):
    """Verifies that DIALOGUE_REPLACEMENT and non-ACTIVE plans are rejected with clear errors."""
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_rej_01"
    dirs = storage.ensure_video_media_dirs(video_id)
    source_video = storage.get_source_video_path(video_id)
    _create_synthetic_mp4(source_video, duration_sec=5.0)

    adaptation_repo = InMemoryAdaptationPlanRepository()
    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    visual_spec_repo = InMemoryVisualGenerationSpecRepository()

    # Plan 1: DIALOGUE_REPLACEMENT
    plan_diag = AdaptationPlan(
        plan_id="plan_diag_01",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_01",
        status=AdaptationPlanStatus.ACTIVE,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="bad word",
    )
    await adaptation_repo.save_plans(video_id, [plan_diag])

    # Plan 2: SUPERSEDED
    plan_sup = AdaptationPlan(
        plan_id="plan_sup_01",
        video_id=video_id,
        scene_id="scene_001",
        detection_id="det_02",
        status=AdaptationPlanStatus.SUPERSEDED,
        category=ContentCategory.INTIMACY,
        subtype="romantic_kiss",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="kiss",
    )
    await adaptation_repo.save_plans(video_id, [plan_sup])

    prep_service = VisualPreparationService(
        adaptation_repo=adaptation_repo,
        video_repo=video_repo,
        scene_repo=scene_repo,
        narrative_repo=narrative_repo,
        visual_spec_repo=visual_spec_repo,
        storage_service=storage,
    )

    with pytest.raises(ValueError, match="DIALOGUE_REPLACEMENT"):
        await prep_service.prepare_visual_adaptation("plan_diag_01")

    with pytest.raises(ValueError, match="Must be ACTIVE"):
        await prep_service.prepare_visual_adaptation("plan_sup_01")


@pytest.mark.asyncio
async def test_visual_preparation_api_routes(temp_media_dir):
    """Verifies all visual REST API endpoints end-to-end via FastAPI TestClient."""
    storage = MediaStorageService(temp_media_dir)
    video_id = "vid_api_01"
    dirs = storage.ensure_video_media_dirs(video_id)
    source_video = storage.get_source_video_path(video_id)
    _create_synthetic_mp4(source_video, duration_sec=8.0)

    video_repo = InMemoryVideoRepository()
    scene_repo = InMemorySceneRepository()
    narrative_repo = InMemoryNarrativeAnalysisRepository()
    adaptation_repo = InMemoryAdaptationPlanRepository()
    visual_spec_repo = InMemoryVisualGenerationSpecRepository()

    v_rec = VideoRecord(
        video_id=video_id,
        external_id="ext_api_01",
        title="Test",
        source=VideoSource.DIRECT_UPLOAD,
        source_url="http://example.com/source.mp4",
        thumbnail_url="http://example.com/thumb.jpg",
        duration_ms=8000,
        status=VideoStatus.COMPLETED,
    )
    await video_repo.save(v_rec)

    scene = Scene(
        scene_id="scene_api",
        video_id=video_id,
        scene_number=1,
        start_ms=0,
        end_ms=6000,
        duration_ms=6000,
        location="Balcony",
        summary="Alice on the balcony.",
        characters=[Character(name="Alice")],
    )
    await scene_repo.save_scenes(video_id, [scene])

    plan = AdaptationPlan(
        plan_id="plan_api_01",
        video_id=video_id,
        scene_id="scene_api",
        detection_id="det_api",
        status=AdaptationPlanStatus.ACTIVE,
        category=ContentCategory.INTIMACY,
        subtype="romantic_kiss",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=4000,
        original_duration_ms=3000,
        original_content="passionate kiss",
        replacement_description="warm embrace",
        reason="Audience safety",
    )
    await adaptation_repo.save_plans(video_id, [plan])

    prep_service = VisualPreparationService(
        adaptation_repo=adaptation_repo,
        video_repo=video_repo,
        scene_repo=scene_repo,
        narrative_repo=narrative_repo,
        visual_spec_repo=visual_spec_repo,
        storage_service=storage,
    )

    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_scene_repository] = lambda: scene_repo
    app.dependency_overrides[get_narrative_analysis_repository] = lambda: narrative_repo
    app.dependency_overrides[get_adaptation_plan_repository] = lambda: adaptation_repo
    app.dependency_overrides[get_visual_generation_spec_repository] = lambda: visual_spec_repo
    app.dependency_overrides[get_visual_preparation_service] = lambda: prep_service

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. POST /api/adaptations/{plan_id}/prepare-visual
            post_resp = await client.post("/api/adaptations/plan_api_01/prepare-visual")
            assert post_resp.status_code == 200
            data = post_resp.json()
            assert data["plan_id"] == "plan_api_01"
            assert data["status"] == "READY_FOR_GENERATION"
            assert data["execution_mode"] == "GENERATION_REQUIRED"
            assert data["source_start_ms"] == 1000
            assert data["source_end_ms"] == 4000
            assert data["target_duration_ms"] == 3000
            spec_id = data["spec_id"]

            # 2. GET /api/adaptations/{plan_id}/visual-spec
            get_plan_resp = await client.get("/api/adaptations/plan_api_01/visual-spec")
            assert get_plan_resp.status_code == 200
            assert get_plan_resp.json()["spec_id"] == spec_id

            # 3. GET /api/visual-specs/{spec_id}
            get_spec_resp = await client.get(f"/api/visual-specs/{spec_id}")
            assert get_spec_resp.status_code == 200
            assert get_spec_resp.json()["plan_id"] == "plan_api_01"

            # 4. GET /api/visual-specs/{spec_id}/source-clip
            clip_resp = await client.get(f"/api/visual-specs/{spec_id}/source-clip")
            assert clip_resp.status_code == 200
            assert clip_resp.headers["content-type"] == "video/mp4"

            # 5. GET /api/visual-specs/{spec_id}/frames/start
            frame_resp = await client.get(f"/api/visual-specs/{spec_id}/frames/start")
            assert frame_resp.status_code == 200
            assert frame_resp.headers["content-type"] == "image/jpeg"

    finally:
        app.dependency_overrides.clear()
