from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.transcript import Transcript, TranscriptSegment


class IClickHouseTranscriptIndexRepository(ABC):
    """Abstract interface for ClickHouse analytical indexing of transcript segments."""

    @abstractmethod
    async def insert_transcript(self, transcript: Transcript) -> int:
        """Indexes transcript segments into ClickHouse table safecut_transcript_segments."""
        pass

    @abstractmethod
    async def delete_by_video_id(self, video_id: str) -> None:
        """Deletes all indexed transcript segments for a single video_id."""
        pass

    @abstractmethod
    async def get_segments_by_video_id(self, video_id: str) -> List[TranscriptSegment]:
        """Retrieves indexed transcript segments ordered by start_ms."""
        pass

    @abstractmethod
    async def count_by_video_id(self, video_id: str) -> int:
        """Returns the count of indexed transcript segments for a video_id."""
        pass
