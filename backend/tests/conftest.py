import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport
from app.config.settings import settings
settings.MEDIA_STORAGE_PROVIDER = "local"
from app.main import app
from app.repositories.memory.video_repository import InMemoryVideoRepository
from app.repositories.memory.transcript_repository import InMemoryTranscriptRepository
from app.repositories.memory.scene_repository import InMemorySceneRepository
from app.repositories.clickhouse.transcript_index_repository import (
    ClickHouseTranscriptIndexRepository,
)
from app.repositories.clickhouse.scene_index_repository import (
    ClickHouseSceneIndexRepository,
)
from app.api.deps import (
    get_video_repository,
    get_transcript_repository,
    get_scene_repository,
    get_clickhouse_transcript_repository,
    get_clickhouse_scene_repository,
)
from tests.test_clickhouse_repositories import MockClickHouseClient


@pytest.fixture(autouse=True)
def override_repositories():
    """
    Override Firestore and ClickHouse dependencies with fast, isolated in-memory repositories
    for general API unit and integration test runs.
    """
    v_repo = InMemoryVideoRepository()
    t_repo = InMemoryTranscriptRepository()
    s_repo = InMemorySceneRepository()

    ch_client = MockClickHouseClient()
    ch_t_repo = ClickHouseTranscriptIndexRepository(client=ch_client)
    ch_s_repo = ClickHouseSceneIndexRepository(client=ch_client)

    app.dependency_overrides[get_video_repository] = lambda: v_repo
    app.dependency_overrides[get_transcript_repository] = lambda: t_repo
    app.dependency_overrides[get_scene_repository] = lambda: s_repo
    app.dependency_overrides[get_clickhouse_transcript_repository] = lambda: ch_t_repo
    app.dependency_overrides[get_clickhouse_scene_repository] = lambda: ch_s_repo

    with patch("app.api.v1.health.check_firestore_health", new=AsyncMock(return_value=True)), \
         patch("app.api.v1.health.check_clickhouse_health", new=AsyncMock(return_value=True)):
        yield v_repo, t_repo, s_repo, ch_t_repo, ch_s_repo

    app.dependency_overrides.clear()


@pytest.fixture
async def async_client():
    """Async HTTP client for testing FastAPI endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
