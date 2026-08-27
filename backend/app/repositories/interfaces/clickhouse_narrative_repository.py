from abc import ABC, abstractmethod
from typing import List
from app.models.narrative import NarrativeAnalysis


class IClickHouseNarrativeIndexRepository(ABC):
    """Abstract interface for indexing Narrative Analyses into ClickHouse Cloud analytical memory."""

    @abstractmethod
    async def insert_analyses(
        self, video_id: str, analyses: List[NarrativeAnalysis]
    ) -> int:
        """Batch inserts narrative analyses into ClickHouse Cloud memory."""
        pass
