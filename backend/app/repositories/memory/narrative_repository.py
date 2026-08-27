from typing import Dict, List, Optional
from app.models.narrative import NarrativeAnalysis
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class InMemoryNarrativeAnalysisRepository(INarrativeAnalysisRepository):
    """In-memory repository for narrative analyses (used in unit/integration tests)."""

    def __init__(self) -> None:
        # video_id -> analysis_id -> NarrativeAnalysis
        self._storage: Dict[str, Dict[str, NarrativeAnalysis]] = {}

    async def save_analyses(
        self, video_id: str, analyses: List[NarrativeAnalysis]
    ) -> List[NarrativeAnalysis]:
        if video_id not in self._storage:
            self._storage[video_id] = {}
        for item in analyses:
            self._storage[video_id][item.analysis_id] = item
        return analyses

    async def get_analyses(
        self,
        video_id: str,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
    ) -> List[NarrativeAnalysis]:
        items = list(self._storage.get(video_id, {}).values())
        if scene_id:
            items = [item for item in items if item.scene_id == scene_id]
        if detection_id:
            items = [item for item in items if item.detection_id == detection_id]
        return items

    async def get_analysis(
        self, video_id: str, analysis_id: str
    ) -> Optional[NarrativeAnalysis]:
        return self._storage.get(video_id, {}).get(analysis_id)

    async def delete_analyses(self, video_id: str) -> int:
        existing = self._storage.pop(video_id, {})
        return len(existing)
