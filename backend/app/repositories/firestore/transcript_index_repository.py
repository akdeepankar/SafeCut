"""Firestore-backed implementation of IClickHouseTranscriptIndexRepository."""
from typing import List
from app.models.transcript import Transcript
from app.repositories.interfaces.clickhouse_transcript_repository import IClickHouseTranscriptIndexRepository
from app.repositories.firestore.transcript_repository import FirestoreTranscriptRepository
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreTranscriptIndexRepository(IClickHouseTranscriptIndexRepository):
    """
    Firestore-backed implementation of the transcript analytical index.
    Replaces the ClickHouse transcript index repository.
    """

    def __init__(self) -> None:
        self._transcript_repo = FirestoreTranscriptRepository()

    async def insert_transcript(self, transcript: Transcript) -> int:
        """No-op: transcripts are already in Firestore as the source of truth."""
        return len(transcript.segments) if transcript and transcript.segments else 0

    async def delete_by_video_id(self, video_id: str) -> None:
        """No-op: do not delete from source-of-truth Firestore."""
        pass

    async def count_by_video_id(self, video_id: str) -> int:
        """Returns count of transcript segments for a video."""
        transcript = await self._transcript_repo.get_by_video_id(video_id)
        if transcript and transcript.segments:
            return len(transcript.segments)
        return 0
