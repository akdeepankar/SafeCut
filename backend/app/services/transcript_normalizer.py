import re
import html
from typing import List, Dict, Any, Optional
from app.models.transcript import (
    Transcript,
    TranscriptSegment,
    TranscriptWord,
    TranscriptionStatus,
    TranscriptionMethod,
)
from app.core.exceptions import TranscriptionError
from app.config.logging import get_logger

logger = get_logger(__name__)

HTML_TAG_REGEX = re.compile(r"<[^>]+>")


def clean_text(text: str) -> str:
    """Removes HTML tags, unescapes HTML entities, and normalizes whitespace."""
    if not text:
        return ""
    # Strip HTML tags like <c.colorE5E5E5> or <b>
    stripped = HTML_TAG_REGEX.sub("", text)
    unescaped = html.unescape(stripped)
    # Collapse multiple whitespaces
    return " ".join(unescaped.split()).strip()


def seconds_to_ms(seconds: float) -> int:
    """Converts a floating-point seconds value to integer milliseconds."""
    return max(0, int(round(seconds * 1000)))


def timestamp_str_to_ms(timestamp: str) -> int:
    """
    Parses VTT / SRT timestamps (e.g. '00:01:23.456' or '01:23,456' or '83.456')
    to milliseconds.
    """
    timestamp = timestamp.strip().replace(",", ".")
    parts = timestamp.split(":")
    try:
        if len(parts) == 3:
            hours, minutes, seconds = float(parts[0]), float(parts[1]), float(parts[2])
            return int(round((hours * 3600 + minutes * 60 + seconds) * 1000))
        elif len(parts) == 2:
            minutes, seconds = float(parts[0]), float(parts[1])
            return int(round((minutes * 60 + seconds) * 1000))
        elif len(parts) == 1:
            return int(round(float(parts[0]) * 1000))
    except (ValueError, IndexError) as e:
        logger.warning(f"Failed to parse timestamp string '{timestamp}': {e}")
    return 0


class TranscriptNormalizer:
    """
    Normalizes raw subtitle/caption dictionaries or Speech-to-Text responses
    into standardized, millisecond-aligned SafeCut Transcript objects.
    """

    @staticmethod
    def normalize_segments(
        raw_segments: List[Dict[str, Any]],
        video_id: str,
        language: str,
        method: TranscriptionMethod,
        raw_metadata: Optional[Dict[str, Any]] = None,
    ) -> Transcript:
        """
        Takes raw segments containing start, end, text, and optional words,
        cleans text, converts timestamps to integer milliseconds, sorts chronologically,
        and builds the Transcript model.
        """
        if not video_id:
            raise TranscriptionError("Cannot normalize transcript without a valid video_id.")

        normalized_segments: List[TranscriptSegment] = []
        seen_texts = set()

        for idx, item in enumerate(raw_segments):
            raw_text = item.get("text", "")
            text = clean_text(raw_text)
            if not text:
                continue

            # Calculate start_ms
            raw_start = item.get("start_ms")
            if raw_start is None:
                start_sec = item.get("start", 0.0)
                if isinstance(start_sec, str):
                    start_ms = timestamp_str_to_ms(start_sec)
                else:
                    start_ms = seconds_to_ms(float(start_sec))
            else:
                start_ms = int(raw_start)

            # Calculate end_ms
            raw_end = item.get("end_ms")
            if raw_end is None:
                end_sec = item.get("end")
                if end_sec is not None:
                    if isinstance(end_sec, str):
                        end_ms = timestamp_str_to_ms(end_sec)
                    else:
                        end_ms = seconds_to_ms(float(end_sec))
                else:
                    duration_sec = item.get("duration", 0.0)
                    if isinstance(duration_sec, str):
                        duration_ms = timestamp_str_to_ms(duration_sec)
                    else:
                        duration_ms = seconds_to_ms(float(duration_sec))
                    end_ms = start_ms + max(duration_ms, 500)
            else:
                end_ms = int(raw_end)

            if end_ms < start_ms:
                end_ms = start_ms + 500

            # Process word-level timestamps if present
            raw_words = item.get("words", [])
            words: List[TranscriptWord] = []
            for w in raw_words:
                w_text = clean_text(w.get("text", w.get("word", "")))
                if not w_text:
                    continue
                w_start = w.get("start_ms")
                if w_start is None:
                    w_start = seconds_to_ms(float(w.get("start", 0.0)))
                else:
                    w_start = int(w_start)

                w_end = w.get("end_ms")
                if w_end is None:
                    w_end = seconds_to_ms(float(w.get("end", 0.0)))
                else:
                    w_end = int(w_end)

                words.append(
                    TranscriptWord(
                        text=w_text,
                        start_ms=max(0, w_start),
                        end_ms=max(w_start, w_end),
                        confidence=w.get("confidence"),
                    )
                )

            # Avoid adjacent identical duplicates caused by live rolling captions
            key = (start_ms, end_ms, text)
            if key in seen_texts:
                continue
            seen_texts.add(key)

            normalized_segments.append(
                TranscriptSegment(
                    segment_id=f"seg_{len(normalized_segments) + 1:03d}",
                    start_ms=start_ms,
                    end_ms=end_ms,
                    text=text,
                    words=words,
                    speaker=item.get("speaker"),
                )
            )

        # Sort segments chronologically
        normalized_segments.sort(key=lambda s: (s.start_ms, s.end_ms))

        # Re-number segment IDs sequentially
        for idx, seg in enumerate(normalized_segments):
            seg.segment_id = f"seg_{idx + 1:03d}"

        # Handle empty transcripts (e.g., silent videos, music-only, or no speech detected)
        if not normalized_segments:
            logger.info(f"[Normalizer] No speech detected for video {video_id}. Creating empty/silent placeholder segment.")
            normalized_segments.append(
                TranscriptSegment(
                    segment_id="seg_001",
                    start_ms=0,
                    end_ms=1000,
                    text="[Silent Video / No Speech Detected]",
                    words=[],
                    speaker="narrator",
                )
            )

        lang_code = language.strip().lower() if language else "en"

        return Transcript(
            video_id=video_id,
            status=TranscriptionStatus.TRANSCRIBED,
            language=lang_code,
            method=method,
            segments=normalized_segments,
            raw_metadata=raw_metadata or {},
        )
