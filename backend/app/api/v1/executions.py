import os
from fastapi import APIRouter, Depends, Query, HTTPException, status
from fastapi.responses import FileResponse
from typing import Optional, Any
from app.config.settings import settings

from app.models.execution import (
    AdaptationExecution,
    ExecuteAdaptationResponse,
)
from app.services.audio_adaptation_executor import AudioAdaptationExecutor
from app.repositories.interfaces.execution_repository import IAdaptationExecutionRepository
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.core.exceptions import (
    AdaptationExecutionNotFoundError,
    AdaptationPlanNotFoundError,
    AdaptationPlanSupersededError,
    UnsupportedAdaptationStrategyError,
)
from app.services.media_storage_service import MediaStorageService
from app.api.deps import (
    get_audio_adaptation_executor,
    get_adaptation_execution_repository,
    get_adaptation_plan_repository,
    get_media_storage_service,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["Adaptation Execution"])


@router.post(
    "/adaptations/{plan_id}/execute",
    response_model=ExecuteAdaptationResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute an active DIALOGUE_REPLACEMENT adaptation plan",
)
async def execute_adaptation_plan(
    plan_id: str,
    force: bool = Query(False, description="Whether to force a new execution even if a completed one exists"),
    voice_name: Optional[str] = Query(None, description="Optional preferred voice profile"),
    executor: AudioAdaptationExecutor = Depends(get_audio_adaptation_executor),
) -> ExecuteAdaptationResponse:
    """
    Executes dialogue replacement audio pipeline for an active adaptation plan:
    - Extracts source audio interval & context
    - Synthesizes replacement speech with target timing
    - Applies safe tempo corrections
    - Blends smoothly into audio track
    - Generates preview video clip
    - Validates quality across text, narrative, timing, and audio
    """
    execution = await executor.execute_plan(
        plan_id=plan_id,
        force=force,
        voice_name=voice_name,
    )
    return ExecuteAdaptationResponse(
        plan_id=execution.plan_id,
        execution_id=execution.execution_id,
        video_id=execution.video_id,
        status=execution.status,
        strategy=execution.strategy,
        replacement_spoken_text=execution.replacement_spoken_text,
        planned_start_ms=execution.planned_start_ms,
        planned_end_ms=execution.planned_end_ms,
        target_duration_ms=execution.target_duration_ms,
        generated_duration_ms=execution.generated_duration_ms,
        timing_fit=execution.timing_fit,
        preview_url=execution.preview_url,
        validation=execution.validation_result,
        attempt_count=execution.attempt_count,
        future_visual_requirement=execution.future_visual_requirement,
    )


@router.get(
    "/adaptations/{plan_id}/execution",
    response_model=AdaptationExecution,
    summary="Get the latest execution for an adaptation plan",
)
async def get_adaptation_execution_by_plan(
    plan_id: str,
    execution_repo: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
) -> AdaptationExecution:
    """Retrieves the latest execution details for an adaptation plan."""
    found = await execution_repo.find_latest_execution_by_plan_id(plan_id)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No execution found for plan '{plan_id}'.",
        )
    return found[1]


@router.get(
    "/executions/{execution_id}",
    response_model=AdaptationExecution,
    summary="Get execution by execution_id",
)
async def get_execution_by_id(
    execution_id: str,
    execution_repo: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
) -> AdaptationExecution:
    """Retrieves execution details by execution_id."""
    found = await execution_repo.find_execution_by_id(execution_id)
    if not found:
        raise AdaptationExecutionNotFoundError(execution_id)
    return found[1]


@router.get(
    "/adaptations/{plan_id}/preview",
    summary="Stream or download the preview video for an adaptation plan",
)
async def get_adaptation_plan_preview(
    plan_id: str,
    execution_repo: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """Returns the preview video clip for the latest execution of the plan or redirects to GCS."""
    found = await execution_repo.find_latest_execution_by_plan_id(plan_id)
    if not found or not found[1].preview_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview video for plan '{plan_id}' not found. Please execute the plan first.",
        )
    execution = found[1]
    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or (execution.preview_path and execution.preview_path.startswith("projects/")):
        from fastapi.responses import RedirectResponse
        signed_url = storage_service.generate_access_url(execution.preview_path, expiration_mins=30)
        return RedirectResponse(url=signed_url)

    if not os.path.exists(execution.preview_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview video file not found on disk at: {execution.preview_path}",
        )
    return FileResponse(execution.preview_path, media_type="video/mp4", filename=f"preview_{plan_id}.mp4")


@router.get(
    "/executions/{execution_id}/preview",
    summary="Stream or download the preview video for an execution",
)
async def get_execution_preview(
    execution_id: str,
    execution_repo: IAdaptationExecutionRepository = Depends(get_adaptation_execution_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """Returns the preview video clip for an execution ID or redirects to GCS."""
    found = await execution_repo.find_execution_by_id(execution_id)
    if not found or not found[1].preview_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview video for execution '{execution_id}' not found.",
        )
    execution = found[1]
    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or (execution.preview_path and execution.preview_path.startswith("projects/")):
        from fastapi.responses import RedirectResponse
        signed_url = storage_service.generate_access_url(execution.preview_path, expiration_mins=30)
        return RedirectResponse(url=signed_url)

    if not os.path.exists(execution.preview_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preview video file not found on disk at: {execution.preview_path}",
        )
    return FileResponse(execution.preview_path, media_type="video/mp4", filename=f"preview_{execution_id}.mp4")
