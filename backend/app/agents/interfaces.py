from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from app.models.adaptation import AdaptationPlan, EditDecision
from app.models.enums import TargetRating


class AgentContext(BaseModel):
    """Contextual runtime information supplied to Google ADK / Gemini agents."""
    video_id: str
    target_rating: Optional[TargetRating] = None
    user_guidelines: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AgentExecutionResult(BaseModel):
    """Structured response from agent planning and tool execution."""
    agent_name: str
    success: bool
    summary: str = Field(default="")
    plan: Optional[AdaptationPlan] = None
    data: Optional[Dict[str, Any]] = None
    logs: List[str] = Field(default_factory=list)
    error: Optional[str] = None
    execution_time_ms: Optional[float] = None


class IAdaptationAgent(ABC):
    """
    Interface for Google ADK / Gemini-powered video adaptation agent.
    Synthesizes visual scenes, audio transcript, and cultural nuances to produce
    narrative-preserving cuts and filters.
    """

    @abstractmethod
    async def create_adaptation_plan(self, context: AgentContext) -> AdaptationPlan:
        """Generates an end-to-end adaptation plan matching the target audience rating."""
        pass


class ISceneAgent(ABC):
    """Agent specialized in visual understanding and scene boundary evaluation."""

    @abstractmethod
    async def review_scene(self, scene_id: str, context: AgentContext) -> List[EditDecision]:
        """Reviews visual frames and flags inappropriate imagery."""
        pass


class IAudioAgent(ABC):
    """Agent specialized in speech, lyrical, and sound effect safety analysis."""

    @abstractmethod
    async def review_transcript(self, video_id: str, context: AgentContext) -> List[EditDecision]:
        """Reviews transcript timestamps and flags profanity or sensitive dialogue."""
        pass
