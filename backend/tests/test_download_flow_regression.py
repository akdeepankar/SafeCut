import pytest
import os
from unittest.mock import patch, MagicMock
from httpx import AsyncClient
from app.config.settings import settings
from app.models.enums import VisualRenderStatus
from app.models.visual_render import VisualAdaptationRender
from app.api.deps import get_visual_render_repository
from app.main import app

class MockVisualRenderRepository:
    def __init__(self):
        self.renders = {}

    async def save_render(self, render: VisualAdaptationRender) -> None:
        self.renders[render.render_id] = render

    async def find_render_by_id(self, render_id: str):
        render = self.renders.get(render_id)
        if render:
            return render.video_id, render
        return None

@pytest.fixture(autouse=True)
def setup_mock_render_repo():
    repo = MockVisualRenderRepository()
    app.dependency_overrides[get_visual_render_repository] = lambda: repo
    yield repo
    app.dependency_overrides.pop(get_visual_render_repository, None)

@pytest.mark.asyncio
async def test_download_url_completed_success(async_client: AsyncClient, setup_mock_render_repo):
    render_repo = setup_mock_render_repo

    render_id = "vrender_test_download_completed"
    video_id = "vid_test_download_completed"

    render = VisualAdaptationRender(
        render_id=render_id,
        visual_execution_id="exec_123",
        plan_id="plan_123",
        video_id=video_id,
        status=VisualRenderStatus.COMPLETED,
        output_path="projects/proj_test_download/videos/vid_test_download_completed/render.mp4",
        replacement_start_ms=1000,
        replacement_end_ms=5000,
        original_duration_ms=60000,
        provider="vertex_ai_veo",
        model="veo-3.1",
        generation_mode="EDIT_ONLY",
    )
    await render_repo.save_render(render)

    # Mock Firestore query for ownership validation
    mock_project_doc = MagicMock()
    mock_project_doc.id = "proj_test_download"
    mock_project_doc.to_dict.return_value = {
        "project_id": "proj_test_download",
        "owner_uid": "mock_google_user_id",
        "video_id": video_id,
        "title": "Notebook Family Film",
    }
    
    mock_query = MagicMock()
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.stream.return_value = [mock_project_doc]

    headers = {"Authorization": "Bearer mock-id-token-google"}

    with patch("google.cloud.firestore_v1.collection.CollectionReference.where", return_value=mock_query), \
         patch("app.services.storage_provider.LocalMediaStorageProvider.exists", return_value=True), \
         patch("app.services.storage_provider.GoogleCloudStorageProvider.exists", return_value=True):
        
        res = await async_client.get(f"/api/visual-renders/{render_id}/download-url", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert data["render_id"] == render_id
        assert "url" in data
        assert data["filename"] == "Notebook-Family-Film-SafeCut.mp4"


@pytest.mark.asyncio
async def test_download_url_render_incomplete(async_client: AsyncClient, setup_mock_render_repo):
    render_repo = setup_mock_render_repo

    render_id = "vrender_test_incomplete"
    video_id = "vid_test_incomplete"

    render = VisualAdaptationRender(
        render_id=render_id,
        visual_execution_id="exec_123",
        plan_id="plan_123",
        video_id=video_id,
        status=VisualRenderStatus.RENDERING, # NOT COMPLETED
        output_path="projects/proj_test_download/videos/vid_test_download_completed/render.mp4",
        replacement_start_ms=1000,
        replacement_end_ms=5000,
        original_duration_ms=60000,
        provider="vertex_ai_veo",
        model="veo-3.1",
        generation_mode="EDIT_ONLY",
    )
    await render_repo.save_render(render)

    headers = {"Authorization": "Bearer mock-id-token-google"}

    res = await async_client.get(f"/api/visual-renders/{render_id}/download-url", headers=headers)
    assert res.status_code == 400
    assert "video is still rendering" in res.json()["detail"]


@pytest.mark.asyncio
async def test_download_url_gcs_object_missing(async_client: AsyncClient, setup_mock_render_repo):
    render_repo = setup_mock_render_repo

    render_id = "vrender_test_missing_gcs"
    video_id = "vid_test_missing_gcs"

    render = VisualAdaptationRender(
        render_id=render_id,
        visual_execution_id="exec_123",
        plan_id="plan_123",
        video_id=video_id,
        status=VisualRenderStatus.COMPLETED,
        output_path="projects/proj_test_download/videos/vid_test_download_completed/render.mp4",
        replacement_start_ms=1000,
        replacement_end_ms=5000,
        original_duration_ms=60000,
        provider="vertex_ai_veo",
        model="veo-3.1",
        generation_mode="EDIT_ONLY",
    )
    await render_repo.save_render(render)

    # Mock Firestore query for ownership validation
    mock_project_doc = MagicMock()
    mock_project_doc.id = "proj_test_download"
    mock_project_doc.to_dict.return_value = {
        "project_id": "proj_test_download",
        "owner_uid": "mock_google_user_id",
        "video_id": video_id,
        "title": "Notebook Family Film",
    }
    
    mock_query = MagicMock()
    mock_query.where.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.stream.return_value = [mock_project_doc]

    headers = {"Authorization": "Bearer mock-id-token-google"}

    with patch("google.cloud.firestore_v1.collection.CollectionReference.where", return_value=mock_query), \
         patch("app.services.storage_provider.LocalMediaStorageProvider.exists", return_value=False), \
         patch("app.services.storage_provider.GoogleCloudStorageProvider.exists", return_value=False):
        
        res = await async_client.get(f"/api/visual-renders/{render_id}/download-url", headers=headers)
        assert res.status_code == 404
        assert "video couldn't be found" in res.json()["detail"]


@pytest.mark.asyncio
async def test_legacy_output_route_supports_head(async_client: AsyncClient, setup_mock_render_repo):
    render_repo = setup_mock_render_repo

    render_id = "vrender_test_head_support"
    video_id = "vid_test_head_support"

    render = VisualAdaptationRender(
        render_id=render_id,
        visual_execution_id="exec_123",
        plan_id="plan_123",
        video_id=video_id,
        status=VisualRenderStatus.COMPLETED,
        output_path="projects/proj_test_download/videos/vid_test_download_completed/render.mp4",
        replacement_start_ms=1000,
        replacement_end_ms=5000,
        original_duration_ms=60000,
        provider="vertex_ai_veo",
        model="veo-3.1",
        generation_mode="EDIT_ONLY",
    )
    await render_repo.save_render(render)

    # Test HEAD request
    with patch("app.services.storage_provider.LocalMediaStorageProvider.get_metadata", return_value={"size_bytes": 1024}), \
         patch("app.services.storage_provider.GoogleCloudStorageProvider.get_metadata", return_value={"size_bytes": 1024}):
        res = await async_client.request("HEAD", f"/api/visual-renders/{render_id}/output")
        assert res.status_code == 200
        assert res.headers["Content-Type"] == "video/mp4"
        assert res.headers["Content-Length"] == "1024"
