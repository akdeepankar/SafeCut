import uuid
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Body
from pydantic import BaseModel
from app.models.project import SafeCutProject
from app.models.job import CreateJobRequest, DetectionConfig, DetectionPrecision, JobStatus
from app.api.deps import (
    get_project_repository,
    get_job_orchestrator,
)
from app.repositories.interfaces.project_repository import IProjectRepository
from app.services.safe_cut_job_orchestrator import SafeCutJobOrchestrator
from app.db.firebase_auth import get_current_user, CurrentUser
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/projects", tags=["Projects"])

class CreateProjectRequest(BaseModel):
    source_url: str
    audience_profile_id: str = "FAMILY"
    precision: str = "BALANCED"  # FAST, BALANCED, THOROUGH
    auto_execute_low_risk: bool = True
    pause_before_generation: bool = False
    visual_provider: str = "vertex_ai_veo"
    visual_model: str = "veo-3.1-generate-001"
    country: Optional[str] = "India"
    release_type: Optional[str] = "STREAMING"
    audience: Optional[str] = "FAMILY"
    policy_id: Optional[str] = None

from pydantic import BaseModel

class UpdateProjectRequest(BaseModel):
    title: Optional[str] = None
    audience_profile_id: Optional[str] = None

@router.post(
    "",
    response_model=SafeCutProject,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new persistent project and start pipeline job",
)
async def create_project(
    req: CreateProjectRequest,
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> SafeCutProject:
    """
    Creates a new user project (Google account or Guest), instantiates its underlying
    SafeCut processing job, links both together, and launches the orchestration run.
    """
    project_id = f"proj_{uuid.uuid4().hex[:12]}"
    video_id = f"vid_{uuid.uuid4().hex[:12]}"

    # Map precision settings
    prec_enum = DetectionPrecision.BALANCED
    if req.precision == "FAST":
        prec_enum = DetectionPrecision.FAST
    elif req.precision == "THOROUGH":
        prec_enum = DetectionPrecision.THOROUGH

    job_req = CreateJobRequest(
        video_id=video_id,
        source_url=req.source_url,
        audience_profile_id=req.audience_profile_id,
        auto_execute_low_risk=req.auto_execute_low_risk,
        pause_before_generation=req.pause_before_generation,
        visual_provider=req.visual_provider,
        visual_model=req.visual_model,
        detection_config=DetectionConfig(precision=prec_enum),
        country=req.country,
        release_type=req.release_type,
        audience=req.audience or req.audience_profile_id,
        policy_id=req.policy_id,
    )

    # Launch background job execution
    job = await orchestrator.create_job(job_req)

    # Link job to project and user owner UID
    job.project_id = project_id
    job.owner_uid = current_user.uid
    await orchestrator.job_repo.save_job(job)

    # Extract starting title
    video_title = "YouTube Video"
    if req.source_url:
        video_title = req.source_url.split("v=")[-1] if "v=" in req.source_url else "Video Adaptation"
        if len(video_title) > 24:
            video_title = "Video Project"

    project = SafeCutProject(
        project_id=project_id,
        owner_uid=current_user.uid,
        is_guest_project=current_user.is_anonymous,
        video_id=video_id,
        source_url=req.source_url,
        title=video_title,
        duration_ms=0,
        audience_profile_id=req.audience_profile_id,
        active_job_id=job.job_id,
        status="ANALYZING",
    )

    await project_repo.save_project(project)
    logger.info(f"[Project] Created persistent project {project_id} for user {current_user.uid}")
    return project

@router.get(
    "",
    response_model=List[SafeCutProject],
    summary="Get recent projects for current user",
)
async def list_projects(
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> List[SafeCutProject]:
    """Retrieves all projects owned by the authenticated/guest user ordered by updated_at DESC."""
    projects = await project_repo.list_projects_by_owner(current_user.uid)
    
    # Self-correct stale status
    for project in projects:
        if project.active_job_id:
            try:
                job = await orchestrator.job_repo.get_job(project.active_job_id)
                if job:
                    # Retrieve latest review items count
                    reviews = []
                    try:
                        reviews = await orchestrator.job_repo.list_review_items(project.active_job_id)
                    except Exception:
                        pass
                    unresolved = sum(1 for item in (reviews or []) if item.status == "PENDING")

                    # Map job status to user-facing status deterministically
                    js = job.status
                    user_status = "ANALYZING"
                    if js == JobStatus.COMPLETED:
                        user_status = "READY"
                    elif js in [JobStatus.FAILED, JobStatus.CANCELLED]:
                        user_status = "FAILED"
                    elif js == JobStatus.WAITING_FOR_REVIEW:
                        user_status = "NEEDS_REVIEW"
                    elif js in [JobStatus.RENDERING, JobStatus.RENDERING_UPDATE]:
                        user_status = "RENDERING"
                    elif js == JobStatus.ADAPTATION_UPDATING:
                        user_status = "UPDATING"
                    elif js == JobStatus.RUNNING:
                        user_status = "ANALYZING"

                    if unresolved > 0:
                        user_status = "NEEDS_REVIEW"

                    updated = False
                    if project.status != user_status:
                        project.status = user_status
                        updated = True
                    if project.unresolved_review_count != unresolved:
                        project.unresolved_review_count = unresolved
                        updated = True
                    if job.detections_count and project.detections_count != job.detections_count:
                        project.detections_count = job.detections_count
                        updated = True
                    if job.adaptations_planned_count and project.adaptations_count != job.adaptations_planned_count:
                        project.adaptations_count = job.adaptations_planned_count
                        updated = True

                    if updated:
                        project.updated_at = datetime.now(timezone.utc)
                        await project_repo.save_project(project)
            except Exception as e:
                logger.error(f"Error self-correcting status for project {project.project_id}: {e}")

    # Re-sort DESC by updated_at
    projects.sort(key=lambda p: p.updated_at, reverse=True)
    return projects

@router.get(
    "/{project_id}",
    response_model=SafeCutProject,
    summary="Get project metadata by ID",
)
async def get_project(
    project_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
) -> SafeCutProject:
    """Retrieves the project metadata, verifying ownership checks."""
    project = await project_repo.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="SafeCut project not found.")
    if project.owner_uid != current_user.uid:
        raise HTTPException(status_code=403, detail="Access denied.")
    return project

@router.get(
    "/{project_id}/snapshot",
    response_model=Dict[str, Any],
    summary="Get complete hydrated project snapshot for editing",
)
async def get_project_snapshot(
    project_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> Dict[str, Any]:
    """Retrieves metadata of the project and completely hydrades its interactive editor timeline."""
    project = await project_repo.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="SafeCut project not found.")
    if project.owner_uid != current_user.uid:
        raise HTTPException(status_code=403, detail="Access denied.")

    # Resolve orchestrator snapshot
    snapshot = await orchestrator.get_snapshot(project.active_job_id)

    # Automatically sync video metadata once imported
    video_rec = snapshot.video
    updated = False
    if video_rec:
        if video_rec.title and project.title in ["Video Project", "YouTube Video"]:
            project.title = video_rec.title
            updated = True
        if video_rec.thumbnail_url and not project.thumbnail_url:
            project.thumbnail_url = video_rec.thumbnail_url
            updated = True
        if video_rec.duration_ms and project.duration_ms == 0:
            project.duration_ms = video_rec.duration_ms
            updated = True

        # Map internal status to user-facing statuses: ANALYZING, NEEDS_REVIEW, RENDERING, READY, UPDATING, FAILED
        js = snapshot.job.status
        user_status = "ANALYZING"
        if js == JobStatus.COMPLETED:
            user_status = "READY"
        elif js in [JobStatus.FAILED, JobStatus.CANCELLED]:
            user_status = "FAILED"
        elif js == JobStatus.WAITING_FOR_REVIEW:
            user_status = "NEEDS_REVIEW"
        elif js in [JobStatus.RENDERING, JobStatus.RENDERING_UPDATE]:
            user_status = "RENDERING"
        elif js == JobStatus.ADAPTATION_UPDATING:
            user_status = "UPDATING"
        elif js == JobStatus.RUNNING:
            user_status = "ANALYZING"

        if project.status != user_status:
            project.status = user_status
            updated = True

        # Sync counts
        project.detections_count = snapshot.job.detections_count
        project.adaptations_count = snapshot.job.adaptations_planned_count
        unresolved = sum(1 for item in (snapshot.review_items or []) if item.status == "PENDING")
        project.unresolved_review_count = unresolved

    project.last_opened_at = datetime.now(timezone.utc)
    if updated:
        project.updated_at = datetime.now(timezone.utc)
    
    await project_repo.save_project(project)

    return {
        "project": project.model_dump(mode="json"),
        "snapshot": snapshot.model_dump(mode="json"),
    }

@router.patch(
    "/{project_id}",
    response_model=SafeCutProject,
    summary="Update project metadata",
)
async def patch_project(
    project_id: str,
    req: UpdateProjectRequest,
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
) -> SafeCutProject:
    """Updates custom user settings on a project, such as renaming its title."""
    project = await project_repo.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="SafeCut project not found.")
    if project.owner_uid != current_user.uid:
        raise HTTPException(status_code=403, detail="Access denied.")

    if req.title is not None:
        project.title = req.title
    if req.audience_profile_id is not None:
        project.audience_profile_id = req.audience_profile_id

    project.updated_at = datetime.now(timezone.utc)
    await project_repo.save_project(project)
    return project

