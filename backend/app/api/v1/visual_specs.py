import os
from fastapi import APIRouter, Depends, Query, HTTPException, status
from fastapi.responses import FileResponse
from typing import Optional, Any
from app.config.settings import settings

from app.models.visual_spec import (
    VisualGenerationSpec,
    VisualPreparationResponse,
    RefineIntervalResponse,
)
from app.services.visual_preparation_service import VisualPreparationService
from app.services.visual_interval_refinement_service import (
    VisualIntervalRefinementService,
    VisualIntervalRefinementError,
)
from app.repositories.interfaces.visual_spec_repository import IVisualGenerationSpecRepository
from app.services.media_storage_service import MediaStorageService
from app.api.deps import (
    get_visual_preparation_service,
    get_visual_generation_spec_repository,
    get_visual_interval_refinement_service,
    get_media_storage_service,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["Visual Adaptation Preparation"])


@router.post(
    "/adaptations/{plan_id}/prepare-visual",
    response_model=VisualPreparationResponse,
    status_code=status.HTTP_200_OK,
    summary="Prepare visual generation and editing specification for an active visual plan",
)
async def prepare_visual_adaptation_plan(
    plan_id: str,
    force: bool = Query(False, description="Whether to re-extract and regenerate visual spec even if already prepared"),
    prep_service: VisualPreparationService = Depends(get_visual_preparation_service),
) -> VisualPreparationResponse:
    """
    Prepares a complete visual generation / editing specification:
    - Verifies plan eligibility (ACTIVE status, visual strategy)
    - Resolves smallest reliable source interval
    - Extracts exact source clip MP4 non-destructively via FFmpeg
    - Extracts boundary reference frames (start, middle, end, before, after)
    - Collates cinematic & narrative continuity requirements
    - Validates specification completeness
    """
    try:
        spec = await prep_service.prepare_visual_adaptation(
            plan_id=plan_id,
            force=force,
        )
    except ValueError as e:
        logger.warning(f"[VisualAPI] Bad request preparing visual spec for plan '{plan_id}': {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileNotFoundError as e:
        logger.error(f"[VisualAPI] File not found preparing visual spec for plan '{plan_id}': {e}")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.error(f"[VisualAPI] Unexpected error preparing visual spec for plan '{plan_id}': {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Visual preparation failed: {e}")

    issues = spec.validation.issues if spec.validation else []
    validation_passed = spec.validation.is_valid if spec.validation else True

    return VisualPreparationResponse(
        plan_id=spec.plan_id,
        spec_id=spec.spec_id,
        status=spec.status,
        execution_mode=spec.execution_mode,
        source_start_ms=spec.source_start_ms,
        source_end_ms=spec.source_end_ms,
        target_duration_ms=spec.target_duration_ms,
        preview_clip_url=f"/api/visual-specs/{spec.spec_id}/source-clip",
        validation_passed=validation_passed,
        issues=issues,
    )


@router.get(
    "/adaptations/{plan_id}/visual-spec",
    response_model=VisualGenerationSpec,
    summary="Get prepared visual generation spec for an adaptation plan",
)
async def get_visual_spec_by_plan(
    plan_id: str,
    spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
) -> VisualGenerationSpec:
    """Retrieves the prepared visual generation specification associated with an adaptation plan."""
    lookup = await spec_repo.find_spec_by_plan_id(plan_id)
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual generation spec not found for adaptation plan '{plan_id}'. Please call POST /api/adaptations/{plan_id}/prepare-visual first.",
        )
    _, spec = lookup
    return spec


@router.get(
    "/visual-specs/{spec_id}",
    response_model=VisualGenerationSpec,
    summary="Get visual generation specification by spec ID",
)
async def get_visual_spec_by_id(
    spec_id: str,
    spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
) -> VisualGenerationSpec:
    """Retrieves a VisualGenerationSpec by its spec_id."""
    lookup = await spec_repo.find_spec_by_id(spec_id)
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual generation spec '{spec_id}' not found.",
        )
    _, spec = lookup
    return spec


