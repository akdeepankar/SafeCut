import uuid
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict

from app.models.enums import (
    AdaptationStrategy,
    VisualExecutionMode,
    VisualSpecStatus,
    ActionPointState,
    IntervalRefinementConfidence,
)
from app.models.scene import Character


class FrameObservation(BaseModel):
    """Observation at a specific sampled frame timestamp."""
    timestamp_ms: int = Field(..., ge=0, description="Timestamp in milliseconds of the sampled frame.")
    state: ActionPointState = Field(..., description="Action state classification at this timepoint.")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0, description="Confidence score of classification.")
    description: Optional[str] = Field(default="", description="Brief visual observation explanation.")
    frame_path: Optional[str] = Field(default=None, description="Local path to extracted frame image.")


class VisualIntervalAnalysisPayload(BaseModel):
    """Structured Gemini analysis response schema for sampled frame observations."""
    observations: List[FrameObservation] = Field(
        default_factory=list,
        description="List of frame observations classified by timestamp.",
    )


class VisualReferenceFrames(BaseModel):
    """Paths to extracted boundary and context reference frames."""
    before: Optional[str] = Field(None, description="Path to reference frame immediately preceding adaptation interval.")
    start: Optional[str] = Field(None, description="Path to reference frame at the start timestamp.")
    middle: Optional[str] = Field(None, description="Path to reference frame at the middle timestamp.")
    end: Optional[str] = Field(None, description="Path to reference frame at the end timestamp.")
    after: Optional[str] = Field(None, description="Path to reference frame immediately succeeding adaptation interval.")


class VisualCharacterSpec(BaseModel):
    """Detailed character visual continuity specification."""
    name: str = Field(..., description="Character name or identifier.")
    description: Optional[str] = Field(default="", description="Visual / demographic description of character.")
    role: Optional[str] = Field(default="", description="Role or relationship in the scene.")
    wardrobe: Optional[str] = Field(default="", description="Specific clothing or costume details to preserve.")
    position_or_action: Optional[str] = Field(default="", description="Initial spatial position or staging.")


class VisualSpecValidationResult(BaseModel):
    """Validation report ensuring visual generation specification is complete and valid."""
    is_valid: bool = Field(..., description="Overall validity of the visual specification.")
    source_clip_valid: bool = Field(default=False, description="Whether extracted source clip exists and is valid.")
    reference_frames_valid: bool = Field(default=False, description="Whether reference frames were successfully extracted.")
    continuity_valid: bool = Field(default=False, description="Whether character, scene, and camera continuity are specified.")
    narrative_valid: bool = Field(default=False, description="Whether narrative intent is preserved.")
    restricted_content_valid: bool = Field(default=False, description="Whether restricted content is explicitly stated.")
    issues: List[str] = Field(default_factory=list, description="List of validation failures or warnings.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Diagnostic metrics.")


