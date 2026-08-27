import asyncio
from typing import Dict, List, Optional
from app.models.scene import Scene
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class InMemorySceneRepository(ISceneRepository):
    """
    In-memory storage for structured scenes.
    Thread-safe and fast for local development and unit tests.
    """

    def __init__(self) -> None:
        self._storage: Dict[str, List[Scene]] = {}
        self._lock = asyncio.Lock()

    async def save_scenes(self, video_id: str, scenes: List[Scene]) -> List[Scene]:
        async with self._lock:
            # Sort scenes by start_ms
            sorted_scenes = sorted(scenes, key=lambda s: s.start_ms)
            self._storage[video_id] = [s.model_copy() for s in sorted_scenes]
            logger.debug(f"Saved {len(scenes)} structured scenes for video {video_id}")
            return [s.model_copy() for s in sorted_scenes]

    async def get_by_video_id(self, video_id: str) -> List[Scene]:
        async with self._lock:
            scenes = self._storage.get(video_id, [])
            sorted_scenes = sorted(scenes, key=lambda s: s.start_ms)
            return [s.model_copy() for s in sorted_scenes]

    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        async with self._lock:
            scenes = self._storage.get(video_id, [])
            for s in scenes:
                if s.scene_id == scene_id:
                    return s.model_copy()
            return None

    async def exists_by_video_id(self, video_id: str) -> bool:
        async with self._lock:
            return video_id in self._storage and len(self._storage[video_id]) > 0

    async def delete_by_video_id(self, video_id: str) -> bool:
        async with self._lock:
            if video_id in self._storage:
                del self._storage[video_id]
                return True
            return False

    async def clear(self) -> None:
        """Clears all in-memory scenes."""
        async with self._lock:
            self._storage.clear()
