from typing import Dict, List, Optional
from app.models.audience_profile import AudienceProfile
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.core.audience_profiles import get_all_builtin_profiles, get_builtin_profile


class InMemoryAudienceProfileRepository(IAudienceProfileRepository):
    """In-memory implementation of IAudienceProfileRepository for test isolation."""

    def __init__(self) -> None:
        self._profiles: Dict[str, AudienceProfile] = {}
        # Prepopulate with built-in profiles
        for p in get_all_builtin_profiles():
            self._profiles[p.profile_id] = p.model_copy(deep=True)

    async def seed_builtin_profiles(self) -> None:
        for p in get_all_builtin_profiles():
            if p.profile_id not in self._profiles:
                self._profiles[p.profile_id] = p.model_copy(deep=True)

    async def get_profile(self, profile_id: str) -> Optional[AudienceProfile]:
        if profile_id in self._profiles:
            return self._profiles[profile_id].model_copy(deep=True)
        try:
            return get_builtin_profile(profile_id)
        except KeyError:
            return None

    async def list_profiles(self) -> List[AudienceProfile]:
        return [p.model_copy(deep=True) for p in self._profiles.values()]

    async def save_profile(self, profile: AudienceProfile) -> AudienceProfile:
        self._profiles[profile.profile_id] = profile.model_copy(deep=True)
        return self._profiles[profile.profile_id]
