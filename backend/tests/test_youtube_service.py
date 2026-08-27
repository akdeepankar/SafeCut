import pytest
from unittest.mock import patch, MagicMock
from app.services.youtube import YouTubeService
from app.core.exceptions import InvalidURLError, VideoExtractionError


def test_extract_video_id_valid_urls():
    service = YouTubeService()

    valid_cases = [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("http://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ&t=10s", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?si=12345", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ]

    for url, expected_id in valid_cases:
        assert service.extract_video_id(url) == expected_id, f"Failed for url: {url}"


def test_extract_video_id_invalid_urls():
    service = YouTubeService()

    invalid_cases = [
        "",
        "https://vimeo.com/123456789",
        "https://example.com/video.mp4",
        "https://youtube.com/not_a_video",
        "https://youtube.com/watch?v=short",  # Not 11 chars
        "invalid_string",
    ]

    for url in invalid_cases:
        with pytest.raises(InvalidURLError):
            service.extract_video_id(url)


@pytest.mark.asyncio
async def test_fetch_metadata_success():
    service = YouTubeService()
    mock_info = {
        "title": "Test Video Title",
        "duration": 185,
        "thumbnail": "https://example.com/thumb.jpg",
        "uploader": "Test Channel",
        "description": "Test video description",
        "upload_date": "20240101",
        "view_count": 1000,
        "like_count": 50,
        "fps": 30,
        "resolution": "1080p",
    }

    with patch.object(service, "_extract_via_ytdlp", return_value=mock_info):
        meta = await service.fetch_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        assert meta.external_id == "dQw4w9WgXcQ"
        assert meta.title == "Test Video Title"
        assert meta.duration_ms == 185000
        assert meta.thumbnail_url == "https://example.com/thumb.jpg"
        assert meta.source_url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert meta.author == "Test Channel"


@pytest.mark.asyncio
async def test_fetch_metadata_fallback_oembed():
    service = YouTubeService()
    mock_oembed = {
        "title": "oEmbed Video Title",
        "author_name": "oEmbed Channel",
        "thumbnail_url": "https://example.com/oembed_thumb.jpg",
    }

    with patch.object(service, "_extract_via_ytdlp", side_effect=Exception("yt-dlp blocked")):
        with patch.object(service, "_fetch_oembed_fallback", return_value=mock_oembed):
            meta = await service.fetch_metadata("https://youtu.be/dQw4w9WgXcQ")

            assert meta.external_id == "dQw4w9WgXcQ"
            assert meta.title == "oEmbed Video Title"
            assert meta.thumbnail_url == "https://example.com/oembed_thumb.jpg"
            assert meta.duration_ms == 0


@pytest.mark.asyncio
async def test_fetch_metadata_failure():
    service = YouTubeService()

    with patch.object(service, "_extract_via_ytdlp", side_effect=Exception("Network error")):
        with patch.object(service, "_fetch_oembed_fallback", return_value=None):
            with pytest.raises(VideoExtractionError):
                await service.fetch_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
