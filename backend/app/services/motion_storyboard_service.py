import os
import json
import asyncio
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from app.config.settings import settings
from app.models.visual_spec import VisualGenerationSpec
from app.models.motion_storyboard import MotionStoryboard, MotionStoryboardState
from app.config.logging import get_logger

logger = get_logger(__name__)

MOTION_STORYBOARD_PROMPT = """You are a cinematic Motion Storyboard Director for AI video adaptation.
Your goal is to break down an adapted action sequence into 3 to 5 distinct physical motion states.

Original Action: {original_action}
Replacement Action: {replacement_action}
Narrative Intent: {narrative_intent}
Characters: {characters}
Prohibited Elements: {prohibited_content}
Duration: {duration_ms}ms

Requirements:
1. Break the action into 3 to 5 discrete, sequential motion states from relative_time 0.0 to 1.0.
2. The primary goal is physical action transformation (e.g. transitioning from near-approach into a hug/embrace), NOT camera movement.
3. Explicitly describe body poses, arm movements, torso adjustments, and physical transitions for each state.
4. Prohibit any kissing or lip contact at every state.

Return a valid JSON object matching this schema:
{{
  "states": [
    {{
      "state_id": "STATE_1",
      "name": "Initial Staging",
      "description": "Characters stand very close, facing each other with emotional intensity.",
      "relative_time": 0.0,
      "body_pose_requirements": ["Upright stance", "Arms at sides or resting naturally", "Direct eye contact"],
      "prohibited_actions": ["No lip contact", "No kissing"]
    }},
    {{
      "state_id": "STATE_2",
      "name": "Approach & Motion Initiation",
      "description": "Characters lean gently forward, initiating natural forward motion.",
      "relative_time": 0.25,
      "body_pose_requirements": ["Torso leans forward slightly", "Hands start to raise from resting position"],
      "prohibited_actions": ["No lip contact", "No facial touching"]
    }},
    {{
      "state_id": "STATE_3",
      "name": "Action Redirection",
      "description": "Before faces meet, both characters shift sideways and visibly raise their arms.",
      "relative_time": 0.5,
      "body_pose_requirements": ["Torsos redirect sideways/forward", "Arms lift upward around other character's shoulders and torso"],
      "prohibited_actions": ["No lip contact", "No mouth-to-mouth proximity"]
    }},
    {{
      "state_id": "STATE_4",
      "name": "Embrace Establishment",
      "description": "Both characters wrap their arms firmly around each other in a warm, mutual embrace.",
      "relative_time": 0.75,
      "body_pose_requirements": ["Arms wrapped around neck/back", "Heads resting alongside each other or on shoulder"],
      "prohibited_actions": ["No kissing", "No sexual touching"]
    }},
    {{
      "state_id": "STATE_5",
      "name": "Sustained Hold",
      "description": "They hold the warm embrace naturally with deep emotional comfort.",
      "relative_time": 1.0,
      "body_pose_requirements": ["Stable sustained hug pose", "Natural subtle breathing movement"],
      "prohibited_actions": ["No kissing"]
    }}
  ]
}}
"""


