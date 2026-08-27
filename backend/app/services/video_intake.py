import uuid
from typing import Optional, List, Union
from app.models.video import VideoRecord, VideoResponse, VideoMetadata, VideoImportRequest
from app.models.enums import VideoStatus, VideoSource
from app.repositories.interfaces.video_repository import IVideoRepository
from app.services.youtube import YouTubeService
from app.core.exceptions import VideoNotFoundError
from app.config.logging import get_logger

logger = get_logger(__name__)


def generate_video_id() -> str:
    """Generates a prefixed unique identifier for video records."""
    return f"vid_{uuid.uuid4().hex[:12]}"


class VideoIntakeService:
    """
    Coordinates ingestion of videos from external platforms,
    metadata extraction, and persistence initialization.
    """

    def __init__(
        self,
        repository: IVideoRepository,
        youtube_service: Optional[YouTubeService] = None,
    ) -> None:
        self.repository = repository
        self.youtube_service = youtube_service or YouTubeService()

    async def import_video(self, request_or_url: Union[VideoImportRequest, str], video_id: Optional[str] = None) -> VideoRecord:
        """Imports a video given either a VideoImportRequest or a URL string."""
        url = str(request_or_url.url) if isinstance(request_or_url, VideoImportRequest) else str(request_or_url)
        return await self.import_youtube_video(url, video_id=video_id)

    async def import_youtube_video(self, url: str, video_id: Optional[str] = None) -> VideoRecord:
        """
        Ingests a YouTube video URL:
        1. Validates the URL
        2. Extracts metadata (title, duration_ms, thumbnail_url, canonical source_url)
        3. Generates unique internal video_id
        4. Persists record in state repository
        5. Returns structured record
        """
        logger.info(f"Initiating video import for URL: {url} (ID override: {video_id})")

        # 1 & 2: Validate and fetch metadata
        metadata: VideoMetadata = await self.youtube_service.fetch_metadata(url)

        # 3: Generate unique internal identifier
        internal_video_id = video_id or generate_video_id()

        # 4: Construct entity record
        record = VideoRecord(
            video_id=internal_video_id,
            external_id=metadata.external_id,
            source=VideoSource.YOUTUBE,
            source_url=metadata.source_url,
            title=metadata.title,
            duration_ms=metadata.duration_ms,
            thumbnail_url=metadata.thumbnail_url,
            status=VideoStatus.IMPORTED,
            metadata=metadata,
        )

        # 5: Store in repository
        saved_record = await self.repository.save(record)
        logger.info(
            f"Successfully imported video '{metadata.title}' as {internal_video_id} "
            f"(duration: {metadata.duration_ms}ms, status: {saved_record.status.value})"
        )

        return saved_record

    async def get_video(self, video_id: str) -> VideoRecord:
        """Retrieves a video record by internal ID, raising VideoNotFoundError if missing."""
        record = await self.repository.get_by_id(video_id)
        if not record:
            raise VideoNotFoundError(video_id)
        return record

    async def list_videos(self, limit: int = 50, offset: int = 0) -> List[VideoRecord]:
        """Lists imported videos."""
        return await self.repository.list_all(limit=limit, offset=offset)
