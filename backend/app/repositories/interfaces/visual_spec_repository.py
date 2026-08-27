from abc import ABC, abstractmethod
from typing import Optional, List, Tuple

from app.models.visual_spec import VisualGenerationSpec


class IVisualGenerationSpecRepository(ABC):
    """Interface for persisting and retrieving visual generation specifications."""

    @abstractmethod
    async def save_spec(self, video_id: str, spec: VisualGenerationSpec) -> VisualGenerationSpec:
        """Persists or updates a VisualGenerationSpec record."""
        pass

    @abstractmethod
    async def get_spec(self, video_id: str, spec_id: str) -> Optional[VisualGenerationSpec]:
        """Retrieves a VisualGenerationSpec by video_id and spec_id."""
        pass

    @abstractmethod
    async def get_spec_by_plan_id(self, video_id: str, plan_id: str) -> Optional[VisualGenerationSpec]:
        """Retrieves the VisualGenerationSpec for a given plan within a video."""
        pass

    @abstractmethod
    async def list_specs_for_video(self, video_id: str) -> List[VisualGenerationSpec]:
        """Lists all VisualGenerationSpecs for a given video."""
        pass

    @abstractmethod
    async def find_spec_by_id(self, spec_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        """Finds a spec across all videos by spec_id. Returns (video_id, spec) or None."""
        pass

    @abstractmethod
    async def find_spec_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        """Finds a spec across all videos by plan_id. Returns (video_id, spec) or None."""
        pass
