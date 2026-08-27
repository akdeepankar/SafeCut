from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class Character(BaseModel):
    """Character detected in a scene."""
    name: str = Field(..., description="Character identifier (e.g. unknown_male_1, unknown_female_1, or named person).")
    description: str = Field(default="", description="Visual / demographic description of the character.")


class CandidateSceneBoundary(BaseModel):
    """Visual shot / candidate scene boundary in milliseconds."""
    start_ms: int = Field(..., ge=0, description="Start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="End timestamp in milliseconds.")


class Scene(BaseModel):
    """
    Structured cinematic scene representation produced by SceneUnderstandingAgent.
    Captures both visual and verbal narrative components.
    """
    scene_id: str = Field(..., description="Unique sequential scene identifier (e.g. scene_001).")
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    start_ms: int = Field(..., ge=0, description="Scene start timestamp in milliseconds.")
    end_ms: int = Field(..., ge=0, description="Scene end timestamp in milliseconds.")

    summary: str = Field(..., description="Concise summary of the scene.")
    characters: List[Character] = Field(default_factory=list, description="Characters visible or present in the scene.")
    location: str = Field(default="unknown", description="Setting or environmental location of the scene.")
    actions: List[str] = Field(default_factory=list, description="List of primary visible actions occurring.")
    dialogue_segment_ids: List[str] = Field(
        default_factory=list,
        description="IDs of transcript segments aligned to this scene."
    )
    transcript: str = Field(default="", description="Coherent combined transcript of dialogue spoken in this scene.")
    emotional_tone: str = Field(default="neutral", description="Emotional tone or atmosphere.")
    narrative_purpose: str = Field(default="", description="Narrative purpose or intent of this scene in the video.")
    visual_description: str = Field(default="", description="Detailed description of the visual framing and shot.")
    important_objects: List[str] = Field(default_factory=list, description="Significant props, tools, or items.")
    continues_previous_scene: bool = Field(
        default=False,
        description="Whether this shot logically continues the previous scene."
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score of the scene analysis.")

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    raw_metadata: Dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "scene_id": "scene_001",
                "video_id": "vid_8c7b5c34149d",
                "start_ms": 0,
                "end_ms": 8200,
                "summary": "A man delivers a motivational speech directly to camera.",
                "characters": [
                    {
                        "name": "unknown_male_1",
                        "description": "Adult male speaker"
                    }
                ],
                "location": "indoor stage or presentation environment",
                "actions": ["speaking to audience"],
                "dialogue_segment_ids": ["seg_001", "seg_002"],
                "transcript": "I don't know what that dream is that you have...",
                "emotional_tone": "motivational",
                "narrative_purpose": "Encourage the audience to continue pursuing their goals.",
                "visual_description": "Adult male speaker addressing an audience.",
                "important_objects": [],
                "continues_previous_scene": False,
                "confidence": 0.92,
            }
        }
    )


class AnalyzeScenesResponse(BaseModel):
    """Response returned upon completion of scene analysis."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    status: str = Field(default="scenes_analyzed", description="Status of scene analysis.")
    scene_count: int = Field(..., ge=0, description="Total number of structured scenes produced.")


class ScenesListResponse(BaseModel):
    """Response returned when fetching structured scenes for a video."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    scene_count: int = Field(..., ge=0, description="Total number of scenes.")
    scenes: List[Scene] = Field(default_factory=list, description="List of structured scenes.")


# Backwards compatibility / alias stubs
SceneBoundary = CandidateSceneBoundary
VisualDetection = Character
SceneAnalysis = Scene
