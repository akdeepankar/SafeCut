from typing import Dict, List, Optional, Tuple
from app.models.render import AdaptationRender
from app.repositories.interfaces.render_repository import IAdaptationRenderRepository


class InMemoryAdaptationRenderRepository(IAdaptationRenderRepository):
    """In-memory mock repository for adaptation renders used in tests and local development."""

    def __init__(self) -> None:
        # Map: video_id -> {render_id: AdaptationRender}
        self._renders: Dict[str, Dict[str, AdaptationRender]] = {}

    async def save_render(self, video_id: str, render: AdaptationRender) -> AdaptationRender:
        if video_id not in self._renders:
            self._renders[video_id] = {}
        self._renders[video_id][render.render_id] = render.model_copy(deep=True)
        return render.model_copy(deep=True)

    async def get_render(self, video_id: str, render_id: str) -> Optional[AdaptationRender]:
        r = self._renders.get(video_id, {}).get(render_id)
        return r.model_copy(deep=True) if r else None

    async def get_renders_for_execution(self, video_id: str, execution_id: str) -> List[AdaptationRender]:
        render_map = self._renders.get(video_id, {})
        matching = [r.model_copy(deep=True) for r in render_map.values() if r.execution_id == execution_id]
        matching.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0), reverse=True)
        return matching

    async def get_latest_render_for_execution(self, video_id: str, execution_id: str) -> Optional[AdaptationRender]:
        renders = await self.get_renders_for_execution(video_id, execution_id)
        return renders[0] if renders else None

    async def get_renders_for_video(self, video_id: str) -> List[AdaptationRender]:
        render_map = self._renders.get(video_id, {})
        renders = [r.model_copy(deep=True) for r in render_map.values()]
        renders.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0), reverse=True)
        return renders

    async def find_render_by_id(self, render_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        for v_id, render_map in self._renders.items():
            if render_id in render_map:
                return v_id, render_map[render_id].model_copy(deep=True)
        return None

    async def find_latest_render_by_execution_id(self, execution_id: str) -> Optional[Tuple[str, AdaptationRender]]:
        matching: List[Tuple[str, AdaptationRender]] = []
        for v_id, render_map in self._renders.items():
            for r in render_map.values():
                if r.execution_id == execution_id:
                    matching.append((v_id, r.model_copy(deep=True)))
        if not matching:
            return None
        matching.sort(key=lambda x: (x[1].created_at.timestamp() if x[1].created_at else 0), reverse=True)
        return matching[0]
