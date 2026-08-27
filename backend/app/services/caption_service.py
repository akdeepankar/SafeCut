import asyncio
import random
import re
from typing import List, Dict, Any, Optional, Tuple, Callable, Awaitable
from pydantic import BaseModel, Field
import httpx
import yt_dlp

from app.services.transcript_normalizer import timestamp_str_to_ms, clean_text
from app.core.exceptions import (
    CaptionUnavailableError,
    CaptionTransientNetworkError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

VTT_TIMESTAMP_REGEX = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})(?:[.,](\d{3}))?\s*-->\s*(?:(\d+):)?(\d{2}):(\d{2})(?:[.,](\d{3}))?"
)

# Transient HTTP errors and status codes suitable for retry with backoff
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}
TRANSIENT_NETWORK_EXCEPTIONS = (
    httpx.RemoteProtocolError,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.ReadTimeout,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.NetworkError,
)


class CaptionResult(BaseModel):
    """Result of checking and fetching caption data."""
    available: bool
    is_manual: bool = False
    language: str = "en"
    raw_segments: List[Dict[str, Any]] = Field(default_factory=list)
    track_name: Optional[str] = None


class CaptionService:
    """
    Checks for and retrieves manual or auto-generated timestamped captions
    from video sources with robust retry, connection reuse, and fallback capabilities.
    """

    def __init__(
        self,
        preferred_languages: Optional[List[str]] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        max_retries: int = 4,
        base_backoff_sec: float = 1.0,
        max_backoff_sec: float = 8.0,
    ) -> None:
        self.preferred_languages = preferred_languages or [
            "en",
            "en-US",
            "en-GB",
            "en-CA",
            "en-AU",
        ]
        self._client = http_client
        self._owns_client = http_client is None
        self.max_retries = max_retries
        self.base_backoff_sec = base_backoff_sec
        self.max_backoff_sec = max_backoff_sec

    def _get_client(self) -> httpx.AsyncClient:
        """Returns or creates a reusable HTTP client with production-grade timeouts."""
        if self._client is None or self._client.is_closed:
            timeout = httpx.Timeout(
                connect=10.0,
                read=30.0,
                write=10.0,
                pool=10.0,
            )
            self._client = httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=True,
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
            )
            self._owns_client = True
        return self._client

    async def aclose(self) -> None:
        """Closes the underlying HTTP client if owned by this service."""
        if self._owns_client and self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _extract_subtitle_info(self, source_url: str) -> Dict[str, Any]:
        """Uses yt-dlp to inspect available manual and auto-generated subtitle tracks."""
        ydl_opts = {
            "skip_download": True,
            "extract_flat": False,
            "no_warnings": True,
            "quiet": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "socket_timeout": 15,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            return ydl.extract_info(source_url, download=False) or {}

    async def _fetch_url_with_retry(
        self,
        url: str,
        on_retry: Optional[Callable[[int, Exception, float], Any]] = None,
    ) -> httpx.Response:
        """
        Fetches caption content with exponential backoff and jitter for transient failures.
        Raises CaptionUnavailableError on permanent 4xx, or CaptionTransientNetworkError on exhaustion.
        """
        client = self._get_client()
        last_error: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = await client.get(url)

                # Permanent client errors (404, 400, 401, 410) should not be retried
                if response.status_code in {404, 410, 400, 401}:
                    logger.warning(
                        f"Caption URL returned permanent status HTTP {response.status_code}: {url}"
                    )
                    raise CaptionUnavailableError(
                        message=f"Caption track unavailable (HTTP {response.status_code})",
                        details={"url": url, "status_code": response.status_code},
                    )

                # Transient server / rate limit errors
                if response.status_code in TRANSIENT_STATUS_CODES:
                    error_msg = f"Caption server returned transient status HTTP {response.status_code}"
                    last_error = httpx.HTTPStatusError(
                        message=error_msg,
                        request=response.request,
                        response=response,
                    )
                    if attempt == self.max_retries:
                        logger.error(
                            f"Caption fetch retry limit reached ({self.max_retries}) for HTTP {response.status_code}"
                        )
                        raise CaptionTransientNetworkError(
                            message=f"Transient server error fetching captions: HTTP {response.status_code}",
                            details={"url": url, "status_code": response.status_code},
                        )

                    # Compute backoff with jitter
                    backoff = min(
                        self.max_backoff_sec,
                        self.base_backoff_sec * (2 ** (attempt - 1)),
                    ) + random.uniform(0.05, 0.3)

                    logger.warning(
                        f"Caption fetch attempt {attempt}/{self.max_retries} failed (HTTP {response.status_code}). Retrying in {backoff:.2f}s…"
                    )
                    if on_retry:
                        cb_res = on_retry(attempt, last_error, backoff)
                        if asyncio.iscoroutine(cb_res):
                            await cb_res
                    await asyncio.sleep(backoff)
                    continue

                # Any other unexpected non-200 code
                if response.status_code != 200:
                    logger.warning(f"Unexpected status code HTTP {response.status_code} for caption URL")
                    raise CaptionUnavailableError(
                        message=f"Unexpected status code HTTP {response.status_code}",
                        details={"url": url, "status_code": response.status_code},
                    )

                return response

            except CaptionUnavailableError:
                raise

            except TRANSIENT_NETWORK_EXCEPTIONS as exc:
                last_error = exc
                logger.warning(
                    f"Transient network error on caption fetch attempt {attempt}/{self.max_retries}: {type(exc).__name__}: {exc}"
                )
                if attempt == self.max_retries:
                    logger.error(
                        f"Caption fetch retry limit reached ({self.max_retries}) due to {type(exc).__name__}: {exc}"
                    )
                    raise CaptionTransientNetworkError(
                        message=f"Network error while fetching captions: {type(exc).__name__}",
                        details={"url": url, "error": str(exc)},
                    ) from exc

                # Compute backoff with jitter
                backoff = min(
                    self.max_backoff_sec,
                    self.base_backoff_sec * (2 ** (attempt - 1)),
                ) + random.uniform(0.05, 0.3)

                logger.info(f"Retrying caption download in {backoff:.2f}s…")
                if on_retry:
                    cb_res = on_retry(attempt, exc, backoff)
                    if asyncio.iscoroutine(cb_res):
                        await cb_res
                await asyncio.sleep(backoff)

            except Exception as exc:
                logger.error(f"Unexpected error fetching caption URL: {exc}", exc_info=True)
                raise CaptionUnavailableError(
                    message=f"Failed to fetch caption data: {exc}",
                    details={"url": url, "error": str(exc)},
                ) from exc

        raise CaptionTransientNetworkError(
            message="Max retries exhausted fetching captions.",
            details={"url": url, "last_error": str(last_error)},
        )

    async def _parse_json3_captions(
        self,
        url: str,
        on_retry: Optional[Callable[[int, Exception, float], Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Parses YouTube JSON3 caption format with millisecond offsets and word tokens."""
        response = await self._fetch_url_with_retry(url, on_retry=on_retry)
        data = response.json()

        events = data.get("events", [])
        segments: List[Dict[str, Any]] = []

        for ev in events:
            # Skip empty or window events
            if "segs" not in ev:
                continue

            start_ms = int(ev.get("tStartMs", 0))
            duration_ms = int(ev.get("dDurationMs", 0))
            end_ms = start_ms + max(duration_ms, 500)

            raw_segs = ev.get("segs", [])
            full_text = "".join(s.get("utf8", "") for s in raw_segs)
            clean_seg_text = clean_text(full_text)
            if not clean_seg_text or clean_seg_text == "\n":
                continue

            words: List[Dict[str, Any]] = []
            for s in raw_segs:
                w_text = clean_text(s.get("utf8", ""))
                if not w_text or w_text == "\n":
                    continue
                w_offset = int(s.get("tOffsetMs", 0))
                w_start_ms = start_ms + w_offset
                words.append({
                    "text": w_text,
                    "start_ms": w_start_ms,
                    "end_ms": w_start_ms + 400,
                })

            segments.append({
                "start_ms": start_ms,
                "end_ms": end_ms,
                "text": clean_seg_text,
                "words": words,
            })

        return segments

    async def _parse_vtt_captions(
        self,
        url: str,
        on_retry: Optional[Callable[[int, Exception, float], Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Parses WebVTT format into segment dictionaries."""
        response = await self._fetch_url_with_retry(url, on_retry=on_retry)
        vtt_content = response.text

        lines = vtt_content.splitlines()
        segments: List[Dict[str, Any]] = []
        i = 0

        while i < len(lines):
            line = lines[i].strip()
            if "-->" in line:
                match = VTT_TIMESTAMP_REGEX.search(line)
                if match:
                    raw_start, raw_end = line.split("-->")[0].strip(), line.split("-->")[1].strip().split()[0]
                    start_ms = timestamp_str_to_ms(raw_start)
                    end_ms = timestamp_str_to_ms(raw_end)

                    text_lines = []
                    i += 1
                    while i < len(lines) and lines[i].strip() and "-->" not in lines[i]:
                        text_lines.append(lines[i].strip())
                        i += 1

                    combined_text = clean_text(" ".join(text_lines))
                    if combined_text:
                        segments.append({
                            "start_ms": start_ms,
                            "end_ms": max(end_ms, start_ms + 500),
                            "text": combined_text,
                            "words": [],
                        })
                    continue
            i += 1

        return segments

    def _select_best_track(
        self,
        subtitles_dict: Dict[str, List[Dict[str, Any]]]
    ) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Selects the best language track matching user preferences."""
        if not subtitles_dict:
            return None

        # 1. Try preferred languages in order
        for pref in self.preferred_languages:
            if pref in subtitles_dict and subtitles_dict[pref]:
                return pref, self._select_format(subtitles_dict[pref])
            # Check prefix match (e.g. 'en' matches 'en-orig')
            for lang, formats in subtitles_dict.items():
                if lang.startswith(pref) and formats:
                    return lang, self._select_format(formats)

        # 2. Fall back to any available subtitle track
        first_lang = next(iter(subtitles_dict))
        return first_lang, self._select_format(subtitles_dict[first_lang])

    def _select_format(self, formats: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Prefers json3, then vtt, then any other format."""
        for fmt in formats:
            if fmt.get("ext") == "json3":
                return fmt
        for fmt in formats:
            if fmt.get("ext") == "vtt":
                return fmt
        return formats[0] if formats else {}

    async def get_captions(
        self,
        source_url: str,
        on_retry: Optional[Callable[[int, Exception, float], Any]] = None,
    ) -> CaptionResult:
        """
        Checks for manual and automatic captions and returns parsed segments.
        Prioritizes manual captions over automatic speech recognition captions.
        Handles transient download errors and expired URL re-resolutions gracefully.
        """
        logger.info(f"Checking for available captions for URL: {source_url}")

        try:
            info = await asyncio.to_thread(self._extract_subtitle_info, source_url)
        except Exception as e:
            logger.warning(f"Could not retrieve caption track info from {source_url}: {e}")
            return CaptionResult(available=False)

        manual_subs = info.get("subtitles") or {}
        auto_subs = info.get("automatic_captions") or {}

        # Helper to fetch and parse candidate track
        async def _fetch_and_parse(track_tuple: Optional[Tuple[str, Dict[str, Any]]], is_manual: bool) -> Optional[CaptionResult]:
            if not track_tuple:
                return None
            lang, track_info = track_tuple
            track_url = track_info.get("url")
            ext = track_info.get("ext", "")
            if not track_url:
                return None

            track_type = "manual" if is_manual else "auto-generated"
            logger.info(f"Found {track_type} caption track ({lang}, format: {ext})")

            try:
                segments = (
                    await self._parse_json3_captions(track_url, on_retry=on_retry)
                    if ext == "json3"
                    else await self._parse_vtt_captions(track_url, on_retry=on_retry)
                )
                if segments:
                    return CaptionResult(
                        available=True,
                        is_manual=is_manual,
                        language=lang[:2],
                        raw_segments=segments,
                        track_name=f"{'manual' if is_manual else 'auto'}_{lang}",
                    )
            except (CaptionUnavailableError, CaptionTransientNetworkError) as e:
                logger.warning(f"Failed to fetch {track_type} caption track ({lang}): {e}")
                return None
            except Exception as e:
                logger.warning(f"Unexpected error parsing {track_type} captions ({lang}): {e}")
                return None
            return None

        # 1. Prioritize manual subtitles
        best_manual = self._select_best_track(manual_subs)
        result = await _fetch_and_parse(best_manual, is_manual=True)
        if result:
            return result

        # 2. Fall back to auto-generated subtitles
        best_auto = self._select_best_track(auto_subs)
        result = await _fetch_and_parse(best_auto, is_manual=False)
        if result:
            return result

        # 3. If caption tracks existed but fetching failed (possibly due to expired URLs),
        # attempt to re-resolve track info once before returning unavailable
        if (manual_subs or auto_subs):
            logger.info(f"Re-resolving subtitle info once in case URLs expired for {source_url}…")
            try:
                fresh_info = await asyncio.to_thread(self._extract_subtitle_info, source_url)
                fresh_manual = fresh_info.get("subtitles") or {}
                fresh_auto = fresh_info.get("automatic_captions") or {}

                best_fresh_manual = self._select_best_track(fresh_manual)
                result = await _fetch_and_parse(best_fresh_manual, is_manual=True)
                if result:
                    return result

                best_fresh_auto = self._select_best_track(fresh_auto)
                result = await _fetch_and_parse(best_fresh_auto, is_manual=False)
                if result:
                    return result
            except Exception as e:
                logger.warning(f"Failed re-resolving caption tracks for {source_url}: {e}")

        logger.info(f"No usable captions found for {source_url}")
        return CaptionResult(available=False)
