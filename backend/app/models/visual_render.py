from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

from app.models.enums import VisualRenderStatus


class VisualFullRenderValidationResult(BaseModel):
    """Validation result for the completed full-length adapted visual video."""
    is_valid: bool = True
    video_stream_valid: bool = True
    audio_stream_valid: bool = True
    duration_valid: bool = True
    continuity_valid: bool = True
    black_frame_valid: bool = True
    timeline_drift_valid: bool = True
    overall_pass: bool = True
    original_duration_ms: Optional[int] = None
    final_duration_ms: Optional[int] = None
    duration_diff_ms: Optional[int] = None
    issues: List[str] = Field(default_factory=list)
    score: Optional[float] = None


class VisualAdaptationRender(BaseModel):
    """
    Metadata record for a full-length adapted visual render.
    Stored under Firestore: videos/{video_id}/visual_renders/{render_id}
    """
    render_id: str = Field(..., description="Unique render ID, e.g. vrender_xxx")
    visual_execution_id: str = Field(..., description="ID of the visual execution inserted")
    plan_id: str = Field(..., description="ID of the adaptation plan")
    video_id: str = Field(..., description="ID of the source video")
    status: VisualRenderStatus = VisualRenderStatus.PENDING
    output_path: Optional[str] = Field(None, description="Local absolute path to full rendered MP4")
    output_url: Optional[str] = Field(None, description="API URL endpoint to stream the full render MP4")
    replacement_start_ms: int = Field(..., description="Start timestamp of visual insertion in source timeline")
    replacement_end_ms: int = Field(..., description="End timestamp of visual insertion in source timeline")
    original_duration_ms: int = Field(..., description="Original full video duration in ms")
    final_duration_ms: Optional[int] = Field(None, description="Final rendered video duration in ms")
    video_adaptations_applied: int = Field(1, description="Number of visual adaptations combined")
    provider: Optional[str] = Field(None, description="Generation provider used for the replacement clip")
    model: Optional[str] = Field(None, description="Model name used for the replacement clip")
    generation_mode: Optional[str] = Field(None, description="Conditioning mode used")
    validation_result: Optional[VisualFullRenderValidationResult] = None
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VisualRenderResponse(BaseModel):
    """API response model for visual render requests."""
    render_id: str
    execution_id: str
    video_id: str
    status: VisualRenderStatus
    output_url: Optional[str] = None
    original_duration_ms: int
    final_duration_ms: Optional[int] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    generation_mode: Optional[str] = None
    validation_result: Optional[VisualFullRenderValidationResult] = None
