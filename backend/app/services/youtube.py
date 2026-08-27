import re
import asyncio
from typing import Optional, Dict, Any
from urllib.parse import urlparse, parse_qs
import httpx
import yt_dlp

from app.models.video import VideoMetadata
from app.core.exceptions import InvalidURLError, VideoExtractionError
from app.config.logging import get_logger

logger = get_logger(__name__)

# Standard YouTube ID pattern (11 characters consisting of letters, digits, _, -)
YOUTUBE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{11}$")

# Comprehensive YouTube URL pattern matching
YOUTUBE_URL_REGEX = re.compile(
    r"^(https?://)?"
    r"((www|m)\.)?"
    r"(youtube\.com/(watch\?.*?v=|embed/|v/|shorts/)|youtu\.be/)"
    r"([a-zA-Z0-9_-]{11})",
    re.IGNORECASE,
)


class YouTubeService:
    """Service for validating, parsing, and extracting metadata from YouTube URLs."""

    @staticmethod
    def extract_video_id(url: str) -> str:
        """
        Validates a YouTube URL and extracts the 11-character video ID.
        Raises InvalidURLError if the URL is not a valid YouTube link.
        """
        if not url or not isinstance(url, str):
            raise InvalidURLError("URL must be a non-empty string.")

        clean_url = url.strip()

        # Direct 11-char ID input support
        if YOUTUBE_ID_PATTERN.match(clean_url):
            return clean_url

        try:
            parsed = urlparse(clean_url)
        except Exception as e:
            raise InvalidURLError(f"Malformed URL: {clean_url}") from e

        hostname = (parsed.hostname or "").lower()

        # Handle youtu.be/<id>
        if hostname == "youtu.be" or hostname.endswith(".youtu.be"):
            path = parsed.path.strip("/")
            # Take the first segment of path (strip extra subpaths)
            vid = path.split("/")[0] if path else ""
            if YOUTUBE_ID_PATTERN.match(vid):
                return vid

        # Handle youtube.com
        if "youtube.com" in hostname or "youtube-nocookie.com" in hostname:
            # Query param ?v=...
            if parsed.path.startswith("/watch"):
                query_params = parse_qs(parsed.query)
                v_param = query_params.get("v")
                if v_param and len(v_param) > 0 and YOUTUBE_ID_PATTERN.match(v_param[0]):
                    return v_param[0]

            # Path segments: /embed/<id>, /v/<id>, /shorts/<id>
            for prefix in ("/embed/", "/v/", "/shorts/", "/live/"):
                if parsed.path.startswith(prefix):
                    parts = parsed.path[len(prefix) :].split("/")
                    vid = parts[0] if parts else ""
                    if YOUTUBE_ID_PATTERN.match(vid):
                        return vid

        # Fallback to general regex match
        match = YOUTUBE_URL_REGEX.search(clean_url)
        if match:
            vid = match.group(6)
            if YOUTUBE_ID_PATTERN.match(vid):
                return vid

        raise InvalidURLError(
            f"The URL '{url}' is not a valid YouTube video link. "
            "Supported formats include https://www.youtube.com/watch?v=..., https://youtu.be/..., and https://youtube.com/shorts/..."
        )

    @staticmethod
    def get_canonical_url(video_id: str) -> str:
        """Returns the canonical watch URL for a YouTube video ID."""
        return f"https://www.youtube.com/watch?v={video_id}"

    @staticmethod
    def get_fallback_thumbnail_url(video_id: str) -> str:
        """Returns the standard high-resolution thumbnail URL for a video ID."""
        return f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"

    def _extract_via_ytdlp(self, canonical_url: str) -> Dict[str, Any]:
        """Synchronously extracts video information using yt-dlp."""
        ydl_opts = {
            "skip_download": True,
            "extract_flat": False,
            "no_warnings": True,
            "quiet": True,
            "ignoreerrors": False,
            "noplaylist": True,
            "socket_timeout": 15,
        }

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(canonical_url, download=False)
            if not info:
                raise VideoExtractionError(f"No metadata returned for URL: {canonical_url}")
            return info

    async def _fetch_oembed_fallback(self, canonical_url: str, video_id: str) -> Optional[Dict[str, Any]]:
        """Fallback to YouTube oEmbed API for basic title/author information."""
        oembed_url = f"https://www.youtube.com/oembed?url={canonical_url}&format=json"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(oembed_url)
                if response.status_code == 200:
                    return response.json()
        except Exception as e:
            logger.warning(f"oEmbed fallback failed for {video_id}: {e}")
        return None

    async def fetch_metadata(self, url: str) -> VideoMetadata:
        """
        Validates URL, extracts YouTube ID, and fetches metadata (title, duration, thumbnail).
        """
        video_id = self.extract_video_id(url)
        canonical_url = self.get_canonical_url(video_id)
        default_thumbnail = self.get_fallback_thumbnail_url(video_id)

        try:
            # Run yt-dlp in a thread pool to prevent blocking the async event loop
            info = await asyncio.to_thread(self._extract_via_ytdlp, canonical_url)

            title = info.get("title") or f"YouTube Video ({video_id})"
            duration_sec = info.get("duration") or 0
            duration_ms = int(duration_sec * 1000)
            thumbnail_url = info.get("thumbnail") or default_thumbnail
            author = info.get("uploader") or info.get("channel")
            description = info.get("description")
            upload_date = info.get("upload_date")

            return VideoMetadata(
                external_id=video_id,
                title=title,
                duration_ms=duration_ms,
                thumbnail_url=thumbnail_url,
                source_url=canonical_url,
                author=author,
                description=description,
                upload_date=upload_date,
                extra_info={
                    "view_count": info.get("view_count"),
                    "like_count": info.get("like_count"),
                    "fps": info.get("fps"),
                    "resolution": info.get("resolution"),
                },
            )

        except Exception as e:
            logger.warning(
                f"yt-dlp extraction encountered an issue for video {video_id} ({e}). Trying oEmbed fallback..."
            )
            oembed_data = await self._fetch_oembed_fallback(canonical_url, video_id)
            if oembed_data:
                title = oembed_data.get("title", f"YouTube Video ({video_id})")
                author = oembed_data.get("author_name")
                thumbnail_url = oembed_data.get("thumbnail_url", default_thumbnail)

                return VideoMetadata(
                    external_id=video_id,
                    title=title,
                    duration_ms=0,  # oEmbed does not provide duration
                    thumbnail_url=thumbnail_url,
                    source_url=canonical_url,
                    author=author,
                    description=None,
                    extra_info={"oembed": True},
                )

            logger.error(f"Failed to fetch metadata for {canonical_url}: {e}")
            raise VideoExtractionError(
                message=f"Failed to extract video information from YouTube: {str(e)}",
                details={"url": url, "video_id": video_id, "error": str(e)},
            ) from e
