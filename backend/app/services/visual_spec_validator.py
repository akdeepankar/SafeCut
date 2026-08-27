import os
from typing import Optional, List, Dict, Any

from app.models.visual_spec import VisualGenerationSpec, VisualSpecValidationResult
from app.models.enums import VisualSpecStatus
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualSpecValidator:
    """
    Validates completeness, media integrity, narrative fidelity, and continuity constraints
    of a VisualGenerationSpec before marking it READY_FOR_GENERATION.
    """

    def validate(
        self,
        spec: VisualGenerationSpec,
        video_duration_ms: Optional[int] = None,
    ) -> VisualSpecValidationResult:
        """
        Validates all critical requirements for visual generation preparation.
        """
        issues: List[str] = []

        # 1. Source clip existence and size
        source_clip_valid = False
        if spec.source_clip_path and os.path.exists(spec.source_clip_path):
            size = os.path.getsize(spec.source_clip_path)
            if size > 0:
                source_clip_valid = True
            else:
                issues.append(f"Source clip file is 0 bytes: '{spec.source_clip_path}'")
        else:
            issues.append(f"Source clip file does not exist: '{spec.source_clip_path}'")

        # 2. Timestamps and target duration
        if spec.source_start_ms < 0:
            issues.append(f"Invalid source_start_ms ({spec.source_start_ms}ms) cannot be negative.")
        if spec.source_end_ms <= spec.source_start_ms:
            issues.append(
                f"Invalid interval: start ({spec.source_start_ms}ms) >= end ({spec.source_end_ms}ms)."
            )
        if spec.target_duration_ms <= 0:
            issues.append(f"Invalid target_duration_ms ({spec.target_duration_ms}ms) must be positive.")
        if video_duration_ms and spec.source_end_ms > (video_duration_ms + 1000):
            issues.append(
                f"Source end ({spec.source_end_ms}ms) exceeds video duration ({video_duration_ms}ms)."
            )

        # 3. Reference frames check
        reference_frames_valid = False
        frames_present = 0
        if spec.reference_frames:
            for frame_type in ["start", "middle", "end", "before", "after"]:
                path = getattr(spec.reference_frames, frame_type, None)
                if path and os.path.exists(path) and os.path.getsize(path) > 0:
                    frames_present += 1

        if frames_present >= 1:
            reference_frames_valid = True
        else:
            issues.append("No valid reference frames (start/middle/end) were found on filesystem.")

        # 4. Replacement action description
        if not spec.replacement_action or len(spec.replacement_action.strip()) < 3:
            issues.append("Replacement action is missing or too vague.")

        # 5. Narrative intent
        narrative_valid = False
        if spec.narrative_intent and len(spec.narrative_intent.strip()) >= 3:
            narrative_valid = True
        else:
            issues.append("Narrative intent is missing.")

        # 6. Continuity requirements
        continuity_valid = False
        has_continuity = (
            bool(spec.characters)
            or bool(spec.wardrobe_requirements)
            or bool(spec.prop_requirements)
            or bool(spec.lighting_requirements)
            or bool(spec.camera_requirements)
            or bool(spec.continuity_requirements)
        )
        if has_continuity:
            continuity_valid = True
        else:
            issues.append("Continuity specifications (characters, wardrobe, lighting, props) are empty.")

        # 7. Restricted content to avoid
        restricted_content_valid = False
        if spec.restricted_content_to_avoid and len(spec.restricted_content_to_avoid) > 0:
            restricted_content_valid = True
        else:
            issues.append("Restricted content elements to avoid are not explicitly listed.")

        # Overall validity check
        is_valid = (
            source_clip_valid
            and reference_frames_valid
            and continuity_valid
            and narrative_valid
            and restricted_content_valid
            and (spec.target_duration_ms > 0)
            and bool(spec.replacement_action)
        )

        result = VisualSpecValidationResult(
            is_valid=is_valid,
            source_clip_valid=source_clip_valid,
            reference_frames_valid=reference_frames_valid,
            continuity_valid=continuity_valid,
            narrative_valid=narrative_valid,
            restricted_content_valid=restricted_content_valid,
            issues=issues,
            metadata={
                "frames_present_count": frames_present,
                "target_duration_ms": spec.target_duration_ms,
                "characters_count": len(spec.characters),
            },
        )

        logger.info(
            f"[VisualSpecValidator] Validated spec '{spec.spec_id}' (valid={is_valid}, issues={len(issues)})"
        )
        return result
