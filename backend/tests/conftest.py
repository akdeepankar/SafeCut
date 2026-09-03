import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport
from app.config.settings import settings
settings.MEDIA_STORAGE_PROVIDER = "local"
from app.main import app
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.firestore.transcript_index_repository import (
    FirestoreTranscriptIndexRepository as ClickHouseTranscriptIndexRepository,
)
from app.repositories.firestore.scene_index_repository import (
    FirestoreSceneIndexRepository as ClickHouseSceneIndexRepository,
)
from app.api.deps import (
    get_video_repository,
    get_transcript_repository,
    get_scene_repository,
)
class MockClickHouseClient:
    def query(self, *args, **kwargs):
        return MagicMock(result_rows=[])
    def command(self, *args, **kwargs):
        return None

@pytest.fixture(autouse=True)
def override_repositories():
    """
    Override Firestore and ClickHouse dependencies with fast, isolated in-memory repositories
    for general API unit and integration test runs.
    """
    v_repo = InMemoryVideoRepository()
    t_repo = InMemoryTranscriptRepository()
    s_repo = InMemorySceneRepository()

    app.dependency_overrides[get_video_repository] = lambda: v_repo
    app.dependency_overrides[get_transcript_repository] = lambda: t_repo
    app.dependency_overrides[get_scene_repository] = lambda: s_repo

    with patch("app.api.v1.health.check_firestore_health", new=AsyncMock(return_value=True)):
        yield v_repo, t_repo, s_repo

    app.dependency_overrides.clear()


@pytest.fixture
async def async_client():
    """Async HTTP client for testing FastAPI endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
