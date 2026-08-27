from typing import List, Optional, Tuple, Dict
from app.models.visual_spec import VisualGenerationSpec
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository


class InMemoryVisualGenerationSpecRepository(IVisualGenerationSpecRepository):
    """In-memory implementation of IVisualGenerationSpecRepository for testing."""

    def __init__(self) -> None:
        # Map: video_id -> {spec_id: VisualGenerationSpec}
        self._specs: Dict[str, Dict[str, VisualGenerationSpec]] = {}

    async def save_spec(self, video_id: str, spec: VisualGenerationSpec) -> VisualGenerationSpec:
        if video_id not in self._specs:
            self._specs[video_id] = {}
        self._specs[video_id][spec.spec_id] = spec.model_copy(deep=True)
        return spec

    async def get_spec(self, video_id: str, spec_id: str) -> Optional[VisualGenerationSpec]:
        specs = self._specs.get(video_id, {})
        spec = specs.get(spec_id)
        return spec.model_copy(deep=True) if spec else None

    async def get_spec_by_plan_id(self, video_id: str, plan_id: str) -> Optional[VisualGenerationSpec]:
        specs = self._specs.get(video_id, {}).values()
        for s in specs:
            if s.plan_id == plan_id:
                return s.model_copy(deep=True)
        return None

    async def list_specs_for_video(self, video_id: str) -> List[VisualGenerationSpec]:
        specs = list(self._specs.get(video_id, {}).values())
        specs.sort(key=lambda s: s.created_at.timestamp() if s.created_at else 0, reverse=True)
        return [s.model_copy(deep=True) for s in specs]

    async def find_spec_by_id(self, spec_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        for video_id, specs in self._specs.items():
            if spec_id in specs:
                return video_id, specs[spec_id].model_copy(deep=True)
        return None

    async def find_spec_by_plan_id(self, plan_id: str) -> Optional[Tuple[str, VisualGenerationSpec]]:
        for video_id, specs in self._specs.items():
            for s in specs.values():
                if s.plan_id == plan_id:
                    return video_id, s.model_copy(deep=True)
        return None
