import asyncio
import time
from typing import Optional, Dict, Any, Callable
from app.agents.base import BaseAgent
from app.agents.interfaces import AgentContext, AgentExecutionResult
from app.models.transcript import (
    Transcript,
    TranscriptionMethod,
    TranscriptionStatus,
)
from app.models.enums import VideoStatus
from app.repositories.interfaces.video_repository import IVideoRepository
from app.repositories.interfaces.transcript_repository import ITranscriptRepository
from app.services.caption_service import CaptionService, CaptionResult
from app.services.audio_service import AudioService
from app.services.speech_to_text_service import ISpeechToTextService, GoogleCloudSpeechToTextService
from app.services.transcript_normalizer import TranscriptNormalizer
from app.services.media_storage_service import MediaStorageService
from app.core.exceptions import (
    VideoNotFoundError,
    TranscriptionError,
    AudioExtractionError,
    AudioTranscriptionError,
    CaptionUnavailableError,
    CaptionTransientNetworkError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

SYSTEM_PROMPT = """You are the SafeCut Video Intake Agent.

Your responsibility is to transform an imported video into a reliable timestamped transcript.

Use available tools rather than guessing.

Prefer existing reliable timestamped captions when available.

If captions are unavailable or transiently fail, use the configured speech-to-text pipeline.

Never fabricate speech, timestamps, language, or metadata.

Your output must be suitable for later scene understanding and content analysis agents."""


class VideoIntakeAgent(BaseAgent):
    """
    Google ADK Agent responsible for orchestrating video intake transcription:
    1. Checks if a valid transcript already exists (for retry efficiency)
    2. Validates imported video presence and metadata
    3. Evaluates reliable manual and auto-generated captions with retry & transient error resilience
    4. Seamlessly falls back to audio extraction + Google Cloud Speech-to-Text when necessary
    5. Normalizes and persists timestamped transcripts in the repository
    """

    def __init__(
        self,
        video_repository: IVideoRepository,
        transcript_repository: ITranscriptRepository,
        caption_service: Optional[CaptionService] = None,
        audio_service: Optional[AudioService] = None,
        speech_service: Optional[ISpeechToTextService] = None,
        normalizer: Optional[TranscriptNormalizer] = None,
        media_storage_service: Optional[MediaStorageService] = None,
        name: str = "VideoIntakeAgent",
        model: Optional[str] = None,
    ) -> None:
        super().__init__(name=name, model=model)
        self.video_repository = video_repository
        self.transcript_repository = transcript_repository
        self.caption_service = caption_service or CaptionService()
        self.audio_service = audio_service or AudioService()
        self.speech_service = speech_service or GoogleCloudSpeechToTextService()
        self.normalizer = normalizer or TranscriptNormalizer()
        self.media_storage_service = media_storage_service
        self.system_prompt = SYSTEM_PROMPT

    async def run(
        self,
        video_id: str,
        on_progress: Optional[Callable[[str], Any]] = None,
    ) -> Transcript:
        """
        Main execution workflow of the VideoIntakeAgent for a given video_id.
        Follows the prompt guidelines and service orchestration.
        """
        start_time = time.perf_counter()
        logger.info(f"[{self.name}] Beginning intake transcription for video_id={video_id}")

        # 0. Check whether a valid transcript already exists (e.g. on job retries)
        existing_transcript = await self.transcript_repository.get_by_video_id(video_id)
        if existing_transcript and existing_transcript.segments:
            logger.info(
                f"[{self.name}] Reusing existing transcript for video_id={video_id} "
                f"({len(existing_transcript.segments)} segments, method={existing_transcript.method})"
            )
            await self.video_repository.update_status(video_id, VideoStatus.TRANSCRIBED)
            return existing_transcript

        # 1. Verify imported video exists
        video_record = await self.video_repository.get_by_id(video_id)
        if not video_record:
            logger.error(f"[{self.name}] Video not found: video_id={video_id}")
            raise VideoNotFoundError(video_id)

        # Update status to TRANSCRIBING
        await self.video_repository.update_status(video_id, VideoStatus.TRANSCRIBING)

        try:
            transcript: Transcript
            caption_result: Optional[CaptionResult] = None

            # Callback for caption download retries
            async def _on_caption_retry(attempt: int, exc: Exception, delay: float) -> None:
                logger.warning(
                    f"[{self.name}] Caption retry attempt {attempt} for video_id={video_id}: {exc}"
                )
                if on_progress:
                    res = on_progress("Caption connection interrupted — retrying…")
                    if asyncio.iscoroutine(res):
                        await res

            # 2. Check available captions / subtitles
            if on_progress:
                res = on_progress("Checking available captions…")
                if asyncio.iscoroutine(res):
                    await res

            try:
                caption_result = await self.caption_service.get_captions(
                    video_record.source_url,
                    on_retry=_on_caption_retry,
                )
            except (CaptionUnavailableError, CaptionTransientNetworkError) as cap_err:
                logger.warning(
                    f"[{self.name}] Caption check returned {type(cap_err).__name__} for video_id={video_id}: {cap_err}"
                )
                caption_result = CaptionResult(available=False)
            except Exception as cap_err:
                logger.warning(
                    f"[{self.name}] Unexpected error during caption retrieval for video_id={video_id}: {cap_err}"
                )
                caption_result = CaptionResult(available=False)

            logger.info(
                f"[{self.name}] Caption check result: video_id={video_id}, "
                f"available={caption_result.available if caption_result else False}, "
                f"is_manual={caption_result.is_manual if caption_result else False}, "
                f"lang={caption_result.language if caption_result else 'none'}"
            )

            # 3. If captions available, use captions path
            if caption_result and caption_result.available and caption_result.raw_segments:
                selected_path = "captions"
                logger.info(f"[{self.name}] Selected transcription path: '{selected_path}' for video_id={video_id}")

                transcript = self.normalizer.normalize_segments(
                    raw_segments=caption_result.raw_segments,
                    video_id=video_id,
                    language=caption_result.language,
                    method=TranscriptionMethod.CAPTIONS,
                    raw_metadata={
                        "track_name": caption_result.track_name,
                        "is_manual": caption_result.is_manual,
                    },
                )

            # 4. Otherwise, seamlessly fall back to audio extraction + speech-to-text pipeline
            else:
                selected_path = "speech_to_text"
                logger.info(
                    f"[{self.name}] Captions unavailable or failed for video_id={video_id}. "
                    f"Falling back to: '{selected_path}' (Audio extraction + STT)"
                )
                if on_progress:
                    res = on_progress("Captions unavailable — transcribing audio instead…")
                    if asyncio.iscoroutine(res):
                        await res

                try:
                    # Prefer GCS-stored copy over re-downloading from source URL
                    audio_source = video_record.source_url
                    if video_record.object_path and self.media_storage_service:
                        try:
                            local_path = self.media_storage_service.download_if_needed(video_record.object_path)
                            logger.info(
                                f"[{self.name}] Using GCS-staged local copy for audio extraction: "
                                f"{local_path} (video_id={video_id})"
                            )
                            audio_source = local_path
                        except Exception as gcs_err:
                            logger.warning(
                                f"[{self.name}] GCS download failed for video_id={video_id}, "
                                f"falling back to source URL: {gcs_err}"
                            )

                    async with self.audio_service.extract_speech_audio(audio_source, video_id) as audio_path:
                        stt_result = await self.speech_service.transcribe_audio(audio_path=audio_path)

                    logger.info(
                        f"[{self.name}] Speech-to-Text completed for video_id={video_id}. "
                        f"Detected language={stt_result.language}, raw_segments={len(stt_result.raw_segments)}"
                    )

                    transcript = self.normalizer.normalize_segments(
                        raw_segments=stt_result.raw_segments,
                        video_id=video_id,
                        language=stt_result.language,
                        method=TranscriptionMethod.SPEECH_TO_TEXT,
                        raw_metadata={"confidence": stt_result.confidence},
                    )
                except (AudioExtractionError, TranscriptionError):
                    raise
                except Exception as stt_err:
                    logger.error(f"[{self.name}] Audio transcription fallback failed: {stt_err}", exc_info=True)
                    raise AudioTranscriptionError(
                        message=f"Audio transcription fallback failed: {stt_err}",
                        details={"video_id": video_id, "error": str(stt_err)},
                    ) from stt_err


            # 5. Persist transcript in repository
            saved_transcript = await self.transcript_repository.save(transcript)

            # 6. Update video processing state
            await self.video_repository.update_status(video_id, VideoStatus.TRANSCRIBED)

            elapsed = time.perf_counter() - start_time
            logger.info(
                f"[{self.name}] Completed transcription for video_id={video_id}: "
                f"path={transcript.method.value}, language={transcript.language}, "
                f"segment_count={len(transcript.segments)}, duration={elapsed:.2f}s"
            )

            return saved_transcript

        except Exception as e:
            elapsed = time.perf_counter() - start_time
            logger.error(
                f"[{self.name}] Transcription failed for video_id={video_id} after {elapsed:.2f}s: {e}",
                exc_info=True,
            )
            # Check if video previously had valid transcript before marking as FAILED
            has_previous_transcript = await self.transcript_repository.exists_by_video_id(video_id)
            if not has_previous_transcript:
                await self.video_repository.update_status(
                    video_id=video_id,
                    status=VideoStatus.FAILED,
                    error_message=str(e),
                )
            if isinstance(e, (VideoNotFoundError, TranscriptionError, AudioExtractionError, AudioTranscriptionError)):
                raise
            raise TranscriptionError(
                message=f"Failed to transcribe video '{video_id}': {str(e)}",
                details={"video_id": video_id, "error": str(e)},
            ) from e

    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """Implements BaseAgent interface for Google ADK execution framework."""
        try:
            transcript = await self.run(context.video_id)
            return AgentExecutionResult(
                agent_name=self.name,
                success=True,
                summary=f"Transcribed {len(transcript.segments)} segments via {transcript.method.value}.",
                logs=[f"Transcription completed for video {context.video_id}"],
            )
        except Exception as e:
            return AgentExecutionResult(
                agent_name=self.name,
                success=False,
                summary=f"Intake transcription failed: {str(e)}",
                logs=[str(e)],
            )
