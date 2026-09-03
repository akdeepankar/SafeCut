from typing import List, Dict, Any, Optional
from app.services.movie_context_service import MovieContextService
from app.models.scene import Scene


class MovieContextTools:
    """
    Google ADK agent tools that provide analytical movie-memory context
    backed by Firestore-backed scene memory.
    """

    def __init__(self, movie_context_service: MovieContextService) -> None:
        self.context_service = movie_context_service

    async def get_scene_context(
        self, video_id: str, scene_id: str, context_size: int = 2
    ) -> Dict[str, Any]:
        """
        Tool: get_scene_context
        Fetches the focal scene along with surrounding chronological scenes (previous and next).
        Use this tool when evaluating narrative continuity or emotional tone shifts.

        Args:
            video_id: SafeCut internal video identifier.
            scene_id: Sequential scene identifier (e.g., 'scene_003').
            context_size: Number of previous and next scenes to include (default 2).
        """
        return await self.context_service.get_scene_context(
            video_id=video_id,
            scene_id=scene_id,
            context_size=context_size,
        )

    async def search_movie_scenes(
        self, video_id: str, query: str, limit: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Tool: search_movie_scenes
        Searches across dialogue transcripts, summaries, narrative purpose, and visuals.
        Use this tool to find scenes related to specific themes, topics, or events.

        Args:
            video_id: SafeCut internal video identifier.
            query: Keywords or phrases to search for (e.g. 'dream', 'argument', 'car chase').
            limit: Maximum number of scenes to return (default 20).
        """
        scenes = await self.context_service.search_scenes(
            video_id=video_id,
            query=query,
            limit=limit,
        )
        return [s.model_dump(mode="json") for s in scenes]

    async def get_character_history(
        self, video_id: str, character_name: str, limit: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Tool: get_character_history
        Retrieves all scenes where a specific character appears or speaks.
        Use this tool to track character development, relationships, or recurring presence.

        Args:
            video_id: SafeCut internal video identifier.
            character_name: Character name or label (e.g. 'Maya', 'unknown_male_1').
            limit: Maximum number of scenes to return.
        """
        scenes = await self.context_service.get_character_scenes(
            video_id=video_id,
            character_name=character_name,
            limit=limit,
        )
        return [s.model_dump(mode="json") for s in scenes]

    async def get_previous_scenes(
        self, video_id: str, scene_id: str, count: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Tool: get_previous_scenes
        Retrieves the preceding N scenes before the target scene in chronological order.

        Args:
            video_id: SafeCut internal video identifier.
            scene_id: Sequential scene identifier.
            count: Number of preceding scenes to fetch.
        """
        scenes = await self.context_service.get_previous_scenes(
            video_id=video_id,
            scene_id=scene_id,
            count=count,
        )
        return [s.model_dump(mode="json") for s in scenes]

    async def get_next_scenes(
        self, video_id: str, scene_id: str, count: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Tool: get_next_scenes
        Retrieves the succeeding N scenes after the target scene in chronological order.

        Args:
            video_id: SafeCut internal video identifier.
            scene_id: Sequential scene identifier.
            count: Number of succeeding scenes to fetch.
        """
        scenes = await self.context_service.get_next_scenes(
            video_id=video_id,
            scene_id=scene_id,
            count=count,
        )
        return [s.model_dump(mode="json") for s in scenes]
