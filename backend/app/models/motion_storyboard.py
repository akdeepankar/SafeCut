import uuid
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class MotionStoryboardState(BaseModel):
    """A discrete temporal state within a physical action sequence."""
    state_id: str = Field(..., description="Unique state identifier, e.g. 'STATE_1', 'STATE_2'")
    name: Optional[str] = Field(None, description="Short descriptive name of the state.")
    description: str = Field(..., description="Description of the physical action and character positions.")
    relative_time: float = Field(..., ge=0.0, le=1.0, description="Normalized timestamp between 0.0 (start) and 1.0 (end).")
    body_pose_requirements: List[str] = Field(default_factory=list, description="Specific body posture, arm, and head requirements.")
    prohibited_actions: List[str] = Field(default_factory=list, description="Specific prohibited actions or contacts for this state.")


class MotionStoryboard(BaseModel):
    """Structured motion storyboard defining key physical action states and motion constraints."""
    storyboard_id: str = Field(default_factory=lambda: f"msb_{uuid.uuid4().hex[:12]}")
    spec_id: str = Field(..., description="Associated VisualGenerationSpec identifier.")
    action_goal: str = Field(default="ACTION_TRANSFORMATION", description="Generation goal: ACTION_TRANSFORMATION vs APPEARANCE_PRESERVATION.")
    states: List[MotionStoryboardState] = Field(default_factory=list, description="Chronological sequence of 3-5 action states.")
    required_motion: List[str] = Field(
        default_factory=lambda: [
            "both characters move their arms",
            "torsos shift naturally",
            "body positions change over time",
            "characters physically enter an embrace",
            "arms wrap around each other",
            "embrace is visibly established",
        ],
        description="Mandatory physical movements required in generated output.",
    )
    forbidden_motion: List[str] = Field(
        default_factory=lambda: [
            "camera-only zoom",
            "Ken Burns effect",
            "static pose",
            "frozen characters",
            "simple face push-in",
            "single-frame animation",
        ],
        description="Forbidden camera-only and frozen-frame artifacts.",
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
