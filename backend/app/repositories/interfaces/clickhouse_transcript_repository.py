# ClickHouse integration removed. This file is intentionally empty.
from abc import ABC, abstractmethod
from typing import List
from app.models.transcript import Transcript


class IClickHouseTranscriptIndexRepository(ABC):
    """Abstract interface for ClickHouse analytical indexing of Transcript Segments."""

    @abstractmethod
    async def insert_transcript(self, transcript: Transcript) -> int:
        """Indexes transcript segments into analytical storage."""
        pass

    @abstractmethod
    async def delete_by_video_id(self, video_id: str) -> None:
        """Deletes all indexed transcript segments for a video_id."""
        pass

    @abstractmethod
    async def count_by_video_id(self, video_id: str) -> int:
        """Returns count of indexed transcript segments for a video_id."""
        pass
