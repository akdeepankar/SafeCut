from typing import List
from fastapi import APIRouter, Depends, status

from app.models.audience_profile import (
    CreateCustomProfileRequest,
    AudienceProfileResponse,
)
from app.services.audience_profile_service import AudienceProfileService
from app.api.deps import get_audience_profile_service
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/audience-profiles", tags=["Audience Profiles"])


@router.get(
    "",
    response_model=List[AudienceProfileResponse],
    summary="List all audience profiles",
    description="Retrieves all available built-in and custom audience profiles.",
)
async def list_audience_profiles(
    service: AudienceProfileService = Depends(get_audience_profile_service),
) -> List[AudienceProfileResponse]:
    return await service.list_profiles()


@router.get(
    "/{profile_id}",
    response_model=AudienceProfileResponse,
    summary="Get audience profile by ID",
    description="Retrieves a specific audience profile by its ID (e.g. 'FAMILY', 'KIDS', 'TEEN').",
)
async def get_audience_profile(
    profile_id: str,
    service: AudienceProfileService = Depends(get_audience_profile_service),
) -> AudienceProfileResponse:
    return await service.get_profile(profile_id)


@router.post(
    "/custom",
    response_model=AudienceProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create custom audience profile",
    description="Creates a new custom audience profile with custom policy rules.",
)
async def create_custom_audience_profile(
    request: CreateCustomProfileRequest,
    service: AudienceProfileService = Depends(get_audience_profile_service),
) -> AudienceProfileResponse:
    return await service.create_custom_profile(request)
