import os
import asyncio
from typing import Optional, List, Dict, Any

from app.models.enums import (
    AdaptationStrategy,
    AdaptationPlanStatus,
    VisualExecutionMode,
    VisualSpecStatus,
    ContentCategory,
)
from app.models.adaptation import AdaptationPlan
from app.models.visual_spec import (
    VisualGenerationSpec,
    VisualReferenceFrames,
    VisualCharacterSpec,
    VisualSpecValidationResult,
)
from app.models.scene import Scene
from app.models.narrative import NarrativeAnalysis
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.narrative_repository import INarrativeAnalysisRepository
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository
from app.services.media_storage_service import MediaStorageService
from app.services.visual_clip_extraction_service import VisualClipExtractionService
from app.services.reference_frame_service import ReferenceFrameService
from app.services.visual_spec_validator import VisualSpecValidator
from app.services.source_media_cache_service import SourceMediaCacheService
from app.config.logging import get_logger

logger = get_logger(__name__)


SUPPORTED_VISUAL_STRATEGIES = {
    AdaptationStrategy.VISUAL_REPLACEMENT,
    AdaptationStrategy.IMPLIED_ACTION,
    AdaptationStrategy.CUTAWAY,
    AdaptationStrategy.TRIM,
}


class VisualPreparationService:
    """
    Orchestrates the preparation layer for visual adaptations (VISUAL_REPLACEMENT, IMPLIED_ACTION, CUTAWAY, TRIM).
    Extracts exact source clips, extracts boundary reference frames, collates narrative/cinematic continuity context,
    and builds a deterministic, validated VisualGenerationSpec.
    """

    def __init__(
        self,
        adaptation_repo: IAdaptationPlanRepository,
        video_repo: IVideoRepository,
        scene_repo: ISceneRepository,
        narrative_repo: INarrativeAnalysisRepository,
        visual_spec_repo: IVisualGenerationSpecRepository,
        storage_service: Optional[MediaStorageService] = None,
        clip_extraction_service: Optional[VisualClipExtractionService] = None,
        reference_frame_service: Optional[ReferenceFrameService] = None,
        validator: Optional[VisualSpecValidator] = None,
        source_media_cache: Optional[SourceMediaCacheService] = None,
    ) -> None:
        self.adaptation_repo = adaptation_repo
        self.video_repo = video_repo
        self.scene_repo = scene_repo
        self.narrative_repo = narrative_repo
        self.visual_spec_repo = visual_spec_repo
        self.storage = storage_service or MediaStorageService()
        self.clip_extractor = clip_extraction_service or VisualClipExtractionService()
        self.frame_extractor = reference_frame_service or ReferenceFrameService()
        self.validator = validator or VisualSpecValidator()
        self.source_media_cache = source_media_cache or SourceMediaCacheService(
            video_repo=video_repo, storage_service=self.storage
        )

    def _determine_execution_mode(
        self,
        strategy: AdaptationStrategy,
        replacement_action: str,
        plan: AdaptationPlan,
    ) -> VisualExecutionMode:
        """Determines whether visual change requires generative AI synthesis or edit-only operations."""
        if plan.requires_human_review:
            return VisualExecutionMode.HUMAN_REVIEW

        if strategy == AdaptationStrategy.VISUAL_REPLACEMENT:
            return VisualExecutionMode.GENERATION_REQUIRED

        # For IMPLIED_ACTION, CUTAWAY, TRIM
        action_lower = (replacement_action or "").lower()
        if any(term in action_lower for term in ["generate", "synthesize", "substitute character", "novel staging"]):
            return VisualExecutionMode.GENERATION_REQUIRED

        return VisualExecutionMode.EDIT_ONLY

    def _extract_restricted_content(self, plan: AdaptationPlan) -> List[str]:
        """Extracts clear, explicit negative prompts / restricted content to avoid."""
        restricted: List[str] = []

        if plan.category == ContentCategory.INTIMACY or plan.category.value == "intimacy":
            restricted.extend(["passionate kiss", "erotic contact", "deep kissing", "sexualized contact", "groping"])
        elif plan.category == ContentCategory.GRAPHIC_VIOLENCE or plan.category.value == "graphic_violence":
            restricted.extend(["wound penetration", "blood splatter", "gore", "explicit stabbing", "mutilation"])
        elif plan.category == ContentCategory.GENERAL_VIOLENCE or plan.category.value == "general_violence":
            restricted.extend(["gratuitous brutality", "severe physical assault"])
        elif plan.category == ContentCategory.SUBSTANCE_USE or plan.category.value == "substance_use":
            restricted.extend(["drug consumption", "paraphernalia ingestion", "smoking inhalation"])

        if plan.subtype:
            restricted.append(plan.subtype.replace("_", " "))

        if plan.original_content:
            restricted.append(plan.original_content)

        # De-duplicate while preserving order
        seen = set()
        clean_restricted = []
        for r in restricted:
            r_str = r.strip()
            if r_str and r_str.lower() not in seen:
                seen.add(r_str.lower())
                clean_restricted.append(r_str)

        return clean_restricted or ["explicit depiction of sensitive content"]

    def _build_continuity_context(
        self,
        plan: AdaptationPlan,
        scene: Optional[Scene],
        narrative: Optional[NarrativeAnalysis],
    ) -> Dict[str, Any]:
        """Collates cinematic and narrative continuity fields from Scene and NarrativeAnalysis."""
        characters_list: List[VisualCharacterSpec] = []
        wardrobe: List[str] = []
        props: List[str] = []
        lighting: List[str] = []
        camera: List[str] = []
        emotional_reqs: List[str] = []
        continuity: List[str] = []
        location = "unknown"

        if scene:
            location = scene.location or "unknown"
            if scene.characters:
                for c in scene.characters:
                    characters_list.append(
                        VisualCharacterSpec(
                            name=c.name,
                            description=c.description or "",
                            role="Scene participant",
                            wardrobe="",
                            position_or_action="",
                        )
                    )
            if scene.visual_description:
                camera.append(scene.visual_description)
                lighting.append(f"Lighting consistent with {scene.location}: {scene.visual_description}")
            if scene.important_objects:
                props.extend(scene.important_objects)
            if scene.emotional_tone:
                emotional_reqs.append(f"Tone: {scene.emotional_tone}")

        if narrative:
            if narrative.emotional_intent:
                emotional_reqs.append(narrative.emotional_intent)
            if narrative.continuity_requirements:
                continuity.extend(narrative.continuity_requirements)
            if narrative.plot_information_preserved:
                continuity.extend([f"Plot requirement: {p}" for p in narrative.plot_information_preserved])
            if narrative.character_relationship_state_before and narrative.character_relationship_state_after:
                rel_str = (
                    f"Relationship evolves from '{', '.join(narrative.character_relationship_state_before)}' "
                    f"to '{', '.join(narrative.character_relationship_state_after)}'"
                )
                continuity.append(rel_str)

        if plan.character_requirements:
            for cr in plan.character_requirements:
                characters_list.append(
                    VisualCharacterSpec(
                        name=cr.replace("Preserve character visual identity of ", "").replace("Preserve appearance of ", ""),
                        description=cr,
                        role="Character in scene",
                    )
                )

        if plan.camera_requirements:
            camera.extend(plan.camera_requirements)

        if plan.environment_requirements:
            lighting.extend(plan.environment_requirements)

        if plan.narrative_goal:
            continuity.append(f"Narrative goal: {plan.narrative_goal}")

        if plan.emotional_goal:
            emotional_reqs.append(f"Emotional goal: {plan.emotional_goal}")

        if not wardrobe and characters_list:
            wardrobe = [f"Maintain consistent clothing and visual style for {c.name}" for c in characters_list]

        if not camera:
            camera = ["Maintain source shot angle, camera height, and framing perspective"]

        if not lighting:
            lighting = ["Match source scene color temperature, key lighting, and ambient illumination"]

        return {
            "characters": characters_list,
            "location": location,
            "wardrobe": wardrobe,
            "props": props,
            "lighting": lighting,
            "camera": camera,
            "emotional_reqs": emotional_reqs,
            "continuity": continuity,
        }

    async def prepare_visual_adaptation(
        self,
        plan_id: str,
        force: bool = False,
    ) -> VisualGenerationSpec:
        """
        Prepares a complete VisualGenerationSpec for an active visual adaptation plan.
        """
        logger.info(f"[VisualPreparationService] Preparing visual adaptation for plan '{plan_id}' (force={force})")

        # 1. Retrieve Adaptation Plan
        lookup = await self.adaptation_repo.find_plan_by_id(plan_id)
        if not lookup:
            raise ValueError(f"Adaptation plan '{plan_id}' not found.")
        video_id, plan = lookup

        # Check existing cached spec if not forcing
        if not force:
            existing_spec = await self.visual_spec_repo.get_spec_by_plan_id(video_id, plan_id)
            if existing_spec and existing_spec.status == VisualSpecStatus.READY_FOR_GENERATION:
                logger.info(f"[VisualPreparationService] Returning existing valid spec '{existing_spec.spec_id}' for plan '{plan_id}'")
                return existing_spec

        # 2. Plan Eligibility Verification
        if plan.status != AdaptationPlanStatus.ACTIVE:
            raise ValueError(
                f"Cannot prepare visual adaptation for plan '{plan_id}' with status '{plan.status.value}'. Must be ACTIVE."
            )

        if plan.strategy == AdaptationStrategy.DIALOGUE_REPLACEMENT:
            raise ValueError(
                f"Plan '{plan_id}' has strategy 'DIALOGUE_REPLACEMENT'. Dialogue replacement must be executed via AudioAdaptationExecutor."
            )

        if plan.strategy not in SUPPORTED_VISUAL_STRATEGIES:
            raise ValueError(
                f"Unsupported visual adaptation strategy '{plan.strategy.value}'. Supported: {[s.value for s in SUPPORTED_VISUAL_STRATEGIES]}"
            )

        # 3. Retrieve Context (Video, Scene, Narrative)
        if hasattr(self.video_repo, "get_by_id"):
            video_rec = await self.video_repo.get_by_id(video_id)
        elif hasattr(self.video_repo, "get_video"):
            video_rec = await self.video_repo.get_video(video_id)
        else:
            video_rec = None
        if not video_rec:
            raise ValueError(f"Video '{video_id}' not found.")

        # Ensure source media is available and valid locally
        source_video_path = await self.source_media_cache.ensure_source_video(video_id=video_id)

        scene: Optional[Scene] = None
        if plan.scene_id:
            scene = await self.scene_repo.get_scene(video_id, plan.scene_id)

        narrative: Optional[NarrativeAnalysis] = None
        if plan.narrative_analysis_id:
            narrative = await self.narrative_repo.get_analysis(video_id, plan.narrative_analysis_id)
        elif plan.scene_id:
            if hasattr(self.narrative_repo, "get_analyses"):
                analyses = await self.narrative_repo.get_analyses(video_id=video_id, scene_id=plan.scene_id)
            elif hasattr(self.narrative_repo, "get_analyses_for_scene"):
                analyses = await self.narrative_repo.get_analyses_for_scene(video_id, plan.scene_id)
            else:
                analyses = []
            if analyses:
                narrative = analyses[0]

        # 4. Determine Exact Source Interval
        cand_start = getattr(plan, "planned_visual_start_ms", None) or plan.detection_start_ms or plan.original_start_ms or 0
        cand_end = getattr(plan, "planned_visual_end_ms", None) or plan.detection_end_ms or plan.original_end_ms or (cand_start + 2000)

        if scene:
            source_start_ms = max(scene.start_ms, cand_start)
            source_end_ms = min(scene.end_ms, cand_end)
            if source_end_ms <= source_start_ms:
                source_end_ms = min(scene.end_ms, source_start_ms + 2000)
        else:
            source_start_ms = max(0, cand_start)
            source_end_ms = max(source_start_ms + 1000, cand_end)

        target_dur_ms = max(0, source_end_ms - source_start_ms)

        # 5. Extract Original Source Clip
        output_clip_path = self.storage.get_visual_source_clip_path(video_id, plan_id)
        await self.clip_extractor.extract_clip(
            source_video_path=source_video_path,
            output_clip_path=output_clip_path,
            start_ms=source_start_ms,
            end_ms=source_end_ms,
        )

        # 6. Extract Reference Frames
        frames_dir = self.storage.get_visual_frames_dir(video_id, plan_id)
        ref_frames = await self.frame_extractor.extract_reference_frames(
            source_video_path=source_video_path,
            frames_dir=frames_dir,
            start_ms=source_start_ms,
            end_ms=source_end_ms,
            video_duration_ms=video_rec.duration_ms,
        )

        # 7. Collates Narrative, Action, and Cinematic Continuity
        original_action = plan.original_content or (scene.summary if scene else "Sensitive visual action")
        replacement_action = (
            plan.replacement_description
            or plan.replacement_content
            or f"Adapted {plan.strategy.value.lower().replace('_', ' ')} preserving scene narrative"
        )
        narrative_intent = (
            (narrative.narrative_purpose if narrative else None)
            or (narrative.emotional_intent if narrative else None)
            or plan.reason
            or "Preserve scene story and relationship continuity safely"
        )

        continuity_ctx = self._build_continuity_context(plan, scene, narrative)
        restricted_content = self._extract_restricted_content(plan)
        execution_mode = self._determine_execution_mode(plan.strategy, replacement_action, plan)

        # 8. Build VisualGenerationSpec
        spec = VisualGenerationSpec(
            plan_id=plan_id,
            video_id=video_id,
            scene_id=plan.scene_id,
            detection_id=plan.detection_id,
            strategy=plan.strategy,
            execution_mode=execution_mode,
            status=VisualSpecStatus.READY_FOR_GENERATION,
            source_start_ms=source_start_ms,
            source_end_ms=source_end_ms,
            target_duration_ms=target_dur_ms,
            # Seed raw_action boundaries from detection timestamps (used by Agentic flow & downstream services)
            raw_action_start_ms=plan.detection_start_ms or plan.original_start_ms or source_start_ms,
            raw_action_end_ms=plan.detection_end_ms or plan.original_end_ms or source_end_ms,
            original_action=original_action,
            replacement_action=replacement_action,
            narrative_intent=narrative_intent,
            characters=continuity_ctx["characters"],
            location=continuity_ctx["location"],
            wardrobe_requirements=continuity_ctx["wardrobe"],
            prop_requirements=continuity_ctx["props"],
            lighting_requirements=continuity_ctx["lighting"],
            camera_requirements=continuity_ctx["camera"],
            emotional_requirements=continuity_ctx["emotional_reqs"],
            continuity_requirements=continuity_ctx["continuity"],
            restricted_content_to_avoid=restricted_content,
            source_clip_path=output_clip_path,
            reference_frames=ref_frames,
        )

        # 9. Validate Spec
        val_res = self.validator.validate(spec, video_duration_ms=video_rec.duration_ms)
        spec.validation = val_res

        if not val_res.is_valid:
            spec.status = VisualSpecStatus.INCOMPLETE
            logger.warning(
                f"[VisualPreparationService] Spec '{spec.spec_id}' has validation issues: {val_res.issues}"
            )
        else:
            spec.status = VisualSpecStatus.READY_FOR_GENERATION

        # 10. Persist Spec
        await self.visual_spec_repo.save_spec(video_id, spec)

        logger.info(
            f"[VisualPreparationService] Successfully prepared visual spec '{spec.spec_id}' for plan '{plan_id}' "
            f"(status={spec.status.value}, mode={spec.execution_mode.value}, duration={spec.target_duration_ms}ms)"
        )
        return spec

    async def prepare_spec(self, plan_id: str, force: bool = False) -> VisualGenerationSpec:
        """Alias for prepare_visual_adaptation for backwards compatibility."""
        return await self.prepare_visual_adaptation(plan_id=plan_id, force=force)
