import asyncio
from datetime import datetime, timezone
from typing import Dict, List, Optional
from app.models.video import VideoRecord
from app.models.enums import VideoStatus
from app.repositories.interfaces.video_repository import IVideoRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class InMemoryVideoRepository(IVideoRepository):
    """
    Thread-safe in-memory repository for storing video state during development
    and testing.
    """

    def __init__(self) -> None:
        self._storage: Dict[str, VideoRecord] = {}
        self._lock = asyncio.Lock()

    async def save(self, record: VideoRecord) -> VideoRecord:
        """Stores or updates a video record in memory."""
        async with self._lock:
            record.updated_at = datetime.now(timezone.utc)
            self._storage[record.video_id] = record.model_copy()
            logger.debug(f"Saved video record {record.video_id} (status: {record.status})")
            return record.model_copy()

    async def get_by_id(self, video_id: str) -> Optional[VideoRecord]:
        """Retrieves a video record by internal video_id."""
        async with self._lock:
            record = self._storage.get(video_id)
            return record.model_copy() if record else None

    async def get_by_external_id(self, external_id: str) -> Optional[VideoRecord]:
        """Finds the most recent record matching external ID (e.g. YouTube ID)."""
        async with self._lock:
            for record in reversed(list(self._storage.values())):
                if record.external_id == external_id or record.youtube_video_id == external_id:
                    return record.model_copy()
            return None

    async def list_all(self, limit: int = 50, offset: int = 0) -> List[VideoRecord]:
        """Returns a paginated list of video records."""
        async with self._lock:
            records = list(self._storage.values())
            # Sort newest first
            records.sort(key=lambda r: r.created_at, reverse=True)
            return [r.model_copy() for r in records[offset : offset + limit]]

    async def update_status(
        self,
        video_id: str,
        status: VideoStatus,
        error_message: Optional[str] = None,
        language: Optional[str] = None,
        transcription_method: Optional[str] = None,
    ) -> Optional[VideoRecord]:
        """Updates the status and optional error message of a video record."""
        async with self._lock:
            record = self._storage.get(video_id)
            if not record:
                return None
            record.status = status
            record.error_message = error_message
            if language is not None:
                record.language = language
            if transcription_method is not None:
                record.transcription_method = transcription_method
            record.updated_at = datetime.now(timezone.utc)
            logger.debug(f"Updated video record {video_id} to status {status}")
            return record.model_copy()

    async def exists(self, video_id: str) -> bool:
        """Checks if video exists in storage."""
        async with self._lock:
            return video_id in self._storage

    async def delete(self, video_id: str) -> bool:
        """Removes a video record from memory."""
        async with self._lock:
            if video_id in self._storage:
                del self._storage[video_id]
                return True
            return False

    async def clear(self) -> None:
        """Clears all in-memory records (useful for test resets)."""
        async with self._lock:
            self._storage.clear()
