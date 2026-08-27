from typing import Optional, List, Dict
from app.models.adaptation import (
    AdaptationPlan,
    PlanAdaptationsResponse,
    AdaptationPlansListResponse,
    AdaptationPlanSummaryResponse,
)
from app.agents.adaptation_planner_agent import AdaptationPlannerAgent
from app.agents.interfaces import AgentContext
from app.models.enums import AdaptationPlanStatus
from app.repositories.interfaces.adaptation_repository import IAdaptationPlanRepository
from app.core.exceptions import (
    AdaptationPlansNotFoundError,
    AdaptationPlanningError,
    AdaptationPlanSupersededError,
)
from app.config.logging import get_logger

logger = get_logger(__name__)


class AdaptationPlanningService:
    """Orchestration service for SafeCut adaptation planning workflow."""

    def __init__(
        self,
        agent: AdaptationPlannerAgent,
        plan_repository: IAdaptationPlanRepository,
    ) -> None:
        self.agent = agent
        self.plan_repo = plan_repository

    async def plan_adaptations(
        self,
        video_id: str,
        audience_profile_id: str = "FAMILY",
        force: bool = False,
    ) -> PlanAdaptationsResponse:
        """Executes adaptation planning on sensitive detections."""
        logger.info(
            f"[AdaptationPlanningService] Triggering plan_adaptations for video_id={video_id}, "
            f"profile={audience_profile_id}, force={force}"
        )
        context = AgentContext(
            video_id=video_id,
            metadata={"audience_profile_id": audience_profile_id, "force": force},
        )
        result = await self.agent.run(context)
        if not result.success:
            raise AdaptationPlanningError(result.error or "Adaptation planning failed.")

        return PlanAdaptationsResponse(
            video_id=video_id,
            status=result.data.get("status", "adaptations_planned"),
            detections_processed=result.data.get("detections_processed", 0),
            plans_created=result.data.get("plans_created", 0),
        )

    async def get_plans(
        self,
        video_id: str,
        strategy: Optional[str] = None,
        category: Optional[str] = None,
        subtype: Optional[str] = None,
        scene_id: Optional[str] = None,
        detection_id: Optional[str] = None,
        audience_profile_id: Optional[str] = None,
        status: Optional[AdaptationPlanStatus] = None,
        include_history: bool = False,
    ) -> AdaptationPlansListResponse:
        """Retrieves adaptation plans with optional filtering."""
        plans = await self.plan_repo.get_plans(
            video_id=video_id,
            strategy=strategy,
            category=category,
            subtype=subtype,
            scene_id=scene_id,
            detection_id=detection_id,
            audience_profile_id=audience_profile_id,
            status=status,
            include_history=include_history,
        )
        return AdaptationPlansListResponse(
            video_id=video_id,
            plan_count=len(plans),
            plans=plans,
        )

    async def get_plan(
        self, video_id: str, plan_id: str
    ) -> Optional[AdaptationPlan]:
        """Retrieves a single adaptation plan by plan_id."""
        plan = await self.plan_repo.get_plan(video_id=video_id, plan_id=plan_id)
        if not plan:
            raise AdaptationPlansNotFoundError(video_id=video_id)
        return plan

    async def validate_plan_for_execution(
        self, video_id: str, plan_id: str
    ) -> AdaptationPlan:
        """
        Validates that a plan exists and is ACTIVE for execution.
        Raises AdaptationPlanSupersededError (HTTP 409) if plan is SUPERSEDED.
        """
        plan = await self.get_plan(video_id=video_id, plan_id=plan_id)
        if plan.status == AdaptationPlanStatus.SUPERSEDED:
            raise AdaptationPlanSupersededError(
                plan_id=plan.plan_id,
                superseded_by_plan_id=plan.superseded_by_plan_id,
            )
        return plan

    async def get_summary(
        self, video_id: str
    ) -> AdaptationPlanSummaryResponse:
        """Calculates summary statistics of adaptation plans grouped by strategy and risk."""
        plans = await self.plan_repo.get_plans(video_id=video_id)
        by_strategy: Dict[str, int] = {}
        by_risk: Dict[str, int] = {}

        for p in plans:
            strat_key = p.strategy.value if hasattr(p.strategy, "value") else str(p.strategy)
            risk_key = p.adaptation_risk.value if hasattr(p.adaptation_risk, "value") else str(p.adaptation_risk)
            by_strategy[strat_key] = by_strategy.get(strat_key, 0) + 1
            by_risk[risk_key] = by_risk.get(risk_key, 0) + 1

        return AdaptationPlanSummaryResponse(
            video_id=video_id,
            total=len(plans),
            by_strategy=by_strategy,
            by_risk=by_risk,
        )
