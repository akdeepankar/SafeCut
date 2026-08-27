from datetime import datetime, timezone
import os
from fastapi import APIRouter, Depends, Query, HTTPException, status
from fastapi.responses import FileResponse
from typing import Optional, Any
from app.config.settings import settings

from app.models.enums import HumanReviewAction, HumanReviewStatus
from app.models.visual_execution import (
    VisualAdaptationExecution,
    ExecuteVisualResponse,
    VisualReviewRequest,
)
from app.services.visual_adaptation_executor import VisualAdaptationExecutor
from app.repositories.interfaces.visual_execution_repository import IVisualAdaptationExecutionRepository
from app.services.media_storage_service import MediaStorageService
from app.api.deps import (
    get_visual_adaptation_executor,
    get_visual_adaptation_execution_repository,
    get_media_storage_service,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["Visual Adaptation Execution"])


@router.post(
    "/adaptations/{plan_id}/execute-visual",
    response_model=ExecuteVisualResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute visual generation and validation for an active visual adaptation plan",
)
async def execute_visual_adaptation(
    plan_id: str,
    force: bool = Query(False, description="Whether to force a new execution even if a completed one exists"),
    executor: VisualAdaptationExecutor = Depends(get_visual_adaptation_executor),
) -> ExecuteVisualResponse:
    """
    Executes the visual generation and validation pipeline:
    - Loads active plan and VisualGenerationSpec
    - Refines action interval and detects black tail frames to compute effective window
    - Builds structured MotionStoryboard and intermediate keyframe plan
    - Extracts source generation clip & reference frames
    - Constructs action-first prompts distinguishing ACTION_TRANSFORMATION from APPEARANCE_PRESERVATION
    - Submits generation to VisualGenerationProvider (Vertex AI Veo / Synthetic)
    - Validates output using media probing, body motion detection, and Gemini Vertex AI multimodal checks
    - Retries up to 3 times with corrective feedback if needed
    - Escalates to HUMAN_REVIEW if provider is unable to perform action transformation
    - Generates contextual review preview
    - Persists execution metadata in Firestore
    """
    execution = await executor.execute_visual_adaptation(
        plan_id=plan_id,
        force=force,
    )
    return ExecuteVisualResponse(
        plan_id=execution.plan_id,
        spec_id=execution.spec_id,
        execution_id=execution.execution_id,
        status=execution.status,
        effective_generation_start_ms=execution.effective_generation_start_ms,
        effective_generation_end_ms=execution.effective_generation_end_ms,
        generated_duration_ms=execution.generated_duration_ms,
        provider=execution.provider,
        model=execution.model,
        location=execution.location,
        generation_goal=execution.generation_goal,
        generation_mode=execution.generation_mode,
        supported_generation_modes=execution.supported_generation_modes,
        selected_generation_mode=execution.selected_generation_mode or execution.generation_mode,
        conditioning_first_frame_ms=execution.conditioning_first_frame_ms,
        conditioning_last_frame_ms=execution.conditioning_last_frame_ms,
        conditioning_reference_frame_ms=execution.conditioning_reference_frame_ms,
        provider_requested_duration_ms=execution.provider_requested_duration_ms,
        provider_generated_duration_ms=execution.provider_generated_duration_ms,
        safecut_required_duration_ms=execution.safecut_required_duration_ms,
        selected_output_duration_ms=execution.selected_output_duration_ms,
        provider_output_path=execution.provider_output_path,
        selected_generated_clip_path=execution.selected_generated_clip_path,
        provider_suitable=execution.provider_suitable,
        failure_reason=execution.failure_reason,
        preview_url=execution.preview_url,
        validation_result=execution.validation_result,
    )


@router.get(
    "/adaptations/{plan_id}/visual-execution",
    response_model=VisualAdaptationExecution,
    summary="Get latest visual execution for an adaptation plan",
)
async def get_visual_execution_by_plan(
    plan_id: str,
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
) -> VisualAdaptationExecution:
    """Retrieves the latest visual execution for an adaptation plan."""
    found = await execution_repo.find_execution_by_plan_id(plan_id)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No visual execution found for plan '{plan_id}'.",
        )
    return found[1]


@router.get(
    "/visual-executions/{execution_id}",
    response_model=VisualAdaptationExecution,
    summary="Get visual execution details by execution_id",
)
async def get_visual_execution_by_id(
    execution_id: str,
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
) -> VisualAdaptationExecution:
    """Retrieves metadata of a specific visual adaptation execution."""
    found = await execution_repo.find_execution_by_id(execution_id)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual adaptation execution '{execution_id}' not found.",
        )
    return found[1]


