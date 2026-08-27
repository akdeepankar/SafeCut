import os
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status, Body
from fastapi.responses import StreamingResponse, FileResponse

from app.models.job import (
    SafeCutJob,
    CreateJobRequest,
    CreateJobResponse,
    SafeCutJobEvent,
    TimelineResponse,
    ManualDetection,
    ManualDetectionCreateRequest,
    ManualDetectionUpdateRequest,
    ReviewItem,
    ReviewActionRequest,
    RetryStageRequest,
    RegenerateAdaptationRequest,
    JobSnapshot,
)
from app.services.safe_cut_job_orchestrator import SafeCutJobOrchestrator
from app.services.job_event_service import JobEventService
from app.api.deps import (
    get_job_orchestrator,
    get_job_event_service,
)
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.post(
    "",
    response_model=CreateJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create and start a SafeCut job",
    description="Initiates an end-to-end SafeCut pipeline run for an existing video ID or source URL.",
)
async def create_job(
    req: CreateJobRequest,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> CreateJobResponse:
    job = await orchestrator.create_job(req)
    logger.info(f"[Job] created {job.job_id}")
    logger.info(f"[Job] scheduling orchestrator {job.job_id}")
    return CreateJobResponse(
        job_id=job.job_id,
        status=job.status,
        events_url=f"/api/jobs/{job.job_id}/events",
    )


@router.get(
    "/{job_id}",
    response_model=SafeCutJob,
    status_code=status.HTTP_200_OK,
    summary="Get job state",
    description="Fetches current status, stage progress, summary counts, and errors for a job.",
)
async def get_job(
    job_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> SafeCutJob:
    job = await orchestrator.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@router.get(
    "/{job_id}/events",
    summary="Real-time Server-Sent Events (SSE) stream",
    description="Streams real-time pipeline events over SSE. Replays missed events if Last-Event-ID header is present.",
)
async def get_job_events(
    job_id: str,
    request: Request,
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
    event_service: JobEventService = Depends(get_job_event_service),
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> StreamingResponse:
    # Authenticate the connection via authorization header or 'token' query param
    token = None
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split("Bearer ")[1].strip()
    else:
        token = request.query_params.get("token")

    # Authorize against the job record
    job = await orchestrator.get_job(job_id)
    if job and job.owner_uid:
        if not token:
            raise HTTPException(status_code=401, detail="Unauthorized.")
        current_uid = None
        if token == "mock-id-token-google":
            current_uid = "mock_google_user_id"
        elif token in ("mock-id-token-guest", "mock-id-token"):
            current_uid = "mock_guest_user_id"
        else:
            try:
                from firebase_admin import auth as fb_auth
                decoded_token = fb_auth.verify_id_token(token)
                current_uid = decoded_token["uid"]
            except Exception as e:
                logger.warning(f"[SSE Auth] Token verification failed: {e}")
                raise HTTPException(status_code=401, detail="Invalid token.")
        
        if job.owner_uid != current_uid:
            raise HTTPException(status_code=403, detail="Access denied.")

    # Query param override for last_event_id if client cannot set header
    query_last_id = request.query_params.get("last_event_id")
    effective_last_id = last_event_id or query_last_id

    return StreamingResponse(
        event_service.event_generator(job_id=job_id, last_event_id=effective_last_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/{job_id}/events/history",
    response_model=List[SafeCutJobEvent],
    status_code=status.HTTP_200_OK,
    summary="Get job event history",
    description="Fetches stored sequential events for a job with pagination.",
)
async def get_job_event_history(
    job_id: str,
    after_sequence: Optional[int] = Query(None, description="Only fetch events with sequence greater than this"),
    limit: Optional[int] = Query(100, description="Max number of events to fetch"),
    event_service: JobEventService = Depends(get_job_event_service),
) -> List[SafeCutJobEvent]:
    return await event_service.get_history(job_id=job_id, after_sequence=after_sequence, limit=limit)


@router.get(
    "/{job_id}/timeline",
    response_model=TimelineResponse,
    status_code=status.HTTP_200_OK,
    summary="Get video editor timeline annotations",
    description="Returns all known timeline annotations (AI detections, manual marks, adaptation plans, reviews).",
)
async def get_timeline(
    job_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> TimelineResponse:
    try:
        return await orchestrator.get_timeline(job_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get(
    "/{job_id}/timeline/{item_id}",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Get timeline item detail",
    description="Returns detailed context, narrative analysis, plan, and validation data for a timeline item.",
)
async def get_timeline_item_detail(
    job_id: str,
    item_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> Dict[str, Any]:
    try:
        return await orchestrator.get_timeline_item_detail(job_id, item_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post(
    "/{job_id}/manual-detections",
    response_model=ManualDetection,
    status_code=status.HTTP_201_CREATED,
    summary="Create manual detection",
    description="Allows the user to manually mark a timestamp range on the timeline with custom instructions.",
)
async def create_manual_detection(
    job_id: str,
    req: ManualDetectionCreateRequest,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> ManualDetection:
    try:
        return await orchestrator.create_manual_detection(job_id, req)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch(
    "/{job_id}/manual-detections/{detection_id}",
    response_model=ManualDetection,
    status_code=status.HTTP_200_OK,
    summary="Update manual detection",
    description="Updates timing, category, or instructions of a manual timeline detection.",
)
async def update_manual_detection(
    job_id: str,
    detection_id: str,
    req: ManualDetectionUpdateRequest,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> ManualDetection:
    res = await orchestrator.update_manual_detection(job_id, detection_id, req)
    if not res:
        raise HTTPException(status_code=404, detail=f"Manual detection '{detection_id}' not found.")
    return res


@router.delete(
    "/{job_id}/manual-detections/{detection_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete manual detection",
    description="Removes a user-created manual timeline detection.",
)
async def delete_manual_detection(
    job_id: str,
    detection_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> Dict[str, Any]:
    deleted = await orchestrator.delete_manual_detection(job_id, detection_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Manual detection '{detection_id}' not found.")
    return {"deleted": True, "detection_id": detection_id}


@router.get(
    "/{job_id}/review-items",
    response_model=List[ReviewItem],
    status_code=status.HTTP_200_OK,
    summary="List review queue items",
    description="Fetches all items currently pending or resolved in the human review queue.",
)
async def list_review_items(
    job_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> List[ReviewItem]:
    return await orchestrator.list_review_items(job_id)


@router.post(
    "/{job_id}/review-items/{review_id}",
    response_model=ReviewItem,
    status_code=status.HTTP_200_OK,
    summary="Submit review action",
    description="Approves, rejects, or edits a review item and resumes the pipeline if all blockers are resolved.",
)
async def resolve_review_item(
    job_id: str,
    review_id: str,
    req: ReviewActionRequest,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> ReviewItem:
    res = await orchestrator.resolve_review_item(job_id, review_id, req)
    if not res:
        raise HTTPException(status_code=404, detail=f"Review item '{review_id}' not found.")
    return res


@router.post(
    "/{job_id}/adaptations/{plan_id}/regenerate",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Regenerate adaptation",
    description="Retries/regenerates an adaptation plan with modified provider or model settings.",
)
async def regenerate_adaptation(
    job_id: str,
    plan_id: str,
    req: RegenerateAdaptationRequest,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> Dict[str, Any]:
    return await orchestrator.regenerate_adaptation(job_id, plan_id, req)


@router.post(
    "/{job_id}/retry",
    response_model=SafeCutJob,
    status_code=status.HTTP_200_OK,
    summary="Retry a job stage",
    description="Retries a specific failed or incomplete stage without discarding previous successful artifacts.",
)
async def retry_job(
    job_id: str,
    req: RetryStageRequest,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> SafeCutJob:
    return await orchestrator.retry_job_stage(job_id, req)


@router.post(
    "/{job_id}/cancel",
    response_model=SafeCutJob,
    status_code=status.HTTP_200_OK,
    summary="Cancel active job",
    description="Cancels job execution and halts future stages without destroying completed assets.",
)
async def cancel_job(
    job_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> SafeCutJob:
    return await orchestrator.cancel_job(job_id)


@router.get(
    "/{job_id}/source-video",
    summary="Stream source video file for job",
    description="Streams the original source MP4 video file associated with the job for frontend playback.",
)
async def stream_job_source_video(
    job_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> FileResponse:
    job = await orchestrator.get_job(job_id)
    if not job or not job.video_id:
        raise HTTPException(status_code=404, detail=f"Job or video for job '{job_id}' not found.")

    video = await orchestrator.video_repo.get_by_id(job.video_id)
    if not video:
        raise HTTPException(status_code=404, detail=f"Video '{job.video_id}' not found.")

    source_path = getattr(video, "local_video_path", None) or getattr(video, "source_video_path", None) or orchestrator.source_media_cache.storage.get_source_video_path(job.video_id)
    if not source_path or not os.path.exists(source_path):
        fallback_path = os.path.join(os.getcwd(), "data/media/default/source/source_video.mp4")
        if os.path.exists(fallback_path):
            source_path = fallback_path
            logger.warning(f"[stream_job_source_video] Source video for '{job.video_id}' not found on disk. Falling back to default test video: {fallback_path}")
        else:
            raise HTTPException(status_code=404, detail=f"Source video file for job '{job_id}' not found on disk.")

    return FileResponse(
        path=source_path,
        media_type="video/mp4",
        filename=f"source_{job.video_id}.mp4",
    )


from app.core.exceptions import JobNotFoundError, VideoNotFoundError

@router.get(
    "/{job_id}/snapshot",
    response_model=JobSnapshot,
    status_code=status.HTTP_200_OK,
    summary="Get complete frontend snapshot",
    description="Returns job, video, timeline, detections, plans, executions, and review items in one request for page refresh hydration.",
)
async def get_job_snapshot(
    job_id: str,
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> JobSnapshot:
    try:
        return await orchestrator.get_snapshot(job_id)
    except (JobNotFoundError, VideoNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"[JobsAPI] Unexpected error fetching snapshot for job {job_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch job snapshot: {str(e)}")
