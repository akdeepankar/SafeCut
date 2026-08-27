from functools import lru_cache
from fastapi import Depends
from typing import Optional

from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.repositories.interfaces.scene_repository import ISceneRepository
from app.repositories.interfaces.clickhouse_transcript_repository import (
    IClickHouseTranscriptIndexRepository,
)
from app.repositories.interfaces.clickhouse_scene_repository import (
    IClickHouseSceneIndexRepository,
)
from app.repositories.interfaces.audience_profile_repository import (
    IAudienceProfileRepository,
)
from app.repositories.interfaces.content_detection_repository import (
    IContentDetectionRepository,
)
from app.repositories.interfaces.clickhouse_detection_repository import (
    IClickHouseContentDetectionIndexRepository,
)
from app.repositories.interfaces.narrative_repository import (
    INarrativeAnalysisRepository,
)
from app.repositories.interfaces.clickhouse_narrative_repository import (
    IClickHouseNarrativeIndexRepository,
)
from app.repositories.interfaces.adaptation_repository import (
    IAdaptationPlanRepository,
)
from app.repositories.interfaces.execution_repository import (
    IAdaptationExecutionRepository,
)
from app.repositories.interfaces.visual_spec_repository import (
    IVisualGenerationSpecRepository,
)
from app.repositories.interfaces.render_repository import (
    IAdaptationRenderRepository,
)
from app.repositories.interfaces.clickhouse_adaptation_repository import (
    IClickHouseAdaptationPlanIndexRepository,
)

from app.repositories.firestore.video_repository import FirestoreVideoRepository
from app.repositories.firestore.transcript_repository import FirestoreTranscriptRepository
from app.repositories.firestore.scene_repository import FirestoreSceneRepository
from app.repositories.firestore.audience_profile_repository import FirestoreAudienceProfileRepository
from app.repositories.firestore.content_detection_repository import FirestoreContentDetectionRepository
from app.repositories.firestore.narrative_repository import FirestoreNarrativeAnalysisRepository
from app.repositories.firestore.adaptation_repository import FirestoreAdaptationPlanRepository
from app.repositories.firestore.execution_repository import FirestoreAdaptationExecutionRepository
from app.repositories.firestore.visual_spec_repository import FirestoreVisualGenerationSpecRepository
from app.repositories.firestore.render_repository import FirestoreAdaptationRenderRepository
from app.repositories.firestore.visual_execution_repository import FirestoreVisualAdaptationExecutionRepository
from app.repositories.firestore.visual_render_repository import FirestoreVisualRenderRepository
from app.repositories.interfaces.project_repository import IProjectRepository
from app.repositories.firestore.project_repository import FirestoreProjectRepository
from app.repositories.interfaces.job_repository import IJobRepository, IJobEventRepository
from app.repositories.firestore.job_repository import FirestoreJobRepository, FirestoreJobEventRepository
from app.services.job_event_service import JobEventService
from app.services.safe_cut_job_orchestrator import SafeCutJobOrchestrator
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository
from app.repositories.interfaces.visual_render_repository import IVisualRenderRepository

from app.repositories.clickhouse.transcript_index_repository import (
    ClickHouseTranscriptIndexRepository,
)
from app.repositories.clickhouse.scene_index_repository import (
    ClickHouseSceneIndexRepository,
)
from app.repositories.clickhouse.detection_index_repository import (
    ClickHouseContentDetectionIndexRepository,
)
from app.repositories.clickhouse.narrative_index_repository import (
    ClickHouseNarrativeIndexRepository,
)
from app.repositories.clickhouse.adaptation_index_repository import (
    ClickHouseAdaptationPlanIndexRepository,
)

