import pytest
import os
import tempfile
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models.enums import (
    AdaptationStrategy,
    AdaptationPlanStatus,
    ExecutionStatus,
    TimingFit,
    VideoStatus,
    VideoSource,
    ContentCategory,
)
from app.models.video import VideoRecord, VideoMetadata
from app.models.adaptation import AdaptationPlan
from app.models.execution import (
    AdaptationExecution,
    ValidationResult,
    ExecuteAdaptationRequest,
)
from app.core.exceptions import (
    AdaptationPlanSupersededError,
    UnsupportedAdaptationStrategyError,
    AdaptationPlanNotFoundError,
    AdaptationExecutionNotFoundError,
)
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.adaptation_repository import InMemoryAdaptationPlanRepository
from app.repositories.memory.execution_repository import InMemoryAdaptationExecutionRepository
from app.services.media_storage_service import MediaStorageService
from app.services.audio_extraction_service import AudioExtractionService, ExtractedAudioContext
from app.services.speech_generation_service import (
    SpeechGenerationService,
    SyntheticWaveSpeechProvider,
    ISpeechGenerationProvider,
    _measure_audio_duration_ms,
)
from app.services.audio_timing_service import AudioTimingService
from app.services.audio_replacement_service import AudioReplacementService
from app.services.audio_preview_service import AudioPreviewService
from app.services.audio_adaptation_validator import AudioAdaptationValidator
from app.services.audio_adaptation_executor import AudioAdaptationExecutor
from app.api.deps import (
    get_video_repository,
    get_adaptation_plan_repository,
    get_adaptation_execution_repository,
    get_audio_adaptation_executor,
)


@pytest.fixture
def temp_media_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


@pytest.fixture
def media_storage(temp_media_dir):
    return MediaStorageService(base_media_dir=temp_media_dir)


