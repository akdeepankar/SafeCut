from typing import Dict, List, Optional, Tuple
from app.models.visual_render import VisualAdaptationRender
from app.repositories.interfaces.visual_render_repository import IVisualRenderRepository


class InMemoryVisualRenderRepository(IVisualRenderRepository):
    """In-memory implementation of IVisualRenderRepository for testing and local execution."""

    def __init__(self) -> None:
        # storage: video_id -> {render_id -> VisualAdaptationRender}
        self._renders: Dict[str, Dict[str, VisualAdaptationRender]] = {}

    async def save_render(self, video_id: str, render: VisualAdaptationRender) -> VisualAdaptationRender:
        if video_id not in self._renders:
            self._renders[video_id] = {}
        self._renders[video_id][render.render_id] = render
        return render

    async def get_render(self, video_id: str, render_id: str) -> Optional[VisualAdaptationRender]:
        return self._renders.get(video_id, {}).get(render_id)

    async def get_renders_for_execution(self, video_id: str, execution_id: str) -> List[VisualAdaptationRender]:
        video_renders = self._renders.get(video_id, {})
        matching = [r for r in video_renders.values() if r.visual_execution_id == execution_id]
        matching.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0), reverse=True)
        return matching

    async def get_latest_render_for_execution(self, video_id: str, execution_id: str) -> Optional[VisualAdaptationRender]:
        renders = await self.get_renders_for_execution(video_id, execution_id)
        return renders[0] if renders else None

    async def get_renders_for_video(self, video_id: str) -> List[VisualAdaptationRender]:
        renders = list(self._renders.get(video_id, {}).values())
        renders.sort(key=lambda x: (x.created_at.timestamp() if x.created_at else 0), reverse=True)
        return renders

    async def list_renders_for_video(self, video_id: str) -> List[VisualAdaptationRender]:
        return await self.get_renders_for_video(video_id)

    async def find_render_by_id(self, render_id: str) -> Optional[Tuple[str, VisualAdaptationRender]]:
        for video_id, renders in self._renders.items():
            if render_id in renders:
                return video_id, renders[render_id]
        return None

    async def find_latest_render_by_execution_id(self, execution_id: str) -> Optional[Tuple[str, VisualAdaptationRender]]:
        all_matches: List[Tuple[str, VisualAdaptationRender]] = []
        for video_id, renders in self._renders.items():
            for render in renders.values():
                if render.visual_execution_id == execution_id:
                    all_matches.append((video_id, render))
        if not all_matches:
            return None
        all_matches.sort(key=lambda x: (x[1].created_at.timestamp() if x[1].created_at else 0), reverse=True)
        return all_matches[0]
