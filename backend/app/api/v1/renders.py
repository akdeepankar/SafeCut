import os
from typing import Optional, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from app.config.settings import settings
from app.api.deps import get_full_render_service, get_adaptation_render_repository, get_media_storage_service
from app.services.media_storage_service import MediaStorageService

from app.models.render import AdaptationRender, RenderResponse
from app.services.full_render_service import FullRenderService
from app.repositories.interfaces.render_repository import IAdaptationRenderRepository
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["Full Video Render"])


@router.post(
    "/executions/{execution_id}/render",
    response_model=RenderResponse,
    status_code=status.HTTP_200_OK,
    summary="Render Full Adapted Video",
    description="Generates the full-length adapted MP4 video for a completed adaptation execution.",
)
async def render_full_adapted_video(
    execution_id: str,
    force: bool = Query(False, description="Whether to re-render even if a completed render exists."),
    render_service: FullRenderService = Depends(get_full_render_service),
):
    """
    Renders full-length video muxing original source video stream with blended audio.
    """
    logger.info(f"[RenderAPI] POST /api/executions/{execution_id}/render (force={force})")
    try:
        render = await render_service.render_execution(execution_id=execution_id, force=force)
        return RenderResponse(
            execution_id=render.execution_id,
            render_id=render.render_id,
            video_id=render.video_id,
            status=render.status,
            output_url=render.output_url,
            original_duration_ms=render.original_duration_ms,
            final_duration_ms=render.final_duration_ms,
            adaptations_applied=render.adaptations_applied,
        )
    except ValueError as e:
        logger.warning(f"[RenderAPI] Validation error for execution '{execution_id}': {e}")
        if "not found" in str(e).lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except FileNotFoundError as e:
        logger.error(f"[RenderAPI] Asset not found for execution '{execution_id}': {e}")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.exception(f"[RenderAPI] Unexpected error rendering execution '{execution_id}': {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate full render: {str(e)}",
        )


@router.get(
    "/renders/{render_id}",
    response_model=AdaptationRender,
    status_code=status.HTTP_200_OK,
    summary="Get Full Render Metadata",
    description="Retrieves the metadata, status, durations, and validation report of a full-length render.",
)
async def get_render_metadata(
    render_id: str,
    render_repo: IAdaptationRenderRepository = Depends(get_adaptation_render_repository),
):
    """
    Retrieves render metadata by render_id.
    """
    logger.info(f"[RenderAPI] GET /api/renders/{render_id}")
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Render '{render_id}' not found.",
        )
    _, render = lookup
    return render


@router.get(
    "/renders/{render_id}/output",
    summary="Stream Full Rendered Video",
    description="Streams the rendered full-length MP4 video file.",
)
async def stream_render_output(
    render_id: str,
    render_repo: IAdaptationRenderRepository = Depends(get_adaptation_render_repository),
    storage_service: MediaStorageService = Depends(get_media_storage_service),
) -> Any:
    """
    Streams the full-length rendered MP4 file or redirects to GCS signed URL.
    """
    logger.info(f"[RenderAPI] GET /api/renders/{render_id}/output")
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Render '{render_id}' not found.",
        )
    _, render = lookup

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or (render.output_path and render.output_path.startswith("projects/")):
        if render.output_path:
            from fastapi.responses import RedirectResponse
            signed_url = storage_service.generate_access_url(render.output_path, expiration_mins=30)
            return RedirectResponse(url=signed_url)

    if not render.output_path or not os.path.exists(render.output_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Rendered video file not found on disk at: {render.output_path}",
        )

    return FileResponse(
        path=render.output_path,
        media_type="video/mp4",
        filename=f"safecut_{render_id}.mp4",
    )
