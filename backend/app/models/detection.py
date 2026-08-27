from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict
from app.models.enums import ContentCategory, ContentSeverity, PolicyAction


class ContentDetection(BaseModel):
    """Precise detection of sensitive or policy-relevant video content."""
    detection_id: str = Field(..., description="Unique detection identifier (e.g. 'det_a1b2c3d4e5f6').")
    video_id: str = Field(..., description="Internal SafeCut video ID.")
    scene_id: str = Field(..., description="Identifier of the scene where detection occurred.")
    
    category: ContentCategory = Field(..., description="Top-level content moderation category.")
    subtype: Optional[str] = Field(None, description="Granular category subtype (e.g., 'profanity', 'abusive_language').")
    
    start_ms: int = Field(..., ge=0, description="Start millisecond timestamp of the precise detection window.")
    end_ms: int = Field(..., ge=0, description="End millisecond timestamp of the precise detection window.")
    
    severity: ContentSeverity = Field(..., description="Objective severity rating (low, medium, high).")
    policy_action: PolicyAction = Field(..., description="Mandated policy action for the selected audience profile.")
    
    description: str = Field(..., description="Clear, objective description of the detected content.")
    reason: str = Field(..., description="Explanation of why this policy action was selected under the audience profile.")
    
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score of the detection.")
    requires_action: bool = Field(default=True, description="True if policy_action != ALLOW.")
    
    audience_profile_id: str = Field(..., description="Audience profile used during this detection run.")
    agent: str = Field(default="ContentDetectionAgent", description="Agent responsible for the detection.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "detection_id": "det_7a18fbc923de",
                "video_id": "vid_d1682c65ad14",
                "scene_id": "scene_004",
                "category": "language",
                "subtype": "profanity",
                "start_ms": 12420,
                "end_ms": 12810,
                "severity": "high",
                "policy_action": "ADAPT",
                "description": "Strong profanity during an angry confrontation.",
                "reason": "The FAMILY audience profile requires adaptation of strong profanity.",
                "confidence": 0.99,
                "requires_action": True,
                "audience_profile_id": "FAMILY",
                "agent": "ContentDetectionAgent",
            }
        }
    )


class SceneContentAnalysis(BaseModel):
    """Aggregate detection and policy outcome for a single cinematic scene."""
    scene_id: str = Field(..., description="Identifier of the analyzed scene.")
    overall_action: PolicyAction = Field(..., description="Highest-priority action mandated across all detections in the scene.")
    detections: List[ContentDetection] = Field(default_factory=list, description="All individual detections inside the scene.")


class ContentAnalysisRun(BaseModel):
    """Execution run metadata for content detection on a video."""
    run_id: str = Field(..., description="Unique run identifier (e.g., 'run_e5f6a1b2c3d4').")
    video_id: str = Field(..., description="Internal SafeCut video ID.")
    audience_profile_id: str = Field(..., description="Audience profile evaluated.")
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    status: str = Field(default="completed", description="Run outcome status.")
    scenes_processed: int = Field(default=0, ge=0)
    detections_count: int = Field(default=0, ge=0)
    scenes_requiring_action: int = Field(default=0, ge=0)
    agent_model: str = Field(default="gemini-2.5-flash")


class DetectContentRequest(BaseModel):
    """Request payload for triggering ContentDetectionAgent."""
    audience_profile_id: str = Field(
        default="FAMILY",
        description="Target audience profile (e.g. 'FAMILY', 'KIDS', 'TEEN', 'AIRLINE', 'SCHOOL', or custom ID)."
    )


class DetectContentResponse(BaseModel):
    """Response returned upon completing content detection."""
    video_id: str
    audience_profile_id: str
    status: str = "content_analyzed"
    scene_count: int
    detections_count: int
    scenes_requiring_action: int


class DetectionsListResponse(BaseModel):
    """Response model for querying content detections with filtering."""
    video_id: str
    audience_profile_id: Optional[str] = None
    count: int
    detections: List[ContentDetection]


class DetectionSummaryResponse(BaseModel):
    """Summary statistics of detections across categories, subtypes, and actions."""
    video_id: str
    total: int
    by_category: Dict[str, int] = Field(default_factory=dict)
    by_subtype: Dict[str, int] = Field(default_factory=dict)
    by_action: Dict[str, int] = Field(default_factory=dict)
