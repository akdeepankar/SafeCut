from typing import Optional, List, Dict, Any, Tuple
from pydantic import BaseModel, Field
from app.models.transcript import Transcript, TranscriptSegment, TranscriptWord
from app.config.logging import get_logger

logger = get_logger(__name__)


class DialogueContext(BaseModel):
    """
    Structured dialogue context extracted around a detected sensitive interval.
    Enables whole-sentence reasoning for dialogue replacements.
    """
    before_text: str = Field(default="", description="Words preceding the target inside the sentence.")
    target_text: str = Field(default="", description="The sensitive target word or phrase.")
    after_text: str = Field(default="", description="Words following the target inside the sentence.")
    full_original_sentence: str = Field(default="", description="The complete reconstructed original sentence.")

    speaker: Optional[str] = Field(None, description="Speaker name or diarization label.")
    segment_id: Optional[str] = Field(None, description="Encompassing transcript segment ID.")

    # Timestamp boundaries
    segment_start_ms: Optional[int] = Field(None, description="Start timestamp of the full sentence segment in ms.")
    segment_end_ms: Optional[int] = Field(None, description="End timestamp of the full sentence segment in ms.")
    target_start_ms: Optional[int] = Field(None, description="Exact start timestamp of the target word(s) in ms.")
    target_end_ms: Optional[int] = Field(None, description="Exact end timestamp of the target word(s) in ms.")

    # Word-level timestamp objects
    words_before: List[TranscriptWord] = Field(default_factory=list)
    target_words: List[TranscriptWord] = Field(default_factory=list)
    words_after: List[TranscriptWord] = Field(default_factory=list)

    def get_phrase_boundaries(self, num_words_before: int = 1, num_words_after: int = 1) -> Tuple[int, int]:
        """
        Computes timestamp range covering the target plus immediate surrounding words.
        Falls back to target or segment bounds if words are unavailable.
        """
        start = self.target_start_ms or self.segment_start_ms or 0
        end = self.target_end_ms or self.segment_end_ms or start

        if self.words_before:
            included_before = self.words_before[-num_words_before:]
            if included_before:
                start = included_before[0].start_ms

        if self.words_after:
            included_after = self.words_after[:num_words_after]
            if included_after:
                end = included_after[-1].end_ms

        return start, end

    def get_sentence_boundaries(self) -> Tuple[int, int]:
        """Returns the start and end timestamp of the entire sentence/segment."""
        start = self.segment_start_ms if self.segment_start_ms is not None else (self.target_start_ms or 0)
        end = self.segment_end_ms if self.segment_end_ms is not None else (self.target_end_ms or start)
        return start, end