@pytest.fixture
def mock_video():
    return VideoRecord(
        video_id="vid_test_audio_exec",
        external_id="mock123",
        source_url="https://www.youtube.com/watch?v=mock123",
        title="SpongeBob Confrontation",
        duration_ms=30000,
        thumbnail_url="https://i.ytimg.com/vi/mock123/hqdefault.jpg",
        source=VideoSource.YOUTUBE,
        status=VideoStatus.ADAPTATIONS_PLANNED,
        metadata=VideoMetadata(
            external_id="mock123",
            title="SpongeBob Confrontation",
            duration_ms=30000,
            thumbnail_url="https://i.ytimg.com/vi/mock123/hqdefault.jpg",
            source_url="https://www.youtube.com/watch?v=mock123",
            author="Nickelodeon",
        ),
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def mock_active_dialogue_plan():
    return AdaptationPlan(
        plan_id="plan_active_001",
        video_id="vid_test_audio_exec",
        scene_id="scene_001",
        detection_id="det_001",
        audience_profile_id="FAMILY",
        status=AdaptationPlanStatus.ACTIVE,
        version=1,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=9160,
        original_end_ms=9560,
        original_duration_ms=400,
        original_content="can you shut the fuck up?",
        planned_audio_start_ms=8800,
        planned_audio_end_ms=9800,
        original_spoken_text="can you shut the fuck up?",
        adapted_spoken_text="can you just shut up?",
        full_original_sentence="So Patrick, can you shut the fuck up?",
        full_adapted_sentence="So Patrick, can you just shut up?",
        replacement_target_text="can you just shut up?",
        replacement_content="can you just shut up?",
        reason="Remove profanity while maintaining SpongeBob's anger",
        audio_requirements=["assertive delivery", "no clipping"],
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def mock_superseded_plan():
    return AdaptationPlan(
        plan_id="plan_superseded_001",
        video_id="vid_test_audio_exec",
        scene_id="scene_001",
        detection_id="det_001",
        audience_profile_id="FAMILY",
        status=AdaptationPlanStatus.SUPERSEDED,
        version=1,
        superseded_by_plan_id="plan_active_002",
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=9160,
        original_end_ms=9560,
        original_duration_ms=400,
        original_content="can you shut the fuck up?",
        planned_audio_start_ms=8800,
        planned_audio_end_ms=9800,
        adapted_spoken_text="heck",
    )


@pytest.fixture
def mock_visual_plan():
    return AdaptationPlan(
        plan_id="plan_visual_001",
        video_id="vid_test_audio_exec",
        scene_id="scene_001",
        detection_id="det_002",
        audience_profile_id="FAMILY",
        status=AdaptationPlanStatus.ACTIVE,
        category=ContentCategory.GRAPHIC_VIOLENCE,
        subtype="stabbing",
        strategy=AdaptationStrategy.VISUAL_REPLACEMENT,
        original_start_ms=12000,
        original_end_ms=14000,
        original_duration_ms=2000,
        original_content="Visual stabbing of character",
    )


# =========================================================================
# 1. Tests for Speech Generation & Timing
# =========================================================================

@pytest.mark.asyncio
async def test_synthetic_speech_generation_and_timing(temp_media_dir):
    provider = SyntheticWaveSpeechProvider()
    out_wav = os.path.join(temp_media_dir, "speech_test.wav")
    
    result = await provider.generate_speech(
        text="can you just shut up?",
        output_path=out_wav,
        target_duration_ms=1000,
        speaking_rate=1.0,
    )
    
    assert os.path.exists(out_wav)
    assert os.path.getsize(out_wav) > 0
    dur_ms = result["duration_ms"]
    assert dur_ms > 0
    assert result["provider"] == "synthetic_harmonic_tts"


@pytest.mark.asyncio
async def test_audio_timing_classification_and_tempo_adjust(temp_media_dir):
    timing_service = AudioTimingService()
    
    # Classification tests
    fit, diff = timing_service.classify_timing(1000, 950)
    assert fit == TimingFit.GOOD
    assert diff == 0.05
    
    fit, diff = timing_service.classify_timing(1000, 1150)
    assert fit == TimingFit.ACCEPTABLE
    
    fit, diff = timing_service.classify_timing(1000, 1350)
    assert fit == TimingFit.POOR
    
    # FFmpeg Tempo adjustment test
    synth = SyntheticWaveSpeechProvider()
    orig_wav = os.path.join(temp_media_dir, "orig.wav")
    adj_wav = os.path.join(temp_media_dir, "adjusted.wav")
    await synth.generate_speech(text="hello test world", output_path=orig_wav, target_duration_ms=1400)
    
    adj_path, new_dur, adj_fit = await timing_service.adjust_tempo(
        input_audio_path=orig_wav,
        output_audio_path=adj_wav,
        target_duration_ms=1000,
    )
    assert os.path.exists(adj_path)
    assert new_dur > 0


# =========================================================================
# 2. Tests for Audio Extraction, Blending & Preview
# =========================================================================

@pytest.mark.asyncio
async def test_audio_extraction_and_replacement(temp_media_dir, media_storage):
    extraction = AudioExtractionService(storage_service=media_storage)
    replacement = AudioReplacementService()
    
    # 1. Extraction (creates baseline if none exists)
    context = await extraction.extract_adaptation_context(
        video_id="vid_test_1",
        plan_id="plan_1",
        planned_start_ms=8800,
        planned_end_ms=9800,
    )
    assert os.path.exists(context.source_audio_path)
    assert os.path.exists(context.target_audio_path)
    assert os.path.exists(context.context_audio_path)
    assert context.target_duration_ms == 1000
    
    # 2. Generate a replacement slice
    synth = SyntheticWaveSpeechProvider()
    rep_wav = os.path.join(temp_media_dir, "replacement.wav")
    await synth.generate_speech(text="can you just shut up", output_path=rep_wav, target_duration_ms=1000)
    
    # 3. Blend into track
    blended_wav = os.path.join(temp_media_dir, "blended.wav")
    res_path = await replacement.blend_audio(
        source_audio_path=context.source_audio_path,
        replacement_audio_path=rep_wav,
        planned_start_ms=8800,
        planned_end_ms=9800,
        output_blended_path=blended_wav,
        crossfade_ms=15,
        video_id="vid_test_audio_exec",
        execution_id="exec_test_001",
    )
    assert os.path.exists(res_path)
    assert os.path.getsize(res_path) > 0

    # 4. Check replacement interval volume in blended audio
    mean_vol, max_vol = replacement._measure_audio_volume_db(res_path, start_sec=8.8, dur_sec=1.0)
    assert mean_vol > -60.0
    assert max_vol > -40.0

    # 5. Check debug artifact was created
    debug_art = os.path.join(os.getcwd(), "data", "media", "vid_test_audio_exec", "debug", "replacement_check_exec_test_001.wav")
    assert os.path.exists(debug_art)


@pytest.mark.asyncio
async def test_preview_generation(temp_media_dir):
    preview_service = AudioPreviewService()
    synth = SyntheticWaveSpeechProvider()
    audio_wav = os.path.join(temp_media_dir, "preview_audio.wav")
    preview_mp4 = os.path.join(temp_media_dir, "preview.mp4")
    
    await synth.generate_speech(text="preview test speech", output_path=audio_wav, target_duration_ms=4000)
    
    res = await preview_service.generate_preview(
        source_video_path=None,
        blended_audio_path=audio_wav,
        planned_start_ms=1000,
        planned_end_ms=2000,
        output_preview_path=preview_mp4,
    )
    assert os.path.exists(res)
    assert os.path.getsize(res) > 0
    
    # Validate with PreviewValidator checks
    probe = preview_service._probe_media(res)
    assert len(probe.get("streams", [])) >= 2
    
    val = preview_service._validate_rendered_preview_sync(
        preview_path=res,
        expected_dur_sec=3.0,
        planned_start_ms=1000,
        planned_end_ms=2000,
        preview_start_ms=0,
        blended_audio_path=audio_wav,
    )
    assert val.is_valid is True
    assert val.frame_luminance > 0
    assert val.frame_variance > 0
    assert val.duration_sec > 0


# =========================================================================
# 3. Tests for Multi-Pillar Validator
# =========================================================================

def test_audio_adaptation_validator(temp_media_dir, mock_active_dialogue_plan):
    validator = AudioAdaptationValidator()
    
    # Generate a sample audio file
    synth = SyntheticWaveSpeechProvider()
    sample_wav = os.path.join(temp_media_dir, "val_sample.wav")
    synth._synthesize_sync("can you just shut up", sample_wav, 1.0, 1000)
    
    # 1. Clean passing validation
    result = validator.validate(
        plan=mock_active_dialogue_plan,
        replacement_text="can you just shut up?",
        full_adapted_sentence="So Patrick, can you just shut up?",
        target_duration_ms=1000,
        generated_duration_ms=980,
        audio_path=sample_wav,
        timing_fit=TimingFit.GOOD,
    )
    assert result.overall_pass is True
    assert result.text_pass is True
    assert result.audio_pass is True
    assert result.timing_pass is True
    assert len(result.issues) == 0
    
    # 2. Text validation failure (banned word present)
    bad_result = validator.validate(
        plan=mock_active_dialogue_plan,
        replacement_text="can you shut the fuck up?",
        full_adapted_sentence="So Patrick, can you shut the fuck up?",
        target_duration_ms=1000,
        generated_duration_ms=980,
        audio_path=sample_wav,
        timing_fit=TimingFit.GOOD,
    )
    assert bad_result.overall_pass is False
    assert bad_result.text_pass is False
    assert any("fuck" in iss for iss in bad_result.issues)


# =========================================================================
# 4. Tests for AudioAdaptationExecutor
# =========================================================================

@pytest.mark.asyncio
async def test_audio_adaptation_executor_success(
    mock_video,
    mock_active_dialogue_plan,
    media_storage,
):
    video_repo = InMemoryVideoRepository()
    plan_repo = InMemoryAdaptationPlanRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    
    await video_repo.save(mock_video)
    await plan_repo.save_plans(mock_video.video_id, [mock_active_dialogue_plan])
    
    executor = AudioAdaptationExecutor(
        video_repository=video_repo,
        adaptation_plan_repository=plan_repo,
        execution_repository=exec_repo,
        storage_service=media_storage,
    )
    
    execution = await executor.execute_plan(
        plan_id=mock_active_dialogue_plan.plan_id,
        video_id=mock_video.video_id,
        force=False,
    )
    
    assert execution is not None
    assert execution.plan_id == mock_active_dialogue_plan.plan_id
    assert execution.status == ExecutionStatus.COMPLETED
    assert execution.strategy == AdaptationStrategy.DIALOGUE_REPLACEMENT
    assert execution.planned_start_ms == 8800
    assert execution.planned_end_ms == 9800
    assert execution.target_duration_ms == 1000
    assert execution.replacement_spoken_text == "can you just shut up?"
    assert execution.future_visual_requirement is True
    assert execution.validation_result is not None
    assert execution.validation_result.overall_pass is True
    
    # Verify persistence
    saved = await exec_repo.get_latest_execution_for_plan(mock_video.video_id, mock_active_dialogue_plan.plan_id)
    assert saved is not None
    assert saved.execution_id == execution.execution_id
    
    # Verify Idempotency (calling again without force returns identical execution)
    repeat_exec = await executor.execute_plan(
        plan_id=mock_active_dialogue_plan.plan_id,
        video_id=mock_video.video_id,
        force=False,
    )
    assert repeat_exec.execution_id == execution.execution_id


@pytest.mark.asyncio
async def test_audio_adaptation_executor_superseded_rejection(
    mock_video,
    mock_superseded_plan,
    media_storage,
):
    video_repo = InMemoryVideoRepository()
    plan_repo = InMemoryAdaptationPlanRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    
    await video_repo.save(mock_video)
    await plan_repo.save_plans(mock_video.video_id, [mock_superseded_plan])
    
    executor = AudioAdaptationExecutor(
        video_repository=video_repo,
        adaptation_plan_repository=plan_repo,
        execution_repository=exec_repo,
        storage_service=media_storage,
    )
    
    with pytest.raises(AdaptationPlanSupersededError) as exc_info:
        await executor.execute_plan(
            plan_id=mock_superseded_plan.plan_id,
            video_id=mock_video.video_id,
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.details["error"] == "AdaptationPlanSuperseded"


@pytest.mark.asyncio
async def test_audio_adaptation_executor_unsupported_strategy(
    mock_video,
    mock_visual_plan,
    media_storage,
):
    video_repo = InMemoryVideoRepository()
    plan_repo = InMemoryAdaptationPlanRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    
    await video_repo.save(mock_video)
    await plan_repo.save_plans(mock_video.video_id, [mock_visual_plan])
    
    executor = AudioAdaptationExecutor(
        video_repository=video_repo,
        adaptation_plan_repository=plan_repo,
        execution_repository=exec_repo,
        storage_service=media_storage,
    )
    
    with pytest.raises(UnsupportedAdaptationStrategyError) as exc_info:
        await executor.execute_plan(
            plan_id=mock_visual_plan.plan_id,
            video_id=mock_video.video_id,
        )
    assert exc_info.value.details["error"] == "NOT_SUPPORTED_YET"


# =========================================================================
# 5. API Router Integration Tests
# =========================================================================

@pytest.mark.asyncio
async def test_api_execute_adaptation_plan(
    mock_video,
    mock_active_dialogue_plan,
    mock_superseded_plan,
    mock_visual_plan,
    media_storage,
):
    video_repo = InMemoryVideoRepository()
    plan_repo = InMemoryAdaptationPlanRepository()
    exec_repo = InMemoryAdaptationExecutionRepository()
    
    await video_repo.save(mock_video)
    await plan_repo.save_plans(mock_video.video_id, [mock_active_dialogue_plan, mock_superseded_plan, mock_visual_plan])
    
    executor = AudioAdaptationExecutor(
        video_repository=video_repo,
        adaptation_plan_repository=plan_repo,
        execution_repository=exec_repo,
        storage_service=media_storage,
    )
    
    app.dependency_overrides[get_video_repository] = lambda: video_repo
    app.dependency_overrides[get_adaptation_plan_repository] = lambda: plan_repo
    app.dependency_overrides[get_adaptation_execution_repository] = lambda: exec_repo
    app.dependency_overrides[get_audio_adaptation_executor] = lambda: executor
    
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Execute active dialogue plan
            res = await client.post(f"/api/adaptations/{mock_active_dialogue_plan.plan_id}/execute")
            assert res.status_code == 200
            data = res.json()
            assert data["plan_id"] == mock_active_dialogue_plan.plan_id
            assert data["status"] == "COMPLETED"
            assert data["strategy"] == "DIALOGUE_REPLACEMENT"
            assert data["planned_start_ms"] == 8800
            assert data["planned_end_ms"] == 9800
            assert data["future_visual_requirement"] is True
            execution_id = data["execution_id"]
            
            # 2. Retrieve execution by plan
            res_plan_exec = await client.get(f"/api/adaptations/{mock_active_dialogue_plan.plan_id}/execution")
            assert res_plan_exec.status_code == 200
            assert res_plan_exec.json()["execution_id"] == execution_id
            
            # 3. Retrieve execution by execution_id
            res_exec = await client.get(f"/api/executions/{execution_id}")
            assert res_exec.status_code == 200
            assert res_exec.json()["execution_id"] == execution_id
            
            # 4. Preview video retrieval
            res_preview = await client.get(f"/api/executions/{execution_id}/preview")
            assert res_preview.status_code == 200
            assert res_preview.headers["content-type"] == "video/mp4"
            
            # 5. Attempt executing superseded plan -> 409 Conflict
            res_sup = await client.post(f"/api/adaptations/{mock_superseded_plan.plan_id}/execute")
            assert res_sup.status_code == 409
            assert res_sup.json()["error"] == "AdaptationPlanSuperseded"
            
            # 6. Attempt executing unsupported visual plan -> 400 NOT_SUPPORTED_YET
            res_vis = await client.post(f"/api/adaptations/{mock_visual_plan.plan_id}/execute")
            assert res_vis.status_code == 400
            assert res_vis.json()["details"]["error"] == "NOT_SUPPORTED_YET"
    finally:
        app.dependency_overrides.clear()
