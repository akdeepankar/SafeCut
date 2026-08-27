from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, HttpUrl, ConfigDict, model_validator
from app.models.enums import VideoStatus, VideoSource


class VideoImportRequest(BaseModel):
    """Input payload for importing a video from an external source."""
    url: str = Field(
        ...,
        description="Supported video URL (e.g. YouTube watch, share, embed, or shorts link).",
        examples=["https://www.youtube.com/watch?v=dQw4w9WgXcQ"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            }
        }
    )


class VideoResponse(BaseModel):
    """Structured response returned after video import."""
    video_id: str = Field(..., description="Unique internal SafeCut identifier for the video.")
    source: str = Field(default=VideoSource.YOUTUBE.value, description="Source platform of the video.")
    source_url: str = Field(..., description="Canonical source URL of the video.")
    title: str = Field(..., description="Title of the video.")
    duration_ms: int = Field(..., ge=0, description="Duration of the video in milliseconds.")
    thumbnail_url: str = Field(..., description="URL of the video thumbnail image.")
    status: str = Field(default=VideoStatus.IMPORTED.value, description="Current processing status.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "video_id": "vid_a1b2c3d4e5f6",
                "source": "youtube",
                "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "title": "Rick Astley - Never Gonna Give You Up (Official Music Video)",
                "duration_ms": 213000,
                "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
                "status": "imported"
            }
        }
    )


class VideoMetadata(BaseModel):
    """Extracted raw metadata for a video source."""
    external_id: str
    title: str
    duration_ms: int
    thumbnail_url: str
    source_url: str
    author: Optional[str] = None
    description: Optional[str] = None
    upload_date: Optional[str] = None
    extra_info: Dict[str, Any] = Field(default_factory=dict)


class VideoRecord(BaseModel):
    """Complete entity record stored in the repository."""
    video_id: str
    external_id: str
    youtube_video_id: Optional[str] = None
    source: VideoSource = VideoSource.YOUTUBE
    source_url: str
    title: str
    duration_ms: int
    thumbnail_url: str
    status: VideoStatus = VideoStatus.IMPORTED
    language: Optional[str] = None
    transcription_method: Optional[str] = None
    source_media_cached: Optional[bool] = False
    source_media_path: Optional[str] = None
    source_media_cached_at: Optional[datetime] = None
    storage_provider: Optional[str] = "local"
    bucket: Optional[str] = None
    object_path: Optional[str] = None
    content_type: Optional[str] = None
    size_bytes: Optional[int] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Optional[VideoMetadata] = None
    error_message: Optional[str] = None

    @model_validator(mode="after")
    def populate_youtube_id(self) -> "VideoRecord":
        if not self.youtube_video_id and self.external_id:
            self.youtube_video_id = self.external_id
        elif not self.external_id and self.youtube_video_id:
            self.external_id = self.youtube_video_id
        return self

    def to_response(self) -> VideoResponse:
        """Converts database record to API response model."""
        return VideoResponse(
            video_id=self.video_id,
            source=self.source.value,
            source_url=self.source_url,
            title=self.title,
            duration_ms=self.duration_ms,
            thumbnail_url=self.thumbnail_url,
            status=self.status.value,
        )


class CacheSourceResponse(BaseModel):
    """Response returned when source media is cached."""
    video_id: str = Field(..., description="Internal SafeCut video identifier.")
    status: str = Field(default="cached", description="Media cache status.")
    duration_ms: int = Field(..., ge=0, description="Duration of the source video in milliseconds.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "video_id": "vid_f33ca12fcab1",
                "status": "cached",
                "duration_ms": 32000,
            }
        }
    )
