from typing import List, Tuple
from pydantic import BaseModel, Field
from app.models.transcript import Transcript, TranscriptSegment
from app.config.logging import get_logger

logger = get_logger(__name__)


class AlignedTranscript(BaseModel):
    """Result of aligning transcript segments to a candidate scene window."""
    text: str = Field(..., description="Deduplicated, coherent spoken transcript text for the scene.")
    dialogue_segment_ids: List[str] = Field(default_factory=list, description="IDs of matching transcript segments.")
    matching_segments: List[TranscriptSegment] = Field(default_factory=list)


def _deduplicate_phrases(phrases: List[str]) -> List[str]:
    """
    Deduplicates overlapping or repeating rolling caption phrases.
    Example: ['that dream you have', 'dream you have in your mind'] -> removes full substring overlaps.
    """
    if not phrases:
        return []

    cleaned: List[str] = []
    for phrase in phrases:
        norm_phrase = " ".join(phrase.split()).strip()
        if not norm_phrase:
            continue

        if not cleaned:
            cleaned.append(norm_phrase)
            continue

        prev = cleaned[-1]
        # If identical or substring of previous, skip
        if norm_phrase == prev or (len(norm_phrase) < len(prev) and norm_phrase in prev):
            continue
        # If previous is suffix/prefix match with start of current
        if prev.endswith(norm_phrase) or prev in norm_phrase:
            cleaned[-1] = norm_phrase
            continue

        # Check for rolling overlap: e.g. "A B C" followed by "B C D"
        prev_words = prev.split()
        curr_words = norm_phrase.split()
        merged = False
        for k in range(min(len(prev_words), len(curr_words)), 0, -1):
            if prev_words[-k:] == curr_words[:k]:
                # Merge overlap
                combined = " ".join(prev_words + curr_words[k:])
                cleaned[-1] = combined
                merged = True
                break

        if not merged:
            cleaned.append(norm_phrase)

    return cleaned


class TranscriptAlignmentService:
    """
    Aligns timestamped transcript segments to candidate visual scenes
    using temporal overlap and deduplication.
    """

    def align_transcript_to_scene(
        self,
        transcript: Transcript,
        scene_start_ms: int,
        scene_end_ms: int,
    ) -> AlignedTranscript:
        """
        Finds all transcript segments that overlap with the candidate scene interval
        [scene_start_ms, scene_end_ms] and produces a clean, deduplicated transcript string.
        """
        if not transcript or not transcript.segments:
            return AlignedTranscript(text="", dialogue_segment_ids=[], matching_segments=[])

        matching_segments: List[TranscriptSegment] = []
        matching_ids: List[str] = []
        phrases: List[str] = []

        for seg in transcript.segments:
            # Overlap check: max(start1, start2) < min(end1, end2)
            overlap_start = max(seg.start_ms, scene_start_ms)
            overlap_end = min(seg.end_ms, scene_end_ms)

            # Accept if there is a positive overlap, or if segment start is exactly within boundary
            if overlap_start < overlap_end or (scene_start_ms <= seg.start_ms < scene_end_ms):
                matching_segments.append(seg)
                matching_ids.append(seg.segment_id)
                phrases.append(seg.text)

        # Deduplicate overlapping caption words/lines
        deduped_phrases = _deduplicate_phrases(phrases)
        combined_text = " ".join(deduped_phrases).strip()

        return AlignedTranscript(
            text=combined_text,
            dialogue_segment_ids=matching_ids,
            matching_segments=matching_segments,
        )
