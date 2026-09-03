import json
import asyncio
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.core.exceptions import AdaptationPlanningError
from app.config.logging import get_logger

logger = get_logger(__name__)

ADAPTATION_PLANNER_SYSTEM_PROMPT = """You are SafeCut's Adaptation Planning Agent.

Your responsibility is to determine how sensitive content can be adapted for the selected audience while strictly preserving the movie's narrative meaning and emotional continuity.

ContentDetectionAgent tells you WHAT needs adaptation.
NarrativeUnderstandingAgent tells you WHAT MUST REMAIN TRUE.
You determine HOW the presentation can change.

Core Invariants:
- Never remove plot-critical information.
- Never contradict required story state after the scene.
- Preserve emotional intent, character relationships, dialogue meaning, and future-scene continuity.

--- DIALOGUE ADAPTATION PRINCIPLES (CRITICAL) ---
For dialogue adaptations (DIALOGUE_REPLACEMENT), NEVER plan a replacement word in isolation unless it produces a natural, grammatically correct, and emotionally faithful complete sentence.

Always reconstruct the surrounding dialogue and validate the full adapted phrase/sentence before choosing a plan.

Rewrite Scope Options:
1. TOKEN: Use when one isolated word can be naturally substituted without altering sentence structure.
   Example: "What the hell happened?" -> "What the heck happened?"
2. PHRASE: Use when replacing only the detected token creates unnatural, robotic, or clumsy dialogue.
   Example: "Fuck you." -> NOT "Heck you." -> "Get lost."
   Example: "This is fucking unbelievable." -> NOT "This is heck unbelievable." -> "This is completely unbelievable." / "This is seriously unbelievable."
   Example: "Shut the [profanity] up!" -> "Just shut up!" or "Shut the heck up!"
3. SENTENCE: Use only when the entire sentence must be rewritten to preserve emotional hostility/intent while removing vulgarity.

Validation Checklist for Dialogue Replacements:
1. Grammatical correctness: Does the adapted sentence parse naturally?
2. Semantic consistency: Does it convey the intended meaning?
3. Emotional consistency: If the original is a hostile angry command, the replacement MUST remain hostile and aggressive (NOT polite acquiescence like "Please stop talking").
4. Narrative consistency: Does it satisfy all plot and character requirements in NarrativeAnalysis?
5. Audience-profile compliance: Does it eliminate prohibited profanity/vulgarity?
6. Approximate spoken duration: Estimate duration for the entire spoken replacement phrase (~130-150 words/min).
7. Natural dialogue style: Does a real person talk like this in the scene's emotional context?

Timing Fit & Execution Intervals:
- The detection timestamp identifies the problematic content.
- The planned audio window (planned_audio_start_ms to planned_audio_end_ms) covers the actual spoken segment being replaced (for PHRASE or SENTENCE rewrites, this expands to cover the rewritten phrase).
- Calculate estimated_adapted_duration_ms based on the adapted spoken text.
- Assess timing_fit:
  - GOOD: Estimated duration is within ±25% of original spoken window.
  - ACCEPTABLE: Estimated duration is within ±50% of original spoken window.
  - POOR: Significant mismatch (>50%).

Supported Non-Dialogue Strategies:
1. VISUAL_REPLACEMENT: For visual content (e.g. passionate kiss -> warm embrace / holding hands / affectionate look).
   - Preserve characters, location, lighting, camera angle, and relationship milestone. Do not display or switch to any other camera angle; keep the shot framing and camera angle exactly as it is.
2. IMPLIED_ACTION: For graphic violence (e.g. attacker movement -> cut to reaction -> remove explicit impact -> retain aftermath showing victim injured).
   - Preserve physical and plot consequences (injuries, incapacitation).
3. TRIM: Minor trim of non-essential start/end frames if narrative is fully preserved.
4. AUDIO_MUTE: For isolated words when silence does not damage dialogue intelligibility.
5. AUDIO_BLEEP: For profanity where replacement would damage authenticity and profile permits bleeping.
6. CUTAWAY: Brief reaction cutaway while audio continues or shifts.
7. HUMAN_REVIEW: For cultural/religious sensitivity or when policy_action is HUMAN_REVIEW.
   - Do NOT generate autonomous replacement content. Specify what narrative requirements the human reviewer must preserve.

Return structured JSON output matching the required schema."""


