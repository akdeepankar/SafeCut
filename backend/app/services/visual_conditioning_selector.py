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

        # 3. First Frame Selection: Latest high-confidence APPROACH before first ACTION_ACTIVE
        approach_obs = [
            o for o in observations
            if o.state == ActionPointState.APPROACH and (first_active_ts is None or o.timestamp_ms < first_active_ts)
        ]
        before_obs = [
            o for o in observations
            if o.state == ActionPointState.BEFORE_ACTION and (first_active_ts is None or o.timestamp_ms < first_active_ts)
        ]

        first_frame_ms: Optional[int] = None

        if attempt == 1:
            # Preferred: latest high-confidence approach frame immediately before action
            if approach_obs:
                # Sort descending by timestamp to get latest
                sorted_approach = sorted(approach_obs, key=lambda x: x.timestamp_ms, reverse=True)
                first_frame_ms = sorted_approach[0].timestamp_ms
            elif before_obs:
                sorted_before = sorted(before_obs, key=lambda x: x.timestamp_ms, reverse=True)
                first_frame_ms = sorted_before[0].timestamp_ms
            else:
                first_frame_ms = max(0, (first_active_ts or effective_start_ms) - 200)

        elif attempt == 2:
            # Adaptive Retry: Shift slightly earlier to avoid any residual pre-contact frame bias
            if len(approach_obs) > 1:
                # Pick an earlier approach frame
                sorted_approach = sorted(approach_obs, key=lambda x: x.timestamp_ms)
                first_frame_ms = sorted_approach[0].timestamp_ms
            elif before_obs:
                sorted_before = sorted(before_obs, key=lambda x: x.timestamp_ms, reverse=True)
                first_frame_ms = sorted_before[0].timestamp_ms
            else:
                first_frame_ms = max(0, (first_active_ts or effective_start_ms) - 500)

        else:
            # Attempt 3: Earliest pre-action approach or refined start
            if before_obs:
                first_frame_ms = before_obs[0].timestamp_ms
            elif approach_obs:
                first_frame_ms = approach_obs[0].timestamp_ms
            else:
                first_frame_ms = effective_start_ms

        # Strict safety check: Never condition on ACTION_ACTIVE
        if first_active_ts is not None and first_frame_ms is not None and first_frame_ms >= first_active_ts:
            logger.warning(
                f"[VisualConditioningSelector] first_frame_ms ({first_frame_ms}ms) >= first_active_ts ({first_active_ts}ms). Clamping to pre-action."
            )
            first_frame_ms = max(0, first_active_ts - 200)

        # 4. Last Frame Selection: ONLY if valid high-confidence clean AFTER_ACTION exists
        last_frame_ms: Optional[int] = None
        if last_active_ts is not None:
            after_obs = [
                o for o in observations
                if o.state == ActionPointState.AFTER_ACTION and o.timestamp_ms > last_active_ts
            ]
            valid_after = []
            for o in after_obs:
                # Must be strictly before black frames / effective end
                if o.timestamp_ms <= effective_end_ms:
                    # Check description does not mention prohibited terms
                    desc = (o.description or "").lower()
                    if not any(w in desc for w in ["kiss", "lip", "mouth", "touching", "embrace"]):
                        valid_after.append(o)

            if valid_after:
                # Found valid clean post-action frame
                last_frame_ms = valid_after[0].timestamp_ms

        # 5. Reference Asset Frames: Clean pre-action frames only
        ref_candidates = [
            o.timestamp_ms for o in observations
            if o.state in (ActionPointState.BEFORE_ACTION, ActionPointState.APPROACH)
            and (first_active_ts is None or o.timestamp_ms < first_active_ts)
        ]
        # Deduplicate and pick representative evenly-spaced subset
        unique_refs = sorted(list(set(ref_candidates)))
        if len(unique_refs) > 4:
            # Pick up to 4 evenly spaced pre-action frames
            step = max(1, len(unique_refs) // 4)
            reference_frame_ms_list = unique_refs[::step][:4]
            if unique_refs[-1] not in reference_frame_ms_list:
                reference_frame_ms_list.append(unique_refs[-1])
        else:
            reference_frame_ms_list = unique_refs

        # Ensure no ACTION_ACTIVE timestamp in reference frames
        if first_active_ts is not None:
            reference_frame_ms_list = [t for t in reference_frame_ms_list if t < first_active_ts]

        # 6. Mode Decision
        if first_frame_ms is not None and last_frame_ms is not None:
            generation_mode = "FIRST_AND_LAST_FRAME"
            reason = f"Clean pre-action first frame ({first_frame_ms}ms) and valid post-action last frame ({last_frame_ms}ms) available."
        elif first_frame_ms is not None:
            generation_mode = "FIRST_FRAME_ONLY"
            reason = f"Clean pre-action first frame ({first_frame_ms}ms) selected. No valid clean post-action last frame exists."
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
