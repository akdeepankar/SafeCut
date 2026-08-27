from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.models.enums import VisualExecutionStatus, HumanReviewAction, HumanReviewStatus


class VisualValidationResult(BaseModel):

    """Result of deterministic and multimodal visual adaptation validation."""
    media_pass: bool = True
    audience_pass: bool = True
    replacement_action_pass: bool = True
    character_continuity_pass: bool = True
    environment_continuity_pass: bool = True
    narrative_pass: bool = True
    timing_pass: bool = True
    body_motion_pass: bool = True
    body_motion_score: Optional[float] = None
    camera_only_motion_detected: bool = False
    overall_pass: bool = True
    issues: List[str] = Field(default_factory=list)
    score: Optional[float] = None


class VisualAdaptationExecutionAttempt(BaseModel):
    """Details of a single generation attempt within an execution lifecycle."""
    attempt_number: int
    prompt: str
    provider: str
    model: str
    location: Optional[str] = None
    generation_goal: Optional[str] = "ACTION_TRANSFORMATION"
    generation_mode: Optional[str] = None
    conditioning_first_frame_ms: Optional[int] = None
    conditioning_last_frame_ms: Optional[int] = None
    conditioning_reference_frame_ms: List[int] = Field(default_factory=list)
    provider_requested_duration_ms: Optional[int] = None
    provider_generated_duration_ms: Optional[int] = None
    safecut_required_duration_ms: Optional[int] = None
    selected_output_duration_ms: Optional[int] = None
    provider_output_path: Optional[str] = None
    selected_generated_clip_path: Optional[str] = None
    provider_job_id: Optional[str] = None
    generated_video_path: Optional[str] = None
    validation_result: Optional[VisualValidationResult] = None
    camera_only_motion_detected: bool = False
    body_motion_score: Optional[float] = None
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VisualGenerationRequest(BaseModel):
    """Structured request payload passed to VisualGenerationProvider."""
    request_id: str
    spec_id: str
    plan_id: str
    video_id: str
    source_clip_path: str
    effective_start_ms: int
    effective_end_ms: int
    target_duration_ms: int
    generation_goal: str = "ACTION_TRANSFORMATION"
    first_frame_path: Optional[str] = None
    last_frame_path: Optional[str] = None
    reference_image_paths: List[str] = Field(default_factory=list)
    reference_frames: Dict[str, Optional[str]] = Field(default_factory=dict)
    generation_mode: Optional[str] = None
    conditioning_first_frame_ms: Optional[int] = None
    conditioning_last_frame_ms: Optional[int] = None
    conditioning_reference_frame_ms: List[int] = Field(default_factory=list)
    provider_requested_duration_ms: Optional[int] = None
    safecut_required_duration_ms: Optional[int] = None
    original_action: str
    replacement_action: str
    narrative_intent: str
    character_requirements: List[str] = Field(default_factory=list)
    wardrobe_requirements: List[str] = Field(default_factory=list)
    location_requirements: Optional[str] = None
    prop_requirements: List[str] = Field(default_factory=list)
    lighting_requirements: List[str] = Field(default_factory=list)
    camera_requirements: List[str] = Field(default_factory=list)
    emotional_requirements: List[str] = Field(default_factory=list)
    continuity_requirements: List[str] = Field(default_factory=list)
    restricted_content_to_avoid: List[str] = Field(default_factory=list)
    required_motion: List[str] = Field(default_factory=list)
    forbidden_motion: List[str] = Field(default_factory=list)
    motion_storyboard: Optional[Dict[str, Any]] = None
    generation_prompt: str
    retry_feedback: Optional[str] = None


class VisualAdaptationExecution(BaseModel):
    """
    Execution record for visual adaptation generation and review.
    Stored under videos/{video_id}/visual_adaptation_executions/{execution_id}
    """
    execution_id: str
    plan_id: str
    spec_id: str
    video_id: str
    status: VisualExecutionStatus = VisualExecutionStatus.PENDING
    provider: str
    model: str
    location: Optional[str] = None
    generation_goal: Optional[str] = "ACTION_TRANSFORMATION"
    generation_mode: Optional[str] = None
    supported_generation_modes: List[str] = Field(
        default_factory=lambda: ["FIRST_FRAME_ONLY", "FIRST_AND_LAST_FRAME", "REFERENCE_IMAGES", "TEXT_ONLY"]
    )
    selected_generation_mode: Optional[str] = None
    motion_storyboard_id: Optional[str] = None
    conditioning_first_frame_ms: Optional[int] = None
    conditioning_last_frame_ms: Optional[int] = None
    conditioning_reference_frame_ms: List[int] = Field(default_factory=list)
    provider_requested_duration_ms: Optional[int] = None
    provider_generated_duration_ms: Optional[int] = None
    safecut_required_duration_ms: Optional[int] = None
    selected_output_duration_ms: Optional[int] = None
    provider_output_path: Optional[str] = None
    selected_generated_clip_path: Optional[str] = None
    provider_job_id: Optional[str] = None
    provider_suitable: bool = True
    failure_reason: Optional[str] = None
    refined_start_ms: int
    refined_end_ms: int
    effective_generation_start_ms: int
    effective_generation_end_ms: int
    effective_generation_duration_ms: int
    generated_duration_ms: Optional[int] = None
    generated_video_path: Optional[str] = None
    preview_path: Optional[str] = None
    preview_url: Optional[str] = None
    attempt_count: int = 1
    attempts: List[VisualAdaptationExecutionAttempt] = Field(default_factory=list)
    validation_result: Optional[VisualValidationResult] = None
    error_message: Optional[str] = None
    human_review_status: Optional[HumanReviewStatus] = None
    human_review_note: Optional[str] = None
    human_reviewed_at: Optional[datetime] = None
    render_approved: bool = False
    
    # Post-completion re-editing fields
    trim_start_ms: Optional[int] = None
    trim_end_ms: Optional[int] = None
    selected_insert_duration_ms: Optional[int] = None
    is_active: bool = True
    keep_original_timing: bool = True

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VisualReviewRequest(BaseModel):
    """Request payload for manual human review approval or rejection."""
    action: HumanReviewAction
    note: Optional[str] = None


class ExecuteVisualResponse(BaseModel):
    """API response model for POST /api/adaptations/{plan_id}/execute-visual."""
    plan_id: str
    spec_id: str
    execution_id: str
    status: VisualExecutionStatus
    effective_generation_start_ms: int
    effective_generation_end_ms: int
    generated_duration_ms: Optional[int] = None
    provider: str
    model: Optional[str] = None
    location: Optional[str] = None
    generation_goal: Optional[str] = "ACTION_TRANSFORMATION"
    generation_mode: Optional[str] = None
    supported_generation_modes: List[str] = Field(default_factory=list)
    selected_generation_mode: Optional[str] = None
    conditioning_first_frame_ms: Optional[int] = None
    conditioning_last_frame_ms: Optional[int] = None
    conditioning_reference_frame_ms: List[int] = Field(default_factory=list)
    provider_requested_duration_ms: Optional[int] = None
    provider_generated_duration_ms: Optional[int] = None
    safecut_required_duration_ms: Optional[int] = None
    selected_output_duration_ms: Optional[int] = None
    provider_output_path: Optional[str] = None
    selected_generated_clip_path: Optional[str] = None
    provider_suitable: bool = True
    failure_reason: Optional[str] = None
    preview_url: Optional[str] = None
    validation_result: Optional[VisualValidationResult] = None
    human_review_status: Optional[HumanReviewStatus] = None
    human_review_note: Optional[str] = None
    human_reviewed_at: Optional[datetime] = None
    render_approved: bool = False

