from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.models.enums import (
    JobStatus,
    PipelineStage,
    StageStatus,
    JobEventType,
    TimelineItemType,
    TimelineItemStatus,
    ReviewActionType,
    ReviewItemStatus,
)


from enum import Enum


class DetectionPrecision(str, Enum):
    """User-configurable visual frame sampling precision preset."""
    FAST = "FAST"
    BALANCED = "BALANCED"
    THOROUGH = "THOROUGH"
    CUSTOM = "CUSTOM"


class DetectionConfig(BaseModel):
    """Configuration for two-stage visual frame sampling and interval refinement."""
    precision: DetectionPrecision = DetectionPrecision.BALANCED
    frame_interval_ms: int = Field(default=500, ge=100, le=5000)  # discovery frame interval
    boundary_refinement_interval_ms: int = Field(default=100, ge=50, le=500)  # dense refinement interval


class SafeCutJobConfig(BaseModel):
    """Configuration options for SafeCut Job execution."""
    auto_execute_low_risk: bool = True
    pause_before_generation: bool = False
    visual_provider: Optional[str] = None
    visual_model: Optional[str] = None
    require_review_for_visual: bool = False
    detection_config: DetectionConfig = Field(default_factory=DetectionConfig)
    stage_weights: Dict[str, int] = Field(
        default_factory=lambda: {
            PipelineStage.IMPORT.value: 5,
            PipelineStage.SOURCE_MEDIA.value: 5,
            PipelineStage.POLICY_RESEARCH.value: 10,
            PipelineStage.VIDEO_UNDERSTANDING.value: 30,
            PipelineStage.TRANSCRIPTION.value: 10,
            PipelineStage.SCENE_ANALYSIS.value: 10,
            PipelineStage.INDEXING.value: 5,
            PipelineStage.CONTENT_DETECTION.value: 15,
            PipelineStage.NARRATIVE_ANALYSIS.value: 10,
            PipelineStage.ADAPTATION_PLANNING.value: 15,
            PipelineStage.REVIEW.value: 0,
            PipelineStage.ADAPTATION_EXECUTION.value: 20,
            PipelineStage.VALIDATION.value: 5,
            PipelineStage.FINAL_RENDER.value: 10,
        }
    )
    country: Optional[str] = "India"
    release_type: Optional[str] = "STREAMING"
    audience: Optional[str] = "FAMILY"
    policy_id: Optional[str] = None  # MarketPolicy ID to use for this job


class JobStageState(BaseModel):
    """Execution state of an individual pipeline stage."""
    stage: PipelineStage
    status: StageStatus = StageStatus.PENDING
    progress_percent: int = 0
    message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    agent: Optional[str] = None
    error: Optional[str] = None


class JobSummary(BaseModel):
    """Summary counts of items produced during the job."""
    scenes: int = 0
    detections: int = 0
    adaptations_planned: int = 0
    adaptations_completed: int = 0
    review_items: int = 0


class SafeCutJob(BaseModel):
    """Top-level SafeCut pipeline coordination job."""
    job_id: str
    project_id: Optional[str] = None
    owner_uid: Optional[str] = None
    video_id: Optional[str] = None
    audience_profile_id: str = "FAMILY"
    status: JobStatus = JobStatus.QUEUED
    current_stage: Optional[PipelineStage] = None
    progress_percent: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: Optional[datetime] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_progress_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    stages: List[JobStageState] = Field(default_factory=list)
    detections_count: int = 0
    adaptations_planned_count: int = 0
    adaptations_completed_count: int = 0
    review_items_count: int = 0
    final_render_id: Optional[str] = None
    final_output_url: Optional[str] = None
    no_changes_required: bool = False
    final_version_type: Optional[str] = None
    error: Optional[str] = None
    configuration: SafeCutJobConfig = Field(default_factory=SafeCutJobConfig)
    summary: JobSummary = Field(default_factory=JobSummary)


class SafeCutJobEvent(BaseModel):
    """Durable and streamable event emitted during SafeCut job lifecycle."""
    event_id: str
    job_id: str
    video_id: Optional[str] = None
    type: JobEventType
    stage: Optional[PipelineStage] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    sequence: int
    payload: Dict[str, Any] = Field(default_factory=dict)


class TimelineItem(BaseModel):
    """Annotation on the video timeline for frontend editor display."""
    id: str
    type: TimelineItemType
    category: Optional[str] = None
    subtype: Optional[str] = None
    start_ms: int
    end_ms: int
    start_seconds: float
    end_seconds: float
    severity: Optional[str] = None
    action: Optional[str] = None
    status: TimelineItemStatus = TimelineItemStatus.DETECTED
    label: Optional[str] = None
    description: Optional[str] = None
    source: Optional[str] = "AI"
    original_start_ms: Optional[int] = None
    original_end_ms: Optional[int] = None
    refined: Optional[bool] = False
    adaptation_start_ms: Optional[int] = None
    adaptation_end_ms: Optional[int] = None
    
    # Dual Timeline Mapping fields
    source_start_ms: Optional[int] = None
    source_end_ms: Optional[int] = None
    safe_cut_start_ms: Optional[int] = None
    safe_cut_end_ms: Optional[int] = None
    source_duration_ms: Optional[int] = None
    insert_duration_ms: Optional[int] = None
    timeline_delta_ms: Optional[int] = None

    details: Dict[str, Any] = Field(default_factory=dict)


