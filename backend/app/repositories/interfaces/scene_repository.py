from abc import ABC, abstractmethod
from typing import Optional, List
from app.models.scene import Scene


class ISceneRepository(ABC):
    """Abstract interface for storing and querying structured cinematic scenes."""

    @abstractmethod
    async def save_scenes(self, video_id: str, scenes: List[Scene]) -> List[Scene]:
        """Stores or replaces all scenes for a given video_id."""
        pass

    @abstractmethod
    async def get_by_video_id(self, video_id: str) -> List[Scene]:
        """Retrieves all scenes for a given video_id, ordered by start_ms."""
        pass

    @abstractmethod
    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        """Retrieves a single scene by video_id and scene_id."""
        pass

    @abstractmethod
    async def exists_by_video_id(self, video_id: str) -> bool:
        """Checks if structured scenes exist for a given video."""
        pass

    @abstractmethod
    async def delete_by_video_id(self, video_id: str) -> bool:
        """Deletes all scenes for a given video_id."""
        pass