@router.post(
    "/visual-specs/{spec_id}/refine-interval",
    response_model=RefineIntervalResponse,
    status_code=status.HTTP_200_OK,
    summary="Refine broad detection interval into precise action interval using coarse-to-fine frame sampling",
)
async def refine_visual_spec_interval(
    spec_id: str,
    force: bool = Query(False, description="Whether to re-run frame refinement even if already computed"),
    refinement_service: VisualIntervalRefinementService = Depends(get_visual_interval_refinement_service),
) -> RefineIntervalResponse:
    """
    Refines broad video detection interval into precise visual action interval:
    - Performs 500ms coarse frame sampling across detection interval
    - Classifies action state timepoints using Gemini Vertex AI
    - Locates transition points and performs 100ms fine boundary scans
    - Applies adaptive transition context margins
    - Updates and persists VisualGenerationSpec
    """
    try:
        spec = await refinement_service.refine_interval_for_spec(spec_id=spec_id, force=force)
    except VisualIntervalRefinementError as e:
        logger.warning(f"[VisualAPI] Interval refinement error for spec '{spec_id}': {e}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileNotFoundError as e:
        logger.error(f"[VisualAPI] File not found during interval refinement for spec '{spec_id}': {e}")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.error(f"[VisualAPI] Unexpected error during interval refinement for spec '{spec_id}': {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Interval refinement failed: {e}")

    return RefineIntervalResponse(
        spec_id=spec.spec_id,
        plan_id=spec.plan_id,
        video_id=spec.video_id,
        source_start_ms=spec.source_start_ms,
        source_end_ms=spec.source_end_ms,
        raw_action_start_ms=spec.raw_action_start_ms,
        raw_action_end_ms=spec.raw_action_end_ms,
        refined_start_ms=spec.refined_start_ms,
        refined_end_ms=spec.refined_end_ms,
        refined_duration_ms=spec.refined_duration_ms,
        context_before_ms=spec.context_before_ms,
        context_after_ms=spec.context_after_ms,
        interval_refinement_confidence=spec.interval_refinement_confidence,
        interval_refinement_score=spec.interval_refinement_score,
        interval_refinement_method=spec.interval_refinement_method,
        requires_human_review=bool(spec.requires_human_review),
    )



@router.get(
    "/visual-specs/{spec_id}/source-clip",
    summary="Download or stream extracted source clip MP4 for a visual spec",
)
async def get_visual_spec_source_clip(
    spec_id: str,
    spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """Streams the sliced source clip MP4 associated with this visual spec or redirects to GCS."""
    lookup = await spec_repo.find_spec_by_id(spec_id)
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual generation spec '{spec_id}' not found.",
        )
    _, spec = lookup

    if not spec.source_clip_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Source clip path not set for spec '{spec_id}'.",
        )

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or spec.source_clip_path.startswith("projects/"):
        from fastapi.responses import RedirectResponse
        signed_url = storage_service.generate_access_url(spec.source_clip_path, expiration_mins=30)
        return RedirectResponse(url=signed_url)

    if not os.path.exists(spec.source_clip_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Source clip file does not exist on disk: {spec.source_clip_path}",
        )

    return FileResponse(
        path=spec.source_clip_path,
        media_type="video/mp4",
        filename=os.path.basename(spec.source_clip_path),
    )


@router.get(
    "/visual-specs/{spec_id}/frames/{frame_name}",
    summary="Get extracted reference frame JPEG (before, start, middle, end, after)",
)
async def get_visual_spec_frame(
    spec_id: str,
    frame_name: str,
    spec_repo: IVisualGenerationSpecRepository = Depends(get_visual_generation_spec_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """Retrieves an extracted reference frame image or redirects to GCS."""
    valid_frames = {"before", "start", "middle", "end", "after"}
    if frame_name not in valid_frames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid frame position '{frame_name}'. Must be one of: {sorted(list(valid_frames))}",
        )

    lookup = await spec_repo.find_spec_by_id(spec_id)
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visual generation spec '{spec_id}' not found.",
        )
    _, spec = lookup

    frame_path = getattr(spec.reference_frames, frame_name, None)
    if not frame_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reference frame '{frame_name}' not available for spec '{spec_id}'.",
        )

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or frame_path.startswith("projects/"):
        from fastapi.responses import RedirectResponse
        signed_url = storage_service.generate_access_url(frame_path, expiration_mins=30)
        return RedirectResponse(url=signed_url)

    if not os.path.exists(frame_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reference frame file not found on disk: {frame_path}",
        )

    return FileResponse(
        path=frame_path,
        media_type="image/jpeg",
        filename=os.path.basename(frame_path),
    )