class AdaptationPlanPayload(BaseModel):
    """Schema for structured Gemini adaptation planning output."""
    strategy: str = Field(
        ...,
        description="Adaptation strategy: DIALOGUE_REPLACEMENT, VISUAL_REPLACEMENT, IMPLIED_ACTION, TRIM, AUDIO_MUTE, AUDIO_BLEEP, CUTAWAY, HUMAN_REVIEW.",
    )
    dialogue_rewrite_scope: Optional[str] = Field(
        default=None,
        description="For DIALOGUE_REPLACEMENT: TOKEN, PHRASE, or SENTENCE.",
    )
    sentence_context_before: Optional[str] = Field(
        None, description="Preceding words in the reconstructed sentence."
    )
    original_target_text: Optional[str] = Field(
        None, description="The original sensitive target word(s) or phrase segment."
    )
    sentence_context_after: Optional[str] = Field(
        None, description="Succeeding words in the reconstructed sentence."
    )
    full_original_sentence: Optional[str] = Field(
        None, description="Full reconstructed original sentence."
    )
    replacement_target_text: Optional[str] = Field(
        None, description="The substituted word(s) or phrase replacement."
    )
    full_adapted_sentence: Optional[str] = Field(
        None, description="Complete validated adapted sentence."
    )
    replacement_content: Optional[str] = Field(
        None, description="Replacement dialogue string or direct text substitution."
    )
    replacement_description: Optional[str] = Field(
        None, description="Detailed visual or staging description of the replacement action."
    )
    original_spoken_text: Optional[str] = Field(
        None, description="Exact text corresponding to the planned execution audio window."
    )
    adapted_spoken_text: Optional[str] = Field(
        None, description="Exact text to be spoken in the adapted audio window."
    )
    planned_audio_start_ms: Optional[int] = Field(
        None, description="Planned audio replacement window start ms."
    )
    planned_audio_end_ms: Optional[int] = Field(
        None, description="Planned audio replacement window end ms."
    )
    original_spoken_duration_ms: Optional[int] = Field(
        None, description="Original spoken audio window duration in ms."
    )
    estimated_adapted_duration_ms: Optional[int] = Field(
        None, description="Estimated duration in ms to speak adapted text."
    )
    preserved_narrative_elements: List[str] = Field(
        default_factory=list,
        description="Explicit narrative and emotional requirements preserved by this adaptation.",
    )
    emotional_preservation: Optional[str] = Field(
        default="high",
        description="Assessment of emotional intent preservation (e.g. high, medium).",
    )
    reason: Optional[str] = Field(
        None,
        description="Rationale for the chosen adaptation scope and replacement wording.",
    )
    estimated_replacement_duration_ms: Optional[int] = Field(
        None, description="Estimated duration in milliseconds to speak replacement dialogue."
    )
    timing_fit: Optional[str] = Field(
        None, description="Assessment of dialogue timing fit: GOOD, ACCEPTABLE, POOR."
    )
    visual_continuity_requirements: List[str] = Field(
        default_factory=list,
        description="Visual constraints (characters, clothing, location, lighting, camera angle) to preserve.",
    )
    audio_requirements: List[str] = Field(
        default_factory=list,
        description="Audio constraints (speaker emotion, vocal pitch/intensity, background ambience).",
    )
    generation_requirements: List[str] = Field(
        default_factory=list,
        description="Prompt directives for future AI video/audio generation models.",
    )
    adaptation_risk: str = Field(
        default="LOW",
        description="Narrative risk assessment: LOW, MEDIUM, HIGH.",
    )
    confidence: float = Field(
        default=0.95,
        ge=0.0,
        le=1.0,
        description="Confidence score in the adaptation plan quality.",
    )
    requires_human_review: bool = Field(
        default=False,
        description="Whether editorial human review is required before execution.",
    )


