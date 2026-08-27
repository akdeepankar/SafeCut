import uuid
from typing import List, Optional
from datetime import datetime, timezone

from app.models.audience_profile import (
    AudienceProfile,
    CreateCustomProfileRequest,
    AudienceProfileResponse,
)
from app.models.enums import ContentCategory, PolicyAction
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.core.exceptions import (
    AudienceProfileNotFoundError,
    AudienceProfileConflictError,
)
from app.core.audience_profiles import BUILTIN_PROFILES
from app.config.logging import get_logger

logger = get_logger(__name__)


class AudienceProfileService:
    """Service handling audience profile retrieval, creation, and management."""

    def __init__(self, profile_repository: IAudienceProfileRepository) -> None:
        self.repo = profile_repository

    async def list_profiles(self) -> List[AudienceProfileResponse]:
        """Returns all built-in and custom audience profiles."""
        profiles = await self.repo.list_profiles()
        return [
            AudienceProfileResponse(
                profile_id=p.profile_id,
                name=p.name,
                description=p.description,
                is_builtin=p.is_builtin,
                policies={
                    (k.value if hasattr(k, "value") else str(k)): (v.value if hasattr(v, "value") else str(v))
                    for k, v in p.policies.items()
                },
                rules={k: v.model_dump(mode="json") for k, v in (p.rules or {}).items()},
                created_at=p.created_at,
            )
            for p in profiles
        ]

    async def get_profile(self, profile_id: str) -> AudienceProfileResponse:
        """Retrieves a specific audience profile by ID."""
        profile = await self.repo.get_profile(profile_id)
        if not profile:
            raise AudienceProfileNotFoundError(profile_id)

        return AudienceProfileResponse(
            profile_id=profile.profile_id,
            name=profile.name,
            description=profile.description,
            is_builtin=profile.is_builtin,
            policies={
                (k.value if hasattr(k, "value") else str(k)): (v.value if hasattr(v, "value") else str(v))
                for k, v in profile.policies.items()
            },
            rules={k: v.model_dump(mode="json") for k, v in (profile.rules or {}).items()},
            created_at=profile.created_at,
        )

    async def create_custom_profile(
        self, request: CreateCustomProfileRequest
    ) -> AudienceProfileResponse:
        """Creates a custom audience profile."""
        profile_id = f"prof_{uuid.uuid4().hex[:8]}"

        # Guarantee cultural sensitivity is always HUMAN_REVIEW
        policies = dict(request.policies)
        policies[ContentCategory.CULTURAL_SENSITIVITY] = PolicyAction.HUMAN_REVIEW

        profile = AudienceProfile(
            profile_id=profile_id,
            name=request.name,
            description=request.description,
            is_builtin=False,
            policies=policies,
            rules=request.rules or {},
            created_at=datetime.now(timezone.utc),
        )

        saved = await self.repo.save_profile(profile)
        logger.info(f"Created custom audience profile '{profile_id}' ({profile.name})")

        return AudienceProfileResponse(
            profile_id=saved.profile_id,
            name=saved.name,
            description=saved.description,
            is_builtin=saved.is_builtin,
            policies={
                (k.value if hasattr(k, "value") else str(k)): (v.value if hasattr(v, "value") else str(v))
                for k, v in saved.policies.items()
            },
            rules={k: v.model_dump(mode="json") for k, v in (saved.rules or {}).items()},
            created_at=saved.created_at,
        )

    async def seed_builtin_profiles(self) -> None:
        """Seeds built-in profiles into storage."""
        await self.repo.seed_builtin_profiles()
