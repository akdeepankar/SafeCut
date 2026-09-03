"""Market policy research API endpoints."""
from fastapi import APIRouter, Depends, HTTPException, status
from typing import Optional

from app.models.policy import MarketPolicy, ResearchPolicyRequest
from app.services.market_policy_service import MarketPolicyService
from app.repositories.firestore.policy_repository import FirestoreMarketPolicyRepository
from app.agents.market_policy_research_agent import MarketPolicyResearchAgent
from app.services.parallel_search_service import ParallelSearchService, ParallelSearchError
from app.config.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/policies", tags=["Market Policies"])


def get_policy_service() -> MarketPolicyService:
    """Dependency provider for MarketPolicyService."""
    return MarketPolicyService(
        policy_repository=FirestoreMarketPolicyRepository(),
        research_agent=MarketPolicyResearchAgent(
            search_service=ParallelSearchService()
        ),
    )


@router.post(
    "/research",
    response_model=MarketPolicy,
    status_code=status.HTTP_200_OK,
    summary="Research a market-specific content adaptation policy",
    description="Executes Parallel Search API to research live web sources and synthesizes a structured MarketPolicy. Uses Firestore cache to avoid repeated calls.",
)
async def research_market_policy(
    request: ResearchPolicyRequest,
    service: MarketPolicyService = Depends(get_policy_service),
) -> MarketPolicy:
    """Research and return a market content policy."""
    try:
        policy = await service.research_policy(request)
        if policy.status.value == "failed":
            raise HTTPException(
                status_code=503,
                detail=policy.error or "Market policy research failed.",
            )
        return policy
    except ParallelSearchError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[PoliciesAPI] Unexpected error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Policy research failed unexpectedly.")


@router.get(
    "/{policy_id}",
    response_model=MarketPolicy,
    summary="Retrieve a saved market policy by ID",
)
async def get_policy(
    policy_id: str,
    service: MarketPolicyService = Depends(get_policy_service),
) -> MarketPolicy:
    """Retrieves a previously researched policy."""
    policy = await service.get_policy(policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy '{policy_id}' not found.")
    return policy
