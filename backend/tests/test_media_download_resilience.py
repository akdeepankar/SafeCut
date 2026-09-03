import pytest
import os
import shutil
import httpx
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.media_download_service import MediaDownloadService
from app.services.gemini_service import GeminiSceneAnalysisService
from app.core.exceptions import VideoProcessingError, SceneAnalysisError

# Test 1: GCS staged video exists, consumer succeeds -> no fallback download
@pytest.mark.asyncio
async def test_access_video_media_gcs_success():
    storage_mock = MagicMock()
    storage_mock.download_if_needed.return_value = "/tmp/fake_staged.mp4"
    
    service = MediaDownloadService(temp_dir="/tmp/test_media", media_storage_service=storage_mock)
    
    with patch("os.path.exists", return_value=True):
        async with service.access_video_media(
            source_url="https://youtube.com/watch?v=123",
            video_id="vid_test",
            object_path="staged/path.mp4"
        ) as path:
            assert path == "/tmp/fake_staged.mp4"
            
    storage_mock.download_if_needed.assert_called_once_with("staged/path.mp4")


# Test 2: GCS staged video exists. Consumer raises error. Media fallback is NOT triggered.
@pytest.mark.asyncio
async def test_access_video_media_consumer_error_propagates():
    storage_mock = MagicMock()
    storage_mock.download_if_needed.return_value = "/tmp/fake_staged.mp4"
    
    service = MediaDownloadService(temp_dir="/tmp/test_media", media_storage_service=storage_mock)
    
    download_spy = MagicMock()
    service._download_video_ytdlp = download_spy

    with patch("os.path.exists", return_value=True):
        with pytest.raises(ValueError, match="Consumer disconnected"):
            async with service.access_video_media(
                source_url="https://youtube.com/watch?v=123",
                video_id="vid_test",
                object_path="staged/path.mp4"
            ) as path:
                assert path == "/tmp/fake_staged.mp4"
                # Raise consumer exception
                raise ValueError("Consumer disconnected")
                
    # Download spy should NOT be called since stage worked, consumer error just propagates
    download_spy.assert_not_called()


# Test 3: GCS staged media retrieval itself fails -> source download fallback runs
@pytest.mark.asyncio
async def test_access_video_media_gcs_fails_falls_back():
    storage_mock = MagicMock()
    storage_mock.download_if_needed.side_effect = RuntimeError("GCS Outage")
    
    service = MediaDownloadService(temp_dir="/tmp/test_media", media_storage_service=storage_mock)
    
    with patch.object(service, "_needs_ytdlp", return_value=True), \
         patch.object(service, "_download_video_ytdlp", return_value="/tmp/fallback_download.mp4") as dl_mock:
         
        async with service.access_video_media(
            source_url="https://youtube.com/watch?v=123",
            video_id="vid_test",
            object_path="staged/path.mp4"
        ) as path:
            assert path == "/tmp/fallback_download.mp4"
            
        dl_mock.assert_called_once()


# Test 4: Async source download uses aiter_bytes() -> no 'async for' requires __aiter__ error
@pytest.mark.asyncio
async def test_async_source_download_uses_aiter_bytes():
    service = MediaDownloadService(temp_dir="/tmp/test_media")
    
    # Mock httpx response with async iterator
    mock_response = MagicMock()
    async def mock_aiter_bytes():
        yield b"chunk1"
        yield b"chunk2"
    mock_response.aiter_bytes = mock_aiter_bytes
    
    # Mock stream to act as a proper async context manager
    class AsyncContextManagerMock:
        async def __aenter__(self):
            return mock_response
        async def __aexit__(self, exc_type, exc, tb):
            pass

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.stream.return_value = AsyncContextManagerMock()
    
    mock_file = MagicMock()
    with patch("httpx.AsyncClient", return_value=mock_client), \
         patch("shutil.copy2") as copy_mock, \
         patch("builtins.open", return_value=mock_file):
         
        async with service.access_video_media(
            source_url="https://example.com/direct.mp4",
            video_id="vid_direct",
            object_path=None
        ) as path:
            assert path.endswith("source_video.mp4")