from app.services.youtube import YouTubeService
from app.services.video_intake import VideoIntakeService
from app.services.caption_service import CaptionService
from app.services.audio_service import AudioService
from app.services.media_download_service import MediaDownloadService
from app.services.speech_to_text_service import ISpeechToTextService, GoogleCloudSpeechToTextService
from app.services.transcript_normalizer import TranscriptNormalizer
from app.services.scene_detection_service import SceneDetectionService
from app.services.frame_extraction_service import FrameExtractionService
from app.services.transcript_alignment_service import TranscriptAlignmentService
from app.services.scene_merge_service import SceneMergeService
from app.services.gemini_service import GeminiSceneAnalysisService
from app.services.gemini_detection_service import GeminiContentDetectionService
from app.services.gemini_narrative_service import GeminiNarrativeService
from app.services.gemini_adaptation_service import GeminiAdaptationPlannerService
from app.services.dialogue_context_service import DialogueContextService
from app.services.movie_indexing_service import MovieIndexingService
from app.services.movie_context_service import MovieContextService
from app.services.audience_profile_service import AudienceProfileService
from app.services.content_detection_service import ContentDetectionService
from app.services.narrative_analysis_service import NarrativeAnalysisService
from app.services.adaptation_planning_service import AdaptationPlanningService
from app.services.media_storage_service import MediaStorageService
from app.services.audio_extraction_service import AudioExtractionService
from app.services.speech_generation_service import SpeechGenerationService
from app.services.speaker_reference_service import SpeakerReferenceService
from app.services.voice_match_service import VoiceMatchService
from app.services.audio_timing_service import AudioTimingService
from app.services.audio_replacement_service import AudioReplacementService
from app.services.audio_preview_service import AudioPreviewService
from app.services.audio_adaptation_validator import AudioAdaptationValidator
from app.services.audio_adaptation_executor import AudioAdaptationExecutor
from app.services.visual_clip_extraction_service import VisualClipExtractionService
from app.services.reference_frame_service import ReferenceFrameService
from app.services.visual_spec_validator import VisualSpecValidator
from app.services.visual_preparation_service import VisualPreparationService
from app.services.full_render_validator import FullRenderValidator
from app.services.full_render_service import FullRenderService
from app.services.source_media_cache_service import SourceMediaCacheService
from app.services.visual_frame_sampling_service import VisualFrameSamplingService
from app.services.gemini_visual_interval_service import GeminiVisualIntervalService
from app.services.visual_interval_refinement_service import VisualIntervalRefinementService
from app.services.black_frame_detector import BlackFrameDetector
from app.services.visual_conditioning_selector import VisualConditioningSelector
from app.services.motion_storyboard_service import MotionStoryboardService
from app.services.visual_keyframe_planner import VisualKeyframePlanner
from app.services.visual_generation_prompt_builder import VisualGenerationPromptBuilder
from app.services.visual_generation_provider import (
    IVisualGenerationProvider,
    get_visual_generation_provider,
)
from app.services.visual_adaptation_validator import VisualAdaptationValidator
from app.services.visual_adaptation_executor import VisualAdaptationExecutor
from app.services.generated_clip_timing_service import GeneratedClipTimingService
from app.services.visual_timing_service import VisualTimingService
from app.services.visual_full_render_validator import VisualFullRenderValidator
from app.services.visual_full_render_service import VisualFullRenderService
from app.agents.tools.movie_context_tools import MovieContextTools

from app.agents.video_intake_agent import VideoIntakeAgent
from app.agents.scene_understanding_agent import SceneUnderstandingAgent
from app.agents.content_detection_agent import ContentDetectionAgent
from app.agents.narrative_understanding_agent import NarrativeUnderstandingAgent
from app.agents.adaptation_planner_agent import AdaptationPlannerAgent

# Singletons for Firestore persistent repositories
_firestore_video_repo = FirestoreVideoRepository()
_firestore_transcript_repo = FirestoreTranscriptRepository()
_firestore_scene_repo = FirestoreSceneRepository()
_firestore_profile_repo = FirestoreAudienceProfileRepository()
_firestore_detection_repo = FirestoreContentDetectionRepository()
_firestore_narrative_repo = FirestoreNarrativeAnalysisRepository()
_firestore_plan_repo = FirestoreAdaptationPlanRepository()
_firestore_execution_repo = FirestoreAdaptationExecutionRepository()
_firestore_visual_spec_repo = FirestoreVisualGenerationSpecRepository()
_firestore_render_repo = FirestoreAdaptationRenderRepository()
_firestore_visual_execution_repo = FirestoreVisualAdaptationExecutionRepository()
_firestore_visual_render_repo = FirestoreVisualRenderRepository()
_firestore_project_repo = FirestoreProjectRepository()
_firestore_job_repo = FirestoreJobRepository()
_firestore_job_event_repo = FirestoreJobEventRepository()
_job_event_service = JobEventService(event_repo=_firestore_job_event_repo)



# Singletons for ClickHouse analytical memory repositories
_ch_transcript_repo = ClickHouseTranscriptIndexRepository()
_ch_scene_repo = ClickHouseSceneIndexRepository()
_ch_detection_repo = ClickHouseContentDetectionIndexRepository()
_ch_narrative_repo = ClickHouseNarrativeIndexRepository()
_ch_plan_repo = ClickHouseAdaptationPlanIndexRepository()


def get_video_repository() -> IVideoRepository:
    """Dependency provider for persistent Firestore video repository."""
    return _firestore_video_repo


def get_project_repository() -> IProjectRepository:
    """Dependency provider for persistent Firestore project repository."""
    return _firestore_project_repo


def get_transcript_repository() -> ITranscriptRepository:
    """Dependency provider for persistent Firestore transcript repository."""
    return _firestore_transcript_repo


def get_scene_repository() -> ISceneRepository:
    """Dependency provider for persistent Firestore scene repository."""
    return _firestore_scene_repo


