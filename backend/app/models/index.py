from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict
from app.models.scene import Scene


class IndexVideoResponse(BaseModel):
    """Response returned upon indexing a video into ClickHouse Cloud memory."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    status: str = Field(default="indexed", description="Indexing outcome status.")
    transcript_segments_indexed: int = Field(default=0, ge=0, description="Number of transcript segments indexed in ClickHouse.")
    scenes_indexed: int = Field(default=0, ge=0, description="Number of structured scenes indexed in ClickHouse.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "video_id": "vid_d1682c65ad14",
                "status": "indexed",
                "transcript_segments_indexed": 42,
                "scenes_indexed": 5,
            }
        }
    )


class SceneContextResponse(BaseModel):
    """Surrounding scene context model returned for agent narrative reasoning."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    current_scene: Optional[Scene] = Field(None, description="The focal scene requested.")
    previous_scenes: List[Scene] = Field(default_factory=list, description="Preceding scenes in chronological order.")
    next_scenes: List[Scene] = Field(default_factory=list, description="Succeeding scenes in chronological order.")


class SceneSearchResultsResponse(BaseModel):
    """Response returned for full text or semantic search across video scenes."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    query: str = Field(..., description="Search query executed.")
    count: int = Field(..., ge=0, description="Total matching scenes found.")
    scenes: List[Scene] = Field(default_factory=list, description="Matching structured scenes.")


class CharacterScenesResponse(BaseModel):
    """Response returned when querying scenes featuring a character."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    character_name: str = Field(..., description="Name or identifier of the character.")
    count: int = Field(..., ge=0, description="Number of scenes featuring this character.")
    scenes: List[Scene] = Field(default_factory=list, description="Structured scenes featuring this character.")


class TimelineRangeScenesResponse(BaseModel):
    """Response returned when querying scenes within a millisecond timestamp range."""
    video_id: str = Field(..., description="SafeCut internal video identifier.")
    start_ms: int = Field(..., ge=0, description="Start millisecond boundary.")
    end_ms: int = Field(..., ge=0, description="End millisecond boundary.")
    count: int = Field(..., ge=0, description="Number of scenes in the requested range.")
    scenes: List[Scene] = Field(default_factory=list, description="Structured scenes overlapping the range.")
