# ClickHouse integration removed. This file is intentionally empty.
from abc import ABC, abstractmethod
from typing import List
from app.models.narrative import NarrativeAnalysis


class IClickHouseNarrativeIndexRepository(ABC):
    """Abstract interface for ClickHouse analytical indexing of Narrative Analyses."""

    @abstractmethod
    async def insert_analyses(self, video_id: str, analyses: List[NarrativeAnalysis]) -> int:
        """Indexes narrative analyses into analytical storage."""
        pass
