import pytest
import os
import wave
import struct
import tempfile
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from app.models.enums import (
    AdaptationStrategy,
    AdaptationPlanStatus,
    ExecutionStatus,
    TimingFit,
    VoiceMatchQuality,
    VoiceMatchConfidence,
    ContentCategory,
)
from app.models.adaptation import AdaptationPlan
from app.models.scene import Scene, Character
from app.models.transcript import Transcript, TranscriptSegment
from app.models.narrative import NarrativeAnalysis
from app.models.execution import AdaptationExecution, ValidationResult
from app.services.speaker_reference_service import SpeakerReferenceService, SpeakerReferenceResult
from app.services.voice_match_service import VoiceMatchService, VoiceMatchContext
from app.services.speech_generation_service import (
    SpeechGenerationService,
    AcousticVoiceMatchSpeechProvider,
    HarmonicVoiceMatchSpeechProvider,
    SyntheticWaveSpeechProvider,
    MacSaySpeechProvider,
    _measure_audio_duration_ms,
)
from app.services.audio_adaptation_validator import AudioAdaptationValidator


@pytest.fixture
def sample_wav(tmp_path):
    """Creates a sample PCM 16-bit 44.1kHz stereo audio file for reference extraction tests."""
    audio_path = str(tmp_path / "test_source.wav")
    sr = 44100
    dur_sec = 6.0
    frames = int(sr * dur_sec)

    with wave.open(audio_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        raw = bytearray()
        for i in range(frames):
            import math
            # 220Hz tone
            val = int(math.sin(2.0 * math.pi * 220.0 * (i / sr)) * 16000.0)
            raw.extend(struct.pack("<hh", val, val))
        wf.writeframes(raw)

    return audio_path


def test_speaker_reference_extraction(sample_wav, tmp_path):
    """Tests that SpeakerReferenceService extracts non-overlapping reference audio and measures pitch/quality."""
    service = SpeakerReferenceService()
    transcript = Transcript(
        video_id="vid_test",
        language="en",
        method="speech_to_text",
        raw_text="I hate you Patrick. This video will be deleted.",
        segments=[
            TranscriptSegment(
                segment_id="seg_001",
                start_ms=0,
                end_ms=3000,
                text="I hate you Patrick.",
                speaker="SpongeBob",
            ),
            TranscriptSegment(
                segment_id="seg_002",
                start_ms=3500,
                end_ms=4500,
                text="shut the heck up",
                speaker="SpongeBob",
            ),
        ],
    )

    result = service.extract_reference_audio(
        video_id="vid_test",
        scene_id="scene_001",
        speaker="SpongeBob",
        planned_start_ms=3500,
        planned_end_ms=4500,
        source_audio_path=sample_wav,
        transcript=transcript,
    )

    assert result.reference_audio_path is not None
    assert os.path.exists(result.reference_audio_path)
    assert result.speaker == "SpongeBob"
    assert result.quality in [VoiceMatchQuality.GOOD, VoiceMatchQuality.ACCEPTABLE]
    assert result.confidence in [VoiceMatchConfidence.HIGH, VoiceMatchConfidence.MEDIUM]
    assert result.start_ms == 0
    assert result.end_ms == 3000
    assert result.duration_ms == 3000
    assert result.estimated_pitch_hz is not None
    # 220Hz test wave should be close to 220Hz
    assert 180.0 <= result.estimated_pitch_hz <= 260.0


def test_voice_match_service_resolution(sample_wav):
    """Tests that VoiceMatchService resolves character identity, emotional tone, and audio requirements."""
    voice_service = VoiceMatchService()

    plan = AdaptationPlan(
        plan_id="plan_test_001",
        video_id="vid_test",
        scene_id="scene_001",
        detection_id="det_001",
        audience_profile_id="FAMILY",
        status=AdaptationPlanStatus.ACTIVE,
        version=1,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=8800,
        original_end_ms=9800,
        original_duration_ms=1000,
        original_content="shut the fuck up",
        planned_audio_start_ms=8800,
        planned_audio_end_ms=9800,
        original_spoken_text="can you shut the [ __ ] up?",
        adapted_spoken_text="can you just shut up?",
        full_original_sentence="So, please like Patrick, can you shut the [ __ ] up?",
        full_adapted_sentence="So, please like Patrick, can you just shut up?",
        reason="Remove strong profanity",
        audio_requirements=["angry confrontation", "high intensity", "SpongeBob vocal delivery"],
    )

    scene = Scene(
        scene_id="scene_001",
        video_id="vid_test",
        start_ms=0,
        end_ms=13000,
        scene_number=1,
        title="Kitchen argument",
        summary="SpongeBob argues with Patrick",
        characters=[
            Character(name="SpongeBob", description="Animated yellow sponge"),
            Character(name="Patrick", description="Pink starfish"),
        ],
    )

    narrative = NarrativeAnalysis(
        analysis_id="nar_001",
        video_id="vid_test",
        scene_id="scene_001",
        detection_id="det_001",
        original_event="SpongeBob swears at Patrick",
        narrative_purpose="Escalate conflict in heated kitchen argument",
        emotional_intent="High anger and frustration",
        core_message="Characters are in a heated conflict",
        audience_sensitivity_summary="Profanity in children cartoon",
    )

    ctx = voice_service.resolve_voice_context(
        video_id="vid_test",
        plan=plan,
        source_audio_path=sample_wav,
        scene=scene,
        narrative=narrative,
    )

    assert "SpongeBob" in (ctx.speaker or "")
    assert "angry" in ctx.emotional_tone.lower() or "frustrated" in ctx.emotional_tone.lower()
    assert ctx.voice_match_quality in [VoiceMatchQuality.GOOD, VoiceMatchQuality.ACCEPTABLE]
    assert ctx.voice_match_confidence in [VoiceMatchConfidence.HIGH, VoiceMatchConfidence.MEDIUM]


@pytest.mark.asyncio
async def test_acoustic_voice_match_speech_generation(tmp_path):
    """Tests AcousticVoiceMatchSpeechProvider synthesizing voice-matched and emotional speech."""
    out_wav = str(tmp_path / "speech_gen.wav")
    provider = AcousticVoiceMatchSpeechProvider()

    res = await provider.generate_speech(
        text="can you just shut up?",
        output_path=out_wav,
        language="en",
        emotional_tone="angry confrontation, high intensity",
        target_duration_ms=1000,
        speaker="SpongeBob",
        speaking_rate=1.0,
        estimated_pitch_hz=240.0,
    )

    assert os.path.exists(out_wav)
    assert res["duration_ms"] > 300
    assert res["provider"] in ["voice_match_acoustic_tts", "synthetic_harmonic_tts"]
    assert "voice_match_metadata" in res
    assert res["voice_match_metadata"]["is_angry_tone_applied"] is True


@pytest.mark.asyncio
async def test_harmonic_voice_match_provider(tmp_path):
    """Tests HarmonicVoiceMatchSpeechProvider for deterministic pitch synthesis."""
    out_wav = str(tmp_path / "harmonic.wav")
    provider = HarmonicVoiceMatchSpeechProvider()

    res = await provider.generate_speech(
        text="can you just shut up?",
        output_path=out_wav,
        target_duration_ms=1000,
        estimated_pitch_hz=220.0,
        emotional_tone="angry",
    )

    assert os.path.exists(out_wav)
    assert res["duration_ms"] > 200
    assert res["provider"] == "harmonic_voice_match_tts"
    assert res["voice_match_metadata"]["estimated_pitch_hz"] == 220.0


def test_validator_voice_match_signals():
    """Tests AudioAdaptationValidator recording voice match quality and confidence without false failures."""
    validator = AudioAdaptationValidator()

    plan = AdaptationPlan(
        plan_id="plan_val_001",
        video_id="vid_test",
        scene_id="scene_001",
        detection_id="det_001",
        audience_profile_id="FAMILY",
        status=AdaptationPlanStatus.ACTIVE,
        version=1,
        category=ContentCategory.LANGUAGE,
        subtype="profanity",
        strategy=AdaptationStrategy.DIALOGUE_REPLACEMENT,
        original_start_ms=1000,
        original_end_ms=2000,
        original_duration_ms=1000,
        original_content="bad word",
        planned_audio_start_ms=1000,
        planned_audio_end_ms=2000,
        original_spoken_text="bad word",
        adapted_spoken_text="kind word",
    )

    # Simulated valid speech file
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        temp_wav = f.name
        with wave.open(temp_wav, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(b"\x00" * 44100 * 4)

    try:
        res = validator.validate(
            plan=plan,
            replacement_text="kind word",
            full_adapted_sentence="this is a kind word",
            target_duration_ms=1000,
            generated_duration_ms=1000,
            audio_path=temp_wav,
            timing_fit=TimingFit.GOOD,
            voice_match_quality=VoiceMatchQuality.GOOD,
            voice_match_confidence=VoiceMatchConfidence.HIGH,
        )

        assert res.overall_pass is True
        assert res.voice_match_quality == VoiceMatchQuality.GOOD
        assert res.voice_match_confidence == VoiceMatchConfidence.HIGH
        assert res.metadata["voice_match_quality"] == "GOOD"
        assert res.metadata["voice_match_confidence"] == "HIGH"

        # Unavailable voice matching should NOT fail overall adaptation
        res_unavail = validator.validate(
            plan=plan,
            replacement_text="kind word",
            full_adapted_sentence="this is a kind word",
            target_duration_ms=1000,
            generated_duration_ms=1000,
            audio_path=temp_wav,
            timing_fit=TimingFit.GOOD,
            voice_match_quality=VoiceMatchQuality.UNAVAILABLE,
            voice_match_confidence=VoiceMatchConfidence.NONE,
        )
        assert res_unavail.overall_pass is True
        assert res_unavail.voice_match_quality == VoiceMatchQuality.UNAVAILABLE

    finally:
        if os.path.exists(temp_wav):
            os.remove(temp_wav)
