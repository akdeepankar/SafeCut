import os
import uuid
import asyncio
import subprocess
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.models.visual_spec import VisualGenerationSpec
from app.models.motion_storyboard import MotionStoryboard
from app.config.logging import get_logger

logger = get_logger(__name__)


class VisualPlannedKeyframe(BaseModel):
    """An intermediate planned visual keyframe combining storyboard state with reference imagery."""
    keyframe_id: str = Field(..., description="Unique keyframe identifier, e.g. 'keyframe_1', 'keyframe_2'")
    label: str = Field(..., description="Keyframe action phase, e.g. 'pre-action approach', 'arms raising', 'full hug', 'stable embrace'")
    relative_time: float = Field(..., ge=0.0, le=1.0)
    description: str = Field(..., description="Action and posture description for this keyframe.")
    source_reference_frame_path: Optional[str] = Field(None, description="Path to clean source reference frame if available.")
    pose_instructions: str = Field(..., description="Target body pose and physical staging instructions.")


class VisualKeyframePlan(BaseModel):
    """Structured plan of intermediate keyframes for action transformation."""
    plan_id: str = Field(default_factory=lambda: f"vkp_{uuid.uuid4().hex[:12]}")
    spec_id: str = Field(...)
    keyframes: List[VisualPlannedKeyframe] = Field(default_factory=list)
    reference_image_paths: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VisualKeyframePlanner:
    """
    Plans intermediate visual keyframes combining clean pre-action source frames
    and structured MotionStoryboard states.
    Strictly filters out any prohibited action (e.g. kissing) frames.
    """

    def _extract_frame_sync(
        self,
        source_video_path: str,
        timestamp_ms: int,
        output_path: str,
    ) -> Optional[str]:
        """Extracts a reference frame at exact timestamp."""
        try:
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            ts_sec = max(0.0, timestamp_ms / 1000.0)
            cmd = [
                "ffmpeg",
                "-y",
                "-ss", f"{ts_sec:.3f}",
                "-i", source_video_path,
                "-vframes", "1",
                "-q:v", "2",
                output_path,
            ]
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            return output_path if os.path.exists(output_path) and os.path.getsize(output_path) > 0 else None
        except Exception as e:
            logger.warning(f"[VisualKeyframePlanner] Failed to extract frame at {timestamp_ms}ms: {e}")
            return None

    async def plan_keyframes(
        self,
        spec: VisualGenerationSpec,
        storyboard: MotionStoryboard,
        source_video_path: str,
        clean_reference_timestamps: List[int],
        output_dir: str,
    ) -> VisualKeyframePlan:
        """
        Builds intermediate keyframe plan and extracts clean appearance reference frames.
        """
        os.makedirs(output_dir, exist_ok=True)
        ref_image_paths: List[str] = []

        # 1. Extract clean pre-action reference frames (for appearance, wardrobe, porch, lighting)
        first_pre_frame: Optional[str] = None
        for ts in clean_reference_timestamps:
            # Prohibit any timestamp >= raw_action_start_ms (kiss start)
            if spec.raw_action_start_ms and ts >= spec.raw_action_start_ms:
                logger.info(f"[VisualKeyframePlanner] Skipping prohibited action timestamp {ts}ms")
                continue

            frame_path = os.path.join(output_dir, f"clean_ref_{ts:05d}ms.jpg")
            extracted = await asyncio.to_thread(
                self._extract_frame_sync,
                source_video_path=source_video_path,
                timestamp_ms=ts,
                output_path=frame_path,
            )
            if extracted:
                ref_image_paths.append(extracted)
                if not first_pre_frame:
                    first_pre_frame = extracted

        # 2. Map storyboard states to planned keyframes
        standard_labels = [
            "pre-action approach",
            "arms beginning to raise",
            "full hug establishment",
            "stable warm embrace",
        ]

        planned_keyframes: List[VisualPlannedKeyframe] = []
        for i, state in enumerate(storyboard.states):
            label = standard_labels[min(i, len(standard_labels) - 1)]
            # Keyframe 1 binds directly to the pre-action approach reference frame
            frame_ref = first_pre_frame if i == 0 else None

            pose_desc = "; ".join(state.body_pose_requirements) if state.body_pose_requirements else state.description
            planned_keyframes.append(
                VisualPlannedKeyframe(
                    keyframe_id=f"keyframe_{i+1}",
                    label=label,
                    relative_time=state.relative_time,
                    description=state.description,
                    source_reference_frame_path=frame_ref,
                    pose_instructions=f"{state.description}. Body requirements: {pose_desc}",
                )
            )

        logger.info(
            f"[VisualKeyframePlanner] Built {len(planned_keyframes)} planned keyframes with {len(ref_image_paths)} clean reference images"
        )

        return VisualKeyframePlan(
            spec_id=spec.spec_id,
            keyframes=planned_keyframes,
            reference_image_paths=ref_image_paths,
            created_at=datetime.now(timezone.utc),
        )
