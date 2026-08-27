import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.video_intake import VideoIntakeService
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.services.youtube import YouTubeService
from app.models.video import VideoMetadata
from app.models.enums import VideoStatus, VideoSource
from app.core.exceptions import VideoNotFoundError


@pytest.mark.asyncio
async def test_video_intake_import():
    repo = InMemoryVideoRepository()
    youtube_service = MagicMock(spec=YouTubeService)

    mock_metadata = VideoMetadata(
        external_id="dQw4w9WgXcQ",
        title="Rick Astley - Never Gonna Give You Up",
        duration_ms=213000,
        thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        author="RickAstleyVEVO",
    )
    youtube_service.fetch_metadata = AsyncMock(return_value=mock_metadata)

    intake_service = VideoIntakeService(repository=repo, youtube_service=youtube_service)

    record = await intake_service.import_youtube_video("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    assert record.video_id.startswith("vid_")
    assert record.title == "Rick Astley - Never Gonna Give You Up"
    assert record.duration_ms == 213000
    assert record.source == VideoSource.YOUTUBE
    assert record.status == VideoStatus.IMPORTED
    assert record.thumbnail_url == "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg"

    # Verify repository storage
    stored = await repo.get_by_id(record.video_id)
    assert stored is not None
    assert stored.video_id == record.video_id


@pytest.mark.asyncio
async def test_video_intake_get_and_list():
    repo = InMemoryVideoRepository()
    youtube_service = MagicMock(spec=YouTubeService)
    intake_service = VideoIntakeService(repository=repo, youtube_service=youtube_service)

    with pytest.raises(VideoNotFoundError):
        await intake_service.get_video("vid_nonexistent")