def get_audience_profile_repository() -> IAudienceProfileRepository:
    """Dependency provider for persistent Firestore audience profile repository."""
    return _firestore_profile_repo


def get_content_detection_repository() -> IContentDetectionRepository:
    """Dependency provider for persistent Firestore content detection repository."""
    return _firestore_detection_repo


def get_narrative_analysis_repository() -> INarrativeAnalysisRepository:
    """Dependency provider for persistent Firestore narrative analysis repository."""
    return _firestore_narrative_repo


def get_adaptation_plan_repository() -> IAdaptationPlanRepository:
    """Dependency provider for persistent Firestore adaptation plan repository."""
    return _firestore_plan_repo


def get_dialogue_context_service() -> DialogueContextService:
    """Dependency provider for DialogueContextService."""
    return DialogueContextService()


def get_clickhouse_transcript_repository() -> IClickHouseTranscriptIndexRepository:
    """Dependency provider for ClickHouse transcript analytical memory."""
    return _ch_transcript_repo


def get_clickhouse_scene_repository() -> IClickHouseSceneIndexRepository:
    """Dependency provider for ClickHouse scene analytical memory."""
    return _ch_scene_repo


def get_clickhouse_detection_repository() -> IClickHouseContentDetectionIndexRepository:
    """Dependency provider for ClickHouse content detection memory."""
    return _ch_detection_repo


def get_clickhouse_narrative_repository() -> IClickHouseNarrativeIndexRepository:
    """Dependency provider for ClickHouse narrative analysis memory."""
    return _ch_narrative_repo


def get_clickhouse_adaptation_repository() -> IClickHouseAdaptationPlanIndexRepository:
    """Dependency provider for ClickHouse adaptation plan analytical memory."""
    return _ch_plan_repo


@lru_cache()
def get_youtube_service() -> YouTubeService:
    """Dependency provider for YouTubeService singleton."""
    return YouTubeService()


def get_video_intake_service(
    video_repository: IVideoRepository = Depends(get_video_repository),
    youtube_service: YouTubeService = Depends(get_youtube_service),
) -> VideoIntakeService:
    """Dependency provider for VideoIntakeService."""
    return VideoIntakeService(
        repository=video_repository,
        youtube_service=youtube_service,
    )


@lru_cache()
def get_caption_service() -> CaptionService:
    """Dependency provider for CaptionService."""
    return CaptionService()


@lru_cache()
def get_audio_service() -> AudioService:
    """Dependency provider for AudioService."""
    return AudioService()


@lru_cache()
def get_speech_to_text_service() -> ISpeechToTextService:
    """Dependency provider for Speech-to-Text service."""
    return GoogleCloudSpeechToTextService()


@lru_cache()
def get_transcript_normalizer() -> TranscriptNormalizer:
    """Dependency provider for TranscriptNormalizer."""
    return TranscriptNormalizer()


@lru_cache()
def get_media_download_service() -> MediaDownloadService:
    """Dependency provider for MediaDownloadService."""
    return MediaDownloadService()


@lru_cache()
def get_scene_detection_service() -> SceneDetectionService:
    """Dependency provider for SceneDetectionService."""
    return SceneDetectionService()


@lru_cache()
def get_frame_extraction_service() -> FrameExtractionService:
    """Dependency provider for FrameExtractionService."""
    return FrameExtractionService()


@lru_cache()
def get_transcript_alignment_service() -> TranscriptAlignmentService:
    """Dependency provider for TranscriptAlignmentService."""
    return TranscriptAlignmentService()


@lru_cache()
def get_scene_merge_service() -> SceneMergeService:
    """Dependency provider for SceneMergeService."""
    return SceneMergeService()


@lru_cache()
def get_gemini_scene_analysis_service() -> GeminiSceneAnalysisService:
    """Dependency provider for GeminiSceneAnalysisService."""
    return GeminiSceneAnalysisService()


@lru_cache()
def get_gemini_detection_service() -> GeminiContentDetectionService:
    """Dependency provider for GeminiContentDetectionService."""
    return GeminiContentDetectionService()


@lru_cache()
def get_gemini_narrative_service() -> GeminiNarrativeService:
    """Dependency provider for GeminiNarrativeService."""
    return GeminiNarrativeService()


def get_gemini_adaptation_service() -> GeminiAdaptationPlannerService:
    """Dependency provider for GeminiAdaptationPlannerService."""
    return GeminiAdaptationPlannerService()