@router.post(
    "/upgrade-guest",
    response_model=Dict[str, Any],
    summary="Convert Guest anonymous projects to authenticated owner profile",
)
async def upgrade_guest_session(
    guest_uid: str = Body(..., embed=True),
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
    orchestrator: SafeCutJobOrchestrator = Depends(get_job_orchestrator),
) -> Dict[str, Any]:
    """
    Called upon successful Firebase account linking.
    Secures ownership transfer of any temporary guest projects to the newly linked Google identity.
    """
    if current_user.is_anonymous:
        raise HTTPException(status_code=400, detail="Cannot upgrade to another anonymous account.")

    # List all projects belonging to the guest_uid
    guest_projects = await project_repo.list_projects_by_owner(guest_uid)
    transferred = 0

    for proj in guest_projects:
        # Transfer ownership
        proj.owner_uid = current_user.uid
        proj.is_guest_project = False
        proj.updated_at = datetime.now(timezone.utc)
        await project_repo.save_project(proj)

        # Also transfer the underlying job
        try:
            job = await orchestrator.get_job(proj.active_job_id)
            if job:
                job.owner_uid = current_user.uid
                await orchestrator.job_repo.save_job(job)
        except Exception as e:
            logger.warning(f"Failed to transfer owner_uid of job {proj.active_job_id}: {e}")

        transferred += 1

    return {
        "status": "upgraded",
        "transferred_projects_count": transferred,
        "owner_uid": current_user.uid,
    }

@router.delete(
    "/{project_id}",
    summary="Delete a project",
)
async def delete_project(
    project_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    project_repo: IProjectRepository = Depends(get_project_repository),
) -> Dict[str, Any]:
    """Deletes the project from the workspace list, verifying permission constraints."""
    project = await project_repo.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="SafeCut project not found.")
    if project.owner_uid != current_user.uid:
        raise HTTPException(status_code=403, detail="Access denied.")

    await project_repo.delete_project(project_id)
    return {"status": "deleted", "project_id": project_id}
