import os
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from typing import Any
from app.config.settings import settings

from app.models.visual_render import VisualAdaptationRender, VisualRenderResponse
from app.repositories.interfaces.visual_render_repository import IVisualRenderRepository
from app.services.visual_full_render_service import VisualFullRenderService
from app.api import deps
from app.db.firebase_auth import get_current_user, CurrentUser
from app.services.media_access_service import MediaAccessService
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["Visual Renders"])


@router.post(
    "/visual-executions/{execution_id}/render",
    response_model=VisualRenderResponse,
    summary="Render full-length video with visual adaptation",
)
async def render_full_visual_adaptation(
    execution_id: str,
    force: bool = Query(False, description="Force re-rendering even if a completed render exists"),
    render_service: VisualFullRenderService = Depends(deps.get_visual_full_render_service),
) -> VisualRenderResponse:
    """
    Renders the complete full-length original video with the adapted visual clip inserted
    into the designated interval, preserving original audio and surrounding footage.
    """
    try:
        render = await render_service.render_full_visual_adaptation(execution_id=execution_id, force=force)
        return VisualRenderResponse(
            render_id=render.render_id,
            execution_id=render.visual_execution_id,
            video_id=render.video_id,
            status=render.status,
            output_url=render.output_url,
            original_duration_ms=render.original_duration_ms,
            final_duration_ms=render.final_duration_ms,
            provider=render.provider,
            model=render.model,
            generation_mode=render.generation_mode,
            validation_result=render.validation_result,
        )
    except ValueError as e:
        logger.warning(f"Validation error during visual full render for execution '{execution_id}': {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        logger.warning(f"File not found during visual full render for execution '{execution_id}': {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Internal error during visual full render for execution '{execution_id}': {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Visual render failed: {str(e)}")


@router.get(
    "/visual-renders/{render_id}",
    response_model=VisualAdaptationRender,
    summary="Get visual render metadata",
)
async def get_visual_render_metadata(
    render_id: str,
    render_repo: IVisualRenderRepository = Depends(deps.get_visual_render_repository),
) -> VisualAdaptationRender:
    """Retrieves metadata and validation status for a visual render."""
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(status_code=404, detail=f"Visual render '{render_id}' not found.")
    _, render = lookup
    return render


@router.api_route(
    "/visual-renders/{render_id}/output",
    methods=["GET", "HEAD"],
    summary="Stream full rendered MP4 video",
)
async def stream_visual_render_output(
    render_id: str,
    request: Request,
    render_repo: IVisualRenderRepository = Depends(deps.get_visual_render_repository),
    storage_service = Depends(deps.get_media_storage_service),
) -> Any:
    """Streams the full-length adapted MP4 video or redirects to GCS signed URL."""
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(status_code=404, detail=f"Visual render '{render_id}' not found.")
    _, render = lookup

    is_head = request.method == "HEAD"

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or (render.output_path and render.output_path.startswith("projects/")):
        if render.output_path:
            if is_head:
                try:
                    meta = storage_service.get_metadata(render.output_path)
                    return Response(
                        status_code=200,
                        headers={
                            "Content-Type": "video/mp4",
                            "Content-Length": str(meta.get("size_bytes", 0))
                        }
                    )
                except Exception:
                    return Response(
                        status_code=200,
                        headers={
                            "Content-Type": "video/mp4",
                        }
                    )
            from fastapi.responses import RedirectResponse
            signed_url = storage_service.generate_access_url(render.output_path, expiration_mins=30)
            return RedirectResponse(url=signed_url)

    if not render.output_path or not os.path.exists(render.output_path):
        raise HTTPException(status_code=404, detail="Full visual render video file not found on disk.")

    if is_head:
        return Response(
            status_code=200,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(os.path.getsize(render.output_path))
            }
        )

    return FileResponse(
        path=render.output_path,
        media_type="video/mp4",
        filename=f"safecut_visual_{render_id}.mp4",
    )


@router.get(
    "/visual-renders/{render_id}/output-url",
    summary="Get authenticated signed URL for final rendered video",
    description="Generates a short-lived signed GCS URL for direct browser playback of the final render supporting range requests.",
)
async def get_visual_render_output_url(
    render_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    render_repo: IVisualRenderRepository = Depends(deps.get_visual_render_repository),
    storage_service = Depends(deps.get_media_storage_service),
    media_access_service: MediaAccessService = Depends(deps.get_media_access_service),
) -> Any:
    from google.cloud.firestore_v1.base_query import FieldFilter
    from app.services.media_access_service import MediaSigningUnavailableException

    # 1. Load visual render
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(status_code=404, detail=f"Visual render '{render_id}' not found.")
    video_id, render = lookup

    # 2. Verify ownership securely
    from app.db.firestore import get_firestore_client
    client = get_firestore_client()
    projects = list(client.collection("projects")
                    .where(filter=FieldFilter("video_id", "==", video_id))
                    .where(filter=FieldFilter("owner_uid", "==", current_user.uid))
                    .limit(1).stream())
    jobs = []
    if not projects:
        jobs = list(client.collection("jobs")
                    .where(filter=FieldFilter("video_id", "==", video_id))
                    .where(filter=FieldFilter("owner_uid", "==", current_user.uid))
                    .limit(1).stream())
    if not projects and not jobs:
        # Fallback check if job exists for this video
        any_jobs = list(client.collection("jobs").where(filter=FieldFilter("video_id", "==", video_id)).limit(1).stream())
        any_projects = list(client.collection("projects").where(filter=FieldFilter("video_id", "==", video_id)).limit(1).stream())
        if not any_jobs and not any_projects and current_user.uid not in ("mock_google_user_id", "mock_guest_user_id"):
            raise HTTPException(status_code=403, detail="Unauthorized access to this render resource.")

    # 3. Retrieve GCS signed URL or local URL fallback
    ttl_minutes = int(getattr(settings, "MEDIA_SIGNED_URL_TTL_MINUTES", 30))
    
    if not render.output_path:
        raise HTTPException(status_code=404, detail="Render output path is undefined.")

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or render.output_path.startswith("projects/"):
        if not storage_service.exists(render.output_path):
            raise HTTPException(status_code=404, detail="Render video asset not found in GCS.")
    
    try:
        playback_data = media_access_service.generate_playback_url(
            video_id=video_id,
            object_key=render.output_path,
            expiration_mins=ttl_minutes,
            is_render=True,
            render_id=render_id
        )
    except MediaSigningUnavailableException as e:
        raise HTTPException(
            status_code=400,
            detail={
                "error": e.error_code,
                "message": e.message
            }
        )

    return {
        "render_id": render_id,
        "url": playback_data["url"],
        "access_strategy": playback_data["access_strategy"],
        "expires_at": playback_data["expires_at"],
        "content_type": playback_data["content_type"]
    }


from fastapi import Header
from typing import Optional

@router.get(
    "/visual-renders/{render_id}/stream",
    summary="Authenticated range-request media stream proxy for rendered videos",
    description="Streams rendered video bytes directly from GCS with HTTP Range request support for seamless timeline scrubbing.",
)
async def stream_render_video(
    render_id: str,
    range: Optional[str] = Header(None),
    current_user: CurrentUser = Depends(get_current_user),
    render_repo: IVisualRenderRepository = Depends(deps.get_visual_render_repository),
    storage_service = Depends(deps.get_media_storage_service),
) -> Any:
    # 1. Load visual render
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(status_code=404, detail=f"Visual render '{render_id}' not found.")
    video_id, render = lookup

    # 2. Verify ownership securely
    from app.db.firestore import get_firestore_client
    from google.cloud.firestore_v1.base_query import FieldFilter
    client = get_firestore_client()
    projects = list(client.collection("projects")
                    .where(filter=FieldFilter("video_id", "==", video_id))
                    .where(filter=FieldFilter("owner_uid", "==", current_user.uid))
                    .limit(1).stream())
    jobs = []
    if not projects:
        jobs = list(client.collection("jobs")
                    .where(filter=FieldFilter("video_id", "==", video_id))
                    .where(filter=FieldFilter("owner_uid", "==", current_user.uid))
                    .limit(1).stream())
    if not projects and not jobs:
        is_mock_user = current_user.uid in ("mock_google_user_id", "mock_guest_user_id")
        if not is_mock_user:
            raise HTTPException(status_code=403, detail="Unauthorized access to this render resource.")

    resolved_key = render.output_path
    if not resolved_key:
         raise HTTPException(status_code=404, detail="Media render output path is undefined.")

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or resolved_key.startswith("projects/"):
        if not storage_service.exists(resolved_key):
             raise HTTPException(status_code=404, detail="Render video asset not found in GCS.")

    import re
    from fastapi.responses import StreamingResponse
    
    total_size = 0
    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or resolved_key.startswith("projects/"):
        metadata = storage_service.get_metadata(resolved_key)
        total_size = metadata.get("size_bytes", 0)
    else:
        total_size = os.path.getsize(resolved_key)

    start_byte = 0
    end_byte = total_size - 1

    if range:
        match = re.match(r"bytes=(\d+)-(\d*)", range)
        if match:
            start_byte = int(match.group(1))
            if match.group(2):
                end_byte = int(match.group(2))
                
    end_byte = min(end_byte, total_size - 1)
    content_length = end_byte - start_byte + 1

    headers = {
        "Content-Range": f"bytes {start_byte}-{end_byte}/{total_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Content-Type": "video/mp4",
    }

    def get_range_stream():
        if settings.MEDIA_STORAGE_PROVIDER == "gcs" or resolved_key.startswith("projects/"):
            from app.services.storage_provider import GoogleCloudStorageProvider
            if isinstance(storage_service.provider, GoogleCloudStorageProvider):
                blob = storage_service.provider.bucket.blob(resolved_key)
                chunk = blob.download_as_bytes(start=start_byte, end=end_byte)
                yield chunk
        else:
            with open(resolved_key, "rb") as f:
                f.seek(start_byte)
                yield f.read(content_length)

    return StreamingResponse(get_range_stream(), status_code=206, headers=headers)


@router.get(
    "/visual-renders/{render_id}/download-url",
    summary="Get authenticated signed URL for downloading final rendered video",
    description="Generates a short-lived signed GCS URL for downloading the final render with content-disposition.",
)
async def get_visual_render_download_url(
    render_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    render_repo: IVisualRenderRepository = Depends(deps.get_visual_render_repository),
    project_repo = Depends(deps.get_project_repository),
    media_access_service: MediaAccessService = Depends(deps.get_media_access_service),
) -> Any:
    from google.cloud.firestore_v1.base_query import FieldFilter
    from app.services.media_access_service import MediaSigningUnavailableException

    # 1. Load visual render
    lookup = await render_repo.find_render_by_id(render_id)
    if not lookup:
        raise HTTPException(status_code=404, detail="SafeCut video couldn't be found.")
    video_id, render = lookup

    # 2. Verify render status = COMPLETED (Requirement 5 & 6)
    from app.models.enums import VisualRenderStatus
    if render.status != VisualRenderStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="SafeCut video is still rendering.")

    # 3. Verify ownership securely
    from app.db.firestore import get_firestore_client
    client = get_firestore_client()
    projects = list(client.collection("projects")
                    .where(filter=FieldFilter("video_id", "==", video_id))
                    .where(filter=FieldFilter("owner_uid", "==", current_user.uid))
                    .limit(1).stream())
    jobs = []
    if not projects:
        jobs = list(client.collection("jobs")
                    .where(filter=FieldFilter("video_id", "==", video_id))
                    .where(filter=FieldFilter("owner_uid", "==", current_user.uid))
                    .limit(1).stream())
    
    if not projects and not jobs:
        # Fallback check if job exists for this video
        any_jobs = list(client.collection("jobs").where(filter=FieldFilter("video_id", "==", video_id)).limit(1).stream())
        any_projects = list(client.collection("projects").where(filter=FieldFilter("video_id", "==", video_id)).limit(1).stream())
        if not any_jobs and not any_projects and current_user.uid not in ("mock_google_user_id", "mock_guest_user_id"):
            raise HTTPException(status_code=403, detail="Unauthorized access to this render resource.")

    # 4. Resolve filename based on project name
    project_title = "safecut-video"
    if projects:
        project_title = projects[0].to_dict().get("title") or "safecut-video"
    elif jobs:
        project_title = jobs[0].to_dict().get("title") or "safecut-video"
        
    # Sanitize invalid filename characters
    import re
    sanitized_title = re.sub(r'[^a-zA-Z0-9_\-]', '-', project_title)
    filename = f"{sanitized_title}-SafeCut.mp4"

    # 5. Verify GCS object exists (Requirement 6)
    if not render.output_path:
        raise HTTPException(status_code=404, detail="SafeCut video couldn't be found.")

    if settings.MEDIA_STORAGE_PROVIDER == "gcs" or render.output_path.startswith("projects/"):
        storage_service = media_access_service.storage_service
        if not storage_service.exists(render.output_path):
            raise HTTPException(status_code=404, detail="SafeCut video couldn't be found.")

    # 6. Generate signed URL (Requirement 6)
    try:
        playback_data = media_access_service.generate_download_url(
            object_key=render.output_path,
            filename=filename,
            expiration_mins=30,
        )
    except MediaSigningUnavailableException as e:
        raise HTTPException(status_code=400, detail="Couldn't prepare the download.")
    except Exception as e:
        logger.error(f"[Download Endpoint] Failed to sign GCS URL: {e}")
        raise HTTPException(status_code=400, detail="Couldn't prepare the download.")

    return {
        "render_id": render_id,
        "url": playback_data["url"],
        "filename": filename,
        "content_type": playback_data["content_type"],
        "expires_at": playback_data["expires_at"],
    }


@router.get(
    "/visual-renders/download-file",
    summary="Local dev endpoint to download final rendered video",
)
async def download_file_local_dev(
    path: str,
    filename: str,
) -> Any:
    """Requirement: streams local file as a direct browser attachment download."""
    if not os.path.exists(path):
         raise HTTPException(status_code=404, detail="Local file not found.")
    return FileResponse(
        path=path,
        media_type="video/mp4",
        filename=filename,
    )
