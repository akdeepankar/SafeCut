import pytest
from unittest.mock import patch, AsyncMock
from httpx import AsyncClient
from app.models.video import VideoMetadata
from app.services.youtube import YouTubeService


@pytest.mark.asyncio
async def test_health_endpoints(async_client: AsyncClient):
    # Test root /health
    res1 = await async_client.get("/health")
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["status"] in ["ok", "healthy", "degraded"]
    assert "services" in data1
    assert "firestore" in data1["services"]
    assert "clickhouse" in data1["services"]
    assert "vertex_ai" in data1["services"]

    # Test /api/health
    res2 = await async_client.get("/api/health")
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["status"] in ["ok", "healthy", "degraded"]
    assert "services" in data2
    assert "clickhouse" in data2["services"]


@pytest.mark.asyncio
async def test_post_video_import_success(async_client: AsyncClient):
    mock_metadata = VideoMetadata(
        external_id="dQw4w9WgXcQ",
        title="Rick Astley - Never Gonna Give You Up",
        duration_ms=213000,
        thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        author="RickAstleyVEVO",
    )

    with patch.object(YouTubeService, "fetch_metadata", new=AsyncMock(return_value=mock_metadata)):
        response = await async_client.post(
            "/api/videos/import",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        )

        assert response.status_code == 201
        data = response.json()

        # Check required fields
        assert "video_id" in data
        assert data["video_id"].startswith("vid_")
        assert data["source"] == "youtube"
        assert data["source_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert data["title"] == "Rick Astley - Never Gonna Give You Up"
        assert data["duration_ms"] == 213000
        assert data["thumbnail_url"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg"
        assert data["status"] == "imported"

        # Check GET /api/videos/{video_id}
        video_id = data["video_id"]
        get_res = await async_client.get(f"/api/videos/{video_id}")
        assert get_res.status_code == 200
        assert get_res.json()["video_id"] == video_id

        # Check GET /api/videos
        list_res = await async_client.get("/api/videos")
        assert list_res.status_code == 200
        assert len(list_res.json()) >= 1


@pytest.mark.asyncio
async def test_post_video_import_invalid_url(async_client: AsyncClient):
    response = await async_client.post(
        "/api/videos/import",
        json={"url": "https://invalid-site.com/not-youtube"},
    )
    assert response.status_code == 400
    data = response.json()
    assert data["error"] == "InvalidURLError"
    assert "not a valid YouTube video link" in data["message"]


@pytest.mark.asyncio
async def test_post_video_import_missing_payload(async_client: AsyncClient):
    response = await async_client.post(
        "/api/videos/import",
        json={},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_video_not_found(async_client: AsyncClient):
    response = await async_client.get("/api/videos/vid_doesnotexist")
    assert response.status_code == 404
    data = response.json()
    assert data["error"] == "VideoNotFoundError"
