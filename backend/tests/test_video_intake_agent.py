import pytest
from unittest.mock import AsyncMock, MagicMock
from contextlib import asynccontextmanager

from app.agents.video_intake_agent import VideoIntakeAgent
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.models.video import VideoRecord
from app.models.enums import VideoStatus, VideoSource
from app.models.transcript import TranscriptionMethod, TranscriptionStatus
from app.services.caption_service import CaptionService, CaptionResult
from app.services.audio_service import AudioService
from app.services.speech_to_text_service import ISpeechToTextService, STTResult
from app.core.exceptions import VideoNotFoundError, TranscriptionError


@pytest.fixture
def test_setup():
    v_repo = InMemoryVideoRepository()
    t_repo = InMemoryTranscriptRepository()
    caption_svc = MagicMock(spec=CaptionService)
    audio_svc = MagicMock(spec=AudioService)
    speech_svc = MagicMock(spec=ISpeechToTextService)

    agent = VideoIntakeAgent(
        video_repository=v_repo,
        transcript_repository=t_repo,
        caption_service=caption_svc,
        audio_service=audio_svc,
        speech_service=speech_svc,
    )

    return v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent


@pytest.mark.asyncio
async def test_agent_invalid_video_id(test_setup):
    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    with pytest.raises(VideoNotFoundError):
        await agent.run("vid_nonexistent")


