from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.enums import AdaptationStrategy, AdaptationRenderStatus


class RenderValidationResult(BaseModel):
    """Multi-dimensional validation report for a full-length adapted render."""
    is_valid: bool = Field(default=True, description="Whether all validation checks passed.")
    source_duration_ms: int = Field(default=0, description="Original source video duration in ms.")
    final_duration_ms: int = Field(default=0, description="Muxed output video duration in ms.")
    duration_diff_ms: int = Field(default=0, description="Absolute difference between source and output duration in ms.")
    video_stream_preserved: bool = Field(default=True, description="Whether original video visual streams/geometry are preserved.")
    audio_stream_present: bool = Field(default=True, description="Whether valid AAC audio stream exists in output.")
    width: int = Field(default=0, description="Video width in pixels.")
    height: int = Field(default=0, description="Video height in pixels.")
    fps: float = Field(default=0.0, description="Video frame rate in frames/sec.")
    audio_channels: int = Field(default=0, description="Audio channel count.")
    audio_sample_rate: int = Field(default=0, description="Audio sample rate in Hz.")
    replacement_interval_active: bool = Field(default=True, description="Whether non-silent audio is confirmed during replacement interval.")
    surrounding_audio_preserved: bool = Field(default=True, description="Whether non-silent audio is present outside replacement interval.")
    issues: List[str] = Field(default_factory=list, description="List of detected anomalies or warnings.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Raw probing and measurement diagnostics.")


class AdaptationRender(BaseModel):
    """Operational entity representing a full-length adapted video render."""
    render_id: str = Field(..., description="Unique ID of the render, e.g. render_123456789abc")
    execution_id: str = Field(..., description="ID of the source AdaptationExecution.")
    plan_id: str = Field(..., description="ID of the parent AdaptationPlan.")
    video_id: str = Field(..., description="ID of the video.")
    strategy: AdaptationStrategy = Field(..., description="Strategy executed, e.g. DIALOGUE_REPLACEMENT.")
    status: AdaptationRenderStatus = Field(default=AdaptationRenderStatus.PENDING, description="Lifecycle status of render.")
    
    output_path: Optional[str] = Field(None, description="Local filesystem path to rendered full MP4.")
    output_url: Optional[str] = Field(None, description="Endpoint path to stream the rendered MP4.")
    
    original_duration_ms: int = Field(..., description="Duration of original source video in ms.")
    final_duration_ms: Optional[int] = Field(None, description="Actual duration of final rendered video in ms.")
    
    video_stream_preserved: bool = Field(default=True, description="Whether source video stream was copied/preserved without alteration.")
    adaptations_applied: int = Field(default=1, description="Number of adaptation intervals applied in this render.")
    
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    
    validation_result: Optional[RenderValidationResult] = Field(None, description="Validation result from FullRenderValidator.")
    error_message: Optional[str] = Field(None, description="Error message if rendering failed.")


class RenderResponse(BaseModel):
    """Structured response payload returned after initiating or completing a render."""
    execution_id: str
    render_id: str
    video_id: str
    status: AdaptationRenderStatus
    output_url: Optional[str] = None
    original_duration_ms: int
    final_duration_ms: Optional[int] = None
    adaptations_applied: int = 1
