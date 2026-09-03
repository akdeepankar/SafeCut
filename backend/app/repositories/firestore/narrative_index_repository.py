"""Firestore-backed implementation of IClickHouseNarrativeIndexRepository."""
from typing import List
from app.models.narrative import NarrativeAnalysis
from app.repositories.interfaces.clickhouse_narrative_repository import IClickHouseNarrativeIndexRepository
from app.repositories.firestore.narrative_repository import FirestoreNarrativeAnalysisRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreNarrativeIndexRepository(IClickHouseNarrativeIndexRepository):
    """
    Firestore-backed implementation of the narrative analytical index.
    Replaces the ClickHouse narrative index repository.
    """

    def __init__(self) -> None:
        self._narrative_repo = FirestoreNarrativeAnalysisRepository()

    async def insert_analyses(self, video_id: str, analyses: List[NarrativeAnalysis]) -> int:
        """No-op: narrative analyses are already in Firestore as source of truth."""
        return len(analyses)
