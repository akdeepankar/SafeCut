from abc import ABC, abstractmethod
from typing import Optional, List
from app.models.video import VideoRecord
from app.models.enums import VideoStatus


class IVideoRepository(ABC):
    """Abstract interface for storing and retrieving video processing entities."""

    @abstractmethod
    async def save(self, record: VideoRecord) -> VideoRecord:
        """Saves a new video record or overwrites an existing one."""
        pass

    @abstractmethod
    async def get_by_id(self, video_id: str) -> Optional[VideoRecord]:
        """Retrieves a video record by its unique internal video_id."""
        pass

    @abstractmethod
    async def get_by_external_id(self, external_id: str) -> Optional[VideoRecord]:
        """Retrieves a video record by external ID (e.g., YouTube video ID)."""
        pass

    @abstractmethod
    async def list_all(self, limit: int = 50, offset: int = 0) -> List[VideoRecord]:
        """Lists video records ordered by creation date."""
        pass

    @abstractmethod
    async def update_status(
        self,
        video_id: str,
        status: VideoStatus,
        error_message: Optional[str] = None,
        language: Optional[str] = None,
        transcription_method: Optional[str] = None,
    ) -> Optional[VideoRecord]:
        """Updates the status and timestamp of a video record."""
        pass

    @abstractmethod
    async def exists(self, video_id: str) -> bool:
        """Checks if a video record exists by video_id."""
        pass

    @abstractmethod
    async def delete(self, video_id: str) -> bool:
        """Deletes a video record by ID."""
        pass
