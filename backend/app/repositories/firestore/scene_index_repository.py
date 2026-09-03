"""Firestore-backed implementation of IClickHouseSceneIndexRepository.

Now that ClickHouse is removed, scene context queries are served from Firestore.
This replaces the ClickHouse analytical memory layer.
"""
from typing import List, Optional
from app.models.scene import Scene
from app.repositories.interfaces.clickhouse_scene_repository import IClickHouseSceneIndexRepository
from app.repositories.firestore.scene_repository import FirestoreSceneRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreSceneIndexRepository(IClickHouseSceneIndexRepository):
    """
    Firestore-backed implementation of the scene analytical index.
    Replaces the ClickHouse scene index repository.
    """

    def __init__(self) -> None:
        self._scene_repo = FirestoreSceneRepository()

    async def insert_scenes(self, video_id: str, scenes: List[Scene]) -> int:
        """No-op: scenes are already in Firestore as the source of truth."""
        return len(scenes)

    async def delete_by_video_id(self, video_id: str) -> None:
        """No-op: do not delete from source-of-truth Firestore."""
        pass

    async def get_by_video_id(self, video_id: str) -> List[Scene]:
        """Retrieves all scenes for a video from Firestore."""
        scenes = await self._scene_repo.get_by_video_id(video_id)
        return scenes or []

    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        """Retrieves a single scene by ID from Firestore."""
        return await self._scene_repo.get_scene(video_id, scene_id)

    async def get_previous_scenes(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        """Returns preceding N scenes before the given timestamp."""
        all_scenes = await self._scene_repo.get_by_video_id(video_id)
        if not all_scenes:
            return []
        before = [s for s in all_scenes if s.start_ms < current_start_ms]
        before.sort(key=lambda s: s.start_ms)
        return before[-count:]

    async def get_next_scenes(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        """Returns succeeding N scenes after the given timestamp."""
        all_scenes = await self._scene_repo.get_by_video_id(video_id)
        if not all_scenes:
            return []
        after = [s for s in all_scenes if s.start_ms > current_start_ms]
        after.sort(key=lambda s: s.start_ms)
        return after[:count]

    async def get_character_scenes(
        self, video_id: str, character_name: str, limit: int = 20
    ) -> List[Scene]:
        """Returns scenes featuring the specified character."""
        all_scenes = await self._scene_repo.get_by_video_id(video_id)
        if not all_scenes:
            return []
        matched = [
            s for s in all_scenes
            if any(
                character_name.lower() in c.name.lower()
                for c in (s.characters or [])
            )
        ]
        matched.sort(key=lambda s: s.start_ms)
        return matched[:limit]

    async def get_scenes_in_range(
        self, video_id: str, start_ms: int, end_ms: int
    ) -> List[Scene]:
        """Returns scenes overlapping the given millisecond timeline range."""
        all_scenes = await self._scene_repo.get_by_video_id(video_id)
        if not all_scenes:
            return []
        overlapping = [
            s for s in all_scenes
            if s.start_ms <= end_ms and s.end_ms >= start_ms
        ]
        overlapping.sort(key=lambda s: s.start_ms)
        return overlapping

    async def search_scenes(
        self, video_id: str, query: str, limit: int = 20
    ) -> List[Scene]:
        """Full-text search across scene fields (case-insensitive substring)."""
        all_scenes = await self._scene_repo.get_by_video_id(video_id)
        if not all_scenes:
            return []
        q = query.lower()
        matched = [
            s for s in all_scenes
            if (
                q in (s.transcript or "").lower()
                or q in (s.summary or "").lower()
                or q in (s.narrative_purpose or "").lower()
                or q in (s.visual_description or "").lower()
                or q in (s.location or "").lower()
            )
        ]
        matched.sort(key=lambda s: s.start_ms)
        return matched[:limit]

    async def count_by_video_id(self, video_id: str) -> int:
        """Returns count of scenes for a video."""
        scenes = await self._scene_repo.get_by_video_id(video_id)
        return len(scenes) if scenes else 0
