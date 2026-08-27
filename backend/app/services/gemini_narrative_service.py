import json
import asyncio
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.core.exceptions import NarrativeAnalysisError
from app.config.logging import get_logger

logger = get_logger(__name__)

NARRATIVE_SYSTEM_PROMPT = """You are SafeCut's Narrative Understanding Agent.

Your responsibility is to determine what story meaning must survive if a flagged piece of content is adapted.

Do not decide whether content is appropriate.
Do not generate replacement content.
Do not remove story events.
Use surrounding movie context when necessary.

Focus on:
- plot consequence
- emotional meaning
- relationship changes
- dialogue dependencies
- continuity with future scenes

Identify what is essential versus what is merely presentation.

For cultural/religious/political content flagged for HUMAN_REVIEW:
- Explain what the scene means, what plot information it carries, and what would break if removed.
- Never recommend automated removal or rewriting. Provide human-review context only.

Adaptation freedom guidelines:
- LOW: The exact action/dialogue is strongly required by later scenes (e.g. fatal character injury or key clue).
- MEDIUM: The presentation may change, but the narrative event must remain (e.g. kiss confirming reconciliation).
- HIGH: The scene or wording can be changed substantially without affecting the story (e.g. gratuitous swear word or background detail).

Return structured JSON output matching the required schema."""


class NarrativeAnalysisPayload(BaseModel):
    """Schema for structured Gemini narrative analysis output."""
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
    adaptation_freedom: str = Field(
        default="medium",
        description="Degree of flexibility available when adapting this content (low, medium, high)."
    )
    confidence: float = Field(
        default=0.92,
        ge=0.0,
        le=1.0,
        description="Confidence score in this narrative assessment."
    )
    cultural_sensitivity_context: Optional[str] = Field(
        default=None,
        description="Human-review context if cultural/religious sensitivity."
    )


class GeminiNarrativeService:
    """
    Narrative understanding service powered by Google Cloud Vertex AI and Gemini.
    Authenticates exclusively via Application Default Credentials (ADC).
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self.project_id = project_id or settings.vertex_project
        self.location = location or settings.vertex_location
        self.model_name = model_name or settings.GEMINI_MODEL
        self._client = None

    def _get_vertex_client(self):
        """Initializes google-genai Vertex AI Client using ADC."""
        if self._client is None:
            try:
                from google import genai

                self._client = genai.Client(
                    vertexai=True,
                    project=self.project_id,
                    location=self.location,
                )
                logger.info(
                    f"Initialized Vertex AI Narrative Service "
                    f"(project={self.project_id}, location={self.location}, model={self.model_name})"
                )
            except Exception as e:
                logger.error(f"Failed to initialize Vertex AI client for narrative analysis: {e}")
                raise NarrativeAnalysisError(
                    message=f"Vertex AI client initialization failed: {str(e)}",
                    details={"project": self.project_id, "location": self.location},
                ) from e
        return self._client

    def _analyze_narrative_sync(
        self,
        video_id: str,
        scene_id: str,
        detection_category: str,
        detection_subtype: Optional[str],
        detection_description: str,
        policy_action: str,
        scene_summary: str,
        visual_description: str,
        transcript_text: str,
        emotional_tone: str,
        character_names: List[str],
        previous_scenes_context: Optional[str] = None,
        next_scenes_context: Optional[str] = None,
        character_history_context: Optional[str] = None,
    ) -> NarrativeAnalysisPayload:
        """Calls Gemini via Vertex AI SDK for structured narrative understanding."""
        from google.genai import types

        client = self._get_vertex_client()

        prompt = (
            f"Video ID: {video_id}\n"
            f"Scene ID: {scene_id}\n"
            f"Characters Present: {', '.join(character_names) if character_names else 'None'}\n"
            f"Emotional Tone: {emotional_tone}\n\n"
            f"FLAGGED DETECTION DETAILS:\n"
            f"- Category: {detection_category}\n"
            f"- Subtype: {detection_subtype or 'general'}\n"
            f"- Policy Action Required: {policy_action}\n"
            f"- Detection Description: {detection_description}\n\n"
            f"CURRENT SCENE DETAILS:\n"
            f"- Scene Summary: {scene_summary}\n"
            f"- Visual Framing: {visual_description}\n"
            f'- Spoken Dialogue: "{transcript_text if transcript_text else "[No dialogue in this scene]"}"\n\n'
        )

        if previous_scenes_context:
            prompt += f"PREVIOUS SCENES CONTEXT:\n{previous_scenes_context}\n\n"
        if next_scenes_context:
            prompt += f"UPCOMING / NEXT SCENES CONTEXT:\n{next_scenes_context}\n\n"
        if character_history_context:
            prompt += f"CHARACTER RELATIONSHIP HISTORY:\n{character_history_context}\n\n"

        prompt += (
            "Analyze what story information, emotional meaning, relationship change, or plot event "
            "must remain true after this scene. Determine the exact narrative purpose, required story state, "
            "continuity requirements, and adaptation freedom."
        )

        try:
            response = client.models.generate_content(
                model=self.model_name,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    system_instruction=NARRATIVE_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=NarrativeAnalysisPayload,
                    temperature=0.1,
                ),
            )

            response_text = response.text.strip()
            parsed_data = json.loads(response_text)
            return NarrativeAnalysisPayload.model_validate(parsed_data)

        except Exception as e:
            logger.error(f"Gemini narrative analysis failed for scene {scene_id}: {e}")
            raise NarrativeAnalysisError(
                message=f"Gemini narrative analysis failed for scene {scene_id}: {str(e)}",
                details={"video_id": video_id, "scene_id": scene_id, "error": str(e)},
            ) from e

    async def analyze_narrative(
        self,
        video_id: str,
        scene_id: str,
        detection_category: str,
        detection_subtype: Optional[str],
        detection_description: str,
        policy_action: str,
        scene_summary: str,
        visual_description: str,
        transcript_text: str,
        emotional_tone: str,
        character_names: List[str],
        previous_scenes_context: Optional[str] = None,
        next_scenes_context: Optional[str] = None,
        character_history_context: Optional[str] = None,
    ) -> NarrativeAnalysisPayload:
        """Asynchronously executes Gemini narrative analysis."""
        return await asyncio.to_thread(
            self._analyze_narrative_sync,
            video_id,
            scene_id,
            detection_category,
            detection_subtype,
            detection_description,
            policy_action,
            scene_summary,
            visual_description,
            transcript_text,
            emotional_tone,
            character_names,
            previous_scenes_context,
            next_scenes_context,
            character_history_context,
        )
