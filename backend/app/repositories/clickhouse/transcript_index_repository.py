import asyncio
import time
from datetime import datetime, timezone
from typing import List, Optional, Any
from clickhouse_connect.driver.client import Client as ClickHouseClient

from app.models.transcript import Transcript, TranscriptSegment
from app.repositories.interfaces.clickhouse_transcript_repository import (
    IClickHouseTranscriptIndexRepository,
)
from app.db.clickhouse import get_clickhouse_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class ClickHouseTranscriptIndexRepository(IClickHouseTranscriptIndexRepository):
    """
    ClickHouse analytical repository for indexing and querying transcript segments.
    Table: safecut_transcript_segments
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
            # Use ClickHouse lightweight delete or alter table delete
            self.client.command(
                "ALTER TABLE safecut_transcript_segments DELETE WHERE video_id = %(video_id)s",
                parameters={"video_id": video_id},
            )
        except Exception:
            # Fallback for standard SQL DELETE
            self.client.command(
                "DELETE FROM safecut_transcript_segments WHERE video_id = %(video_id)s",
                parameters={"video_id": video_id},
            )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(f"[ClickHouse] Deleted transcript segments for video_id={video_id} in {elapsed_ms:.2f}ms")

    async def delete_by_video_id(self, video_id: str) -> None:
        """Deletes all indexed transcript segments for a single video_id."""
        await asyncio.to_thread(self._delete_sync, video_id)

    def _insert_sync(self, transcript: Transcript) -> int:
        if not transcript.segments:
            return 0

        start = time.perf_counter()
        now = datetime.now(timezone.utc)
        columns = [
            "video_id",
            "segment_id",
            "start_ms",
            "end_ms",
            "text",
            "language",
            "transcription_method",
            "speaker",
            "created_at",
        ]

        rows = []
        for seg in transcript.segments:
            rows.append(
                [
                    transcript.video_id,
                    seg.segment_id,
                    seg.start_ms,
                    seg.end_ms,
                    seg.text,
                    transcript.language or "en",
                    transcript.method.value,
                    seg.speaker,
                    now,
                ]
            )

        self.client.insert(
            "safecut_transcript_segments",
            rows,
            column_names=columns,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[ClickHouse] Indexed {len(rows)} transcript segments for video_id={transcript.video_id} in {elapsed_ms:.2f}ms"
        )
        return len(rows)

    async def insert_transcript(self, transcript: Transcript) -> int:
        """Indexes transcript segments into ClickHouse table safecut_transcript_segments."""
        return await asyncio.to_thread(self._insert_sync, transcript)

    def _get_segments_sync(self, video_id: str) -> List[TranscriptSegment]:
        start = time.perf_counter()
        query = """
            SELECT segment_id, start_ms, end_ms, text, speaker
            FROM safecut_transcript_segments
            WHERE video_id = %(video_id)s
            ORDER BY start_ms ASC, segment_id ASC
        """
        result = self.client.query(query, parameters={"video_id": video_id})
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.debug(
            f"[ClickHouse] Retrieved {len(result.result_rows)} transcript segments for video_id={video_id} in {elapsed_ms:.2f}ms"
        )

        segments = []
        for row in result.result_rows:
            seg_id, start_ms, end_ms, text, speaker = row
            segments.append(
                TranscriptSegment(
                    segment_id=seg_id,
                    start_ms=int(start_ms),
                    end_ms=int(end_ms),
                    text=text,
                    speaker=speaker,
                    words=[],
                )
            )
        return segments

    async def get_segments_by_video_id(self, video_id: str) -> List[TranscriptSegment]:
        """Retrieves indexed transcript segments ordered by start_ms."""
        return await asyncio.to_thread(self._get_segments_sync, video_id)

    def _count_sync(self, video_id: str) -> int:
        query = "SELECT count() FROM safecut_transcript_segments WHERE video_id = %(video_id)s"
        res = self.client.query(query, parameters={"video_id": video_id})
        return int(res.result_set[0][0]) if res.result_set else 0

    async def count_by_video_id(self, video_id: str) -> int:
        """Returns the count of indexed transcript segments for a video_id."""
        return await asyncio.to_thread(self._count_sync, video_id)
