from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.audience_profile import AudienceProfile


class IAudienceProfileRepository(ABC):
    """Abstract interface for storing and retrieving Audience Profiles."""

    @abstractmethod
    async def get_profile(self, profile_id: str) -> Optional[AudienceProfile]:
        """Retrieves an audience profile by ID."""
        pass

    @abstractmethod
    async def list_profiles(self) -> List[AudienceProfile]:
        """Returns all available audience profiles (built-in and custom)."""
        pass

    @abstractmethod
    async def save_profile(self, profile: AudienceProfile) -> AudienceProfile:
        """Saves a custom audience profile."""
        pass

    @abstractmethod
    async def seed_builtin_profiles(self) -> None:
        """Idempotently seeds standard built-in audience profiles into storage."""
        pass
