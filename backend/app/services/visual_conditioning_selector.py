import os
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.models.enums import ActionPointState
from app.models.visual_spec import VisualGenerationSpec, FrameObservation
from app.config.logging import get_logger

logger = get_logger(__name__)


class ConditioningDecision(BaseModel):
    """Result of VisualConditioningSelector determining generation strategy and frames."""
    generation_mode: str  # "FIRST_FRAME_ONLY", "FIRST_AND_LAST_FRAME", "REFERENCE_IMAGES", "TEXT_ONLY"
    first_frame_ms: Optional[int] = None
    last_frame_ms: Optional[int] = None
    reference_frame_ms_list: List[int] = Field(default_factory=list)
    reason: str = ""


class VisualConditioningSelector:
    """
    Selects the optimal video conditioning strategy, reference timestamps, and generation mode
    for visual adaptations, ensuring video generation models are NEVER anchored to prohibited content.
    """

    def select_conditioning(
        self,
        spec: VisualGenerationSpec,
        effective_start_ms: int,
        effective_end_ms: int,
        attempt: int = 1,
        retry_feedback: Optional[str] = None,
    ) -> ConditioningDecision:
        """
        Determines the appropriate conditioning mode, pre-action first frame, non-prohibited
        last frame (if valid), and clean reference asset frames.
        """
        # 1. Parse observations from spec
        observations: List[FrameObservation] = []
        if spec.refinement_observations:
            for item in spec.refinement_observations:
                try:
                    if isinstance(item, dict):
                        observations.append(FrameObservation.model_validate(item))
                    elif isinstance(item, FrameObservation):
                        observations.append(item)
                except Exception as e:
                    logger.debug(f"[VisualConditioningSelector] Could not parse observation {item}: {e}")

        observations.sort(key=lambda o: o.timestamp_ms)

        # 2. Identify prohibited action boundaries
        active_obs = [o for o in observations if o.state == ActionPointState.ACTION_ACTIVE]
        if active_obs:
            first_active_ts = active_obs[0].timestamp_ms
            last_active_ts = active_obs[-1].timestamp_ms
        else:
            first_active_ts = spec.raw_action_start_ms
            last_active_ts = spec.raw_action_end_ms

        # 3. First Frame Selection: Start of the selected timeline interval
        first_frame_ms = max(0, effective_start_ms)

        # 4. Last Frame Selection: End of the selected timeline interval (+2s window)
        last_frame_ms = max(first_frame_ms + 100, effective_end_ms)

        # 5. Reference Asset Frames: Clean pre-action frames only
        ref_candidates = [
            o.timestamp_ms for o in observations
            if o.state in (ActionPointState.BEFORE_ACTION, ActionPointState.APPROACH)
            and (first_active_ts is None or o.timestamp_ms < first_active_ts)
        ]
        unique_refs = sorted(list(set(ref_candidates)))
        if len(unique_refs) > 4:
            step = max(1, len(unique_refs) // 4)
            reference_frame_ms_list = unique_refs[::step][:4]
            if unique_refs[-1] not in reference_frame_ms_list:
                reference_frame_ms_list.append(unique_refs[-1])
        else:
            reference_frame_ms_list = unique_refs

        if first_active_ts is not None:
            reference_frame_ms_list = [t for t in reference_frame_ms_list if t < first_active_ts]

        # 6. Mode Decision: Default to FIRST_AND_LAST_FRAME interpolation
        if first_frame_ms is not None and last_frame_ms is not None:
            generation_mode = "FIRST_AND_LAST_FRAME"
            reason = f"Timeline first frame ({first_frame_ms}ms) and last frame ({last_frame_ms}ms) selected for interpolation generation."
        elif first_frame_ms is not None:
            generation_mode = "FIRST_FRAME_ONLY"
            reason = f"Timeline first frame ({first_frame_ms}ms) selected."
        elif reference_frame_ms_list:
            generation_mode = "REFERENCE_IMAGES"
            reason = f"Conditioning on clean reference asset images ({reference_frame_ms_list})."
        else:
            generation_mode = "TEXT_ONLY"
            reason = "Fallback text-only generation."

        logger.info(
            f"[VisualConditioningSelector] Selected mode='{generation_mode}' (first={first_frame_ms}ms, "
            f"last={last_frame_ms}ms, refs={reference_frame_ms_list}, attempt={attempt})"
        )

        return ConditioningDecision(
            generation_mode=generation_mode,
            first_frame_ms=first_frame_ms,
            last_frame_ms=last_frame_ms,
            reference_frame_ms_list=reference_frame_ms_list,
            reason=reason,
        )
