from typing import Optional, List
from app.models.visual_spec import VisualGenerationSpec
from app.models.motion_storyboard import MotionStoryboard


class VisualGenerationPromptBuilder:
    """
    Builds concise, specific, action-first prompts for video generation models.
    Distinguishes between APPEARANCE CONDITIONING and ACTION CONDITIONING.
    Emphasizes physical body motion transformation and prohibits camera-only zoom/static artifacts.
    """

    def build_prompt(
        self,
        spec: VisualGenerationSpec,
        storyboard: Optional[MotionStoryboard] = None,
        generation_goal: str = "ACTION_TRANSFORMATION",
        attempt: int = 1,
        retry_feedback: Optional[str] = None,
    ) -> str:
        """
        Builds an action-first prompt combining:
        1. Context & Character Continuity
        2. Primary Action Transformation directive
        3. Motion Storyboard state progression
        4. Strict prohibitions (no camera zoom, no static frame, no kissing)
        5. Preserved environment and lighting
        """
        # Character & Wardrobe anchors
        if spec.characters:
            char_items = []
            for c in spec.characters:
                if hasattr(c, "name"):
                    desc = f"{c.name} ({c.description})" if getattr(c, "description", None) else c.name
                    char_items.append(desc)
                else:
                    char_items.append(str(c))
            char_desc = "the same " + " and ".join(char_items)
        else:
            char_desc = "the same two characters"

        wardrobe_desc = ", ".join(spec.wardrobe_requirements) if spec.wardrobe_requirements else "clothing"
        location_desc = spec.location if spec.location and spec.location != "unknown" else "porch setting"
        lighting_desc = ", ".join(spec.lighting_requirements) if spec.lighting_requirements else "nighttime lighting"

        # Action descriptions
        replacement_action = spec.replacement_action or "transition into a warm mutual hug and embrace"

        # Section 1: Core Action Directive
        header = (
            f"Create a live-action continuation of the same scene with {char_desc}, "
            f"clothing ({wardrobe_desc}), {location_desc}, {lighting_desc}, and exact composition. "
            f"Keep the camera angle, framing, and perspective exactly as it is without displaying any other angle."
        )

        action_goal_text = (
            "The PRIMARY TASK is a physical action change.\n"
            "The primary task is to animate a new physical action, not to move the camera or change the angle.\n"
            "Do not display any other angle; keep the shot from the exact same camera angle as it is."
        )

        # Section 2: Narrative & Motion Sequence
        if storyboard and storyboard.states:
            state_lines = ["Motion Storyboard:"]
            for st in storyboard.states:
                state_lines.append(f"- {st.state_id} (t={st.relative_time:.2f}): {st.description}")
            motion_body = "\n".join(state_lines)
        else:
            motion_body = (
                "The two characters are standing very close. Before their faces make contact, "
                "both visibly raise their arms and move into a warm mutual hug. "
                "Their arms wrap around each other and they hold the embrace naturally, filmed from the identical camera angle throughout."
            )

        pose_change_directive = "Their body poses must visibly change over time while maintaining the exact original camera angle."

        # Section 3: Forbidden Motion & Negative Constraints
        forbidden_lines = [
            "Do not display any other angle; keep it as it is from the original camera angle and framing.",
            "Do not switch, rotate, pan, or cut to any other camera angle or viewpoint.",
            "Do not create camera-only motion.",
            "Do not zoom into a static frame.",
            "Do not create a frozen pose.",
            "Do not show kissing or lip contact.",
        ]
        if storyboard and storyboard.forbidden_motion:
            for fm in storyboard.forbidden_motion:
                if fm not in "\n".join(forbidden_lines):
                    forbidden_lines.append(f"Do not create {fm}.")

        forbidden_section = "\n".join(forbidden_lines)

        # Section 4: Preservation
        preservation_section = (
            f"Preserve character identity, clothing ({wardrobe_desc}), environment ({location_desc}), "
            f"and {lighting_desc}. Maintain the exact same camera angle and framing without displaying any other angle."
        )

        sections = [
            header,
            action_goal_text,
            motion_body,
            pose_change_directive,
            forbidden_section,
            preservation_section,
        ]

        if retry_feedback:
            sections.append(f"Correction required from previous attempt: {retry_feedback}")

        return "\n\n".join(sections)