@pytest.mark.asyncio
async def test_agent_captions_available_path(test_setup):
    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    # 1. Save video record
    record = VideoRecord(
        video_id="vid_caption_test",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Rick Astley Video",
        duration_ms=213000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    # 2. Mock captions available
    mock_caption_result = CaptionResult(
        available=True,
        is_manual=True,
        language="en",
        raw_segments=[
            {
                "start_ms": 1000,
                "end_ms": 4000,
                "text": "Never gonna give you up",
                "words": [
                    {"text": "Never", "start_ms": 1000, "end_ms": 1500},
                    {"text": "gonna", "start_ms": 1500, "end_ms": 2000},
                    {"text": "give", "start_ms": 2000, "end_ms": 2500},
                    {"text": "you", "start_ms": 2500, "end_ms": 3000},
                    {"text": "up", "start_ms": 3000, "end_ms": 4000},
                ],
            }
        ],
    )
    caption_svc.get_captions = AsyncMock(return_value=mock_caption_result)

    # 3. Run agent
    transcript = await agent.run("vid_caption_test")

    # Assertions
    assert transcript.video_id == "vid_caption_test"
    assert transcript.method == TranscriptionMethod.CAPTIONS
    assert transcript.status == TranscriptionStatus.TRANSCRIBED
    assert transcript.language == "en"
    assert len(transcript.segments) == 1
    assert transcript.segments[0].text == "Never gonna give you up"

    # Verify audio_service and speech_service were NOT called
    audio_svc.extract_speech_audio.assert_not_called()
    speech_svc.transcribe_audio.assert_not_called()

    # Verify storage
    stored_t = await t_repo.get_by_video_id("vid_caption_test")
    assert stored_t is not None
    assert stored_t.method == TranscriptionMethod.CAPTIONS

    updated_v = await v_repo.get_by_id("vid_caption_test")
    assert updated_v.status == VideoStatus.TRANSCRIBED


@pytest.mark.asyncio
async def test_agent_captions_unavailable_speech_to_text_path(test_setup):
    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    # 1. Save video record
    record = VideoRecord(
        video_id="vid_stt_test",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Podcast Audio",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    # 2. Mock captions unavailable
    caption_svc.get_captions = AsyncMock(return_value=CaptionResult(available=False))

    # 3. Mock audio extraction context manager
    @asynccontextmanager
    async def mock_extract(source_url, video_id):
        yield "/tmp/mock_speech_16k.wav"

    audio_svc.extract_speech_audio = mock_extract

    # 4. Mock Speech-to-Text result
    mock_stt_result = STTResult(
        language="en",
        raw_segments=[
            {
                "start_ms": 0,
                "end_ms": 3500,
                "text": "Welcome back to the podcast.",
                "words": [
                    {"text": "Welcome", "start_ms": 0, "end_ms": 500},
                    {"text": "back", "start_ms": 510, "end_ms": 900},
                ],
            }
        ],
        confidence=0.95,
    )
    speech_svc.transcribe_audio = AsyncMock(return_value=mock_stt_result)

    # 5. Run agent
    transcript = await agent.run("vid_stt_test")

    # Assertions
    assert transcript.video_id == "vid_stt_test"
    assert transcript.method == TranscriptionMethod.SPEECH_TO_TEXT
    assert transcript.status == TranscriptionStatus.TRANSCRIBED
    assert len(transcript.segments) == 1
    assert transcript.segments[0].text == "Welcome back to the podcast."

    # Verify repository storage
    stored_t = await t_repo.get_by_video_id("vid_stt_test")
    assert stored_t is not None
    assert stored_t.method == TranscriptionMethod.SPEECH_TO_TEXT

    updated_v = await v_repo.get_by_id("vid_stt_test")
    assert updated_v.status == VideoStatus.TRANSCRIBED


@pytest.mark.asyncio
async def test_agent_transcription_failure_and_state_update(test_setup):
    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    # 1. Save video record
    record = VideoRecord(
        video_id="vid_fail_test",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Silent or corrupted video",
        duration_ms=30000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    # 2. Captions unavailable
    caption_svc.get_captions = AsyncMock(return_value=CaptionResult(available=False))

    # 3. Audio extraction or STT raises error
    @asynccontextmanager
    async def mock_extract(source_url, video_id):
        yield "/tmp/mock.wav"

    audio_svc.extract_speech_audio = mock_extract
    speech_svc.transcribe_audio = AsyncMock(side_effect=Exception("STT API quota exceeded"))

    # 4. Agent run should raise TranscriptionError and update video status to FAILED
    with pytest.raises(TranscriptionError):
        await agent.run("vid_fail_test")

    updated_v = await v_repo.get_by_id("vid_fail_test")
    assert updated_v.status == VideoStatus.FAILED
    assert "STT API quota exceeded" in updated_v.error_message


@pytest.mark.asyncio
async def test_agent_empty_transcript_rejection(test_setup):
    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    # 1. Save video record
    record = VideoRecord(
        video_id="vid_empty_test",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Completely Silent video",
        duration_ms=30000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    # 2. Captions unavailable
    caption_svc.get_captions = AsyncMock(return_value=CaptionResult(available=False))

    # 3. STT produces empty segments
    @asynccontextmanager
    async def mock_extract(source_url, video_id):
        yield "/tmp/mock.wav"

    audio_svc.extract_speech_audio = mock_extract
    speech_svc.transcribe_audio = AsyncMock(return_value=STTResult(language="en", raw_segments=[]))

    # 4. Agent must reject empty transcript
    with pytest.raises(TranscriptionError):
        await agent.run("vid_empty_test")

    updated_v = await v_repo.get_by_id("vid_empty_test")
    assert updated_v.status == VideoStatus.FAILED


@pytest.mark.asyncio
async def test_agent_reuses_existing_transcript(test_setup):
    """Verifies that an existing valid transcript is immediately reused without calling caption or audio services."""
    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    from app.models.transcript import Transcript, TranscriptSegment
    existing = Transcript(
        video_id="vid_existing_transcript",
        language="en",
        method=TranscriptionMethod.CAPTIONS,
        status=TranscriptionStatus.TRANSCRIBED,
        segments=[
            TranscriptSegment(segment_id="seg_1", start_ms=0, end_ms=3000, text="Existing speech")
        ],
    )
    await t_repo.save(existing)

    record = VideoRecord(
        video_id="vid_existing_transcript",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Already Transcribed Video",
        duration_ms=30000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    result = await agent.run("vid_existing_transcript")
    assert result.video_id == "vid_existing_transcript"
    assert len(result.segments) == 1
    assert result.segments[0].text == "Existing speech"

    caption_svc.get_captions.assert_not_called()
    speech_svc.transcribe_audio.assert_not_called()


@pytest.mark.asyncio
async def test_agent_transient_caption_failure_falls_back_to_speech_to_text(test_setup):
    """Verifies that when caption retrieval encounters transient error, agent falls back to STT."""
    from app.core.exceptions import CaptionTransientNetworkError

    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    record = VideoRecord(
        video_id="vid_transient_cap_test",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Video with disconnected captions",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    # Caption service raises CaptionTransientNetworkError
    caption_svc.get_captions = AsyncMock(side_effect=CaptionTransientNetworkError("Server disconnected"))

    @asynccontextmanager
    async def mock_extract(source_url, video_id):
        yield "/tmp/mock_fallback.wav"

    audio_svc.extract_speech_audio = mock_extract

    mock_stt_result = STTResult(
        language="en",
        raw_segments=[
            {
                "start_ms": 0,
                "end_ms": 4000,
                "text": "Audio fallback successfully transcribed.",
                "words": [],
            }
        ],
        confidence=0.92,
    )
    speech_svc.transcribe_audio = AsyncMock(return_value=mock_stt_result)

    progress_messages = []

    def on_progress(msg: str):
        progress_messages.append(msg)

    transcript = await agent.run("vid_transient_cap_test", on_progress=on_progress)

    assert transcript.video_id == "vid_transient_cap_test"
    assert transcript.method == TranscriptionMethod.SPEECH_TO_TEXT
    assert len(transcript.segments) == 1
    assert transcript.segments[0].text == "Audio fallback successfully transcribed."

    assert "Checking available captions…" in progress_messages
    assert "Captions unavailable — transcribing audio instead…" in progress_messages


@pytest.mark.asyncio
async def test_agent_caption_and_stt_both_fail_raises_error(test_setup):
    """Verifies that when both caption and STT fallback fail, TranscriptionError is raised."""
    from app.core.exceptions import CaptionTransientNetworkError

    v_repo, t_repo, caption_svc, audio_svc, speech_svc, agent = test_setup

    record = VideoRecord(
        video_id="vid_both_fail_test",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Total Failure Video",
        duration_ms=60000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )
    await v_repo.save(record)

    caption_svc.get_captions = AsyncMock(side_effect=CaptionTransientNetworkError("Server disconnected"))

    @asynccontextmanager
    async def mock_extract(source_url, video_id):
        yield "/tmp/mock.wav"

    audio_svc.extract_speech_audio = mock_extract
    speech_svc.transcribe_audio = AsyncMock(side_effect=Exception("Speech API down"))

    with pytest.raises(TranscriptionError):
        await agent.run("vid_both_fail_test")

    updated_v = await v_repo.get_by_id("vid_both_fail_test")
    assert updated_v.status == VideoStatus.FAILED

