import pytest
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.models.video import VideoRecord, VideoMetadata
from app.models.enums import VideoStatus, VideoSource


@pytest.mark.asyncio
async def test_in_memory_repository_crud():
    repo = InMemoryVideoRepository()

    record = VideoRecord(
        video_id="vid_test123",
        external_id="dQw4w9WgXcQ",
        source=VideoSource.YOUTUBE,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        title="Sample Video",
        duration_ms=120000,
        thumbnail_url="https://example.com/thumb.jpg",
        status=VideoStatus.IMPORTED,
    )

    # Save
    saved = await repo.save(record)
    assert saved.video_id == "vid_test123"

    # Get by ID
    fetched = await repo.get_by_id("vid_test123")
    assert fetched is not None
    assert fetched.title == "Sample Video"
    assert fetched.duration_ms == 120000

    # Get by external ID
    by_ext = await repo.get_by_external_id("dQw4w9WgXcQ")
    assert by_ext is not None
    assert by_ext.video_id == "vid_test123"

    # Update status
    updated = await repo.update_status("vid_test123", VideoStatus.TRANSCRIBING)
    assert updated is not None
    assert updated.status == VideoStatus.TRANSCRIBING

    # List all
    records = await repo.list_all()
    assert len(records) == 1

    # Delete
    deleted = await repo.delete("vid_test123")
    assert deleted is True

    # Not found after deletion
    assert await repo.get_by_id("vid_test123") is None
