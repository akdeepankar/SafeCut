from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict, field_validator
from app.models.enums import AdaptationFreedom


class NarrativeAnalysis(BaseModel):
    """Deep narrative understanding for an adaptation-required or human-review detection."""
    analysis_id: str = Field(..., description="Unique narrative analysis ID (e.g. nar_abc123).")
    video_id: str = Field(..., description="Internal SafeCut video ID.")
    scene_id: str = Field(..., description="ID of the scene containing the detection.")
    detection_id: str = Field(..., description="ID of the ContentDetection evaluated.")
    
    original_event: str = Field(..., description="Concise description of the original event or action.")
    narrative_purpose: str = Field(..., description="Why this scene/event happens and what it achieves in the story.")
    emotional_intent: str = Field(..., description="The emotional tone or takeaway intended for the audience.")
    
    character_relationship_state_before: List[str] = Field(
        default_factory=list,
        description="Relationship status between involved characters prior to this scene."
    )
    character_relationship_state_after: List[str] = Field(
        default_factory=list,
        description="Required relationship status between involved characters after this scene."
    )
    
    plot_information_preserved: List[str] = Field(
        default_factory=list,
        description="Key plot points or factual narrative developments that must remain true."
    )
    required_story_state_after_scene: List[str] = Field(
        default_factory=list,
        description="World/character state required for upcoming scenes to remain coherent."
    )
    
    continuity_requirements: List[str] = Field(
        default_factory=list,
        description="Visual, auditory, or location continuity requirements that must be respected."
    )
    dialogue_dependencies: List[str] = Field(
        default_factory=list,
        description="Dialogue lines or references that later scenes depend on."
    )
    next_scene_dependencies: List[str] = Field(
        default_factory=list,
        description="Specific dependencies that immediate or future scenes have on this event."
    )
    
    adaptation_freedom: AdaptationFreedom = Field(
        default=AdaptationFreedom.MEDIUM,
        description="Degree of flexibility available when adapting this content (low, medium, high)."
    )
    confidence: float = Field(
        default=0.9,
        ge=0.0,
        le=1.0,
        description="Agent confidence in this narrative breakdown."
    )
    cultural_sensitivity_context: Optional[str] = Field(
        default=None,
        description="Human-review context for religious/cultural/political scenes (never automated rewrites)."
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of analysis generation."
    )
    model_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Metadata on the Gemini model and agent run."
    )

    @field_validator("adaptation_freedom", mode="before")
    @classmethod
    def _normalize_freedom(cls, v: Any) -> Any:
        if isinstance(v, str):
            v_lower = v.strip().lower()
            if v_lower in ("low", "medium", "high"):
                return AdaptationFreedom(v_lower)
        return v

    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={
            "example": {
                "analysis_id": "nar_8f2b3c1d4e5f",
                "video_id": "vid_8c7b5c34149d",
                "scene_id": "scene_004",
                "detection_id": "det_9e1a2b3c4d5e",
                "original_event": "Maya and Alex reconcile after an argument and kiss.",
                "narrative_purpose": "Confirm that their conflict has ended and their relationship has been restored.",
                "emotional_intent": "relief and romantic reconciliation",
                "character_relationship_state_before": ["Maya and Alex are in conflict."],
                "character_relationship_state_after": ["Maya and Alex are reconciled."],
                "plot_information_preserved": [
                    "The argument is resolved.",
                    "Both characters choose to remain together."
                ],
                "required_story_state_after_scene": [
                    "The next scene must be able to treat Maya and Alex as reconciled."
                ],
                "continuity_requirements": [
                    "same characters",
                    "same location",
                    "same emotional tone",
                    "no contradiction with the next scene"
                ],
                "dialogue_dependencies": [],
                "next_scene_dependencies": [
                    "Scene 5 references them being together again."
                ],
                "adaptation_freedom": "medium",
                "confidence": 0.94,
            }
        }
    )


class AnalyzeNarrativeRequest(BaseModel):
    """Request payload for triggering narrative understanding on a video."""
    audience_profile_id: str = Field(
        default="FAMILY",
        description="Audience profile whose ADAPT/HUMAN_REVIEW detections will be analyzed."
    )


class AnalyzeNarrativeResponse(BaseModel):
    """Response payload upon completing narrative analysis."""
    video_id: str
    status: str = "narrative_analyzed"
    audience_profile_id: str
    detections_processed: int
    analyses_created: int


class NarrativeAnalysesListResponse(BaseModel):
    """Response payload for querying narrative analyses."""
    video_id: str
    count: int
    analyses: List[NarrativeAnalysis]