def get_video_intake_agent(
    video_repository: IVideoRepository = Depends(get_video_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    caption_service: CaptionService = Depends(get_caption_service),
    audio_service: AudioService = Depends(get_audio_service),
    stt_service: ISpeechToTextService = Depends(get_speech_to_text_service),
    normalizer: TranscriptNormalizer = Depends(get_transcript_normalizer),
) -> VideoIntakeAgent:
    """Dependency provider for VideoIntakeAgent."""
    return VideoIntakeAgent(
        video_repository=video_repository,
        transcript_repository=transcript_repository,
        caption_service=caption_service,
        audio_service=audio_service,
        speech_service=stt_service,
        normalizer=normalizer,
    )


def get_scene_understanding_agent(
    video_repository: IVideoRepository = Depends(get_video_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    scene_repository: ISceneRepository = Depends(get_scene_repository),
    media_service: MediaDownloadService = Depends(get_media_download_service),
    detection_service: SceneDetectionService = Depends(get_scene_detection_service),
    frame_service: FrameExtractionService = Depends(get_frame_extraction_service),
    alignment_service: TranscriptAlignmentService = Depends(get_transcript_alignment_service),
    merge_service: SceneMergeService = Depends(get_scene_merge_service),
    gemini_service: GeminiSceneAnalysisService = Depends(get_gemini_scene_analysis_service),
) -> SceneUnderstandingAgent:
    """Dependency provider for SceneUnderstandingAgent."""
    return SceneUnderstandingAgent(
        video_repository=video_repository,
        transcript_repository=transcript_repository,
        scene_repository=scene_repository,
        media_service=media_service,
        detection_service=detection_service,
        frame_service=frame_service,
        alignment_service=alignment_service,
        merge_service=merge_service,
        gemini_service=gemini_service,
    )


def get_movie_indexing_service(
    video_repository: IVideoRepository = Depends(get_video_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    scene_repository: ISceneRepository = Depends(get_scene_repository),
    ch_transcript_repository: IClickHouseTranscriptIndexRepository = Depends(
        get_clickhouse_transcript_repository
    ),
    ch_scene_repository: IClickHouseSceneIndexRepository = Depends(
        get_clickhouse_scene_repository
    ),
) -> MovieIndexingService:
    """Dependency provider for MovieIndexingService."""
    return MovieIndexingService(
        video_repository=video_repository,
        transcript_repository=transcript_repository,
        scene_repository=scene_repository,
        ch_transcript_repository=ch_transcript_repository,
        ch_scene_repository=ch_scene_repository,
    )


def get_movie_context_service(
    ch_scene_repository: IClickHouseSceneIndexRepository = Depends(
        get_clickhouse_scene_repository
    ),
) -> MovieContextService:
    """Dependency provider for MovieContextService."""
    return MovieContextService(
        scene_index_repository=ch_scene_repository,
    )


def get_movie_context_tools(
    context_service: MovieContextService = Depends(get_movie_context_service),
) -> MovieContextTools:
    """Dependency provider for Google ADK Agent MovieContextTools."""
    return MovieContextTools(
        movie_context_service=context_service,
    )


def get_audience_profile_service(
    profile_repository: IAudienceProfileRepository = Depends(get_audience_profile_repository),
) -> AudienceProfileService:
    """Dependency provider for AudienceProfileService."""
    return AudienceProfileService(
        profile_repository=profile_repository,
    )


def get_content_detection_agent(
    video_repository: IVideoRepository = Depends(get_video_repository),
    scene_repository: ISceneRepository = Depends(get_scene_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    audience_profile_repository: IAudienceProfileRepository = Depends(get_audience_profile_repository),
    content_detection_repository: IContentDetectionRepository = Depends(get_content_detection_repository),
    ch_detection_repository: IClickHouseContentDetectionIndexRepository = Depends(get_clickhouse_detection_repository),
    detection_service: GeminiContentDetectionService = Depends(get_gemini_detection_service),
    movie_context_service: MovieContextService = Depends(get_movie_context_service),
) -> ContentDetectionAgent:
    """Dependency provider for ContentDetectionAgent."""
    return ContentDetectionAgent(
        video_repository=video_repository,
        scene_repository=scene_repository,
        transcript_repository=transcript_repository,
        audience_profile_repository=audience_profile_repository,
        content_detection_repository=content_detection_repository,
        clickhouse_detection_repository=ch_detection_repository,
        detection_service=detection_service,
        movie_context_service=movie_context_service,
    )


def get_content_detection_service(
    video_repository: IVideoRepository = Depends(get_video_repository),
    content_detection_repository: IContentDetectionRepository = Depends(get_content_detection_repository),
    agent: ContentDetectionAgent = Depends(get_content_detection_agent),
) -> ContentDetectionService:
    """Dependency provider for ContentDetectionService."""
    return ContentDetectionService(
        video_repository=video_repository,
        content_detection_repository=content_detection_repository,
        content_detection_agent=agent,
    )


def get_narrative_understanding_agent(
    video_repository: IVideoRepository = Depends(get_video_repository),
    scene_repository: ISceneRepository = Depends(get_scene_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    audience_profile_repository: IAudienceProfileRepository = Depends(get_audience_profile_repository),
    content_detection_repository: IContentDetectionRepository = Depends(get_content_detection_repository),
    narrative_repository: INarrativeAnalysisRepository = Depends(get_narrative_analysis_repository),
    ch_narrative_repository: IClickHouseNarrativeIndexRepository = Depends(get_clickhouse_narrative_repository),
    narrative_service: GeminiNarrativeService = Depends(get_gemini_narrative_service),
    movie_context_service: MovieContextService = Depends(get_movie_context_service),
) -> NarrativeUnderstandingAgent:
    """Dependency provider for NarrativeUnderstandingAgent."""
    return NarrativeUnderstandingAgent(
        video_repository=video_repository,
        scene_repository=scene_repository,
        transcript_repository=transcript_repository,
        audience_profile_repository=audience_profile_repository,
        content_detection_repository=content_detection_repository,
        narrative_analysis_repository=narrative_repository,
        clickhouse_narrative_repository=ch_narrative_repository,
        narrative_service=narrative_service,
        movie_context_service=movie_context_service,
    )


def get_narrative_analysis_service(
    agent: NarrativeUnderstandingAgent = Depends(get_narrative_understanding_agent),
    narrative_repository: INarrativeAnalysisRepository = Depends(get_narrative_analysis_repository),
    video_repository: IVideoRepository = Depends(get_video_repository),
) -> NarrativeAnalysisService:
    """Dependency provider for NarrativeAnalysisService."""
    return NarrativeAnalysisService(
        agent=agent,
        narrative_repository=narrative_repository,
        video_repository=video_repository,
    )


def get_adaptation_planner_agent(
    video_repository: IVideoRepository = Depends(get_video_repository),
    scene_repository: ISceneRepository = Depends(get_scene_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    audience_profile_repository: IAudienceProfileRepository = Depends(get_audience_profile_repository),
    content_detection_repository: IContentDetectionRepository = Depends(get_content_detection_repository),
    narrative_repository: INarrativeAnalysisRepository = Depends(get_narrative_analysis_repository),
    adaptation_repository: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
    ch_adaptation_repository: IClickHouseAdaptationPlanIndexRepository = Depends(get_clickhouse_adaptation_repository),
    adaptation_service: GeminiAdaptationPlannerService = Depends(get_gemini_adaptation_service),
    movie_context_service: MovieContextService = Depends(get_movie_context_service),
) -> AdaptationPlannerAgent:
    """Dependency provider for AdaptationPlannerAgent."""
    return AdaptationPlannerAgent(
        video_repository=video_repository,
        scene_repository=scene_repository,
        transcript_repository=transcript_repository,
        audience_profile_repository=audience_profile_repository,
        content_detection_repository=content_detection_repository,
        narrative_analysis_repository=narrative_repository,
        adaptation_plan_repository=adaptation_repository,
        clickhouse_adaptation_repository=ch_adaptation_repository,
        adaptation_service=adaptation_service,
        movie_context_service=movie_context_service,
    )


def get_adaptation_planning_service(
    agent: AdaptationPlannerAgent = Depends(get_adaptation_planner_agent),
    plan_repository: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
) -> AdaptationPlanningService:
    """Dependency provider for AdaptationPlanningService."""
    return AdaptationPlanningService(
        agent=agent,
        plan_repository=plan_repository,
    )


def get_adaptation_execution_repository() -> IAdaptationExecutionRepository:
    """Dependency provider for persistent Firestore adaptation execution repository."""
    return _firestore_execution_repo


@lru_cache()
def get_media_storage_service() -> MediaStorageService:
    """Dependency provider for MediaStorageService."""
    return MediaStorageService()


@lru_cache()
def get_media_access_service(
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> "MediaAccessService":
    """Dependency provider for MediaAccessService."""
    from app.services.media_access_service import MediaAccessService
    return MediaAccessService(storage_service=storage_service)


def get_audio_extraction_service(
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> AudioExtractionService:
    """Dependency provider for AudioExtractionService."""
    return AudioExtractionService(storage_service=storage_service)


@lru_cache()
def get_speaker_reference_service() -> SpeakerReferenceService:
    """Dependency provider for SpeakerReferenceService."""
    return SpeakerReferenceService()


def get_voice_match_service(
    speaker_reference_service: SpeakerReferenceService = Depends(get_speaker_reference_service),
) -> VoiceMatchService:
    """Dependency provider for VoiceMatchService."""
    return VoiceMatchService(speaker_reference_service=speaker_reference_service)


@lru_cache()
def get_speech_generation_service() -> SpeechGenerationService:
    """Dependency provider for SpeechGenerationService."""
    return SpeechGenerationService()


@lru_cache()
def get_audio_timing_service() -> AudioTimingService:
    """Dependency provider for AudioTimingService."""
    return AudioTimingService()


@lru_cache()
def get_audio_replacement_service() -> AudioReplacementService:
    """Dependency provider for AudioReplacementService."""
    return AudioReplacementService()


@lru_cache()
def get_audio_preview_service() -> AudioPreviewService:
    """Dependency provider for AudioPreviewService."""
    return AudioPreviewService()


@lru_cache()
def get_audio_adaptation_validator() -> AudioAdaptationValidator:
    """Dependency provider for AudioAdaptationValidator."""
    return AudioAdaptationValidator()


def get_audio_adaptation_executor(
    video_repository: IVideoRepository = Depends(get_video_repository),
    adaptation_repository: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
    execution_repository: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
    scene_repository: ISceneRepository = Depends(get_scene_repository),
    narrative_repository: INarrativeAnalysisRepository = Depends(get_narrative_analysis_repository),
    transcript_repository: ITranscriptRepository = Depends(get_transcript_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
    extraction_service: AudioExtractionService = Depends(get_audio_extraction_service),
    speech_service: SpeechGenerationService = Depends(get_speech_generation_service),
    voice_match_service: VoiceMatchService = Depends(get_voice_match_service),
    timing_service: AudioTimingService = Depends(get_audio_timing_service),
    replacement_service: AudioReplacementService = Depends(get_audio_replacement_service),
    preview_service: AudioPreviewService = Depends(get_audio_preview_service),
    validator: AudioAdaptationValidator = Depends(get_audio_adaptation_validator),
) -> AudioAdaptationExecutor:
    """Dependency provider for AudioAdaptationExecutor."""
    return AudioAdaptationExecutor(
        video_repository=video_repository,
        adaptation_plan_repository=adaptation_repository,
        execution_repository=execution_repository,
        scene_repository=scene_repository,
        narrative_repository=narrative_repository,
        transcript_repository=transcript_repository,
        storage_service=storage_service,
        extraction_service=extraction_service,
        speech_service=speech_service,
        voice_match_service=voice_match_service,
        timing_service=timing_service,
        replacement_service=replacement_service,
        preview_service=preview_service,
        validator=validator,
    )


def get_visual_generation_spec_repository() -> IVisualGenerationSpecRepository:
    """Dependency provider for persistent Firestore visual generation spec repository."""
    return _firestore_visual_spec_repo


@lru_cache()
def get_visual_clip_extraction_service() -> VisualClipExtractionService:
    """Dependency provider for VisualClipExtractionService."""
    return VisualClipExtractionService()


@lru_cache()
def get_reference_frame_service() -> ReferenceFrameService:
    """Dependency provider for ReferenceFrameService."""
    return ReferenceFrameService()


@lru_cache()
def get_visual_spec_validator() -> VisualSpecValidator:
    """Dependency provider for VisualSpecValidator."""
    return VisualSpecValidator()


def get_source_media_cache_service(
    video_repo: IVideoRepository = Depends(get_video_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> SourceMediaCacheService:
    """Dependency provider for SourceMediaCacheService."""
    return SourceMediaCacheService(
        video_repo=video_repo,
        storage_service=storage_service,
    )


def get_visual_preparation_service(
    adaptation_repo: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
    video_repo: IVideoRepository = Depends(get_video_repository),
    scene_repo: ISceneRepository = Depends(get_scene_repository),
    narrative_repo: INarrativeAnalysisRepository = Depends(get_narrative_analysis_repository),
    visual_spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
    clip_extraction_service: VisualClipExtractionService = Depends(get_visual_clip_extraction_service),
    reference_frame_service: ReferenceFrameService = Depends(get_reference_frame_service),
    validator: VisualSpecValidator = Depends(get_visual_spec_validator),
    source_media_cache: SourceMediaCacheService = Depends(get_source_media_cache_service),
) -> VisualPreparationService:
    """Dependency provider for VisualPreparationService."""
    return VisualPreparationService(
        adaptation_repo=adaptation_repo,
        video_repo=video_repo,
        scene_repo=scene_repo,
        narrative_repo=narrative_repo,
        visual_spec_repo=visual_spec_repo,
        storage_service=storage_service,
        clip_extraction_service=clip_extraction_service,
        reference_frame_service=reference_frame_service,
        validator=validator,
        source_media_cache=source_media_cache,
    )


def get_adaptation_render_repository() -> IAdaptationRenderRepository:
    """Dependency provider for persistent Firestore adaptation render repository."""
    return _firestore_render_repo


@lru_cache()
def get_full_render_validator() -> FullRenderValidator:
    """Dependency provider for FullRenderValidator."""
    return FullRenderValidator()


def get_full_render_service(
    render_repo: IAdaptationRenderRepository = Depends(get_adaptation_render_repository),
    execution_repo: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
    video_repo: IVideoRepository = Depends(get_video_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
    validator: FullRenderValidator = Depends(get_full_render_validator),
    source_media_cache: SourceMediaCacheService = Depends(get_source_media_cache_service),
) -> FullRenderService:
    """Dependency provider for FullRenderService."""
    return FullRenderService(
        render_repo=render_repo,
        execution_repo=execution_repo,
        video_repo=video_repo,
        storage_service=storage_service,
        validator=validator,
        source_media_cache=source_media_cache,
    )


@lru_cache()
def get_visual_frame_sampling_service(
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> VisualFrameSamplingService:
    """Dependency provider for VisualFrameSamplingService."""
    return VisualFrameSamplingService(storage_service=storage_service)


@lru_cache()
def get_gemini_visual_interval_service() -> GeminiVisualIntervalService:
    """Dependency provider for GeminiVisualIntervalService."""
    return GeminiVisualIntervalService()


def get_visual_interval_refinement_service(
    spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
    sampling_service: VisualFrameSamplingService = Depends(get_visual_frame_sampling_service),
    gemini_service: GeminiVisualIntervalService = Depends(get_gemini_visual_interval_service),
    source_media_cache: SourceMediaCacheService = Depends(get_source_media_cache_service),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> VisualIntervalRefinementService:
    """Dependency provider for VisualIntervalRefinementService."""
    return VisualIntervalRefinementService(
        spec_repo=spec_repo,
        sampling_service=sampling_service,
        gemini_service=gemini_service,
        source_media_cache=source_media_cache,
        storage_service=storage_service,
    )


def get_visual_adaptation_execution_repository() -> IVisualAdaptationExecutionRepository:
    """Dependency provider for persistent Firestore visual adaptation execution repository."""
    return _firestore_visual_execution_repo


def get_visual_render_repository() -> IVisualRenderRepository:
    """Dependency provider for persistent Firestore visual adaptation render repository."""
    return _firestore_visual_render_repo


@lru_cache()
def get_black_frame_detector() -> BlackFrameDetector:
    """Dependency provider for BlackFrameDetector."""
    return BlackFrameDetector()


@lru_cache()
def get_visual_conditioning_selector() -> VisualConditioningSelector:
    """Dependency provider for VisualConditioningSelector."""
    return VisualConditioningSelector()


@lru_cache()
def get_motion_storyboard_service() -> MotionStoryboardService:
    """Dependency provider for MotionStoryboardService."""
    return MotionStoryboardService()


@lru_cache()
def get_visual_keyframe_planner() -> VisualKeyframePlanner:
    """Dependency provider for VisualKeyframePlanner."""
    return VisualKeyframePlanner()


@lru_cache()
def get_visual_generation_prompt_builder() -> VisualGenerationPromptBuilder:
    """Dependency provider for VisualGenerationPromptBuilder."""
    return VisualGenerationPromptBuilder()


@lru_cache()
def get_visual_generation_provider_dep() -> IVisualGenerationProvider:
    """Dependency provider for VisualGenerationProvider."""
    return get_visual_generation_provider()


@lru_cache()
def get_visual_adaptation_validator() -> VisualAdaptationValidator:
    """Dependency provider for VisualAdaptationValidator."""
    return VisualAdaptationValidator()


@lru_cache()
def get_generated_clip_timing_service() -> GeneratedClipTimingService:
    """Dependency provider for GeneratedClipTimingService."""
    return GeneratedClipTimingService()


def get_visual_adaptation_executor(
    plan_repo: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
    spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
    source_media_cache: SourceMediaCacheService = Depends(get_source_media_cache_service),
    refinement_service: VisualIntervalRefinementService = Depends(get_visual_interval_refinement_service),
    black_frame_detector: BlackFrameDetector = Depends(get_black_frame_detector),
    conditioning_selector: VisualConditioningSelector = Depends(get_visual_conditioning_selector),
    storyboard_service: MotionStoryboardService = Depends(get_motion_storyboard_service),
    keyframe_planner: VisualKeyframePlanner = Depends(get_visual_keyframe_planner),
    prompt_builder: VisualGenerationPromptBuilder = Depends(get_visual_generation_prompt_builder),
    timing_service: GeneratedClipTimingService = Depends(get_generated_clip_timing_service),
    provider: IVisualGenerationProvider = Depends(get_visual_generation_provider_dep),
    validator: VisualAdaptationValidator = Depends(get_visual_adaptation_validator),
) -> VisualAdaptationExecutor:
    """Dependency provider for VisualAdaptationExecutor."""
    return VisualAdaptationExecutor(
        plan_repo=plan_repo,
        spec_repo=spec_repo,
        execution_repo=execution_repo,
        storage_service=storage_service,
        source_media_cache=source_media_cache,
        refinement_service=refinement_service,
        black_frame_detector=black_frame_detector,
        conditioning_selector=conditioning_selector,
        storyboard_service=storyboard_service,
        keyframe_planner=keyframe_planner,
        prompt_builder=prompt_builder,
        timing_service=timing_service,
        provider=provider,
        validator=validator,
    )


@lru_cache()
def get_visual_timing_service() -> VisualTimingService:
    """Dependency provider for VisualTimingService."""
    return VisualTimingService()


@lru_cache()
def get_visual_full_render_validator() -> VisualFullRenderValidator:
    """Dependency provider for VisualFullRenderValidator."""
    return VisualFullRenderValidator()


def get_visual_full_render_service(
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
    render_repo: IVisualRenderRepository = Depends(get_visual_render_repository),
    plan_repo: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
    source_media_cache: SourceMediaCacheService = Depends(get_source_media_cache_service),
    timing_service: VisualTimingService = Depends(get_visual_timing_service),
    validator: VisualFullRenderValidator = Depends(get_visual_full_render_validator),
) -> VisualFullRenderService:
    """Dependency provider for VisualFullRenderService."""
    return VisualFullRenderService(
        execution_repo=execution_repo,
        render_repo=render_repo,
        plan_repo=plan_repo,
        storage_service=storage_service,
        source_media_cache=source_media_cache,
        timing_service=timing_service,
        validator=validator,
    )


@lru_cache()
def get_job_repository() -> IJobRepository:
    """Dependency provider for IJobRepository."""
    return _firestore_job_repo


@lru_cache()
def get_job_event_repository() -> IJobEventRepository:
    """Dependency provider for IJobEventRepository."""
    return _firestore_job_event_repo


@lru_cache()
def get_job_event_service() -> JobEventService:
    """Dependency provider for singleton JobEventService."""
    return _job_event_service


def get_job_orchestrator(
    job_repo: IJobRepository = Depends(get_job_repository),
    event_service: JobEventService = Depends(get_job_event_service),
    video_repo: IVideoRepository = Depends(get_video_repository),
    transcript_repo: ITranscriptRepository = Depends(get_transcript_repository),
    scene_repo: ISceneRepository = Depends(get_scene_repository),
    detection_repo: IContentDetectionRepository = Depends(get_content_detection_repository),
    narrative_repo: INarrativeAnalysisRepository = Depends(get_narrative_analysis_repository),
    plan_repo: IAdaptationPlanRepository = Depends(get_adaptation_plan_repository),
    audio_execution_repo: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
    visual_execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
    visual_spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
    render_repo: IAdaptationRenderRepository = Depends(get_adaptation_render_repository),
    visual_render_repo: IVisualRenderRepository = Depends(get_visual_render_repository),
    video_intake_service: VideoIntakeService = Depends(get_video_intake_service),
    source_media_cache: SourceMediaCacheService = Depends(get_source_media_cache_service),
    video_intake_agent: VideoIntakeAgent = Depends(get_video_intake_agent),
    scene_agent: SceneUnderstandingAgent = Depends(get_scene_understanding_agent),
    indexing_service: MovieIndexingService = Depends(get_movie_indexing_service),
    detection_service: ContentDetectionService = Depends(get_content_detection_service),
    narrative_service: NarrativeAnalysisService = Depends(get_narrative_analysis_service),
    planning_service: AdaptationPlanningService = Depends(get_adaptation_planning_service),
    audio_executor: AudioAdaptationExecutor = Depends(get_audio_adaptation_executor),
    visual_prep_service: VisualPreparationService = Depends(get_visual_preparation_service),
    refinement_service: VisualIntervalRefinementService = Depends(get_visual_interval_refinement_service),
    visual_executor: VisualAdaptationExecutor = Depends(get_visual_adaptation_executor),
    visual_render_service: VisualFullRenderService = Depends(get_visual_full_render_service),
    full_render_service: FullRenderService = Depends(get_full_render_service),
) -> SafeCutJobOrchestrator:
    """Dependency provider for SafeCutJobOrchestrator."""
    return SafeCutJobOrchestrator(
        job_repo=job_repo,
        event_service=event_service,
        video_repo=video_repo,
        transcript_repo=transcript_repo,
        scene_repo=scene_repo,
        detection_repo=detection_repo,
        narrative_repo=narrative_repo,
        plan_repo=plan_repo,
        audio_execution_repo=audio_execution_repo,
        visual_execution_repo=visual_execution_repo,
        visual_spec_repo=visual_spec_repo,
        render_repo=render_repo,
        visual_render_repo=visual_render_repo,
        video_intake_service=video_intake_service,
        source_media_cache=source_media_cache,
        video_intake_agent=video_intake_agent,
        scene_agent=scene_agent,
        indexing_service=indexing_service,
        detection_service=detection_service,
        narrative_service=narrative_service,
        planning_service=planning_service,
        audio_executor=audio_executor,
        visual_prep_service=visual_prep_service,
        refinement_service=refinement_service,
        visual_executor=visual_executor,
        visual_render_service=visual_render_service,
        full_render_service=full_render_service,
    )






