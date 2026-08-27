import asyncio
from datetime import datetime, timezone
from typing import List, Optional
from clickhouse_connect.driver.client import Client as ClickHouseClient

from app.models.narrative import NarrativeAnalysis
from app.repositories.interfaces.clickhouse_narrative_repository import IClickHouseNarrativeIndexRepository
from app.db.clickhouse import get_clickhouse_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class ClickHouseNarrativeIndexRepository(IClickHouseNarrativeIndexRepository):
    """ClickHouse repository for analytical narrative analysis indexing."""

    def __init__(self, client: Optional[ClickHouseClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> ClickHouseClient:
        if self._client is None:
            self._client = get_clickhouse_client()
        return self._client

    def _insert_sync(self, video_id: str, analyses: List[NarrativeAnalysis]) -> int:
        if not analyses:
            return 0

        columns = [
            "video_id",
            "analysis_id",
            "scene_id",
            "detection_id",
            "original_event",
            "narrative_purpose",
            "emotional_intent",
            "relationship_before",
            "relationship_after",
            "plot_information_preserved",
            "required_story_state_after_scene",
            "continuity_requirements",
            "dialogue_dependencies",
            "next_scene_dependencies",
            "adaptation_freedom",
            "confidence",
            "created_at",
        ]

        data = []
        for a in analyses:
            freedom_val = (
                a.adaptation_freedom.value
                if hasattr(a.adaptation_freedom, "value")
                else str(a.adaptation_freedom)
            )
            created = a.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)

            data.append([
                a.video_id,
                a.analysis_id,
                a.scene_id,
                a.detection_id,
                a.original_event,
                a.narrative_purpose,
                a.emotional_intent,
                list(a.character_relationship_state_before or []),
                list(a.character_relationship_state_after or []),
                list(a.plot_information_preserved or []),
                list(a.required_story_state_after_scene or []),
                list(a.continuity_requirements or []),
                list(a.dialogue_dependencies or []),
                list(a.next_scene_dependencies or []),
                freedom_val,
                float(a.confidence),
                created,
            ])

        self.client.insert(
            table="safecut_narrative_analyses",
            data=data,
            column_names=columns,
        )
        logger.info(
            f"[ClickHouse] Indexed {len(data)} narrative analyses for video '{video_id}'"
        )
        return len(data)

    async def insert_analyses(
        self, video_id: str, analyses: List[NarrativeAnalysis]
    ) -> int:
        return await asyncio.to_thread(self._insert_sync, video_id, analyses)
