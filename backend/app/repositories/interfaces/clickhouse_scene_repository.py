from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.scene import Scene


class IClickHouseSceneIndexRepository(ABC):
    """Abstract interface for ClickHouse analytical indexing and querying of scenes."""

    @abstractmethod
    async def insert_scenes(self, video_id: str, scenes: List[Scene]) -> int:
        """Indexes structured scenes into ClickHouse table safecut_scenes."""
        pass

    @abstractmethod
    async def delete_by_video_id(self, video_id: str) -> None:
        """Deletes all indexed scenes for a single video_id."""
        pass

    @abstractmethod
    async def get_by_video_id(self, video_id: str) -> List[Scene]:
        """Retrieves all indexed scenes for a video_id ordered by start_ms."""
        pass

    @abstractmethod
    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        """Retrieves a single scene by scene_id."""
        pass

    @abstractmethod
    async def get_previous_scenes(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        """Returns the preceding N scenes before the given timestamp ordered by start_ms ASC."""
        pass

    @abstractmethod
    async def get_next_scenes(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        """Returns the succeeding N scenes after the given timestamp ordered by start_ms ASC."""
        pass

    @abstractmethod
    async def get_character_scenes(
        self, video_id: str, character_name: str, limit: int = 20
    ) -> List[Scene]:
        """Returns scenes featuring the specified character."""
        pass

    @abstractmethod
    async def get_scenes_in_range(
        self, video_id: str, start_ms: int, end_ms: int
    ) -> List[Scene]:
        """Returns scenes overlapping the given millisecond timeline range."""
        pass

    @abstractmethod
    async def search_scenes(
        self, video_id: str, query: str, limit: int = 20
    ) -> List[Scene]:
        """Performs full text search across summary, transcript, purpose, and visual description."""
        pass

    @abstractmethod
    async def count_by_video_id(self, video_id: str) -> int:
        """Returns the count of indexed scenes for a video_id."""
        pass
