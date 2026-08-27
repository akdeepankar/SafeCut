import pytest
from unittest.mock import patch, AsyncMock
from contextlib import asynccontextmanager
from httpx import AsyncClient

from app.models.video import VideoMetadata
from app.services.youtube import YouTubeService
from app.services.caption_service import CaptionService, CaptionResult
from app.services.audio_service import AudioService
from app.services.speech_to_text_service import GoogleCloudSpeechToTextService, STTResult


@pytest.mark.asyncio
async def test_transcribe_flow_with_captions(async_client: AsyncClient):
    # 1. Import video
    mock_metadata = VideoMetadata(
        external_id="dQw4w9WgXcQ",
        title="Rick Astley Video",
        duration_ms=213000,
        thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    )

    with patch.object(YouTubeService, "fetch_metadata", new=AsyncMock(return_value=mock_metadata)):
        import_res = await async_client.post(
            "/api/videos/import",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )
        assert import_res.status_code == 201
        video_id = import_res.json()["video_id"]

    # 2. Mock CaptionService returns captions
    mock_caption_res = CaptionResult(
        available=True,
        is_manual=True,
        language="en",
        raw_segments=[
            {
                "start_ms": 0,
                "end_ms": 4200,
                "text": "Where are you going?",
                "words": [{"text": "Where", "start_ms": 0, "end_ms": 400}],
            }
        ],
    )

    with patch.object(CaptionService, "get_captions", new=AsyncMock(return_value=mock_caption_res)):
        # 3. Trigger POST /api/videos/{video_id}/transcribe
        transcribe_res = await async_client.post(f"/api/videos/{video_id}/transcribe")
        assert transcribe_res.status_code == 200
        data = transcribe_res.json()

        assert data["video_id"] == video_id
        assert data["status"] == "transcribed"
        assert data["language"] == "en"
        assert data["method"] == "captions"
        assert data["segment_count"] == 1

        # 4. Fetch full transcript via GET /api/videos/{video_id}/transcript
        transcript_res = await async_client.get(f"/api/videos/{video_id}/transcript")
        assert transcript_res.status_code == 200
        t_data = transcript_res.json()

        assert t_data["video_id"] == video_id
        assert t_data["language"] == "en"
        assert t_data["method"] == "captions"
        assert len(t_data["segments"]) == 1
        assert t_data["segments"][0]["text"] == "Where are you going?"
        assert t_data["segments"][0]["words"][0]["text"] == "Where"


@pytest.mark.asyncio
async def test_transcribe_flow_with_speech_to_text(async_client: AsyncClient):
    # 1. Import video
    mock_metadata = VideoMetadata(
        external_id="dQw4w9WgXcQ",
        title="Podcast Clip",
        duration_ms=60000,
        thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    )

    with patch.object(YouTubeService, "fetch_metadata", new=AsyncMock(return_value=mock_metadata)):
        import_res = await async_client.post(
            "/api/videos/import",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )
        assert import_res.status_code == 201
        video_id = import_res.json()["video_id"]

    # 2. Mock captions unavailable
    mock_caption_res = CaptionResult(available=False)

    @asynccontextmanager
    async def mock_extract(self, source_url, v_id):
        yield "/tmp/mock.wav"

    mock_stt_res = STTResult(
        language="en",
        raw_segments=[
            {
                "start_ms": 500,
                "end_ms": 3000,
                "text": "This is spoken audio transcription.",
                "words": [{"text": "This", "start_ms": 500, "end_ms": 800}],
            }
        ],
        confidence=0.96,
    )

    with patch.object(CaptionService, "get_captions", new=AsyncMock(return_value=mock_caption_res)):
        with patch.object(AudioService, "extract_speech_audio", mock_extract):
            with patch.object(GoogleCloudSpeechToTextService, "transcribe_audio", new=AsyncMock(return_value=mock_stt_res)):
                # 3. Transcribe
                res = await async_client.post(f"/api/videos/{video_id}/transcribe")
                assert res.status_code == 200
                data = res.json()
                assert data["video_id"] == video_id
                assert data["method"] == "speech_to_text"
                assert data["status"] == "transcribed"
                assert data["segment_count"] == 1

                # 4. Fetch transcript
                get_t = await async_client.get(f"/api/videos/{video_id}/transcript")
                assert get_t.status_code == 200
                t_data = get_t.json()
                assert t_data["method"] == "speech_to_text"
                assert t_data["segments"][0]["text"] == "This is spoken audio transcription."


@pytest.mark.asyncio
async def test_transcribe_video_not_found(async_client: AsyncClient):
    res = await async_client.post("/api/videos/vid_nonexistent/transcribe")
    assert res.status_code == 404
    assert res.json()["error"] == "VideoNotFoundError"


@pytest.mark.asyncio
async def test_get_transcript_not_found(async_client: AsyncClient):
    res = await async_client.get("/api/videos/vid_not_transcribed_yet/transcript")
    assert res.status_code == 404
    assert res.json()["error"] == "TranscriptNotFoundError"