class TimelineResponse(BaseModel):
    """Response containing all known timestamped timeline annotations."""
    video_id: str
    job_id: str
    duration_ms: int
    items: List[TimelineItem] = Field(default_factory=list)


class ManualDetection(BaseModel):
    """User-created manual content detection annotation."""
    detection_id: str
    job_id: str
    video_id: str
    start_ms: int
    end_ms: int
    category: str
    instruction: str
    subtype: Optional[str] = None
    severity: Optional[str] = "medium"
    requested_action: Optional[str] = "ADAPT"
    source: str = "MANUAL"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ManualDetectionCreateRequest(BaseModel):
    """Request payload for creating a manual detection."""
    start_ms: int
    end_ms: int
    category: str
    instruction: str
    subtype: Optional[str] = None
    severity: Optional[str] = "medium"
    requested_action: Optional[str] = "ADAPT"


class ManualDetectionUpdateRequest(BaseModel):
    """Request payload for updating an existing manual detection."""
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    category: Optional[str] = None
    instruction: Optional[str] = None
    subtype: Optional[str] = None
    severity: Optional[str] = None
    requested_action: Optional[str] = None


class ReviewItem(BaseModel):
    """Item placed in human review queue requiring reviewer action."""
    review_id: str
    job_id: str
    video_id: str
    plan_id: Optional[str] = None
    execution_id: Optional[str] = None
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    source: str
    reason: str
    suggested_action: Optional[str] = None
    status: ReviewItemStatus = ReviewItemStatus.PENDING
    decision: Optional[ReviewActionType] = None
    review_note: Optional[str] = None
    instruction: Optional[str] = None
    original_preview_url: Optional[str] = None
    adapted_preview_url: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    resolved_at: Optional[datetime] = None
    details: Dict[str, Any] = Field(default_factory=dict)


class ReviewActionRequest(BaseModel):
    """Request to resolve a review item with an approval, rejection, or edit."""
    action: ReviewActionType
    note: Optional[str] = None
    instruction: Optional[str] = None


class CreateJobRequest(BaseModel):
    """Request to initiate a SafeCut pipeline coordination job."""
    video_id: Optional[str] = None
    source_url: Optional[str] = None
    audience_profile_id: str = "FAMILY"
    auto_execute_low_risk: Optional[bool] = None
    pause_before_generation: Optional[bool] = None
    visual_provider: Optional[str] = None
    visual_model: Optional[str] = None
    require_review_for_visual: Optional[bool] = None
    detection_config: Optional[DetectionConfig] = None
    country: Optional[str] = None
    release_type: Optional[str] = None
    audience: Optional[str] = None
    policy_id: Optional[str] = None  # Optional market policy to apply


class CreateJobResponse(BaseModel):
    """Immediate response after queuing a SafeCut job."""
    job_id: str
    status: JobStatus
    events_url: str


class RetryStageRequest(BaseModel):
    """Request to retry a failed or stalled pipeline stage, or re-run detection with deeper scan."""
    stage: Optional[PipelineStage] = None
    plan_id: Optional[str] = None
    detection_config: Optional[DetectionConfig] = None


class RegenerateAdaptationRequest(BaseModel):
    """Request to regenerate an adaptation plan with modified provider/model/prompt."""
    provider: Optional[str] = None
    model: Optional[str] = None
    instruction: Optional[str] = None
    duration_sec: Optional[int] = None
    trim_start_ms: Optional[int] = None
    trim_end_ms: Optional[int] = None
    selected_insert_duration_ms: Optional[int] = None
    keep_original_timing: Optional[bool] = None
    approve_and_activate: Optional[bool] = None
    restore_original: Optional[bool] = None


class JobSnapshot(BaseModel):
    """Full snapshot of job, video, timeline, and sub-artifact states for frontend hydration."""
    job: SafeCutJob
    video: Optional[Dict[str, Any]] = None
    stages: List[JobStageState] = Field(default_factory=list)
    timeline: List[TimelineItem] = Field(default_factory=list)
    detections: List[Dict[str, Any]] = Field(default_factory=list)
    plans: List[Dict[str, Any]] = Field(default_factory=list)
    executions: List[Dict[str, Any]] = Field(default_factory=list)
    review_items: List[ReviewItem] = Field(default_factory=list)
    final_render: Optional[Dict[str, Any]] = None
