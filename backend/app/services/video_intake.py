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
        
        is_youtube = self.youtube_service.extract_video_id(url) is not None
        if is_youtube:
            return await self.import_youtube_video(url, video_id=video_id)
        else:
            return await self.import_direct_video(url, video_id=video_id)

    async def import_direct_video(self, url: str, video_id: Optional[str] = None) -> VideoRecord:
        """
        Ingests a direct GCS or HTTP video URL:
        1. Infers basic metadata from URL segments
        2. Generates unique internal video_id
        3. Persists record in state repository
        """
        logger.info(f"Initiating direct video import for URL: {url} (ID override: {video_id})")
        
        internal_video_id = video_id or generate_video_id()
        
        # Parse standard filename from URL path if possible
        filename = "Source Video"
        try:
            from urllib.parse import urlparse
            path = urlparse(url).path
            if path and "/" in path:
                parsed_filename = path.split("/")[-1]
                if parsed_filename and "." in parsed_filename:
                    filename = parsed_filename
        except Exception:
            pass

        # Construct basic direct upload metadata
        metadata = VideoMetadata(
            external_id=internal_video_id,
            title=filename,
            duration_ms=0, # Will be self-healed by downstream processing or metadata analyzers
            thumbnail_url="https://images.unsplash.com/photo-1485846234645-a62644f84728?auto=format&fit=crop&q=80&w=350",
            source_url=url,
            author="Direct Upload",
        )

        record = VideoRecord(
            video_id=internal_video_id,
            external_id=internal_video_id,
            source=VideoSource.DIRECT_UPLOAD,
            source_url=url,
            title=filename,
            duration_ms=0,
            thumbnail_url=metadata.thumbnail_url,
            status=VideoStatus.IMPORTED,
            metadata=metadata,
            object_path=url if "storage.googleapis.com" in url or url.startswith("gs://") else None,
        )

        # Extract bucket and object key if GCS link
        if "storage.googleapis.com" in url:
            try:
                from urllib.parse import urlparse
                parsed = urlparse(url)
                path_parts = parsed.path.lstrip("/").split("/")
                if len(path_parts) >= 2:
                    record.bucket = path_parts[0]
                    # Restore full path key excluding bucket prefix
                    record.object_path = "/".join(path_parts[1:])
            except Exception:
                pass

        saved_record = await self.repository.save(record)
        logger.info(f"Successfully imported direct video '{filename}' as {internal_video_id}")
        return saved_record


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