class VisualGenerationSpec(BaseModel):
    """
    Structured visual generation and editing specification for video adaptation.
    Provides complete continuity context and reference assets for downstream AI video generation or editing.
    """
    spec_id: str = Field(
        default_factory=lambda: f"vspec_{uuid.uuid4().hex[:12]}",
        description="Unique identifier for this visual generation specification.",
    )
    plan_id: str = Field(..., description="Associated AdaptationPlan identifier.")
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    scene_id: Optional[str] = Field(None, description="Scene identifier.")
    detection_id: Optional[str] = Field(None, description="ContentDetection identifier.")

    strategy: AdaptationStrategy = Field(..., description="Visual adaptation strategy (VISUAL_REPLACEMENT, IMPLIED_ACTION, CUTAWAY, TRIM).")
    execution_mode: VisualExecutionMode = Field(
        default=VisualExecutionMode.GENERATION_REQUIRED,
        description="Execution mode (GENERATION_REQUIRED, EDIT_ONLY, HUMAN_REVIEW).",
    )
    status: VisualSpecStatus = Field(
        default=VisualSpecStatus.READY_FOR_GENERATION,
        description="Lifecycle status of this specification.",
    )

    source_start_ms: int = Field(..., ge=0, description="Start timestamp of source interval in milliseconds.")
    source_end_ms: int = Field(..., ge=0, description="End timestamp of source interval in milliseconds.")
    target_duration_ms: int = Field(..., ge=0, description="Target duration in milliseconds.")

    original_action: str = Field(..., description="Description of the original sensitive visual action.")
    replacement_action: str = Field(..., description="Detailed description of the adapted replacement action.")
    narrative_intent: str = Field(..., description="Narrative intent and relationship resolution preserved.")

    characters: List[VisualCharacterSpec] = Field(
        default_factory=list,
        description="Characters present in the visual adaptation interval.",
    )
    location: str = Field(default="unknown", description="Environmental setting or location.")

    wardrobe_requirements: List[str] = Field(default_factory=list, description="Clothing and styling continuity rules.")
    prop_requirements: List[str] = Field(default_factory=list, description="Important objects or props to maintain or remove.")
    lighting_requirements: List[str] = Field(default_factory=list, description="Lighting and atmospheric continuity rules.")
    camera_requirements: List[str] = Field(default_factory=list, description="Shot framing, camera angle, and lens perspective.")
    emotional_requirements: List[str] = Field(default_factory=list, description="Character emotions and tonal expressions.")
    continuity_requirements: List[str] = Field(default_factory=list, description="General visual and temporal continuity constraints.")
    restricted_content_to_avoid: List[str] = Field(
        default_factory=list,
        description="Specific explicit visual elements that must be avoided in generation.",
    )

    source_clip_path: str = Field(..., description="Filesystem path to extracted source clip MP4.")
    reference_frames: VisualReferenceFrames = Field(
        default_factory=VisualReferenceFrames,
        description="Collection of boundary and context reference frame images.",
    )
    validation: Optional[VisualSpecValidationResult] = Field(
        None,
        description="Automated validation result for this specification.",
    )

    # --- Refined Action Interval Boundaries ---
    raw_action_start_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Precise start timestamp in ms where the sensitive visual action begins.",
    )
    raw_action_end_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Precise end timestamp in ms where the sensitive visual action ends.",
    )
    refined_start_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Refined generation start timestamp in ms including context margin.",
    )
    refined_end_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Refined generation end timestamp in ms including context margin.",
    )
    refined_duration_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Refined generation duration in milliseconds.",
    )
    context_before_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Context margin duration in ms before raw action.",
    )
    context_after_ms: Optional[int] = Field(
        None,
        ge=0,
        description="Context margin duration in ms after raw action.",
    )
    interval_refinement_confidence: Optional[IntervalRefinementConfidence] = Field(
        None,
        description="Confidence level of the refined visual action interval (HIGH, MEDIUM, LOW).",
    )
    interval_refinement_score: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Numeric confidence score of interval refinement.",
    )
    interval_refinement_method: Optional[str] = Field(
        None,
        description="Method used for refinement, e.g. gemini_frame_sampling_coarse_to_fine.",
    )
    requires_human_review: Optional[bool] = Field(
        default=False,
        description="Flag indicating if interval boundary refinement requires manual human review.",
    )
    refinement_observations: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description="Diagnostic logged frame observation states.",
    )

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when specification was created.",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when specification was last updated.",
    )

    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "spec_id": "vspec_243a89bc",
                "plan_id": "plan_7b89f2a0",
                "video_id": "vid_83ff03168363",
                "scene_id": "scene_004",
                "strategy": "VISUAL_REPLACEMENT",
                "execution_mode": "GENERATION_REQUIRED",
                "source_start_ms": 20000,
                "source_end_ms": 32000,
                "target_duration_ms": 12000,
                "raw_action_start_ms": 25300,
                "raw_action_end_ms": 28100,
                "refined_start_ms": 24700,
                "refined_end_ms": 28700,
                "refined_duration_ms": 4000,
                "context_before_ms": 600,
                "context_after_ms": 600,
                "interval_refinement_confidence": "HIGH",
                "interval_refinement_method": "gemini_frame_sampling_coarse_to_fine",
                "requires_human_review": False,
                "original_action": "The two characters kiss.",
                "replacement_action": "The two characters share a warm embrace.",
                "narrative_intent": "Romantic reconciliation.",
                "status": "READY_FOR_GENERATION",
            }
        },
    )


class VisualPreparationResponse(BaseModel):
    """API response schema for POST /api/adaptations/{plan_id}/prepare-visual."""
    plan_id: str
    spec_id: str
    status: VisualSpecStatus
    execution_mode: VisualExecutionMode
    source_start_ms: int
    source_end_ms: int
    target_duration_ms: int
    preview_clip_url: Optional[str] = None
    validation_passed: bool = True
    issues: List[str] = Field(default_factory=list)


class RefineIntervalResponse(BaseModel):
    """API response schema for POST /api/visual-specs/{spec_id}/refine-interval."""
    spec_id: str
    plan_id: str
    video_id: str
    source_start_ms: int
    source_end_ms: int
    raw_action_start_ms: Optional[int] = None
    raw_action_end_ms: Optional[int] = None
    refined_start_ms: Optional[int] = None
    refined_end_ms: Optional[int] = None
    refined_duration_ms: Optional[int] = None
    context_before_ms: Optional[int] = None
    context_after_ms: Optional[int] = None
    interval_refinement_confidence: Optional[IntervalRefinementConfidence] = None
    interval_refinement_score: Optional[float] = None
    interval_refinement_method: Optional[str] = None
    requires_human_review: bool = False

