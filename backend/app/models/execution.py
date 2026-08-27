from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.enums import (
    AdaptationStrategy,
    ExecutionStatus,
    TimingFit,
    VoiceMatchQuality,
    VoiceMatchConfidence,
)


class ValidationResult(BaseModel):
    """Result of multi-pillar adaptation quality validation."""
    text_pass: bool = Field(default=True, description="Whether banned/profane content is removed and text matches plan.")
    narrative_pass: bool = Field(default=True, description="Whether emotional and narrative requirements are preserved.")
    timing_pass: bool = Field(default=True, description="Whether replacement duration and timeline fit are acceptable.")
    audio_pass: bool = Field(default=True, description="Whether audio file is valid, uncorrupted, with no severe clipping or gaps.")
    overall_pass: bool = Field(default=True, description="Whether all validation pillars passed.")
    voice_match_quality: VoiceMatchQuality = Field(default=VoiceMatchQuality.UNAVAILABLE, description="Quality signal for speaker reference voice matching: GOOD, ACCEPTABLE, POOR, UNAVAILABLE.")
    voice_match_confidence: VoiceMatchConfidence = Field(default=VoiceMatchConfidence.NONE, description="Confidence in speaker identity resolution: HIGH, MEDIUM, LOW, NONE.")
    issues: List[str] = Field(default_factory=list, description="List of detected validation issues or warnings.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Detailed diagnostic metrics from validation.")


class ExecutionAttemptRecord(BaseModel):
    """Historical record of an individual execution attempt for debugging and observability."""
    attempt_number: int
    provider: str
    speaking_rate: float = 1.0
    generated_duration_ms: Optional[int] = None
    timing_fit: Optional[TimingFit] = None
    validation: Optional[ValidationResult] = None
    audio_path: Optional[str] = None
    failure_reason: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AdaptationExecution(BaseModel):
    """Operational entity representing the execution of an adaptation plan."""
    execution_id: str = Field(..., description="Unique ID of the execution, e.g. exec_123456789abc")
    plan_id: str = Field(..., description="ID of the parent AdaptationPlan.")
    video_id: str = Field(..., description="ID of the video.")
    scene_id: str = Field(..., description="ID of the scene containing the adaptation.")
    strategy: AdaptationStrategy = Field(..., description="Strategy executed, e.g. DIALOGUE_REPLACEMENT.")
    status: ExecutionStatus = Field(default=ExecutionStatus.PENDING, description="Current execution lifecycle status.")
    
    planned_start_ms: int = Field(..., description="Planned audio start timestamp in ms.")
    planned_end_ms: int = Field(..., description="Planned audio end timestamp in ms.")
    target_duration_ms: int = Field(..., description="Target replacement duration in ms.")
    
    original_spoken_text: Optional[str] = Field(None, description="Original spoken phrase or sentence.")
    replacement_spoken_text: Optional[str] = Field(None, description="Adapted replacement spoken segment.")
    full_adapted_sentence: Optional[str] = Field(None, description="Complete reconstructed adapted sentence.")
    
    generated_duration_ms: Optional[int] = Field(None, description="Actual generated speech duration in ms.")
    timing_fit: Optional[TimingFit] = Field(None, description="Timing classification: GOOD, ACCEPTABLE, POOR.")
    
    generated_audio_path: Optional[str] = Field(None, description="Local or object path to raw generated speech audio.")
    blended_audio_path: Optional[str] = Field(None, description="Path to audio track with replacement blended in.")
    preview_path: Optional[str] = Field(None, description="Path to generated preview video clip.")
    preview_url: Optional[str] = Field(None, description="Endpoint/URL for retrieving the preview video.")
    
    validation_result: Optional[ValidationResult] = Field(None, description="Validation report across text, narrative, timing, and audio.")
    
    attempt_count: int = Field(default=1, description="Number of speech generation and timing attempts made.")
    future_visual_requirement: bool = Field(default=True, description="Indicates whether visual/lip-sync adjustment remains for future milestones.")
    
    provider_metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata from the speech generation and timing services.")
    history_attempts: List[ExecutionAttemptRecord] = Field(default_factory=list, description="Historical record of all generation attempts.")
    
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_message: Optional[str] = Field(None, description="Error message if execution failed.")


class ExecuteAdaptationRequest(BaseModel):
    """Request payload for executing an adaptation plan."""
    force: bool = Field(default=False, description="Whether to force a new execution even if a COMPLETED one exists.")
    voice_name: Optional[str] = Field(None, description="Optional preferred voice or speaker profile.")


class ExecuteAdaptationResponse(BaseModel):
    """Response payload after initiating or completing an adaptation execution."""
    plan_id: str
    execution_id: str
    video_id: str
    status: ExecutionStatus
    strategy: AdaptationStrategy
    replacement_spoken_text: Optional[str] = None
    planned_start_ms: int
    planned_end_ms: int
    target_duration_ms: int
    generated_duration_ms: Optional[int] = None
    timing_fit: Optional[TimingFit] = None
    preview_url: Optional[str] = None
    validation: Optional[ValidationResult] = None
    attempt_count: int = 1
    future_visual_requirement: bool = True