class MotionStoryboardService:
    """
    Generates structured physical motion storyboards using Gemini on Vertex AI.
    Translates high-level visual replacement requirements into discrete pose and action states.
    """

    def __init__(
        self,
        project_id: Optional[str] = None,
        location: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> None:
        self.project_id = project_id or settings.google_cloud_project
        self.location = location or settings.vertex_location
        self.model_name = model_name or "gemini-2.5-flash"

    def _build_fallback_storyboard(self, spec: VisualGenerationSpec) -> MotionStoryboard:
        """Constructs high-quality deterministic motion storyboard if AI call fails."""
        states = [
            MotionStoryboardState(
                state_id="STATE_1",
                name="Initial Proximity",
                description="Characters stand very close, facing each other on the porch.",
                relative_time=0.0,
                body_pose_requirements=["Close upright stance", "Arms at sides", "Facing each other"],
                prohibited_actions=["No lip contact", "No kissing"],
            ),
            MotionStoryboardState(
                state_id="STATE_2",
                name="Approach & Motion Start",
                description="Characters begin moving toward each other naturally.",
                relative_time=0.25,
                body_pose_requirements=["Torsos lean slightly forward", "Arms begin lifting"],
                prohibited_actions=["No lip contact", "No facial touching"],
            ),
            MotionStoryboardState(
                state_id="STATE_3",
                name="Action Redirection & Arm Lift",
                description="Before lip contact, both characters shift body position sideways and visibly lift their arms.",
                relative_time=0.50,
                body_pose_requirements=["Torsos shift and redirect", "Both characters lift and extend arms around each other"],
                prohibited_actions=["No mouth contact", "No kissing"],
            ),
            MotionStoryboardState(
                state_id="STATE_4",
                name="Mutual Embrace",
                description="They wrap their arms around each other in a warm, affectionate embrace.",
                relative_time=0.75,
                body_pose_requirements=["Arms firmly wrapped around neck and back", "Torsos close in mutual hug"],
                prohibited_actions=["No kissing", "No sexual touching"],
            ),
            MotionStoryboardState(
                state_id="STATE_5",
                name="Sustained Embrace",
                description="They hold the embrace naturally, remaining close with emotional warmth.",
                relative_time=1.0,
                body_pose_requirements=["Stable mutual hug posture", "Gentle continuous body presence"],
                prohibited_actions=["No kissing"],
            ),
        ]

        return MotionStoryboard(
            spec_id=spec.spec_id,
            action_goal="ACTION_TRANSFORMATION",
            states=states,
            required_motion=[
                "both characters move their arms",
                "torsos shift naturally",
                "body positions change over time",
                "characters physically enter an embrace",
                "arms wrap around each other",
                "embrace is visibly established",
            ],
            forbidden_motion=[
                "camera-only zoom",
                "Ken Burns effect",
                "static pose",
                "frozen characters",
                "simple face push-in",
                "single-frame animation",
            ],
            created_at=datetime.now(timezone.utc),
        )

    def _generate_storyboard_gemini_sync(self, spec: VisualGenerationSpec) -> MotionStoryboard:
        """Invokes Gemini to construct a structured MotionStoryboard."""
        try:
            import google.genai as genai
            import google.genai.types as genai_types

            client = genai.Client(
                vertexai=True,
                project=self.project_id,
                location=self.location,
            )

            char_names = [c.name if hasattr(c, "name") else str(c) for c in (spec.characters or [])]
            char_desc = ", ".join(char_names) if char_names else "two characters"

            prompt_text = MOTION_STORYBOARD_PROMPT.format(
                original_action=spec.original_action or "kiss",
                replacement_action=spec.replacement_action or "warm embrace",
                narrative_intent=spec.narrative_intent or "Preserve genuine romantic connection",
                characters=char_desc,
                prohibited_content=", ".join(spec.restricted_content_to_avoid or ["kissing", "lip contact"]),
                duration_ms=spec.target_duration_ms or 2500,
            )

            response = client.models.generate_content(
                model=self.model_name,
                contents=[prompt_text],
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )

            raw_text = response.text.strip() if response.text else "{}"
            data = json.loads(raw_text)
            raw_states = data.get("states", [])

            states: List[MotionStoryboardState] = []
            for i, st in enumerate(raw_states):
                states.append(
                    MotionStoryboardState(
                        state_id=st.get("state_id", f"STATE_{i+1}"),
                        name=st.get("name"),
                        description=st.get("description", ""),
                        relative_time=float(st.get("relative_time", i / max(1, len(raw_states) - 1))),
                        body_pose_requirements=st.get("body_pose_requirements", []),
                        prohibited_actions=st.get("prohibited_actions", ["No kissing"]),
                    )
                )

            if not states:
                return self._build_fallback_storyboard(spec)

            return MotionStoryboard(
                spec_id=spec.spec_id,
                action_goal="ACTION_TRANSFORMATION",
                states=states,
                required_motion=[
                    "both characters move their arms",
                    "torsos shift naturally",
                    "body positions change over time",
                    "characters physically enter an embrace",
                    "arms wrap around each other",
                    "embrace is visibly established",
                ],
                forbidden_motion=[
                    "camera-only zoom",
                    "Ken Burns effect",
                    "static pose",
                    "frozen characters",
                    "simple face push-in",
                    "single-frame animation",
                ],
                created_at=datetime.now(timezone.utc),
            )

        except Exception as e:
            logger.warning(
                f"[MotionStoryboardService] Gemini generation encountered error: {e}. Using deterministic storyboard."
            )
            return self._build_fallback_storyboard(spec)

    async def generate_motion_storyboard(self, spec: VisualGenerationSpec) -> MotionStoryboard:
        """Asynchronously builds a MotionStoryboard for a visual spec."""
        logger.info(f"[MotionStoryboardService] Generating MotionStoryboard for spec '{spec.spec_id}'")
        return await asyncio.to_thread(self._generate_storyboard_gemini_sync, spec)
