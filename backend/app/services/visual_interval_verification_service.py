from typing import Optional, Tuple
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualIntervalVerificationService:
    """
    Refines visual event boundaries (e.g., kisses, violence, substance use)
    to the smallest reliable interval within a scene without reprocessing the entire video.
    """

    @classmethod
    def refine_visual_interval(
        cls,
        candidate_start_ms: Optional[int],
        candidate_end_ms: Optional[int],
        scene_start_ms: int,
        scene_end_ms: int,
    ) -> Tuple[int, int]:
        """
        Clamps and bounds candidate visual detection timestamps within the scene.
        Guarantees: scene_start_ms <= start_ms <= end_ms <= scene_end_ms.
        """
        if candidate_start_ms is None or candidate_start_ms < 0:
            start_ms = scene_start_ms
        else:
            start_ms = max(scene_start_ms, min(scene_end_ms, candidate_start_ms))

        if candidate_end_ms is None or candidate_end_ms < 0:
            end_ms = scene_end_ms
        else:
            end_ms = max(start_ms, min(scene_end_ms, candidate_end_ms))

        # If start and end collapsed, maintain minimum duration or scene bounds
        if start_ms >= end_ms:
            start_ms = scene_start_ms
            end_ms = scene_end_ms

        return start_ms, end_ms
