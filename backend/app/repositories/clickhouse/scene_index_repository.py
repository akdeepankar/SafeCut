import asyncio
import time
from datetime import datetime, timezone
from typing import List, Optional, Any, Dict
from clickhouse_connect.driver.client import Client as ClickHouseClient

from app.models.scene import Scene, Character
from app.repositories.interfaces.clickhouse_scene_repository import (
    IClickHouseSceneIndexRepository,
)
from app.db.clickhouse import get_clickhouse_client
from app.config.logging import get_logger

logger = get_logger(__name__)

SCENE_COLUMNS = [
    "video_id",
    "scene_id",
    "start_ms",
    "end_ms",
    "summary",
    "transcript",
    "location",
    "actions",
    "character_names",
    "character_descriptions",
    "emotional_tone",
    "narrative_purpose",
    "visual_description",
    "important_objects",
    "continues_previous_scene",
    "confidence",
    "created_at",
]

SCENE_SELECT_FIELDS = ", ".join(SCENE_COLUMNS)


def _row_to_scene(row: tuple) -> Scene:
    """Converts a ClickHouse row tuple into a typed Scene model."""
    (
        video_id,
        scene_id,
        start_ms,
        end_ms,
        summary,
        transcript,
        location,
        actions,
        character_names,
        character_descriptions,
        emotional_tone,
        narrative_purpose,
        visual_description,
        important_objects,
        continues_previous_scene,
        confidence,
        created_at,
    ) = row

    characters = []
    # Zip names and descriptions if equal length
    char_names_list = list(character_names or [])
    char_desc_list = list(character_descriptions or [])
    for idx, name in enumerate(char_names_list):
        desc = char_desc_list[idx] if idx < len(char_desc_list) else ""
        characters.append(Character(name=name, description=desc))

    if isinstance(created_at, (int, float)):
        created_at_dt = datetime.fromtimestamp(created_at, tz=timezone.utc)
    elif isinstance(created_at, datetime):
        created_at_dt = created_at
    else:
        created_at_dt = datetime.now(timezone.utc)

    return Scene(
        scene_id=str(scene_id),
        video_id=str(video_id),
        start_ms=int(start_ms),
        end_ms=int(end_ms),
        summary=str(summary),
        transcript=str(transcript),
        location=str(location),
        actions=list(actions or []),
        characters=characters,
        emotional_tone=str(emotional_tone or "neutral"),
        narrative_purpose=str(narrative_purpose or ""),
        visual_description=str(visual_description or ""),
        important_objects=list(important_objects or []),
        continues_previous_scene=bool(continues_previous_scene),
        confidence=float(confidence) if confidence is not None else 1.0,
        created_at=created_at_dt,
        dialogue_segment_ids=[],
    )


