import asyncio
from typing import List, Optional, Dict, Any
from google.cloud.firestore_v1.client import Client as FirestoreClient

from app.models.audience_profile import AudienceProfile
from app.repositories.interfaces.audience_profile_repository import IAudienceProfileRepository
from app.core.audience_profiles import get_all_builtin_profiles, get_builtin_profile, BUILTIN_PROFILES
from app.db.firestore import get_firestore_client
from app.config.logging import get_logger

logger = get_logger(__name__)


class FirestoreAudienceProfileRepository(IAudienceProfileRepository):
    """
    Firestore persistent repository for Audience Profiles.
    Collection: audience_profiles/{profile_id}
    """

    def __init__(self, client: Optional[FirestoreClient] = None) -> None:
        self._client = client

    @property
    def client(self) -> FirestoreClient:
        if self._client is None:
            self._client = get_firestore_client()
        return self._client

    def _seed_sync(self) -> None:
        collection = self.client.collection("audience_profiles")
        batch = self.client.batch()
        count = 0
        for profile in get_all_builtin_profiles():
            doc_ref = collection.document(profile.profile_id)
            doc = doc_ref.get()
            if not doc.exists:
                batch.set(doc_ref, profile.model_dump(mode="json"))
                count += 1
        if count > 0:
            batch.commit()
            logger.info(f"[Firestore] Seeded {count} built-in audience profiles.")

    async def seed_builtin_profiles(self) -> None:
        """Idempotently seeds built-in audience profiles."""
        await asyncio.to_thread(self._seed_sync)

    def _get_sync(self, profile_id: str) -> Optional[AudienceProfile]:
        doc_ref = self.client.collection("audience_profiles").document(profile_id)
        doc = doc_ref.get()
        if doc.exists:
            return AudienceProfile.model_validate(doc.to_dict())
        
        # Check built-in fallback
        try:
            return get_builtin_profile(profile_id)
        except KeyError:
            return None

    async def get_profile(self, profile_id: str) -> Optional[AudienceProfile]:
        """Retrieves an audience profile by ID."""
        return await asyncio.to_thread(self._get_sync, profile_id)

    def _list_sync(self) -> List[AudienceProfile]:
        docs = list(self.client.collection("audience_profiles").stream())
        profiles_dict = {p.profile_id: p for p in get_all_builtin_profiles()}
        for doc in docs:
            data = doc.to_dict()
            prof = AudienceProfile.model_validate(data)
            profiles_dict[prof.profile_id] = prof
        return list(profiles_dict.values())

    async def list_profiles(self) -> List[AudienceProfile]:
        """Returns all audience profiles."""
        return await asyncio.to_thread(self._list_sync)

    def _save_sync(self, profile: AudienceProfile) -> AudienceProfile:
        doc_ref = self.client.collection("audience_profiles").document(profile.profile_id)
        doc_ref.set(profile.model_dump(mode="json"))
        logger.info(f"[Firestore] Saved audience profile '{profile.profile_id}' ({profile.name})")
        return profile

    async def save_profile(self, profile: AudienceProfile) -> AudienceProfile:
        """Saves custom audience profile to Firestore."""
        return await asyncio.to_thread(self._save_sync, profile)
