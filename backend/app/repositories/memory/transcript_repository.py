import asyncio
from typing import Dict, Optional, List
from app.models.transcript import Transcript
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class InMemoryTranscriptRepository(ITranscriptRepository):
    """
    Thread-safe in-memory storage for transcripts during development and testing.
    """

    def __init__(self) -> None:
        self._storage: Dict[str, Transcript] = {}
        self._lock = asyncio.Lock()

    async def save(self, transcript: Transcript) -> Transcript:
        async with self._lock:
            self._storage[transcript.video_id] = transcript.model_copy()
            logger.debug(
                f"Saved transcript for video {transcript.video_id} "
                f"({len(transcript.segments)} segments, method: {transcript.method.value})"
            )
            return transcript.model_copy()

    async def get_by_video_id(self, video_id: str) -> Optional[Transcript]:
        async with self._lock:
            transcript = self._storage.get(video_id)
            if transcript:
                # Ensure segments are sorted by start_ms
                sorted_segments = sorted(transcript.segments, key=lambda s: s.start_ms)
                copy = transcript.model_copy()
                copy.segments = sorted_segments
                return copy
            return None

    async def exists_by_video_id(self, video_id: str) -> bool:
        async with self._lock:
            return video_id in self._storage

    async def delete_by_video_id(self, video_id: str) -> bool:
        async with self._lock:
            if video_id in self._storage:
                del self._storage[video_id]
                return True
            return False

    async def list_all(self, limit: int = 50, offset: int = 0) -> List[Transcript]:
        async with self._lock:
            transcripts = list(self._storage.values())
            return [t.model_copy() for t in transcripts[offset : offset + limit]]

    async def clear(self) -> None:
        """Clears all in-memory transcripts (useful for test isolation)."""
        async with self._lock:
            self._storage.clear()