@router.post(
    "/visual-executions/{execution_id}/review",
    response_model=VisualAdaptationExecution,
    summary="Submit human review approval or rejection for visual execution",
)
async def review_visual_execution(
    execution_id: str,
    review_req: VisualReviewRequest,
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
) -> VisualAdaptationExecution:
    """
    Submits a human review decision (APPROVE or REJECT) for a visual execution:
    - Sets human_review_status, human_review_note, human_reviewed_at
    - Sets render_approved = True (if APPROVE) or False (if REJECT)
    - Preserves historical automatic validation results and status
    - Persists updated execution document to Firestore
    """
    found = await execution_repo.find_execution_by_id(execution_id)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual adaptation execution '{execution_id}' not found.",
        )
    video_id, execution = found

    now = datetime.now(timezone.utc)
    if review_req.action == HumanReviewAction.APPROVE:
        execution.human_review_status = HumanReviewStatus.APPROVED
        execution.human_review_note = review_req.note
        execution.human_reviewed_at = now
        execution.render_approved = True
        logger.info(f"[VisualExecutionReview] Execution '{execution_id}' approved for rendering: {review_req.note}")
    else:
        execution.human_review_status = HumanReviewStatus.REJECTED
        execution.human_review_note = review_req.note
        execution.human_reviewed_at = now
        execution.render_approved = False
        logger.info(f"[VisualExecutionReview] Execution '{execution_id}' rejected: {review_req.note}")

    execution.updated_at = now
    await execution_repo.save_execution(video_id, execution)
    return execution



@router.get(
    "/visual-executions/{execution_id}/preview",
    summary="Stream contextual review preview video for visual execution",
)
async def get_visual_execution_preview(
    execution_id: str,
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """Streams the rendered preview MP4 file for a given visual execution or redirects to GCS."""
    found = await execution_repo.find_execution_by_id(execution_id)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual adaptation execution '{execution_id}' not found.",
        )
    _, execution = found
    if not execution.preview_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview video path not set for execution '{execution_id}'.",
        )

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or execution.preview_path.startswith("projects/"):
        from fastapi.responses import RedirectResponse
        signed_url = storage_service.generate_access_url(execution.preview_path, expiration_mins=30)
        return RedirectResponse(url=signed_url)

    if not os.path.exists(execution.preview_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview video not found on disk for execution '{execution_id}'.",
        )
    return FileResponse(
        path=execution.preview_path,
        media_type="video/mp4",
        filename=f"preview_{execution_id}.mp4",
    )


@router.get(
    "/visual-executions/{execution_id}/generated-video",
    summary="Stream raw generated video output for visual execution",
)
async def get_visual_execution_generated_video(
    execution_id: str,
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """Streams the raw generated MP4 file from AI video generation or redirects to GCS."""
    found = await execution_repo.find_execution_by_id(execution_id)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual adaptation execution '{execution_id}' not found.",
        )
    _, execution = found
    if not execution.generated_video_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Generated video path not set for execution '{execution_id}'.",
        )

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or execution.generated_video_path.startswith("projects/"):
        from fastapi.responses import RedirectResponse
        signed_url = storage_service.generate_access_url(execution.generated_video_path, expiration_mins=30)
        return RedirectResponse(url=signed_url)

    if not os.path.exists(execution.generated_video_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Generated video file not found on disk for execution '{execution_id}'.",
        )
    return FileResponse(
        path=execution.generated_video_path,
        media_type="video/mp4",
        filename=f"generated_{execution_id}.mp4",
    )


from typing import List

@router.get(
    "/adaptations/{plan_id}/executions",
    response_model=List[VisualAdaptationExecution],
    summary="Get all visual execution versions for an adaptation plan",
)
async def get_visual_executions_for_plan(
    plan_id: str,
    execution_repo: IVisualAdaptationExecutionRepository = Depends(get_visual_adaptation_execution_repository),
) -> List[VisualAdaptationExecution]:
    """Retrieves all visual executions for an adaptation plan to manage versioned edits."""
    found = await execution_repo.find_execution_by_plan_id(plan_id)
    if not found:
        return []
    video_id, _ = found
    all_execs = await execution_repo.list_executions_for_video(video_id)
    return [ex for ex in all_execs if ex.plan_id == plan_id]
