from typing import List
from app.models.scene import Scene, Character
from app.services.transcript_alignment_service import _deduplicate_phrases
from app.config.logging import get_logger

logger = get_logger(__name__)


class SceneMergeService:
    """
    Merges adjacent shot-level candidate scenes into unified logical cinematic scenes
    when they represent the same narrative event, location, and character context.
    """

    def merge_scenes(self, candidate_scenes: List[Scene]) -> List[Scene]:
        """
        Iterates through analyzed candidate scenes in chronological order and merges
        adjacent scenes that continue the previous scene or share contiguous context.
        """
        if not candidate_scenes:
            return []

        merged: List[Scene] = []

        for curr in candidate_scenes:
            if not merged:
                merged.append(curr.model_copy(deep=True))
                continue

            prev = merged[-1]

            # Decide whether to merge
            should_merge = False

            if curr.continues_previous_scene:
                should_merge = True
            elif (
                curr.location.strip().lower() == prev.location.strip().lower()
                and (curr.start_ms - prev.end_ms) <= 1000
                and self._characters_match(prev.characters, curr.characters)
            ):
                should_merge = True

            if should_merge:
                logger.debug(f"Merging shot [{curr.start_ms}ms-{curr.end_ms}ms] into scene [{prev.start_ms}ms-{prev.end_ms}ms]")
                # Merge into prev
                prev.end_ms = curr.end_ms

                # Merge characters
                seen_char_names = {c.name for c in prev.characters}
                for c in curr.characters:
                    if c.name not in seen_char_names:
                        prev.characters.append(c)
                        seen_char_names.add(c.name)

                # Merge actions
                for action in curr.actions:
                    if action not in prev.actions:
                        prev.actions.append(action)

                # Merge dialogue segment IDs
                for seg_id in curr.dialogue_segment_ids:
                    if seg_id not in prev.dialogue_segment_ids:
                        prev.dialogue_segment_ids.append(seg_id)

                # Merge transcripts
                combined_phrases = _deduplicate_phrases([prev.transcript, curr.transcript])
                prev.transcript = " ".join(combined_phrases).strip()

                # Merge objects
                for obj in curr.important_objects:
                    if obj not in prev.important_objects:
                        prev.important_objects.append(obj)

                # Combine summary if distinct
                if curr.summary and curr.summary not in prev.summary:
                    prev.summary = f"{prev.summary} {curr.summary}".strip()

                # Keep high confidence
                prev.confidence = min(prev.confidence, curr.confidence)
            else:
                merged.append(curr.model_copy(deep=True))

        # Re-number sequential scene IDs
        for idx, scene in enumerate(merged):
            scene.scene_id = f"scene_{idx + 1:03d}"

        logger.info(f"Merged {len(candidate_scenes)} candidate shots into {len(merged)} logical scenes.")
        return merged

    def _characters_match(self, chars1: List[Character], chars2: List[Character]) -> bool:
        """Checks if two scenes share the same character set."""
        if not chars1 and not chars2:
            return True
        names1 = {c.name for c in chars1}
        names2 = {c.name for c in chars2}
        return bool(names1.intersection(names2))