# Test 5: Gemini attempt 1 raises RemoteProtocolError. Attempt 2 succeeds. Scene succeeds.
@pytest.mark.asyncio
async def test_gemini_retry_on_transient_error():
    service = GeminiSceneAnalysisService()
    service.model_name = "gemini-3.5-flash"
    
    mock_response = MagicMock()
    mock_response.text = '{"summary": "Test", "characters": [], "location": "Test", "actions": [], "visual_description": "Test"}'
    
    mock_client = MagicMock()
    
    # 1st attempt: Raise RemoteProtocolError under httpx/httpcore wrapper
    # 2nd attempt: return valid response
    import httpx
    import httpcore
    
    side_effects = [
        httpx.RemoteProtocolError("Server disconnected"),
        mock_response
    ]
    mock_client.models.generate_content.side_effect = side_effects
    
    mock_file = MagicMock()
    mock_file.__enter__.return_value.read.return_value = b"fake_image_bytes"
    
    with patch("google.genai.Client", return_value=mock_client), \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", return_value=mock_file), \
         patch("time.sleep") as sleep_mock: # bypass sleep delay in tests
         
        scene = await service.analyze_scene(
            video_id="vid_test",
            scene_id="cand_001",
            start_ms=0,
            end_ms=5000,
            frame_paths=["/tmp/frame.jpg"],
            transcript_text="hello",
            dialogue_segment_ids=[]
        )
        assert scene.summary == "Test"
        assert mock_client.models.generate_content.call_count == 2
        sleep_mock.assert_called_once()


# Test 6: Gemini fails with transient error 3 times -> SceneAnalysisError
@pytest.mark.asyncio
async def test_gemini_retry_exhausted():
    service = GeminiSceneAnalysisService()
    service.model_name = "gemini-3.5-flash"
    
    import httpx
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = httpx.RemoteProtocolError("Connection reset")
    
    mock_file = MagicMock()
    mock_file.__enter__.return_value.read.return_value = b"fake_image_bytes"
    
    with patch("google.genai.Client", return_value=mock_client), \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", return_value=mock_file), \
         patch("time.sleep") as sleep_mock:
         
        with pytest.raises(SceneAnalysisError, match="Gemini scene analysis failed"):
            await service.analyze_scene(
                video_id="vid_test",
                scene_id="cand_001",
                start_ms=0,
                end_ms=5000,
                frame_paths=["/tmp/frame.jpg"],
                transcript_text="hello",
                dialogue_segment_ids=[]
            )
        assert mock_client.models.generate_content.call_count == 3


# Test 7: Gemini returns permanent 400/401/403 style error -> no retry
@pytest.mark.asyncio
async def test_gemini_permanent_error_no_retry():
    service = GeminiSceneAnalysisService()
    service.model_name = "gemini-3.5-flash"
    
    import httpx
    mock_client = MagicMock()
    # 400 Bad Request
    mock_error = httpx.HTTPStatusError("Bad Request", request=MagicMock(), response=MagicMock(status_code=400))
    mock_client.models.generate_content.side_effect = mock_error
    
    mock_file = MagicMock()
    mock_file.__enter__.return_value.read.return_value = b"fake_image_bytes"
    
    with patch("google.genai.Client", return_value=mock_client), \
         patch("os.path.exists", return_value=True), \
         patch("builtins.open", return_value=mock_file), \
         patch("time.sleep") as sleep_mock:
         
        with pytest.raises(SceneAnalysisError):
            await service.analyze_scene(
                video_id="vid_test",
                scene_id="cand_001",
                start_ms=0,
                end_ms=5000,
                frame_paths=["/tmp/frame.jpg"],
                transcript_text="hello",
                dialogue_segment_ids=[]
            )
        assert mock_client.models.generate_content.call_count == 1
        sleep_mock.assert_not_called()
