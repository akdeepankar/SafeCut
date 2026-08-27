import time
from typing import List, Optional, Dict, Any
from app.config.logging import get_logger
from app.core.exceptions import SceneNotFoundError, SafeCutException
from app.models.scene import Scene
from app.repositories.interfaces.clickhouse_scene_repository import (
    IClickHouseSceneIndexRepository,
)

logger = get_logger(__name__)


class MovieContextService:
    """
    Searchable movie-memory layer for SafeCut ADK agents.
    Directly queries ClickHouse Cloud for temporal, character, and semantic context.
    """

    def __init__(
        self,
        scene_index_repository: IClickHouseSceneIndexRepository,
    ) -> None:
        self.scene_repo = scene_index_repository

    async def get_scene(self, video_id: str, scene_id: str) -> Optional[Scene]:
        """Fetches a single scene by ID from ClickHouse memory."""
        return await self.scene_repo.get_scene(video_id, scene_id)

    async def get_previous_scenes(
        self, video_id: str, scene_id: str, count: int = 3
    ) -> List[Scene]:
        """
        Retrieves preceding N scenes before the specified scene in chronological order.
        """
        current_scene = await self.scene_repo.get_scene(video_id, scene_id)
        if not current_scene:
            logger.warning(
                f"[MovieContextService] Target scene={scene_id} not found in video={video_id} for previous_scenes lookup."
            )
            return []

        return await self.scene_repo.get_previous_scenes(
            video_id=video_id,
            current_start_ms=current_scene.start_ms,
            count=count,
        )

    async def get_next_scenes(
        self, video_id: str, scene_id: str, count: int = 3
    ) -> List[Scene]:
        """
        Retrieves succeeding N scenes after the specified scene in chronological order.
        """
        current_scene = await self.scene_repo.get_scene(video_id, scene_id)
        if not current_scene:
            logger.warning(
                f"[MovieContextService] Target scene={scene_id} not found in video={video_id} for next_scenes lookup."
            )
            return []

        return await self.scene_repo.get_next_scenes(
            video_id=video_id,
            current_start_ms=current_scene.start_ms,
            count=count,
        )

    async def get_scene_context(
        self, video_id: str, scene_id: str, context_size: int = 2
    ) -> Dict[str, Any]:
        """
        Builds surrounding context (preceding and succeeding scenes) around a focal scene.
        Essential for downstream ADK narrative and safety reasoning.
        """
        start = time.perf_counter()
        current_scene = await self.scene_repo.get_scene(video_id, scene_id)
        if not current_scene:
            raise SceneNotFoundError(video_id=video_id, scene_id=scene_id)

        previous_scenes = await self.scene_repo.get_previous_scenes(
            video_id=video_id,
            current_start_ms=current_scene.start_ms,
            count=context_size,
        )
        next_scenes = await self.scene_repo.get_next_scenes(
            video_id=video_id,
            current_start_ms=current_scene.start_ms,
            count=context_size,
        )

        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[MovieContextService] Built scene context for video={video_id}, scene={scene_id} "
            f"(prev={len(previous_scenes)}, next={len(next_scenes)}) in {elapsed_ms:.2f}ms"
        )

        return {
            "video_id": video_id,
            "current_scene": current_scene,
            "previous_scenes": previous_scenes,
            "next_scenes": next_scenes,
        }

    async def get_character_scenes(
        self, video_id: str, character_name: str, limit: int = 20
    ) -> List[Scene]:
        """
        Queries all scenes where a specific character appears or speaks.
        """
        start = time.perf_counter()
        scenes = await self.scene_repo.get_character_scenes(
            video_id=video_id,
            character_name=character_name,
            limit=limit,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[MovieContextService] Found {len(scenes)} scenes for character='{character_name}' in video={video_id} in {elapsed_ms:.2f}ms"
        )
        return scenes

    async def get_scenes_in_range(
        self, video_id: str, start_ms: int, end_ms: int
    ) -> List[Scene]:
        """
        Queries scenes overlapping a specific millisecond timeline range.
        """
        start = time.perf_counter()
        scenes = await self.scene_repo.get_scenes_in_range(
            video_id=video_id,
            start_ms=start_ms,
            end_ms=end_ms,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[MovieContextService] Found {len(scenes)} scenes in range [{start_ms}ms, {end_ms}ms] for video={video_id} in {elapsed_ms:.2f}ms"
        )
        return scenes

    async def search_scenes(
        self, video_id: str, query: str, limit: int = 20
    ) -> List[Scene]:
        """
        Full text search across scene summaries, transcripts, narrative purpose, and visuals.
        """
        start = time.perf_counter()
        scenes = await self.scene_repo.search_scenes(
            video_id=video_id,
            query=query,
            limit=limit,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[MovieContextService] Search for '{query}' in video={video_id} returned {len(scenes)} scenes in {elapsed_ms:.2f}ms"
        )
        return scenes

    get_character_history = get_character_scenes
    search_movie_scenes = search_scenes
