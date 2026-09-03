"""Orchestrates market policy research with Firestore caching."""
from typing import Optional
from app.config.settings import settings
from app.config.logging import get_logger
from app.models.policy import MarketPolicy, PolicyResearchStatus, ResearchPolicyRequest
from app.repositories.interfaces.policy_repository import IMarketPolicyRepository
from app.agents.market_policy_research_agent import MarketPolicyResearchAgent

logger = get_logger(__name__)


class MarketPolicyService:
    """
    Orchestrates the full market policy research lifecycle:
    - Cache lookup (Firestore)
    - Parallel Search + Gemini synthesis (if cache miss or force_refresh)
    - Persistence
    """

    def __init__(
        self,
        policy_repository: Optional[IMarketPolicyRepository] = None,
        research_agent: Optional[MarketPolicyResearchAgent] = None,
    ) -> None:
        if policy_repository is None:
            from app.repositories.firestore.policy_repository import FirestoreMarketPolicyRepository
            policy_repository = FirestoreMarketPolicyRepository()
        self.policy_repo = policy_repository
        self.research_agent = research_agent or MarketPolicyResearchAgent()

    async def research_policy(self, request: ResearchPolicyRequest) -> MarketPolicy:
        """
        Main entry: returns an existing recent policy or researches a new one.
        """
        ttl_hours = settings.POLICY_RESEARCH_TTL_HOURS

        # 1. Cache check (unless force_refresh)
        if not request.force_refresh:
            existing = await self.policy_repo.find_recent(
                country=request.country,
                release_type=request.release_type,
                audience=request.audience,
                max_age_hours=ttl_hours,
            )
            if existing:
                logger.info(
                    f"[MarketPolicyService] Returning cached policy policy_id={existing.policy_id} "
                    f"for {request.country}/{request.release_type}/{request.audience}"
                )
                return existing

        # 2. Execute fresh research via Parallel
        policy = await self.research_agent.research(request)

        # 3. Persist
        if policy.status == PolicyResearchStatus.READY:
            await self.policy_repo.save(policy, project_id=request.project_id)
            logger.info(f"[MarketPolicyService] Saved new policy policy_id={policy.policy_id}")
        else:
            logger.warning(f"[MarketPolicyService] Policy research failed, not persisting: {policy.error}")

        return policy

    async def get_policy(self, policy_id: str) -> Optional[MarketPolicy]:
        return await self.policy_repo.get_by_id(policy_id)
