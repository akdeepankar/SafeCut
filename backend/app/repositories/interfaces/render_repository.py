from abc import ABC, abstractmethod
from typing import Optional, List, Tuple
from app.models.render import AdaptationRender


class IAdaptationRenderRepository(ABC):
    """Abstract interface for persisting and querying full-length adaptation renders."""

    @abstractmethod
    async def save_render(self, video_id: str, render: AdaptationRender) -> AdaptationRender:
        """Persists or updates an AdaptationRender entity."""
        pass

    @abstractmethod
    async def get_render(self, video_id: str, render_id: str) -> Optional[AdaptationRender]:
        """Retrieves an AdaptationRender by video_id and render_id."""
        pass

    @abstractmethod
    async def get_latest_render_for_execution(self, video_id: str, execution_id: str) -> Optional[AdaptationRender]:
        """Retrieves the latest completed/active render for a specific execution."""
        pass

    @abstractmethod
    async def get_renders_for_execution(self, video_id: str, execution_id: str) -> List[AdaptationRender]:
        """Retrieves all renders for a specific execution in chronological order."""
        pass

    @abstractmethod
    async def get_renders_for_video(self, video_id: str) -> List[AdaptationRender]:
        """Retrieves all renders for a video."""
        pass

    @abstractmethod
    async def find_render_by_id(self, render_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        """Searches across all videos for a render by render_id. Returns (video_id, render) or None."""
        pass

    @abstractmethod
    async def find_latest_render_by_execution_id(self, execution_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        """Searches across all videos for the latest render by execution_id. Returns (video_id, render) or None."""
        pass
