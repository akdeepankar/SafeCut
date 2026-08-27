import re
from typing import Optional, List, Dict, Any, Tuple
from pydantic import BaseModel, Field

from app.models.adaptation import AdaptationPlan
from app.models.scene import Scene
from app.models.transcript import Transcript
from app.models.narrative import NarrativeAnalysis
from app.models.enums import VoiceMatchQuality, VoiceMatchConfidence
from app.services.speaker_reference_service import SpeakerReferenceService, SpeakerReferenceResult
from app.config.logging import get_logger

logger = get_logger(__name__)


class VoiceMatchContext(BaseModel):
    """Encapsulates resolved speaker identity, emotional delivery requirements, and reference audio."""
    speaker: Optional[str] = Field(None, description="Resolved speaker name.")
    speaker_description: Optional[str] = Field(None, description="Acoustic description or role of the speaker.")
    emotional_tone: str = Field(default="angry, frustrated, high intensity", description="Required emotional delivery.")
    reference_audio_path: Optional[str] = Field(None, description="Clean reference speech audio path.")
    reference_duration_ms: int = Field(default=0, description="Duration of reference audio in ms.")
    estimated_pitch_hz: Optional[float] = Field(None, description="Fundamental pitch in Hz.")
    voice_match_quality: VoiceMatchQuality = Field(default=VoiceMatchQuality.UNAVAILABLE, description="Quality signal.")
    voice_match_confidence: VoiceMatchConfidence = Field(default=VoiceMatchConfidence.NONE, description="Confidence level.")
    audio_requirements: List[str] = Field(default_factory=list, description="Preserved audio/emotional requirements.")
    speaking_rate_hint: float = Field(default=1.0, description="Suggested base speaking rate.")


class VoiceMatchService:
    """
    Coordinates speaker identification, emotional requirement extraction, and clean
    reference audio retrieval for high-fidelity dialogue adaptations.
    """

    def __init__(self, speaker_reference_service: Optional[SpeakerReferenceService] = None) -> None:
        self.reference_service = speaker_reference_service or SpeakerReferenceService()

    def _resolve_speaker_identity(
        self,
        plan: AdaptationPlan,
        scene: Optional[Scene] = None,
        narrative: Optional[NarrativeAnalysis] = None,
        transcript: Optional[Transcript] = None,
    ) -> Tuple[Optional[str], VoiceMatchConfidence, Optional[str]]:
        """
        Determines the speaker for the adaptation using plan requirements,
        scene characters, narrative analysis, and transcript metadata.
        """
        speaker: Optional[str] = None
        confidence: VoiceMatchConfidence = VoiceMatchConfidence.NONE
        speaker_desc: Optional[str] = None

        # 1. Check audio requirements in adaptation plan
        char_map = {
            "spongebob": "SpongeBob",
            "patrick": "Patrick",
            "squidward": "Squidward",
            "mr. krabs": "Mr. Krabs",
            "sandy": "Sandy",
            "plankton": "Plankton",
        }
        if plan.audio_requirements:
            for req in plan.audio_requirements:
                req_lower = req.lower()
                for known_key, canonical_name in char_map.items():
                    if known_key in req_lower:
                        speaker = canonical_name
                        confidence = VoiceMatchConfidence.HIGH
                        break
                if speaker:
                    break

        # 2. Check scene characters
        if not speaker and scene and scene.characters:
            # If 1 character in scene, high confidence; if multiple, pick the primary speaking character
            if len(scene.characters) == 1:
                speaker = scene.characters[0].name
                speaker_desc = scene.characters[0].description
                confidence = VoiceMatchConfidence.HIGH
            elif len(scene.characters) > 1:
                # Check if narrative beats or plan context mentions character
                combined_context = f"{plan.original_spoken_text or ''} {plan.rationale or ''}".lower()
                for char in scene.characters:
                    if char.name.lower() in combined_context:
                        speaker = char.name
                        speaker_desc = char.description
                        confidence = VoiceMatchConfidence.MEDIUM
                        break
                if not speaker:
                    speaker = scene.characters[0].name
                    speaker_desc = scene.characters[0].description
                    confidence = VoiceMatchConfidence.MEDIUM

        # 3. Check transcript segment at target interval
        if not speaker and transcript and transcript.segments:
            for seg in transcript.segments:
                if seg.start_ms <= plan.planned_audio_start_ms and seg.end_ms >= plan.planned_audio_end_ms:
                    if seg.speaker:
                        speaker = seg.speaker
                        confidence = VoiceMatchConfidence.HIGH
                        break

        # 4. Fallback default
        if not speaker:
            speaker = "Original Speaker"
            confidence = VoiceMatchConfidence.LOW

        return speaker, confidence, speaker_desc

    def _resolve_emotional_tone(
        self,
        plan: AdaptationPlan,
        narrative: Optional[NarrativeAnalysis] = None,
    ) -> Tuple[str, List[str]]:
        """
        Extracts the required emotional delivery from narrative analysis and plan requirements.
        Ensures intense emotions (anger, frustration) are preserved rather than flattened.
        """
        emotions: List[str] = []

        if plan.audio_requirements:
            for req in plan.audio_requirements:
                if any(w in req.lower() for w in ["anger", "angry", "frustrat", "hostil", "yell", "shout", "intensity"]):
                    emotions.append(req)

        if narrative and getattr(narrative, "emotional_intent", None):
            emotions.append(narrative.emotional_intent)

        if not emotions:
            emotions = ["angry confrontation", "frustrated demand", "high emotional intensity"]

        tone_str = ", ".join(emotions) if emotions else "angry, frustrated, high intensity"
        return tone_str, plan.audio_requirements or emotions

    def resolve_voice_context(
        self,
        video_id: str,
        plan: AdaptationPlan,
        source_audio_path: str,
        scene: Optional[Scene] = None,
        narrative: Optional[NarrativeAnalysis] = None,
        transcript: Optional[Transcript] = None,
    ) -> VoiceMatchContext:
        """
        Resolves the full voice matching context, extracts reference speech from source audio,
        and packages parameters for the speech generation service.
        """
        speaker, id_confidence, speaker_desc = self._resolve_speaker_identity(plan, scene, narrative, transcript)
        emotional_tone, audio_reqs = self._resolve_emotional_tone(plan, narrative)

        ref_result = self.reference_service.extract_reference_audio(
            video_id=video_id,
            scene_id=plan.scene_id,
            speaker=speaker,
            planned_start_ms=plan.planned_audio_start_ms,
            planned_end_ms=plan.planned_audio_end_ms,
            source_audio_path=source_audio_path,
            transcript=transcript,
            scene=scene,
        )

        final_confidence = ref_result.confidence if ref_result.confidence != VoiceMatchConfidence.NONE else id_confidence

        logger.info(
            f"[VoiceMatchService] Resolved voice context for plan '{plan.plan_id}': "
            f"speaker='{speaker}', emotion='{emotional_tone}', ref_quality={ref_result.quality.value}, "
            f"confidence={final_confidence.value}"
        )

        return VoiceMatchContext(
            speaker=speaker,
            speaker_description=speaker_desc,
            emotional_tone=emotional_tone,
            reference_audio_path=ref_result.reference_audio_path,
            reference_duration_ms=ref_result.duration_ms,
            estimated_pitch_hz=ref_result.estimated_pitch_hz,
            voice_match_quality=ref_result.quality,
            voice_match_confidence=final_confidence,
            audio_requirements=audio_reqs,
        )
