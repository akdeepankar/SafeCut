import time
from typing import Optional
from app.config.logging import get_logger
from app.core.exceptions import VideoNotFoundError, SafeCutException
from app.models.index import IndexVideoResponse
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.clickhouse_transcript_repository import (
    IClickHouseTranscriptIndexRepository,
)
from app.repositories.interfaces.clickhouse_scene_repository import (
    IClickHouseSceneIndexRepository,
)

logger = get_logger(__name__)


class IndexingError(SafeCutException):
    """Raised when indexing into ClickHouse memory layer fails."""
    def __init__(self, message: str, details: Optional[dict] = None):
        super().__init__(
            status_code=500,
            message=message,
            details=details or {},
        )


class MovieIndexingService:
    """
    Service responsible for projecting canonical Firestore operational truth
    into ClickHouse Cloud analytical/searchable movie-memory.
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        transcript_repository: ITranscriptRepository,
        scene_repository: ISceneRepository,
        ch_transcript_repository: IClickHouseTranscriptIndexRepository,
        ch_scene_repository: IClickHouseSceneIndexRepository,
    ) -> None:
        self.video_repo = video_repository
        self.transcript_repo = transcript_repository
        self.scene_repo = scene_repository
        self.ch_transcript_repo = ch_transcript_repository
        self.ch_scene_repo = ch_scene_repository

    async def index_transcript(self, video_id: str) -> int:
        """
        Retrieves transcript from Firestore and indexes it into ClickHouse.
        Deletes existing ClickHouse transcript rows for this video_id first.
        """
        start = time.perf_counter()
        transcript = await self.transcript_repo.get_by_video_id(video_id)
        if not transcript or not transcript.segments:
            logger.info(f"[MovieIndexingService] No transcript in Firestore for video_id={video_id} to index.")
            return 0

        # Delete existing and insert fresh
        await self.ch_transcript_repo.delete_by_video_id(video_id)
        count = await self.ch_transcript_repo.insert_transcript(transcript)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[MovieIndexingService] Indexed {count} transcript segments into ClickHouse for video_id={video_id} in {elapsed_ms:.2f}ms"
        )
        return count

    async def index_scenes(self, video_id: str) -> int:
        """
        Retrieves structured scenes from Firestore and indexes them into ClickHouse.
        Deletes existing ClickHouse scene rows for this video_id first.
        """
        start = time.perf_counter()
        scenes = await self.scene_repo.get_by_video_id(video_id)
        if not scenes:
            logger.info(f"[MovieIndexingService] No scenes in Firestore for video_id={video_id} to index.")
            return 0

        # Delete existing and insert fresh
        await self.ch_scene_repo.delete_by_video_id(video_id)
        count = await self.ch_scene_repo.insert_scenes(video_id, scenes)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            f"[MovieIndexingService] Indexed {count} scenes into ClickHouse for video_id={video_id} in {elapsed_ms:.2f}ms"
        )
        return count

    async def index_video(self, video_id: str, force: bool = False) -> IndexVideoResponse:
        """
        Transfers Firestore transcript and scene data into ClickHouse Cloud memory.
        If force=False and data is already indexed, returns current indexed counts.
        """
        logger.info(f"[MovieIndexingService] Initiating indexing for video_id={video_id} (force={force})")

        # 1. Ensure video exists in Firestore
        video = await self.video_repo.get_by_id(video_id)
        if not video:
            raise VideoNotFoundError(video_id)

        # 2. Check if already indexed when force=False
        if not force:
            try:
                ch_t_count = await self.ch_transcript_repo.count_by_video_id(video_id)
                ch_s_count = await self.ch_scene_repo.count_by_video_id(video_id)
                if ch_t_count > 0 or ch_s_count > 0:
                    logger.info(
                        f"[MovieIndexingService] Video {video_id} already indexed in ClickHouse "
                        f"(transcript={ch_t_count}, scenes={ch_s_count}). Returning cached index."
                    )
                    return IndexVideoResponse(
                        video_id=video_id,
                        status="indexed",
                        transcript_segments_indexed=ch_t_count,
                        scenes_indexed=ch_s_count,
                    )
            except Exception as e:
                logger.warning(
                    f"[MovieIndexingService] Could not check existing ClickHouse count for {video_id}: {e}. Proceeding with fresh index."
                )

        # 3. Perform indexing with failure safety
        try:
            indexed_segments = await self.index_transcript(video_id)
            indexed_scenes = await self.index_scenes(video_id)

            logger.info(
                f"[MovieIndexingService] Successfully indexed video_id={video_id} into ClickHouse: "
                f"{indexed_segments} transcript segments, {indexed_scenes} scenes."
            )
            return IndexVideoResponse(
                video_id=video_id,
                status="indexed",
                transcript_segments_indexed=indexed_segments,
                scenes_indexed=indexed_scenes,
            )
        except Exception as e:
            logger.error(
                f"[MovieIndexingService] Failed to index video_id={video_id} into ClickHouse Cloud: {e}. "
                f"Firestore data remains untouched and safe."
            )
            raise IndexingError(
                message=f"ClickHouse memory indexing failed for video '{video_id}'. Firestore source of truth is preserved.",
                details={"video_id": video_id, "error": str(e)},
            ) from e

    async def reindex_video(self, video_id: str) -> IndexVideoResponse:
        """Forces full re-indexing of Firestore data into ClickHouse Cloud."""
        return await self.index_video(video_id=video_id, force=True)
