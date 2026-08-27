import pytest
import os
from unittest.mock import patch, AsyncMock, MagicMock
from httpx import AsyncClient
from app.config.settings import settings
from app.models.enums import VideoStatus, VideoSource
from app.models.video import VideoRecord

@pytest.mark.asyncio
async def test_source_endpoint_authenticated_success(async_client: AsyncClient, override_repositories):
    v_repo, _, _, _, _ = override_repositories

    # Seed a video record in our mock repository
    video_id = "vid_test_reg_123"
    rec = VideoRecord(
        video_id=video_id,
        external_id="ext_test",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=ext_test",
        title="Test Source Regression Video",
        duration_ms=60000,
        thumbnail_url="http://example.com/thumb.jpg",
        status=VideoStatus.COMPLETED,
        source_media_cached=True,
    )
    await v_repo.save(rec)

    # 1. Unauthenticated request should fail with 401
    res = await async_client.get(f"/api/videos/{video_id}/source")
    assert res.status_code == 401

    # 2. Authenticated request (without project/job context)
    # Since they are mock users in the test suite, we fallback gracefully for mock users
    # directly using headers
    headers = {"Authorization": "Bearer mock-id-token-google"}
    res = await async_client.get(f"/api/videos/{video_id}/source", headers=headers)
    
    # It will try to serve the local video, or default to the default test video on disk.
    assert res.status_code in (200, 404)


@pytest.mark.asyncio
async def test_source_endpoint_self_healing(async_client: AsyncClient, override_repositories):
    v_repo, _, _, _, _ = override_repositories
    video_id = "vid_test_self_heal"

    # Ensure no record exists in repository
    assert await v_repo.get_by_id(video_id) is None

    # Try streaming - should return 401 unauthenticated
    res = await async_client.get(f"/api/videos/{video_id}/source")
    assert res.status_code == 401

    headers = {"Authorization": "Bearer mock-id-token-google"}
    
    # We query projects/jobs in Firestore to verify ownership.
    # We patch Firestore query stream to return a mock project or job context owned by the mock user.
    mock_project_doc = MagicMock()
    mock_project_doc.id = "proj_test_self_heal"
    mock_project_doc.to_dict.return_value = {
        "project_id": "proj_test_self_heal",
        "owner_uid": "mock_google_user_id",
        "video_id": video_id,
        "source_url": "https://youtube.com/watch?v=test_self_heal",
        "title": "Self Healed Project Video",
    }
    
    mock_query = MagicMock()
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.stream.return_value = [mock_project_doc]
    
    orig_exists = os.path.exists
    def mock_exists(path):
        if "vid_test_self_heal" in str(path):
            return True
        return orig_exists(path)
    
    with patch("google.cloud.firestore_v1.collection.CollectionReference.where", return_value=mock_query), \
         patch("os.path.exists", side_effect=mock_exists), \
         patch("app.api.v1.videos.FileResponse", return_value="dummy_response"):
        # Now, if we hit the endpoint, it should find our mock project, verify ownership,
        # self-heal and create the VideoRecord, and proceed to serve/stream the source media.
        res = await async_client.get(f"/api/videos/{video_id}/source", headers=headers)
        
        # Check that a VideoRecord was successfully self-healed in the repository!
        healed_record = await v_repo.get_by_id(video_id)
        assert healed_record is not None
        assert healed_record.video_id == video_id
        assert healed_record.title == "Self Healed Project Video"
        assert healed_record.source_url == "https://youtube.com/watch?v=test_self_heal"


@pytest.mark.asyncio
async def test_get_source_video_url_endpoint(async_client: AsyncClient, override_repositories):
    v_repo, _, _, _, _ = override_repositories
    video_id = "vid_test_source_url"

    rec = VideoRecord(
        video_id=video_id,
        external_id="ext_test",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=ext_test",
        title="Test Source URL Video",
        duration_ms=60000,
        thumbnail_url="http://example.com/thumb.jpg",
        status=VideoStatus.COMPLETED,
        source_media_cached=True,
    )
    await v_repo.save(rec)

    # 1. Unauthenticated request should fail with 401
    res = await async_client.get(f"/api/videos/{video_id}/source-url")
    assert res.status_code == 401

    # 2. Authenticated request
    headers = {"Authorization": "Bearer mock-id-token-google"}
    
    mock_project_doc = MagicMock()
    mock_project_doc.id = "proj_test_source_url"
    mock_project_doc.to_dict.return_value = {
        "project_id": "proj_test_source_url",
        "owner_uid": "mock_google_user_id",
        "video_id": video_id,
        "source_url": "https://youtube.com/watch?v=ext_test",
        "title": "Test Source URL Video",
    }
    
    mock_query = MagicMock()
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.stream.return_value = [mock_project_doc]

    with patch("google.cloud.firestore_v1.collection.CollectionReference.where", return_value=mock_query):
        res = await async_client.get(f"/api/videos/{video_id}/source-url", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["video_id"] == video_id
        assert "url" in data
        assert "expires_at" in data


@pytest.mark.asyncio
async def test_media_access_service_strategies_and_streaming(async_client: AsyncClient, override_repositories):
    v_repo, _, _, _, _ = override_repositories
    video_id = "vid_access_test_999"

    rec = VideoRecord(
        video_id=video_id,
        external_id="ext_test",
        source=VideoSource.YOUTUBE,
        source_url="https://youtube.com/watch?v=ext_test",
        title="Test Access Video",
        duration_ms=60000,
        thumbnail_url="http://example.com/thumb.jpg",
        status=VideoStatus.COMPLETED,
        source_media_cached=True,
        source_media_path="/tmp/dummy.mp4",
    )
    await v_repo.save(rec)

    # Mock owner doc
    mock_project_doc = MagicMock()
    mock_project_doc.id = "proj_test"
    mock_project_doc.to_dict.return_value = {
        "project_id": "proj_test",
        "owner_uid": "mock_google_user_id",
        "video_id": video_id,
        "source_url": "https://youtube.com/watch?v=ext_test",
        "title": "Test Access Video",
    }
    mock_query = MagicMock()
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.stream.return_value = [mock_project_doc]

    headers = {"Authorization": "Bearer mock-id-token-google"}

    from unittest.mock import mock_open

    with patch("google.cloud.firestore_v1.collection.CollectionReference.where", return_value=mock_query), \
         patch("os.path.getsize", return_value=5000), \
         patch("builtins.open", mock_open(read_data=b"test_bytes")):
        # 1. Test source-url endpoint returns strategy and proxy stream URL under local mode
        res = await async_client.get(f"/api/videos/{video_id}/source-url", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["access_strategy"] == "LOCAL_DEV_PLAYBACK"
        assert f"/api/videos/{video_id}/source" in data["url"]

        # 2. Test stream endpoint supports partial HTTP range streaming
        stream_headers = {"Range": "bytes=0-1023", **headers}
        res_stream = await async_client.get(f"/api/videos/{video_id}/stream", headers=stream_headers)
        assert res_stream.status_code == 206
        assert "Content-Range" in res_stream.headers
        assert "bytes 0-1023" in res_stream.headers["Content-Range"]
