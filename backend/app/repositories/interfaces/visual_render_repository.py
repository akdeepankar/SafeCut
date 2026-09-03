from abc import ABC, abstractmethod
from typing import Optional, List, Tuple
from app.models.visual_render import VisualAdaptationRender


class IVisualRenderRepository(ABC):
    """Abstract interface for persisting and querying full-length visual adaptation renders."""

    @abstractmethod
    async def save_render(self, video_id: str, render: VisualAdaptationRender) -> VisualAdaptationRender:
        """Persists or updates a VisualAdaptationRender entity."""
        pass

    @abstractmethod
    async def get_render(self, video_id: str, render_id: str) -> Optional[VisualAdaptationRender]:
        """Retrieves a VisualAdaptationRender by video_id and render_id."""
        pass

    @abstractmethod
    async def get_latest_render_for_execution(self, video_id: str, execution_id: str) -> Optional[VisualAdaptationRender]:
        """Retrieves the latest completed/active visual render for a specific execution."""
        pass

    @abstractmethod
    async def get_renders_for_execution(self, video_id: str, execution_id: str) -> List[VisualAdaptationRender]:
        """Retrieves all visual renders for a specific execution in chronological order."""
        pass

    @abstractmethod
    async def get_renders_for_video(self, video_id: str) -> List[VisualAdaptationRender]:
        """Retrieves all visual renders for a video."""
        pass

    @abstractmethod
    async def list_renders_for_video(self, video_id: str) -> List[VisualAdaptationRender]:
        """Retrieves all visual renders for a video."""
        pass

    @abstractmethod
    async def find_render_by_id(self, render_id: str) -> Optional[Tuple[str, VisualAdaptationRender]]:
        """Searches across all videos for a visual render by render_id. Returns (video_id, render) or None."""
        pass

    @abstractmethod
    async def find_latest_render_by_execution_id(self, execution_id: str) -> Optional[Tuple[str, VisualAdaptationRender]]:
        """Searches across all videos for the latest visual render associated with an execution_id."""
        pass