class ClickHouseSceneIndexRepository(IClickHouseSceneIndexRepository):
    """
    ClickHouse analytical repository for structured movie scenes.
    Table: safecut_scenes
    """

    def __init__(self, client: Optional[ClickHouseClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> ClickHouseClient:
        if self._client is None:
            self._client = get_clickhouse_client()
        return self._client

    def _delete_sync(self, video_id: str) -> None:
        start = time.perf_counter()
        try:
            self.client.command(
                "ALTER TABLE safecut_scenes DELETE WHERE video_id = %(video_id)s",
                parameters={"video_id": video_id},
            )
        except Exception:
            self.client.command(
                "DELETE FROM safecut_scenes WHERE video_id = %(video_id)s",
                parameters={"video_id": video_id},
            )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(f"[ClickHouse] Deleted scenes for video_id={video_id} in {elapsed_ms:.2f}ms")

    async def delete_by_video_id(self, video_id: str) -> None:
        """Deletes all indexed scenes for a single video_id."""
        await asyncio.to_thread(self._delete_sync, video_id)

    def _insert_sync(self, video_id: str, scenes: List[Scene]) -> int:
        if not scenes:
            return 0

        start = time.perf_counter()
        now = datetime.now(timezone.utc)

        rows = []
        for sc in sorted(scenes, key=lambda s: s.start_ms):
            char_names = [c.name for c in sc.characters]
            char_descs = [c.description for c in sc.characters]
            rows.append(
                [
                    video_id,
                    sc.scene_id,
                    sc.start_ms,
                    sc.end_ms,
                    sc.summary,
                    sc.transcript,
                    sc.location,
                    sc.actions,
                    char_names,
                    char_descs,
                    sc.emotional_tone,
                    sc.narrative_purpose,
                    sc.visual_description,
                    sc.important_objects,
                    sc.continues_previous_scene,
                    sc.confidence,
                    now,
                ]
            )

        self.client.insert(
            "safecut_scenes",
            rows,
            column_names=SCENE_COLUMNS,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[ClickHouse] Indexed {len(rows)} scenes for video_id={video_id} in {elapsed_ms:.2f}ms"
        )
        return len(rows)

    async def insert_scenes(self, video_id: str, scenes: List[Scene]) -> int:
        """Indexes structured scenes into ClickHouse table safecut_scenes."""
        return await asyncio.to_thread(self._insert_sync, video_id, scenes)

    def _get_by_video_id_sync(self, video_id: str) -> List[Scene]:
        start = time.perf_counter()
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s
            ORDER BY start_ms ASC, scene_id ASC
        """
        result = self.client.query(query, parameters={"video_id": video_id})
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Retrieved {len(result.result_rows)} scenes for video_id={video_id} in {elapsed_ms:.2f}ms"
        )
        return [_row_to_scene(r) for r in result.result_rows]

    async def get_by_video_id(self, video_id: str) -> List[Scene]:
        """Retrieves all indexed scenes for a video_id ordered by start_ms."""
        return await asyncio.to_thread(self._get_by_video_id_sync, video_id)

    def _get_scene_sync(self, video_id: str, scene_id: str) -> Optional[Scene]:
        start = time.perf_counter()
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s AND scene_id = %(scene_id)s
            LIMIT 1
        """
        result = self.client.query(
            query, parameters={"video_id": video_id, "scene_id": scene_id}
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Fetched scene={scene_id} for video_id={video_id} in {elapsed_ms:.2f}ms"
        )
        if result.result_rows:
            return _row_to_scene(result.result_rows[0])
        return None

    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        """Retrieves a single scene by scene_id."""
        return await asyncio.to_thread(self._get_scene_sync, video_id, scene_id)

    def _get_previous_scenes_sync(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        start = time.perf_counter()
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s AND start_ms < %(current_start_ms)s
            ORDER BY start_ms DESC, scene_id DESC
            LIMIT %(count)s
        """
        result = self.client.query(
            query,
            parameters={
                "video_id": video_id,
                "current_start_ms": current_start_ms,
                "count": count,
            },
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Fetched {len(result.result_rows)} previous scenes for video_id={video_id} (before {current_start_ms}ms) in {elapsed_ms:.2f}ms"
        )
        # Reverse to return in chronological ASC order
        scenes = [_row_to_scene(r) for r in result.result_rows]
        scenes.reverse()
        return scenes

    async def get_previous_scenes(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        """Returns the preceding N scenes before the given timestamp ordered by start_ms ASC."""
        return await asyncio.to_thread(
            self._get_previous_scenes_sync, video_id, current_start_ms, count
        )

    def _get_next_scenes_sync(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        start = time.perf_counter()
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s AND start_ms > %(current_start_ms)s
            ORDER BY start_ms ASC, scene_id ASC
            LIMIT %(count)s
        """
        result = self.client.query(
            query,
            parameters={
                "video_id": video_id,
                "current_start_ms": current_start_ms,
                "count": count,
            },
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Fetched {len(result.result_rows)} next scenes for video_id={video_id} (after {current_start_ms}ms) in {elapsed_ms:.2f}ms"
        )
        return [_row_to_scene(r) for r in result.result_rows]

    async def get_next_scenes(
        self, video_id: str, current_start_ms: int, count: int = 3
    ) -> List[Scene]:
        """Returns the succeeding N scenes after the given timestamp ordered by start_ms ASC."""
        return await asyncio.to_thread(
            self._get_next_scenes_sync, video_id, current_start_ms, count
        )

    def _get_character_scenes_sync(
        self, video_id: str, character_name: str, limit: int = 20
    ) -> List[Scene]:
        start = time.perf_counter()
        # Search exact match or substring in character_names array
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s
              AND (
                has(character_names, %(char_name)s)
                OR arrayExists(x -> ilike(x, concat('%%', %(char_name)s, '%%')), character_names)
              )
            ORDER BY start_ms ASC, scene_id ASC
            LIMIT %(limit)s
        """
        result = self.client.query(
            query,
            parameters={
                "video_id": video_id,
                "char_name": character_name,
                "limit": limit,
            },
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Fetched {len(result.result_rows)} scenes for character='{character_name}' in {elapsed_ms:.2f}ms"
        )
        return [_row_to_scene(r) for r in result.result_rows]

    async def get_character_scenes(
        self, video_id: str, character_name: str, limit: int = 20
    ) -> List[Scene]:
        """Returns scenes featuring the specified character."""
        return await asyncio.to_thread(
            self._get_character_scenes_sync, video_id, character_name, limit
        )

    def _get_scenes_in_range_sync(
        self, video_id: str, start_ms: int, end_ms: int
    ) -> List[Scene]:
        start = time.perf_counter()
        # Overlap condition: scene.start_ms <= range.end_ms AND scene.end_ms >= range.start_ms
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s
              AND start_ms <= %(end_ms)s
              AND end_ms >= %(start_ms)s
            ORDER BY start_ms ASC, scene_id ASC
        """
        result = self.client.query(
            query,
            parameters={
                "video_id": video_id,
                "start_ms": start_ms,
                "end_ms": end_ms,
            },
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Fetched {len(result.result_rows)} scenes in range [{start_ms}ms, {end_ms}ms] in {elapsed_ms:.2f}ms"
        )
        return [_row_to_scene(r) for r in result.result_rows]

    async def get_scenes_in_range(
        self, video_id: str, start_ms: int, end_ms: int
    ) -> List[Scene]:
        """Returns scenes overlapping the given millisecond timeline range."""
        return await asyncio.to_thread(
            self._get_scenes_in_range_sync, video_id, start_ms, end_ms
        )

    def _search_scenes_sync(
        self, video_id: str, query_str: str, limit: int = 20
    ) -> List[Scene]:
        start = time.perf_counter()
        query = f"""
            SELECT {SCENE_SELECT_FIELDS}
            FROM safecut_scenes
            WHERE video_id = %(video_id)s
              AND (
                ilike(transcript, concat('%%', %(q)s, '%%'))
                OR ilike(summary, concat('%%', %(q)s, '%%'))
                OR ilike(narrative_purpose, concat('%%', %(q)s, '%%'))
                OR ilike(visual_description, concat('%%', %(q)s, '%%'))
                OR ilike(location, concat('%%', %(q)s, '%%'))
              )
            ORDER BY start_ms ASC, scene_id ASC
            LIMIT %(limit)s
        """
        result = self.client.query(
            query,
            parameters={
                "video_id": video_id,
                "q": query_str,
                "limit": limit,
            },
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Full-text search for '{query_str}' returned {len(result.result_rows)} scenes in {elapsed_ms:.2f}ms"
        )
        return [_row_to_scene(r) for r in result.result_rows]

    async def search_scenes(
        self, video_id: str, query: str, limit: int = 20
    ) -> List[Scene]:
        """Performs full text search across summary, transcript, purpose, and visual description."""
        return await asyncio.to_thread(
            self._search_scenes_sync, video_id, query, limit
        )

    def _count_sync(self, video_id: str) -> int:
        query = "SELECT count() FROM safecut_scenes WHERE video_id = %(video_id)s"
        res = self.client.query(query, parameters={"video_id": video_id})
        return int(res.result_set[0][0]) if res.result_set else 0

    async def count_by_video_id(self, video_id: str) -> int:
        """Returns the count of indexed scenes for a video_id."""
        return await asyncio.to_thread(self._count_sync, video_id)
