from abc import ABC, abstractmethod
from typing import Optional, List
from app.models.transcript import Transcript


class ITranscriptRepository(ABC):
    """Abstract interface for storing and querying normalized SafeCut transcripts."""

    @abstractmethod
    async def save(self, transcript: Transcript) -> Transcript:
        """Stores or updates a normalized transcript."""
        pass

    @abstractmethod
    async def get_by_video_id(self, video_id: str) -> Optional[Transcript]:
        """Retrieves a normalized transcript by internal video_id."""
        pass

    @abstractmethod
    async def exists_by_video_id(self, video_id: str) -> bool:
        """Checks if a transcript exists for a given video."""
        pass

    @abstractmethod
    async def delete_by_video_id(self, video_id: str) -> bool:
        """Removes a transcript for a given video."""
        pass

    @abstractmethod
    async def list_all(self, limit: int = 50, offset: int = 0) -> List[Transcript]:
        """Lists stored transcripts."""
        pass
