"""Firestore implementation of IMarketPolicyRepository."""
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from google.cloud.firestore_v1 import FieldFilter
from app.db.firestore import get_firestore_client
from app.repositories.interfaces.policy_repository import IMarketPolicyRepository
from app.models.policy import MarketPolicy, PolicyResearchStatus
from app.config.logging import get_logger

logger = get_logger(__name__)

POLICIES_COLLECTION = "market_policies"


class FirestoreMarketPolicyRepository(IMarketPolicyRepository):
    """Firestore-backed market policy repository."""

    def _get_db(self):
        return get_firestore_client()

    async def save(self, policy: MarketPolicy, project_id: Optional[str] = None) -> MarketPolicy:
        """Saves or overwrites a policy document."""
        def _save():
            db = self._get_db()
            doc_ref = db.collection(POLICIES_COLLECTION).document(policy.policy_id)
            data = policy.model_dump(mode="json")
            if project_id:
                data["project_id"] = project_id
            doc_ref.set(data)
            return policy
        return await asyncio.to_thread(_save)

    async def get_by_id(self, policy_id: str) -> Optional[MarketPolicy]:
        """Retrieves a policy by ID."""
        def _get():
            db = self._get_db()
            doc = db.collection(POLICIES_COLLECTION).document(policy_id).get()
            if not doc.exists:
                return None
            return MarketPolicy(**doc.to_dict())
        return await asyncio.to_thread(_get)

    async def find_recent(
        self, country: str, release_type: str, audience: str, max_age_hours: int = 24
    ) -> Optional[MarketPolicy]:
        """Finds a recent matching policy within the TTL window."""
        def _find():
            db = self._get_db()
            cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
            query = (
                db.collection(POLICIES_COLLECTION)
                .where(filter=FieldFilter("country", "==", country))
                .where(filter=FieldFilter("release_type", "==", release_type))
                .where(filter=FieldFilter("audience", "==", audience))
                .where(filter=FieldFilter("status", "==", PolicyResearchStatus.READY.value))
            )
            docs = list(query.stream())
            if not docs:
                return None

            valid_policies = []
            for doc in docs:
                data = doc.to_dict()
                created = data.get("created_at")
                if isinstance(created, str):
                    try:
                        created_dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
                    except Exception:
                        continue
                elif isinstance(created, datetime):
                    created_dt = created if created.tzinfo else created.replace(tzinfo=timezone.utc)
                else:
                    continue

                if created_dt >= cutoff:
                    valid_policies.append((created_dt, data))

            if not valid_policies:
                return None

            valid_policies.sort(key=lambda item: item[0], reverse=True)
            return MarketPolicy(**valid_policies[0][1])

        return await asyncio.to_thread(_find)

    async def list_for_project(self, project_id: str) -> List[MarketPolicy]:
        """Lists policies associated with a project."""
        def _list():
            db = self._get_db()
            query = (
                db.collection(POLICIES_COLLECTION)
                .where(filter=FieldFilter("project_id", "==", project_id))
            )
            policies = [MarketPolicy(**doc.to_dict()) for doc in query.stream()]
            policies.sort(key=lambda p: p.created_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
            return policies[:10]
        return await asyncio.to_thread(_list)


# Alias for compatibility
FirestorePolicyRepository = FirestoreMarketPolicyRepository

