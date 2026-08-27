import re
import string
from typing import List, Optional, Tuple
from app.models.transcript import TranscriptSegment, TranscriptWord
from app.config.logging import get_logger

logger = get_logger(__name__)


class LanguageTimestampAligner:
    """
    Aligns detected language phrases/words against transcript word timestamps
    to produce precise millisecond boundaries (e.g. 12420ms -> 12810ms) rather than flagging
    entire multi-second scenes.
    """

    @staticmethod
    def _normalize_token(text: str) -> str:
        """Strips punctuation and lowercases text for reliable token matching."""
        return text.lower().strip(string.punctuation)

    @classmethod
    def align_language_detection(
        cls,
        target_phrase: str,
        segments: List[TranscriptSegment],
        scene_start_ms: int,
        scene_end_ms: int,
    ) -> Tuple[int, int, bool]:
        """
        Finds the smallest reliable [start_ms, end_ms] interval for target_phrase
        within the given transcript segments.
        
        Returns: (start_ms, end_ms, is_word_level_precision)
        """
        if not target_phrase or not segments:
            return scene_start_ms, scene_end_ms, False

        clean_target = cls._normalize_token(target_phrase)
        target_words = [cls._normalize_token(w) for w in target_phrase.split() if cls._normalize_token(w)]
        if not target_words:
            return scene_start_ms, scene_end_ms, False

        # 1. Attempt word-level alignment across all segments
        for seg in segments:
            if not seg.words:
                continue

            # Check consecutive word sequences in seg.words
            seg_words = seg.words
            n_target = len(target_words)
            for i in range(len(seg_words) - n_target + 1):
                match = True
                for j in range(n_target):
                    w_token = cls._normalize_token(seg_words[i + j].text)
                    if target_words[j] not in w_token and w_token not in target_words[j]:
                        match = False
                        break
                if match:
                    start_ms = max(scene_start_ms, seg_words[i].start_ms)
                    end_ms = min(scene_end_ms, seg_words[i + n_target - 1].end_ms)
                    if start_ms <= end_ms:
                        return start_ms, end_ms, True

            # If multi-word target didn't match sequence, check single word substring matches
            for word in seg.words:
                w_token = cls._normalize_token(word.text)
                for tw in target_words:
                    if tw and (tw in w_token or w_token in tw):
                        start_ms = max(scene_start_ms, word.start_ms)
                        end_ms = min(scene_end_ms, word.end_ms)
                        if start_ms <= end_ms:
                            return start_ms, end_ms, True

        # 2. Fallback to smallest matching transcript segment
        for seg in segments:
            clean_seg = cls._normalize_token(seg.text)
            if any(tw in clean_seg for tw in target_words):
                start_ms = max(scene_start_ms, seg.start_ms)
                end_ms = min(scene_end_ms, seg.end_ms)
                if start_ms <= end_ms:
                    return start_ms, end_ms, False

        # 3. If segments exist in the scene, use the first enclosing segment bounds
        if segments:
            start_ms = max(scene_start_ms, segments[0].start_ms)
            end_ms = min(scene_end_ms, segments[-1].end_ms)
            return start_ms, end_ms, False

        return scene_start_ms, scene_end_ms, False
