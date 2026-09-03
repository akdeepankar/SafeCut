"""Interface for MarketPolicy Firestore persistence."""
from abc import ABC, abstractmethod
from typing import Optional, List
from app.models.policy import MarketPolicy


class IMarketPolicyRepository(ABC):
    @abstractmethod
    async def save(self, policy: MarketPolicy, project_id: Optional[str] = None) -> MarketPolicy:
        pass

    @abstractmethod
    async def get_by_id(self, policy_id: str) -> Optional[MarketPolicy]:
        pass

    @abstractmethod
    async def find_recent(
        self, country: str, release_type: str, audience: str, max_age_hours: int = 24
    ) -> Optional[MarketPolicy]:
        pass

    @abstractmethod
    async def list_for_project(self, project_id: str) -> List[MarketPolicy]:
        pass