class DialogueContextService:
    """
    Extracts structured dialogue context around detected sensitive timestamps
    using word-level timestamps and transcript segment boundaries.
    """

    @staticmethod
    def extract_dialogue_context(
        transcript: Optional[Transcript],
        detection_start_ms: int,
        detection_end_ms: int,
        detection_description: Optional[str] = None,
        scene_transcript: Optional[str] = None,
        scene_summary: Optional[str] = None,
    ) -> DialogueContext:
        """
        Reconstructs the surrounding sentence, words before, target words, and words after.
        Avoids fixed-length character slicing by operating on transcript words and segment structure.
        """
        if not transcript or not transcript.segments:
            # Fallback to scene transcript or detection description
            text = (scene_transcript or scene_summary or detection_description or "").strip()
            return DialogueContext(
                target_text=detection_description or text,
                full_original_sentence=text or detection_description or "",
                target_start_ms=detection_start_ms,
                target_end_ms=detection_end_ms,
                segment_start_ms=detection_start_ms,
                segment_end_ms=detection_end_ms,
            )

        # 1. Find overlapping segment
        target_segment: Optional[TranscriptSegment] = None
        for seg in transcript.segments:
            # Check for overlap: max(start1, start2) < min(end1, end2) or segment encompasses
            if max(seg.start_ms, detection_start_ms) < min(seg.end_ms, detection_end_ms) or (
                seg.start_ms <= detection_start_ms and seg.end_ms >= detection_end_ms
            ):
                target_segment = seg
                break

        # If no strict overlap, find closest segment by proximity
        if not target_segment:
            closest = min(
                transcript.segments,
                key=lambda s: min(abs(s.start_ms - detection_start_ms), abs(s.end_ms - detection_end_ms)),
            )
            if abs(closest.start_ms - detection_start_ms) < 3000:
                target_segment = closest

        if not target_segment:
            text = (scene_transcript or detection_description or "").strip()
            return DialogueContext(
                target_text=detection_description or text,
                full_original_sentence=text or detection_description or "",
                target_start_ms=detection_start_ms,
                target_end_ms=detection_end_ms,
                segment_start_ms=detection_start_ms,
                segment_end_ms=detection_end_ms,
            )

        # 2. Extract with word-level timestamps if available
        if target_segment.words and len(target_segment.words) > 0:
            words = target_segment.words
            target_idx_start = None
            target_idx_end = None

            # First attempt: strict timestamp overlap
            for i, w in enumerate(words):
                if max(w.start_ms, detection_start_ms) < min(w.end_ms, detection_end_ms):
                    if target_idx_start is None:
                        target_idx_start = i
                    target_idx_end = i

            # Second attempt: matching word text from description if not found
            if target_idx_start is None and detection_description:
                desc_words = [dw.lower().strip(".,!?:;\"'") for dw in detection_description.split()]
                for i, w in enumerate(words):
                    w_clean = w.text.lower().strip(".,!?:;\"'")
                    if w_clean in desc_words:
                        target_idx_start = i
                        target_idx_end = i
                        break

            # Third attempt: tolerance overlap (with 40ms tolerance)
            if target_idx_start is None:
                for i, w in enumerate(words):
                    if max(w.start_ms, detection_start_ms - 40) < min(w.end_ms, detection_end_ms + 40):
                        if target_idx_start is None:
                            target_idx_start = i
                        target_idx_end = i

            # Fourth attempt: pick closest word by start timestamp
            if target_idx_start is None:
                closest_idx = min(range(len(words)), key=lambda i: abs(words[i].start_ms - detection_start_ms))
                target_idx_start = closest_idx
                target_idx_end = closest_idx

            words_before = words[:target_idx_start]
            target_words = words[target_idx_start : target_idx_end + 1]
            words_after = words[target_idx_end + 1 :]

            before_text = " ".join(w.text for w in words_before).strip()
            target_text = " ".join(w.text for w in target_words).strip()
            after_text = " ".join(w.text for w in words_after).strip()
            full_sentence = target_segment.text.strip() or f"{before_text} {target_text} {after_text}".strip()

            target_start = target_words[0].start_ms if target_words else detection_start_ms
            target_end = target_words[-1].end_ms if target_words else detection_end_ms

            return DialogueContext(
                before_text=before_text,
                target_text=target_text,
                after_text=after_text,
                full_original_sentence=full_sentence,
                speaker=target_segment.speaker,
                segment_id=target_segment.segment_id,
                segment_start_ms=target_segment.start_ms,
                segment_end_ms=target_segment.end_ms,
                target_start_ms=target_start,
                target_end_ms=target_end,
                words_before=words_before,
                target_words=target_words,
                words_after=words_after,
            )

        # 3. Fallback when segment has no word-level timestamps
        seg_text = target_segment.text.strip()
        before_text = ""
        target_text = ""
        after_text = ""

        # Try to split segment text by matching detection text
        if detection_description:
            # Check if description appears in segment text
            cleaned_desc = detection_description.strip("\"'")
            if cleaned_desc and cleaned_desc in seg_text:
                parts = seg_text.split(cleaned_desc, 1)
                before_text = parts[0].strip()
                target_text = cleaned_desc.strip()
                after_text = parts[1].strip() if len(parts) > 1 else ""

        if not target_text:
            # Heuristic word split if description not verbatim
            seg_words = seg_text.split()
            if len(seg_words) == 1:
                target_text = seg_words[0]
            elif len(seg_words) > 1:
                mid = len(seg_words) // 2
                before_text = " ".join(seg_words[:mid])
                target_text = seg_words[mid]
                after_text = " ".join(seg_words[mid + 1 :])
            else:
                target_text = seg_text

        return DialogueContext(
            before_text=before_text,
            target_text=target_text,
            after_text=after_text,
            full_original_sentence=seg_text,
            speaker=target_segment.speaker,
            segment_id=target_segment.segment_id,
            segment_start_ms=target_segment.start_ms,
            segment_end_ms=target_segment.end_ms,
            target_start_ms=detection_start_ms,
            target_end_ms=detection_end_ms,
        )