class GeminiAdaptationPlannerService:
    """
    Adaptation planning service powered by Google Cloud Vertex AI and Gemini.
    Authenticates exclusively via Application Default Credentials (ADC).
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self.project_id = project_id or settings.GOOGLE_CLOUD_PROJECT
        self.location = location or settings.GOOGLE_CLOUD_LOCATION
        self.model_name = model_name or settings.GEMINI_MODEL
        self._client = None

    def _get_genai_client(self):
        """Initializes Google GenAI Client targeting Vertex AI with ADC."""
        if self._client is None:
            from google import genai
            logger.info(
                f"[GeminiAdaptationPlannerService] Initializing Vertex AI GenAI client "
                f"(project={self.project_id}, location={self.location}, model={self.model_name})"
            )
            self._client = genai.Client(
                vertexai=True,
                project=self.project_id,
                location=self.location,
            )
        return self._client

    def _build_prompt(
        self,
        video_id: str,
        scene_id: str,
        detection_category: str,
        detection_subtype: str,
        detection_description: str,
        detection_interval: Dict[str, int],
        policy_action: str,
        audience_profile_name: str,
        audience_profile_id: str,
        original_event: str,
        narrative_purpose: str,
        emotional_intent: str,
        relationship_before: List[str],
        relationship_after: List[str],
        plot_preserved: List[str],
        required_story_state: List[str],
        continuity_requirements: List[str],
        dialogue_dependencies: List[str],
        next_scene_dependencies: List[str],
        adaptation_freedom: str,
        scene_summary: str,
        visual_description: str,
        transcript_text: str,
        character_names: List[str],
        word_timestamps: Optional[List[Dict[str, Any]]] = None,
        dialogue_context: Optional[Dict[str, Any]] = None,
        previous_scenes_context: Optional[List[Dict[str, Any]]] = None,
        next_scenes_context: Optional[List[Dict[str, Any]]] = None,
        character_history_context: Optional[List[Dict[str, Any]]] = None,
        cultural_sensitivity_context: Optional[str] = None,
    ) -> str:
        prompt_lines = [
            "Please create a precise AdaptationPlan for the following sensitive content detection and narrative requirements:",
            "",
            f"Video ID: {video_id}",
            f"Scene ID: {scene_id}",
            f"Audience Profile: {audience_profile_name} ({audience_profile_id})",
            "",
            "--- DETECTED CONTENT ---",
            f"Category: {detection_category}",
            f"Subtype: {detection_subtype}",
            f"Description: {detection_description}",
            f"Policy Action: {policy_action}",
            f"Interval: {detection_interval.get('start_ms', 0)}ms to {detection_interval.get('end_ms', 0)}ms (duration: {detection_interval.get('duration_ms', 0)}ms)",
            f"Original Spoken / Visual Content: \"{transcript_text or detection_description}\"",
        ]

        if dialogue_context:
            prompt_lines.extend([
                "",
                "--- RECONSTRUCTED DIALOGUE SENTENCE CONTEXT ---",
                f"Sentence Preceding Words: \"{dialogue_context.get('before_text', '')}\"",
                f"Target Sensitive Word(s): \"{dialogue_context.get('target_text', '')}\"",
                f"Sentence Succeeding Words: \"{dialogue_context.get('after_text', '')}\"",
                f"Full Original Sentence: \"{dialogue_context.get('full_original_sentence', '')}\"",
                f"Speaker: {dialogue_context.get('speaker', 'Unknown')}",
                "",
                "CRITICAL VALIDATION FOR DIALOGUE REPLACEMENT:",
                "1. Reason about the COMPLETE sentence. Never generate an isolated replacement word that produces unnatural, ungrammatical, or silly phrasing (e.g. 'Fuck you' -> NOT 'Heck you' -> 'Get lost').",
                "2. Choose rewrite scope: TOKEN (if isolated word swap works naturally), PHRASE (if substituting the full clause/phrase is required), or SENTENCE (if whole sentence rewrite is best).",
                "3. Preserve the scene's emotional intensity/hostility (e.g. angry demands must remain angry commands, not polite requests).",
            ])

        if word_timestamps:
            prompt_lines.append(f"Word Timestamps in Segment: {json.dumps(word_timestamps)}")

        prompt_lines.extend([
            "",
            "--- NARRATIVE INVARIANCE REQUIREMENTS (from NarrativeUnderstandingAgent) ---",
            f"Original Event: {original_event}",
            f"Narrative Purpose: {narrative_purpose}",
            f"Emotional Intent: {emotional_intent}",
            f"Relationship State Before: {json.dumps(relationship_before)}",
            f"Relationship State After: {json.dumps(relationship_after)}",
            f"Plot Information Preserved: {json.dumps(plot_preserved)}",
            f"Required Story State After Scene: {json.dumps(required_story_state)}",
            f"Continuity Requirements: {json.dumps(continuity_requirements)}",
            f"Dialogue Dependencies: {json.dumps(dialogue_dependencies)}",
            f"Next Scene Dependencies: {json.dumps(next_scene_dependencies)}",
            f"Adaptation Freedom: {adaptation_freedom}",
        ])

        if cultural_sensitivity_context:
            prompt_lines.append(f"Cultural Sensitivity Context: {cultural_sensitivity_context}")

        prompt_lines.extend([
            "",
            "--- CURRENT SCENE DETAILS ---",
            f"Summary: {scene_summary}",
            f"Visuals: {visual_description}",
            f"Characters: {', '.join(character_names)}",
            f"Full Scene Transcript: \"{transcript_text}\"",
        ])

        if previous_scenes_context:
            prompt_lines.append("")
            prompt_lines.append("--- PRECEDING SCENES CONTEXT ---")
            for prev in previous_scenes_context:
                prompt_lines.append(
                    f"- Scene {prev.get('scene_id')}: {prev.get('summary')} (tone: {prev.get('emotional_tone')})"
                )

        if next_scenes_context:
            prompt_lines.append("")
            prompt_lines.append("--- SUCCEEDING SCENES CONTEXT ---")
            for nxt in next_scenes_context:
                prompt_lines.append(
                    f"- Scene {nxt.get('scene_id')}: {nxt.get('summary')} (purpose: {nxt.get('narrative_purpose')})"
                )

        if character_history_context:
            prompt_lines.append("")
            prompt_lines.append("--- CHARACTER RECENT HISTORY ---")
            for ch in character_history_context[:3]:
                prompt_lines.append(f"- {ch.get('scene_id')}: {ch.get('summary')}")

        prompt_lines.extend([
            "",
            "Determine the optimal adaptation strategy, concrete replacement content/description, timing fit, visual continuity, and generation requirements.",
            "If policy_action is HUMAN_REVIEW or category is cultural_sensitivity, set strategy='HUMAN_REVIEW', requires_human_review=true, and describe guidelines for human reviewer.",
        ])

        return "\n".join(prompt_lines)

    def _sync_generate(self, prompt: str) -> AdaptationPlanPayload:
        from google.genai import types

        client = self._get_genai_client()
        logger.info(f"[GeminiAdaptationPlannerService] Invoking model={self.model_name}")

        config = types.GenerateContentConfig(
            system_instruction=ADAPTATION_PLANNER_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=AdaptationPlanPayload,
            temperature=0.2,
        )

        response = client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=config,
        )

        if not response.text:
            raise AdaptationPlanningError("Empty response from Gemini Vertex AI")

        try:
            data = json.loads(response.text)
            return AdaptationPlanPayload(**data)
        except Exception as e:
            logger.error(f"[GeminiAdaptationPlannerService] Failed to parse output: {e}. Raw: {response.text}")
            raise AdaptationPlanningError(
                f"Failed to parse Gemini adaptation plan output: {e}",
                details={"raw_text": response.text},
            ) from e

    async def plan_adaptation(
        self,
        video_id: str,
        scene_id: str,
        detection_category: str,
        detection_subtype: str,
        detection_description: str,
        detection_interval: Dict[str, int],
        policy_action: str,
        audience_profile_name: str,
        audience_profile_id: str,
        original_event: str,
        narrative_purpose: str,
        emotional_intent: str,
        relationship_before: List[str],
        relationship_after: List[str],
        plot_preserved: List[str],
        required_story_state: List[str],
        continuity_requirements: List[str],
        dialogue_dependencies: List[str],
        next_scene_dependencies: List[str],
        adaptation_freedom: str,
        scene_summary: str,
        visual_description: str,
        transcript_text: str,
        character_names: List[str],
        word_timestamps: Optional[List[Dict[str, Any]]] = None,
        dialogue_context: Optional[Dict[str, Any]] = None,
        previous_scenes_context: Optional[List[Dict[str, Any]]] = None,
        next_scenes_context: Optional[List[Dict[str, Any]]] = None,
        character_history_context: Optional[List[Dict[str, Any]]] = None,
        cultural_sensitivity_context: Optional[str] = None,
    ) -> AdaptationPlanPayload:
        """Executes adaptation planning reasoning asynchronously via Vertex AI Gemini."""
        prompt = self._build_prompt(
            video_id=video_id,
            scene_id=scene_id,
            detection_category=detection_category,
            detection_subtype=detection_subtype,
            detection_description=detection_description,
            detection_interval=detection_interval,
            policy_action=policy_action,
            audience_profile_name=audience_profile_name,
            audience_profile_id=audience_profile_id,
            original_event=original_event,
            narrative_purpose=narrative_purpose,
            emotional_intent=emotional_intent,
            relationship_before=relationship_before,
            relationship_after=relationship_after,
            plot_preserved=plot_preserved,
            required_story_state=required_story_state,
            continuity_requirements=continuity_requirements,
            dialogue_dependencies=dialogue_dependencies,
            next_scene_dependencies=next_scene_dependencies,
            adaptation_freedom=adaptation_freedom,
            scene_summary=scene_summary,
            visual_description=visual_description,
            transcript_text=transcript_text,
            character_names=character_names,
            word_timestamps=word_timestamps,
            dialogue_context=dialogue_context,
            previous_scenes_context=previous_scenes_context,
            next_scenes_context=next_scenes_context,
            character_history_context=character_history_context,
            cultural_sensitivity_context=cultural_sensitivity_context,
        )

        return await asyncio.to_thread(self._sync_generate, prompt)
